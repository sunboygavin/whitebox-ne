"""控制面之外、需要在网元内可执行的数据面逻辑。

VPP 负责 SRv6 / IPsec(AES,DES,3DES) / NAT66 / NAT64 / ACL / QoS / BFD。
这里实现：APN DOH、IFIT（RFC 8321 染色）、国密 ESP、ALG、零信任判定、
内容安全示例引擎、以及与 VPP 平行的可单测报文处理。
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from . import gm
from .profile import (
    APN_CAPACITY,
    APP_PROTOCOL_TARGET,
    ARCHIVE_DEPTH,
    CVE_SIGNATURE_TARGET,
    IFIT_HEAD_CAPACITY,
    IFIT_PERIODS,
    IPSEC_POLICY_CAPACITY,
    IPSEC_TUNNEL_CAPACITY,
    IPS_SIGNATURE_TARGET,
    URL_CLOUD_TARGET,
)

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:  # pragma: no cover
    AESGCM = None


def _checksum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\x00"
    total = sum(int.from_bytes(data[i : i + 2], "big") for i in range(0, len(data), 2))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


@dataclass
class ApnInstance:
    name: str
    apn_id: int
    src: str = ""
    dst: str = ""
    proto: str = "any"
    sport: int = 0
    dport: int = 0
    packets: int = 0


@dataclass
class IfitInstance:
    name: str
    vpn: str
    interface: str
    src: str
    dst: str
    proto: int
    sport: int
    dport: int
    period: int
    e2e: bool = True
    hop: bool = True
    color: int = 0
    tx: int = 0
    rx: int = 0


@dataclass
class AclRule:
    acl: str
    rule_id: int
    action: str
    src: str = "any"
    dst: str = "any"
    src6: str = ""
    dst6: str = ""
    proto: str = "ip"
    sport: str = "any"
    dport: str = "any"
    mac: str = ""
    app: str = ""
    zone: str = ""
    time_range: str = ""


@dataclass
class SecurityPolicy:
    name: str
    src_zone: str = "any"
    dst_zone: str = "any"
    action: str = "permit"
    src_addr: str = "any"
    dst_addr: str = "any"
    src6: str = ""
    dst6: str = ""
    service: str = "any"
    application: str = ""
    time_range: str = ""
    mac: str = ""


class DataEngine:
    def __init__(self, security: bool):
        self.security = security
        self.apn: dict[str, ApnInstance] = {}
        self.ifit: dict[str, IfitInstance] = {}
        self.acls: dict[str, list[AclRule]] = {}
        self.policies: list[SecurityPolicy] = []
        self.zones: dict[str, list[str]] = {}
        self.time_ranges: dict[str, dict] = {}
        self.ipsec_proposals: dict[str, dict] = {}
        self.ipsec_policies: dict[str, dict] = {}
        self.sas: list[dict] = []
        self.nat66: list[dict] = []
        self.nat64_prefix = ""
        self.nat64_pool: list[str] = []
        self.nat44: list[dict] = []
        self.ztna: list[dict] = []
        self.ztna_decisions: list[dict] = []
        self.alg_hits: dict[str, int] = {}
        self.ips_loaded = False
        self.ips_hits = 0
        self.qos: dict[str, dict] = {}
        self._sigs = list(SAMPLE_SIGNATURES)
        self._apps = dict(SAMPLE_APPS)
        self._urls = dict(SAMPLE_URLS)

    # ----- APN -----
    def add_apn(self, inst: ApnInstance) -> None:
        if inst.name not in self.apn and len(self.apn) >= APN_CAPACITY:
            raise ValueError(f"APN 实例已达数联CPE 上限 {APN_CAPACITY}")
        if not (0 <= inst.apn_id < APN_CAPACITY):
            raise ValueError(f"APN ID 必须落在 0..{APN_CAPACITY - 1}")
        self.apn[inst.name] = inst

    def encapsulate_apn(self, name: str, payload: bytes) -> bytes:
        inst = self.apn[name]
        doh = self._build_doh(inst.apn_id)
        inst.packets += 1
        return doh + payload

    @staticmethod
    def _build_doh(apn_id: int) -> bytes:
        option = b"\x1e\x08" + b"APN1" + struct.pack("!I", apn_id)  # 10
        pad = b"\x01\x04\x00\x00\x00\x00"  # 6 -> 16 bytes options
        # header = next(1) + hdr_ext_len(1) + options(16) = 18, not aligned.
        # options must make total multiple of 8. next+len = 2, so options % 8 == 6.
        # 10 byte option + 4 byte Pad1? PadN: type 1, len, data.
        # 2 + options = 8 * (hdr_ext_len+1). Let options be 22 bytes: total 24, hdr_ext_len=2.
        option = b"\x1e\x0c" + b"APN1" + struct.pack("!I", apn_id) + b"\x00\x00\x00\x00"  # 2+12=14
        pad = b"\x01\x06" + b"\x00" * 6  # 8 -> options 22
        return bytes([59, 2]) + option + pad  # 24 bytes

    # ----- IFIT -----
    def add_ifit(self, inst: IfitInstance) -> None:
        if inst.period not in IFIT_PERIODS:
            raise ValueError(f"IFIT 周期只能是 {list(IFIT_PERIODS)} 秒")
        if inst.name not in self.ifit and len(self.ifit) >= IFIT_HEAD_CAPACITY:
            raise ValueError(f"IFIT 头节点实例已达 {IFIT_HEAD_CAPACITY}")
        self.ifit[inst.name] = inst

    def ifit_mark(self, name: str, payload: bytes, rx: bool = False) -> bytes:
        inst = self.ifit[name]
        # RFC 8321 交替染色：用首字节的最低位承载 color（实验封装，便于单测往返）。
        color = inst.color & 1
        marked = bytes([payload[0] & 0xFE | color]) + payload[1:] if payload else bytes([color])
        if rx:
            inst.rx += 1
        else:
            inst.tx += 1
        return marked

    def ifit_rotate(self, name: str) -> None:
        inst = self.ifit[name]
        inst.color ^= 1

    def ifit_loss(self, name: str) -> int:
        inst = self.ifit[name]
        return abs(inst.tx - inst.rx)

    # ----- ACL -----
    def add_acl(self, rule: AclRule) -> None:
        self.acls.setdefault(rule.acl, [])
        self.acls[rule.acl] = [r for r in self.acls[rule.acl] if r.rule_id != rule.rule_id]
        self.acls[rule.acl].append(rule)
        self.acls[rule.acl].sort(key=lambda r: r.rule_id)

    def match_acl(self, acl: str, pkt: dict) -> str:
        for rule in self.acls.get(acl, []):
            if rule.src not in ("any", "", pkt.get("src")) and pkt.get("src") != rule.src:
                if not _prefix_has(rule.src, pkt.get("src", "")):
                    continue
            if rule.dst not in ("any", "", pkt.get("dst")) and not _prefix_has(rule.dst, pkt.get("dst", "")):
                continue
            if rule.src6 and pkt.get("src6") and not pkt["src6"].startswith(rule.src6.split("/")[0]):
                continue
            if rule.proto not in ("ip", "any", pkt.get("proto")):
                continue
            if rule.dport not in ("any", "", str(pkt.get("dport"))):
                continue
            if rule.mac and rule.mac.lower() != str(pkt.get("mac", "")).lower():
                continue
            if rule.app and rule.app != pkt.get("app"):
                continue
            if rule.zone and rule.zone != pkt.get("zone"):
                continue
            return rule.action
        return "deny"

    # ----- QoS -----
    def set_car(self, name: str, cir_kbps: int, pir_kbps: int) -> None:
        self.qos[name] = {"cir": cir_kbps, "pir": pir_kbps, "green": 0, "yellow": 0, "red": 0}

    def police(self, name: str, bits: int) -> str:
        q = self.qos[name]
        # 单报文着色：不超过 CIR 绿，不超过 PIR 黄，否则红。
        if bits <= q["cir"] * 1000:
            q["green"] += 1
            return "green"
        if bits <= q["pir"] * 1000:
            q["yellow"] += 1
            return "yellow"
        q["red"] += 1
        return "red"

    # ----- IPsec -----
    def add_proposal(self, name: str, **fields) -> None:
        self.ipsec_proposals[name] = fields

    def add_policy(self, name: str, **fields) -> None:
        if name not in self.ipsec_policies and len(self.ipsec_policies) >= IPSEC_POLICY_CAPACITY:
            raise ValueError(f"IPsec 策略已达数联CPE 上限 {IPSEC_POLICY_CAPACITY}")
        self.ipsec_policies[name] = fields

    def add_sa(self, sa: dict) -> None:
        self.sas = [item for item in self.sas if item.get("name") != sa.get("name")]
        if len(self.sas) >= IPSEC_TUNNEL_CAPACITY:
            raise ValueError(f"IPsec 隧道已达数联CPE 上限 {IPSEC_TUNNEL_CAPACITY}")
        self.sas.append(sa)

    def esp_protect(self, proposal: str, payload: bytes) -> bytes:
        prop = self.ipsec_proposals[proposal]
        alg = prop["encryption"]
        mode = prop.get("mode", "tunnel")
        key = bytes.fromhex(prop["key"])
        spi = int(prop.get("spi", 1))
        seq = int(prop.get("seq", 1))
        prop["seq"] = seq + 1
        iv = hashlib.sha256(f"{proposal}:{seq}".encode()).digest()[: _iv_len(alg)]
        ct, icv = _encrypt(alg, key, iv, payload)
        # SPI | SEQ | IV | ciphertext | ICV | mode tag
        blob = struct.pack("!II", spi, seq) + iv + ct + icv
        return bytes([1 if mode == "tunnel" else 0, len(alg)]) + alg.encode() + blob

    def esp_unprotect(self, proposal: str, blob: bytes) -> bytes:
        prop = self.ipsec_proposals[proposal]
        alg = prop["encryption"]
        key = bytes.fromhex(prop["key"])
        # skip mode byte + alg
        alen = blob[1]
        rest = blob[2 + alen :]
        spi, seq = struct.unpack("!II", rest[:8])
        iv_len = _iv_len(alg)
        iv = rest[8 : 8 + iv_len]
        icv_len = _icv_len(alg)
        ct = rest[8 + iv_len : -icv_len] if icv_len else rest[8 + iv_len :]
        icv = rest[-icv_len:] if icv_len else b""
        plain = _decrypt(alg, key, iv, ct, icv)
        if spi != int(prop.get("spi", 1)):
            raise ValueError("SPI mismatch")
        return plain

    # ----- NAT -----
    def add_nat66(self, local: str, external: str) -> None:
        self.nat66.append({"local": local, "external": external, "hits": 0})

    def translate_nat66(self, src: str, dst: str) -> tuple[str, str]:
        for m in self.nat66:
            if src == m["local"]:
                m["hits"] += 1
                return m["external"], dst
            if dst == m["external"]:
                m["hits"] += 1
                return src, m["local"]
        return src, dst

    def set_nat64(self, prefix: str, pool: list[str]) -> None:
        self.nat64_prefix = prefix
        self.nat64_pool = pool

    def embed_nat64(self, ipv4: str) -> str:
        # RFC 6052 /96
        parts = [int(x) for x in ipv4.split(".")]
        hextets = f"{parts[0]:02x}{parts[1]:02x}:{parts[2]:02x}{parts[3]:02x}"
        base = self.nat64_prefix.split("/")[0]
        if not base.endswith("::"):
            base = "64:ff9b::"
        return base + hextets

    # ----- ALG -----
    def alg_detect(self, payload: bytes) -> str:
        text = payload.decode("latin1", errors="ignore")
        name = "unknown"
        if payload[:2] in (b"\x00\x01", b"\x00\x00") or b"\x00\x01\x00\x01" in payload[:12]:
            name = "dns" if len(payload) > 12 else "unknown"
        if text.startswith("PORT ") or text.startswith("EPRT ") or "220 " in text[:8]:
            name = "ftp"
        if text.startswith("INVITE ") or text.startswith("SIP/2.0"):
            name = "sip"
        if text.startswith("DESCRIBE ") or text.startswith("RTSP/"):
            name = "rtsp"
        if payload[:4] == b"\x03\x00\x00" or b"H323" in payload[:16]:
            name = "h323"
        if b"NetBIOS" in payload or payload[:4] == b"\x81\x00\x00\x00":
            name = "netbios"
        if text.startswith("MSN") or b"MSNP" in payload[:8]:
            name = "msn"
        if payload[:2] == b"\x00\x01" and b"PPTP" in payload:
            name = "pptp"
        if text.startswith("stderr") or payload[:1] == b"\x02" and b"rsh" in payload[:16]:
            name = "rsh"
        if payload[:2] == b"\x00\x00" and b"(DESCRIPTION=" in payload:
            name = "sqlnet"
        if name == "unknown" and b"(DESCRIPTION=" in payload:
            name = "sqlnet"
        if name != "unknown":
            self.alg_hits[name] = self.alg_hits.get(name, 0) + 1
        return name

    def alg_rewrite_ftp_port(self, line: str, new_host: str, new_port: int) -> str:
        h = new_host.split(".")
        p1, p2 = new_port // 256, new_port % 256
        self.alg_hits["ftp"] = self.alg_hits.get("ftp", 0) + 1
        return f"PORT {','.join(h)},{p1},{p2}\r\n"

    # ----- ZTNA -----
    def add_ztna(self, policy: dict) -> None:
        self.ztna = [p for p in self.ztna if p["name"] != policy["name"]]
        self.ztna.append(policy)

    def ztna_eval(self, user: str, score: int, dest: str) -> str:
        decision = "deny"
        for p in self.ztna:
            users = p.get("users") or []
            if users and user not in users:
                continue
            if score < int(p.get("min_score", 0)):
                continue
            if p.get("dest") and p["dest"] not in ("any", dest):
                continue
            decision = p.get("action", "permit")
            break
        self.ztna_decisions.append({"user": user, "score": score, "dest": dest, "action": decision})
        return decision

    # ----- content security -----
    def load_builtin_signatures(self) -> int:
        self.ips_loaded = True
        return len(self._sigs)

    def scan(self, payload: bytes) -> dict | None:
        for sig in self._sigs:
            if sig["content"] in payload:
                self.ips_hits += 1
                return {"id": sig["id"], "name": sig["name"], "action": sig["action"]}
        return None

    def scan_archive(self, layers: list[bytes]) -> dict:
        if len(layers) > ARCHIVE_DEPTH:
            return {"action": "block", "reason": f"压缩层数 {len(layers)} 超过 {ARCHIVE_DEPTH}"}
        for layer in layers:
            hit = self.scan(layer)
            if hit:
                hit["reason"] = "signature"
                return hit
        return {"action": "permit", "reason": "clean", "layers": len(layers)}

    def classify_app(self, dport: int, payload: bytes = b"") -> str:
        if payload.startswith(b"GET ") or payload.startswith(b"POST ") or payload.startswith(b"HTTP/"):
            return "http"
        return self._apps.get(dport, "unknown")

    def lookup_url(self, url: str) -> dict:
        cat = self._urls.get(url)
        return {
            "url": url,
            "category": cat or "unknown",
            "source": "local" if cat else "cloud-adapter-empty",
            "local_entries": len(self._urls),
            "cloud_target": URL_CLOUD_TARGET,
            "cloud_loaded": False,
        }

    def capability(self) -> dict:
        return {
            "ips_loaded": len(self._sigs) if self.ips_loaded else 0,
            "ips_target": IPS_SIGNATURE_TARGET,
            "cve_target": CVE_SIGNATURE_TARGET,
            "app_loaded": len(self._apps),
            "app_target": APP_PROTOCOL_TARGET,
            "url_local": len(self._urls),
            "url_cloud_target": URL_CLOUD_TARGET,
            "archive_depth": ARCHIVE_DEPTH,
            "feed": "未挂载商用特征库；检测引擎与示例规则已运行，feed 目录可替换为 Suricata/ET 规则",
        }


def _prefix_has(rule: str, ip: str) -> bool:
    if rule in ("any", "", ip):
        return True
    if "/" not in rule:
        return rule == ip
    net, bits = rule.split("/")
    return ip.startswith(".".join(net.split(".")[: max(1, int(bits) // 8)])) or ip == net


def _iv_len(alg: str) -> int:
    if alg.startswith("aes-gcm") or alg.startswith("sm4") or alg.startswith("aes-cbc"):
        return 16
    return 8


def _icv_len(alg: str) -> int:
    if alg.startswith("aes-gcm"):
        return 16
    if alg.startswith("sm4"):
        return 32
    return 0


def _encrypt(alg: str, key: bytes, iv: bytes, data: bytes) -> tuple[bytes, bytes]:
    if alg == "sm4-cbc":
        ct = gm.sm4_cbc_encrypt(key, iv[:16], data)
        return ct, gm.sm3(key + iv + ct)
    if alg.startswith("aes-gcm"):
        if AESGCM is None:
            raise RuntimeError("AESGCM unavailable")
        # AESGCM wants 12-byte nonce; fold iv.
        nonce = iv[:12]
        ct_tag = AESGCM(key).encrypt(nonce, data, None)
        return ct_tag[:-16], ct_tag[-16:]
    cipher_alg, block = _block_alg(alg, key)
    pad_n = block - (len(data) % block)
    padded = data + bytes([pad_n]) * pad_n
    enc = Cipher(cipher_alg, modes.CBC(iv[:block])).encryptor()
    return enc.update(padded) + enc.finalize(), b""


def _decrypt(alg: str, key: bytes, iv: bytes, ct: bytes, icv: bytes) -> bytes:
    if alg == "sm4-cbc":
        if gm.sm3(key + iv + ct) != icv:
            raise ValueError("SM3 ICV mismatch")
        return gm.sm4_cbc_decrypt(key, iv[:16], ct)
    if alg.startswith("aes-gcm"):
        nonce = iv[:12]
        return AESGCM(key).decrypt(nonce, ct + icv, None)
    cipher_alg, block = _block_alg(alg, key)
    dec = Cipher(cipher_alg, modes.CBC(iv[:block])).decryptor()
    plain = dec.update(ct) + dec.finalize()
    n = plain[-1]
    return plain[:-n]


def _block_alg(alg: str, key: bytes):
    if alg == "des-cbc":
        # 单 DES：24 字节 K1=K2=K3 的 3DES 等价实现，cryptography 仍提供 TripleDES。
        k = key[:8]
        return algorithms.TripleDES(k + k + k), 8
    if alg == "3des-cbc":
        return algorithms.TripleDES(key[:24]), 8
    if alg == "aes-cbc-128":
        return algorithms.AES(key[:16]), 16
    if alg == "aes-cbc-192":
        return algorithms.AES(key[:24]), 16
    if alg == "aes-cbc-256":
        return algorithms.AES(key[:32]), 16
    raise ValueError(f"unsupported alg {alg}")


SAMPLE_SIGNATURES = [
    {"id": 1001, "name": "eicar-test", "content": b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR", "action": "block"},
    {"id": 1002, "name": "sqli-or-1", "content": b"' OR 1=1", "action": "block"},
    {"id": 1003, "name": "cmd-injection", "content": b";rm -rf", "action": "block"},
    {"id": 1004, "name": "xss-script", "content": b"<script>alert(1)</script>", "action": "block"},
    {"id": 1005, "name": "log4j-probe", "content": b"${jndi:ldap://", "action": "block"},
]

SAMPLE_APPS = {
    20: "ftp",
    21: "ftp",
    22: "ssh",
    23: "telnet",
    25: "smtp",
    53: "dns",
    80: "http",
    110: "pop3",
    123: "ntp",
    161: "snmp",
    179: "bgp",
    443: "https",
    554: "rtsp",
    1433: "mssql",
    1521: "sqlnet",
    1723: "pptp",
    1883: "mqtt",
    3306: "mysql",
    3389: "rdp",
    5060: "sip",
    5222: "xmpp",
    5900: "vnc",
    6379: "redis",
    8080: "http-alt",
    8443: "https-alt",
    53_53: "dns",
}

SAMPLE_URLS = {
    "http://example.com/": "business",
    "http://malware.test/eicar": "malicious",
    "https://bank.example/": "finance",
    "http://ads.example/": "advertising",
}
