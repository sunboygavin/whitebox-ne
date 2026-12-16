"""IPsec VPN（IKEv2，站点到站点，基于隧道接口）与 GRE 隧道。

按华为 AR/NE 的写法配置：

    ike proposal 10                       IKE 安全提议（加密/完整性/DH/生存期）
    ike peer HQ                           IKE 对等体（版本 2、预共享密钥、对端地址、DPD）
    ipsec proposal P1                     IPsec 安全提议（ESP 加密/认证）
    ipsec profile PF1                     安全框架：ike-peer + proposal + SA 生存期
    interface Tunnel1                     隧道接口
     tunnel-protocol ipsec                （或 gre）
     source GE0/0/0 | <IP>
     destination <IP>
     ip address 172.16.0.1 255.255.255.252
     ipsec profile PF1
    ip route-static 10.2.0.0 24 Tunnel1   需要保护的流量路由进隧道

落地（合一数据面，cpbridge）：
- 隧道接口在 VPP 里是 ipip（或 gre）接口，tag 为控制面接口名 tunN，cpbridge 上报给 zebra，
  地址、路由都经 FRR 下发，路由协议（OSPF/IS-IS/BGP）可以直接跑在隧道上；
- IKEv2 协商与 ESP 加解密都在 VPP 数据面（ikev2 插件 + crypto engine：ipsecmb/native/openssl），
  一条隧道对应一个 VPP ikev2 profile（tunN），SA 建立后 VPP 自动做 tunnel protect；
- 常驻服务 IpsecService 每 3 秒对账：没有 SA 的隧道按角色主动发起协商（地址小的一端先发起，
  另一端 15 秒后兜底，避免两端同时发起产生重复 SA；发起按 10/20/40…120 秒退避）；隧道 up/down 产生告警与日志；
  DPD 由 VPP liveness 完成（全局参数，取各对等体配置的最小值）。

约束（如实说明，与华为对比文档一致）：
- 只支持 IKEv2、预共享密钥认证；不支持 IKEv1、证书、国密 SM1/SM4（VPP ikev2 插件无对应实现）；
- 一个 IKE 对等体使用一个 IKE 提议（华为可配多个按序匹配）；
- 不支持 PFS（VPP ikev2 子 SA 不做额外 DH），配置时报错；
- 只做基于路由（隧道接口）的 IPsec；基于 ACL 的 ipsec policy 未实现。
"""

from __future__ import annotations

import ipaddress
import json
import re
import threading
import time
from pathlib import Path

from . import alarms

# ----------------------------------------------------------------------
# 算法映射（华为名 → VPP ikev2 名）

IKE_ENC = {
    "aes-128": "aes-cbc 128", "aes-192": "aes-cbc 192", "aes-256": "aes-cbc 256",
    "aes-cbc-128": "aes-cbc 128", "aes-cbc-192": "aes-cbc 192", "aes-cbc-256": "aes-cbc 256",
    "aes-gcm-128": "aes-gcm-16 128", "aes-gcm-256": "aes-gcm-16 256",
}
ESP_ENC = dict(IKE_ENC)
INTEG = {
    "sha1": "sha1-96", "hmac-sha1-96": "sha1-96",
    "sha2-256": "hmac-sha2-256-128", "hmac-sha2-256": "hmac-sha2-256-128",
    "sha2-384": "hmac-sha2-384-192", "hmac-sha2-384": "hmac-sha2-384-192",
    "sha2-512": "hmac-sha2-512-256", "hmac-sha2-512": "hmac-sha2-512-256",
}
DH = {
    "group2": "modp-1024", "group5": "modp-1536", "group14": "modp-2048", "group15": "modp-3072",
    "group16": "modp-4096", "group19": "ecp-256", "group20": "ecp-384", "group21": "ecp-521",
}
WEAK = {"des", "3des", "md5", "group1"}

IKE_ENC_KW = "{ aes-128 | aes-192 | aes-256 | aes-gcm-128 | aes-gcm-256 | des | 3des }"
IKE_AUTH_KW = "{ sha1 | sha2-256 | sha2-384 | sha2-512 | md5 }"
IKE_INTEG_KW = "{ hmac-sha1-96 | hmac-sha2-256 | hmac-sha2-384 | hmac-sha2-512 }"
DH_KW = "{ group1 | group2 | group5 | group14 | group15 | group16 | group19 | group20 | group21 }"

SYSTEM_PATTERNS = [
    "ike proposal <1-99>",
    "undo ike proposal <1-99>",
    "ike peer <IKE-PEER>",
    "undo ike peer <IKE-PEER>",
    "ipsec proposal <IPSEC-PROPOSAL>",
    "undo ipsec proposal <IPSEC-PROPOSAL>",
    "ipsec profile <IPSEC-PROFILE>",
    "undo ipsec profile <IPSEC-PROFILE>",
]
VIEW_PATTERNS = {
    "ike-proposal": [
        f"encryption-algorithm {IKE_ENC_KW}",
        f"authentication-algorithm {IKE_AUTH_KW}",
        f"integrity-algorithm {IKE_INTEG_KW}",
        "prf { hmac-sha1 | hmac-sha2-256 | hmac-sha2-384 | hmac-sha2-512 }",
        f"dh {DH_KW}",
        "authentication-method pre-share",
        "sa duration <60-604800>",
        "undo sa duration",
    ],
    "ike-peer": [
        "version { 1 | 2 }",
        "undo version { 1 | 2 }",
        "pre-shared-key { simple | cipher } <STRING>",
        "undo pre-shared-key",
        "ike-proposal <1-99>",
        "undo ike-proposal",
        "remote-address <A.B.C.D>",
        "undo remote-address",
        "local-address <A.B.C.D>",
        "undo local-address",
        "local-id-type { ip | fqdn | user-fqdn }",
        "local-id <STRING>",
        "undo local-id",
        "remote-id-type { ip | fqdn | user-fqdn | any }",
        "remote-id <STRING>",
        "undo remote-id",
        "dpd type { periodic | on-demand }",
        "undo dpd type",
        "dpd idle-time <10-3600>",
        "dpd retransmit-interval <2-60>",
        "dpd retry-limit <1-10>",
        "nat traversal",
        "undo nat traversal",
    ],
    "ipsec-proposal": [
        "transform { esp | ah | ah-esp }",
        "encapsulation-mode { tunnel | transport }",
        "esp encryption-algorithm { aes-128 | aes-192 | aes-256 | aes-gcm-128 | aes-gcm-256 | des | 3des }",
        "esp authentication-algorithm { sha1 | sha2-256 | sha2-384 | sha2-512 | md5 }",
    ],
    "ipsec-profile": [
        "ike-peer <IKE-PEER>",
        "undo ike-peer",
        "proposal <IPSEC-PROPOSAL>",
        "undo proposal",
        f"pfs {{ dh-group2 | dh-group5 | dh-group14 | dh-group15 | dh-group16 | dh-group19 | dh-group20 }}",
        "undo pfs",
        "sa duration time-based <30-604800>",
        "sa duration traffic-based <256-4194303>",
        "undo sa duration { time-based | traffic-based }",
    ],
}
INTERFACE_PATTERNS = [
    "tunnel-protocol { ipsec | gre | none }",
    "undo tunnel-protocol",
    "source { <A.B.C.D> | <IFNAME> }",
    "undo source",
    "destination <A.B.C.D>",
    "undo destination",
    "ipsec profile <IPSEC-PROFILE>",
    "undo ipsec profile",
]
DISPLAY_PATTERNS = [
    "display ike proposal [ number <1-99> ]",
    "display ike peer [ name <IKE-PEER> ] [ verbose ]",
    "display ike sa [ verbose ]",
    "display ipsec proposal [ name <IPSEC-PROPOSAL> ]",
    "display ipsec profile [ name <IPSEC-PROFILE> ]",
    "display ipsec sa [ brief ]",
    "display ipsec statistics",
    "display interface tunnel",
]
USER_PATTERNS = [
    "reset ike sa [ peer <IKE-PEER> ]",
    "reset ipsec sa [ profile <IPSEC-PROFILE> ]",
    "reset ipsec statistics",
]
KW_HELP = {
    "ike": "IKE 协商", "peer": "IKE 对等体", "proposal": "安全提议", "ipsec": "IPsec",
    "profile": "IPsec 安全框架", "encryption-algorithm": "加密算法", "authentication-algorithm": "认证算法",
    "integrity-algorithm": "完整性算法（IKEv2）", "prf": "伪随机函数", "dh": "DH 组",
    "authentication-method": "认证方式", "pre-share": "预共享密钥", "duration": "生存期",
    "pre-shared-key": "预共享密钥", "ike-proposal": "引用 IKE 提议", "remote-address": "对端隧道地址",
    "local-address": "本端隧道地址", "local-id-type": "本端 ID 类型", "local-id": "本端 ID",
    "remote-id-type": "对端 ID 类型", "remote-id": "对端 ID", "dpd": "对等体存活检测",
    "idle-time": "空闲多久发 DPD（秒）", "retransmit-interval": "DPD 重传间隔（秒）",
    "retry-limit": "DPD 重传次数", "traversal": "NAT 穿越", "transform": "安全协议",
    "encapsulation-mode": "封装模式", "esp": "ESP", "ike-peer": "引用 IKE 对等体",
    "pfs": "完美前向保密", "time-based": "按时间", "traffic-based": "按流量（KB）",
    "tunnel-protocol": "隧道协议", "source": "隧道源", "destination": "隧道目的",
    "gre": "GRE", "statistics": "统计", "brief": "简要",
}

_IFNAME = re.compile(r"^tunnel(\d+(?:/\d+/\d+)?)$", re.I)


# ----------------------------------------------------------------------
# 状态

def ensure(node) -> dict:
    d = getattr(node, "ipsec", None)
    if not isinstance(d, dict):
        d = {}
    d.setdefault("ike_proposals", {})
    d.setdefault("ike_peers", {})
    d.setdefault("proposals", {})
    d.setdefault("profiles", {})
    node.ipsec = d
    return d


def _default_ike_proposal() -> dict:
    # 与华为 V200R010 之后的缺省一致：AES-256 / SHA2-256 / DH14 / 86400 秒
    return {"enc": "aes-256", "auth": "sha2-256", "integ": "", "prf": "", "dh": "group14", "duration": 86400}


def _default_peer() -> dict:
    return {"version": 2, "psk": "", "ike_proposal": "", "remote": "", "local": "", "local_id_type": "ip",
            "local_id": "", "remote_id_type": "ip", "remote_id": "", "dpd": "", "dpd_idle": 30,
            "dpd_retrans": 15, "dpd_retry": 3, "natt": True}


def _default_proposal() -> dict:
    return {"transform": "esp", "mode": "tunnel", "enc": "aes-256", "auth": "sha2-256"}


def _default_profile() -> dict:
    return {"ike_peer": "", "proposal": "", "duration": 3600, "traffic_kb": 0}


def tunnel_no(name: str) -> str:
    m = _IFNAME.match(name)
    return m.group(1).replace("/", "-") if m else ""


def tunnels(node) -> dict[str, dict]:
    return {k: v for k, v in (node.ifs or {}).items() if v.get("kind") == "tunnel"}


# ----------------------------------------------------------------------
# 配置命令

def handle_config(shell, parts: list[str]) -> str | None:
    node = shell.node
    v = shell.view
    undo = parts[0] == "undo"
    p = parts[1:] if undo else parts
    if not p:
        return None
    d = ensure(node)

    def done() -> str:
        node.save()
        return ""

    if v == "system":
        if p[:2] == ["ike", "proposal"] and len(p) == 3:
            node.require("ipsec")
            pid = str(int(p[2]))
            if undo:
                users = [n for n, peer in d["ike_peers"].items() if peer.get("ike_proposal") == pid]
                if users:
                    return f"Error: IKE 提议 {pid} 正被 IKE 对等体 {', '.join(users)} 引用，先解除引用"
                d["ike_proposals"].pop(pid, None)
                return done()
            d["ike_proposals"].setdefault(pid, _default_ike_proposal())
            shell.ctx["ike_proposal"] = pid
            shell.stack.append("ike-proposal")
            return done()
        if p[:2] == ["ike", "peer"] and len(p) == 3:
            node.require("ipsec")
            name = p[2]
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,15}", name):
                return "Error: IKE 对等体名 1-15 个字符，只能包含字母、数字和 . _ -"
            if undo:
                users = [n for n, pf in d["profiles"].items() if pf.get("ike_peer") == name]
                if users:
                    return f"Error: IKE 对等体 {name} 正被安全框架 {', '.join(users)} 引用，先解除引用"
                d["ike_peers"].pop(name, None)
                return done()
            d["ike_peers"].setdefault(name, _default_peer())
            shell.ctx["ike_peer"] = name
            shell.stack.append("ike-peer")
            return done()
        if p[:2] == ["ipsec", "proposal"] and len(p) == 3:
            node.require("ipsec")
            name = p[2]
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,15}", name):
                return "Error: IPsec 提议名 1-15 个字符，只能包含字母、数字和 . _ -"
            if undo:
                users = [n for n, pf in d["profiles"].items() if pf.get("proposal") == name]
                if users:
                    return f"Error: IPsec 提议 {name} 正被安全框架 {', '.join(users)} 引用，先解除引用"
                d["proposals"].pop(name, None)
                return done()
            d["proposals"].setdefault(name, _default_proposal())
            shell.ctx["ipsec_proposal"] = name
            shell.stack.append("ipsec-proposal")
            return done()
        if p[:2] == ["ipsec", "profile"] and len(p) == 3:
            node.require("ipsec")
            name = p[2]
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,15}", name):
                return "Error: 安全框架名 1-15 个字符，只能包含字母、数字和 . _ -"
            if undo:
                users = [t for t, st in tunnels(node).items() if (st.get("tunnel") or {}).get("profile") == name]
                if users:
                    return f"Error: 安全框架 {name} 正在接口 {', '.join(users)} 上使用，先在接口下 undo ipsec profile"
                d["profiles"].pop(name, None)
                return done()
            d["profiles"].setdefault(name, _default_profile())
            shell.ctx["ipsec_profile"] = name
            shell.stack.append("ipsec-profile")
            return done()
        return None

    if v == "ike-proposal":
        pr = d["ike_proposals"].setdefault(shell.ctx["ike_proposal"], _default_ike_proposal())
        if p[0] == "encryption-algorithm" and len(p) == 2:
            if p[1] in WEAK:
                return f"Error: {p[1]} 已不安全，不支持。请用 aes-128/aes-256/aes-gcm-128/aes-gcm-256"
            pr["enc"] = p[1]
        elif p[0] == "authentication-algorithm" and len(p) == 2:
            if p[1] in WEAK:
                return f"Error: {p[1]} 已不安全，不支持。请用 sha2-256/sha2-384/sha2-512"
            pr["auth"] = p[1]
        elif p[0] == "integrity-algorithm" and len(p) == 2:
            pr["integ"] = "" if undo else p[1]
        elif p[0] == "prf" and len(p) == 2:
            pr["prf"] = "" if undo else p[1]
        elif p[0] == "dh" and len(p) == 2:
            if p[1] in WEAK:
                return "Error: group1（768 位）已不安全，不支持"
            pr["dh"] = p[1]
        elif p[:2] == ["authentication-method", "pre-share"]:
            pass
        elif p[:2] == ["sa", "duration"]:
            pr["duration"] = 86400 if undo else int(p[2])
        else:
            return None
        return _reapply_users(node, ike_proposal=shell.ctx["ike_proposal"]) or done()

    if v == "ike-peer":
        peer = d["ike_peers"].setdefault(shell.ctx["ike_peer"], _default_peer())
        if p[0] == "version" and len(p) == 2:
            if (p[1] == "1" and not undo) or (p[1] == "2" and undo):
                return "Error: 只支持 IKEv2（version 2）。IKEv1 存在已知安全缺陷，VPP 数据面不提供"
            peer["version"] = 2
        elif p[0] == "pre-shared-key":
            if undo:
                peer["psk"] = ""
            else:
                from .oam import encrypt, decrypt, is_cipher

                secret = p[2]
                if p[1] == "cipher" and is_cipher(secret):
                    try:
                        secret = decrypt(node.root, secret)
                    except Exception:  # noqa: BLE001
                        return "Error: 密文无法解密（不是本设备生成的密文）"
                if not (1 <= len(secret) <= 128) or any(c.isspace() for c in secret):
                    return "Error: 预共享密钥长度 1-128，不能包含空白字符"
                peer["psk"] = encrypt(node.root, secret)
                # 运行配置与命令回放里只出现密文
                shell._applied_line = f"pre-shared-key cipher {peer['psk']}"
        elif p[0] == "ike-proposal":
            if undo:
                peer["ike_proposal"] = ""
            else:
                pid = str(int(p[1]))
                if pid not in d["ike_proposals"]:
                    return f"Error: IKE 提议 {pid} 不存在，先用 ike proposal {pid} 创建"
                peer["ike_proposal"] = pid
        elif p[0] == "remote-address":
            peer["remote"] = "" if undo else str(ipaddress.IPv4Address(p[1]))
        elif p[0] == "local-address":
            peer["local"] = "" if undo else str(ipaddress.IPv4Address(p[1]))
        elif p[0] == "local-id-type":
            peer["local_id_type"] = p[1]
        elif p[0] == "local-id":
            peer["local_id"] = "" if undo else p[1]
        elif p[0] == "remote-id-type":
            peer["remote_id_type"] = p[1]
        elif p[0] == "remote-id":
            peer["remote_id"] = "" if undo else p[1]
        elif p[:2] == ["dpd", "type"]:
            peer["dpd"] = "" if undo else p[2]
        elif p[:2] == ["dpd", "idle-time"]:
            peer["dpd_idle"] = int(p[2])
        elif p[:2] == ["dpd", "retransmit-interval"]:
            peer["dpd_retrans"] = int(p[2])
        elif p[:2] == ["dpd", "retry-limit"]:
            peer["dpd_retry"] = int(p[2])
        elif p[:2] == ["nat", "traversal"]:
            peer["natt"] = not undo
        else:
            return None
        return _reapply_users(node, ike_peer=shell.ctx["ike_peer"]) or done()

    if v == "ipsec-proposal":
        pr = d["proposals"].setdefault(shell.ctx["ipsec_proposal"], _default_proposal())
        if p[0] == "transform":
            if p[1] != "esp":
                return "Error: 只支持 ESP（AH 不加密，且不能穿越 NAT；VPP IKEv2 不协商 AH）"
            pr["transform"] = "esp"
        elif p[0] == "encapsulation-mode":
            pr["mode"] = p[1]
        elif p[:2] == ["esp", "encryption-algorithm"]:
            if p[2] in WEAK:
                return f"Error: {p[2]} 已不安全，不支持。请用 aes-128/aes-256/aes-gcm-128/aes-gcm-256"
            pr["enc"] = p[2]
        elif p[:2] == ["esp", "authentication-algorithm"]:
            if p[2] in WEAK:
                return "Error: md5 已不安全，不支持。请用 sha2-256/sha2-384/sha2-512"
            pr["auth"] = p[2]
        else:
            return None
        return _reapply_users(node, proposal=shell.ctx["ipsec_proposal"]) or done()

    if v == "ipsec-profile":
        pf = d["profiles"].setdefault(shell.ctx["ipsec_profile"], _default_profile())
        if p[0] == "ike-peer":
            if undo:
                pf["ike_peer"] = ""
            else:
                if p[1] not in d["ike_peers"]:
                    return f"Error: IKE 对等体 {p[1]} 不存在"
                pf["ike_peer"] = p[1]
        elif p[0] == "proposal":
            if undo:
                pf["proposal"] = ""
            else:
                if p[1] not in d["proposals"]:
                    return f"Error: IPsec 提议 {p[1]} 不存在"
                pf["proposal"] = p[1]
        elif p[0] == "pfs":
            if undo:
                return done()
            return "Error: 不支持 PFS（VPP IKEv2 子 SA 不做额外 DH 交换）。IKE SA 本身使用 DH，密钥仍具前向安全"
        elif p[:2] == ["sa", "duration"]:
            if p[2] == "time-based":
                pf["duration"] = 3600 if undo else int(p[3])
            else:
                pf["traffic_kb"] = 0 if undo else int(p[3])
        else:
            return None
        return _reapply_users(node, profile=shell.ctx["ipsec_profile"]) or done()

    if v == "interface" and str(shell.ctx.get("if", "")).lower().startswith("tunnel"):
        return _tunnel_cmd(shell, undo, p)
    return None


def _tunnel_cmd(shell, undo: bool, p: list[str]) -> str | None:
    node = shell.node
    name = shell.ctx["if"]
    st = node.ifs[name]
    t = st.setdefault("tunnel", {"protocol": "", "source": "", "destination": "", "profile": ""})
    if p[0] == "tunnel-protocol":
        proto = "" if undo or p[1] == "none" else p[1]
        if proto == "ipsec":
            node.require("ipsec")
        elif proto == "gre":
            node.require("gre")
        if t.get("profile") and proto != "ipsec":
            return "Error: 接口上还绑定着 IPsec 安全框架，先 undo ipsec profile"
        t["protocol"] = proto
    elif p[0] == "source":
        if undo:
            t["source"] = ""
        else:
            val = p[1]
            try:
                val = str(ipaddress.IPv4Address(val))
            except ValueError:
                from .ports import parse_interface

                try:
                    val = parse_interface(val)["huawei"]
                except ValueError:
                    return f"Error: 源 {p[1]} 既不是 IPv4 地址也不是接口"
                if val.lower().startswith("tunnel"):
                    return "Error: 隧道源不能是隧道接口"
            t["source"] = val
    elif p[0] == "destination":
        t["destination"] = "" if undo else str(ipaddress.IPv4Address(p[1]))
    elif p[:2] == ["ipsec", "profile"]:
        if undo:
            t["profile"] = ""
        else:
            node.require("ipsec")
            if t.get("protocol") != "ipsec":
                return "Error: 先配置 tunnel-protocol ipsec"
            d = ensure(node)
            if p[2] not in d["profiles"]:
                return f"Error: 安全框架 {p[2]} 不存在"
            for other, ost in tunnels(node).items():
                if other != name and (ost.get("tunnel") or {}).get("profile") == p[2]:
                    return f"Error: 安全框架 {p[2]} 已在 {other} 上使用，一个安全框架只能绑定一个隧道接口"
            t["profile"] = p[2]
    else:
        return None
    err = apply_tunnel(node, name)
    node.save()
    return err or ""


def _reapply_users(node, **ref) -> str:
    """提议/对等体/安全框架改了：重新下发引用它的隧道"""
    d = ensure(node)
    errs = []
    for name, st in tunnels(node).items():
        t = st.get("tunnel") or {}
        pf = d["profiles"].get(t.get("profile") or "")
        if not pf:
            continue
        peer = d["ike_peers"].get(pf.get("ike_peer") or "") or {}
        hit = (ref.get("profile") == t.get("profile")
               or ref.get("proposal") == pf.get("proposal")
               or ref.get("ike_peer") == pf.get("ike_peer")
               or (ref.get("ike_proposal") and ref.get("ike_proposal") == peer.get("ike_proposal")))
        if hit:
            e = apply_tunnel(node, name)
            if e:
                errs.append(e)
    if errs:
        node.save()
        return "\n".join(errs)
    return ""


# ----------------------------------------------------------------------
# 下发到 VPP

def _source_ip(node, src: str) -> tuple[str, str]:
    """返回 (源 IPv4, 出接口 VPP 名)"""
    if not src:
        return "", ""
    try:
        ip = str(ipaddress.IPv4Address(src))
        for st in node.ifs.values():
            cidr = st.get("ipv4") or ""
            if cidr and cidr.split("/")[0] == ip:
                return ip, st.get("vpp") or ""
        return ip, ""
    except ValueError:
        st = node.ifs.get(src) or {}
        cidr = st.get("ipv4") or ""
        return (cidr.split("/")[0] if cidr else ""), st.get("vpp") or ""


def desired(node, name: str) -> tuple[dict | None, str]:
    """计算隧道应有的 VPP 配置；配置不完整时返回 (None, 原因)"""
    st = node.ifs.get(name) or {}
    t = st.get("tunnel") or {}
    proto = t.get("protocol")
    if not proto:
        return None, "未配置 tunnel-protocol"
    src_ip, out_if = _source_ip(node, t.get("source") or "")
    if not t.get("source"):
        return None, "未配置 source"
    if not src_ip:
        return None, f"源 {t['source']} 没有 IPv4 地址"
    if not t.get("destination"):
        return None, "未配置 destination"
    want = {"protocol": proto, "src": src_ip, "dst": t["destination"], "out_if": out_if,
            "no": tunnel_no(name), "admin_up": st.get("admin_up", True)}
    if proto != "ipsec" or not t.get("profile"):
        return want, ""
    d = ensure(node)
    pf = d["profiles"].get(t["profile"])
    if not pf:
        return want | {"ike": None}, f"安全框架 {t['profile']} 不存在"
    peer = d["ike_peers"].get(pf.get("ike_peer") or "")
    if not peer:
        return want | {"ike": None}, f"安全框架 {t['profile']} 未引用 IKE 对等体"
    if not peer.get("psk"):
        return want | {"ike": None}, f"IKE 对等体 {pf['ike_peer']} 未配置 pre-shared-key"
    ikp = d["ike_proposals"].get(peer.get("ike_proposal") or "") or _default_ike_proposal()
    esp = d["proposals"].get(pf.get("proposal") or "")
    if not esp:
        return want | {"ike": None}, f"安全框架 {t['profile']} 未引用 IPsec 提议"
    if peer.get("remote") and peer["remote"] != t["destination"]:
        return want | {"ike": None}, (f"IKE 对等体 {pf['ike_peer']} 的 remote-address {peer['remote']} "
                                      f"与隧道目的 {t['destination']} 不一致")
    ike = {
        "profile": t["profile"], "peer": pf["ike_peer"], "psk": peer["psk"],
        "local_id": _vpp_id(peer.get("local_id_type"), peer.get("local_id") or src_ip),
        "remote_id": _vpp_id(peer.get("remote_id_type"), peer.get("remote_id") or t["destination"]),
        "ike_enc": IKE_ENC[ikp["enc"]], "ike_integ": INTEG.get(ikp.get("integ") or ikp["auth"], "hmac-sha2-256-128"),
        "ike_dh": DH[ikp["dh"]], "ike_life": int(ikp.get("duration") or 86400),
        "esp_enc": ESP_ENC[esp["enc"]], "esp_integ": INTEG[esp["auth"]],
        "life": int(pf.get("duration") or 3600), "maxdata": int(pf.get("traffic_kb") or 0) * 1024,
        "natt": bool(peer.get("natt", True)),
    }
    return want | {"ike": ike}, ""


def _vpp_id(kind: str | None, value: str) -> str:
    if kind in ("fqdn",):
        return f"fqdn {value}"
    if kind == "user-fqdn":
        return f"rfc822 {value}"
    if kind == "any":
        return ""
    return f"ip4-addr {value}"


def _vpp_ifname(want: dict) -> str:
    return f"{'ipip' if want['protocol'] == 'ipsec' else 'gre'}{want['no']}"


class _Lock:
    """命令行进程与常驻 IpsecService 都会改 VPP 里的 ikev2 profile：用网元目录下的文件锁串行化"""

    def __init__(self, node):
        self.path = Path(node.root) / ".ipsec.lock"
        self.fd = None

    def __enter__(self):
        import fcntl

        try:
            self.fd = open(self.path, "a+")
            fcntl.flock(self.fd, fcntl.LOCK_EX)
        except OSError:
            self.fd = None
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            import fcntl

            fcntl.flock(self.fd, fcntl.LOCK_UN)
            self.fd.close()


def apply_tunnel(node, name: str) -> str:
    with _Lock(node):
        return _apply_tunnel(node, name)


def _apply_tunnel(node, name: str) -> str:
    """让 VPP 与隧道配置一致。返回提示/错误（空串表示正常）。幂等：只在期望值变化时重建。"""
    st = node.ifs.get(name)
    if st is None:
        return ""
    if not node.cpbridge:
        if (st.get("tunnel") or {}).get("protocol"):
            return "Error: 隧道接口需要合一数据面（NE_DATAPATH=cpbridge）"
        return ""
    want, why = desired(node, name)
    have = st.get("vpp_applied") or None
    b = node.backend
    key_want = _sig(want)
    if have and _sig(have) == key_want:
        return f"Info: {why}" if why else ""
    # 1. 拆旧的
    if have:
        _teardown(node, have)
        st["vpp_applied"] = None
    if not want:
        st["vpp"] = ""
        return f"Info: 隧道尚未生效：{why}" if why else ""
    # 2. 建新的（VPP 里若残留同名接口——例如状态文件丢失——先删掉）
    no = want["no"]
    vif = _vpp_ifname(want)
    num = no.split("-")[-1]
    stale = _sw_if_index(b, vif)
    if stale is not None:
        b.vpp(f"ikev2 profile del {_prof(want)}")
        if want["protocol"] == "ipsec":
            b.vpp(f"delete ipip tunnel sw_if_index {stale}")
        else:
            b.vpp(f"create gre tunnel src {want['src']} dst {want['dst']} instance {num} del")
    if want["protocol"] == "ipsec":
        out = b.vpp(f"create ipip tunnel src {want['src']} dst {want['dst']} instance {num}")
    else:
        out = b.vpp(f"create gre tunnel src {want['src']} dst {want['dst']} instance {num}")
    if "error" in out.lower() or "unknown" in out.lower() or "failed" in out.lower():
        return f"Error: VPP 创建隧道失败：{out}"
    vif = out.strip().split()[-1] if out.strip() else vif
    b.vpp(f"set interface tag {vif} {st['linux']}")
    b.vpp(f"set interface state {vif} {'up' if want.get('admin_up', True) else 'down'}")
    st["vpp"] = vif
    applied = dict(want)
    applied["vif"] = vif
    ike = want.get("ike")
    if ike:
        err = _program_ike(node, want, vif)
        if err:
            applied["ike_error"] = err
            st["vpp_applied"] = applied
            return f"Error: {err}"
    st["vpp_applied"] = applied
    _apply_liveness(node)
    node.note(f"tunnel {name} -> VPP {vif} ({want['protocol']} {want['src']}->{want['dst']})")
    if why:
        return f"Info: 隧道已建立，IPsec 尚未生效：{why}"
    return ""


def _sig(w: dict | None) -> str:
    if not w:
        return ""
    keep = {k: w.get(k) for k in ("protocol", "src", "dst", "out_if", "no", "ike")}
    return json.dumps(keep, sort_keys=True)


def _teardown(node, have: dict) -> None:
    b = node.backend
    ike = have.get("ike")
    if ike:
        b.vpp(f"ikev2 profile del {_prof(have)}")
    vif = have.get("vif") or _vpp_ifname(have)
    if have.get("protocol") == "ipsec":
        idx = _sw_if_index(b, vif)
        if idx is not None:
            b.vpp(f"delete ipip tunnel sw_if_index {idx}")
    else:
        num = (have.get("no") or "0").split("-")[-1]
        b.vpp(f"create gre tunnel src {have['src']} dst {have['dst']} instance {num} del")


def _prof(w: dict) -> str:
    return f"tun{w['no']}"


def _sw_if_index(b, vif: str) -> int | None:
    out = b.vpp(f"show interface {vif}")
    for line in out.splitlines():
        cols = line.split()
        if len(cols) >= 2 and cols[0] == vif and cols[1].isdigit():
            return int(cols[1])
    return None


def _program_ike(node, want: dict, vif: str) -> str:
    from .oam import decrypt

    b = node.backend
    ike = want["ike"]
    prof = _prof(want)
    psk = decrypt(node.root, ike["psk"])
    life = ike["life"]
    jitter = max(1, min(60, life // 20))
    handover = max(1, min(60, life // 10))
    cmds = [
        f"ikev2 profile add {prof}",
        f"ikev2 profile set {prof} auth shared-key-mic string {psk}",
        *([f"ikev2 profile set {prof} id local {ike['local_id']}"] if ike["local_id"] else []),
        *([f"ikev2 profile set {prof} id remote {ike['remote_id']}"] if ike["remote_id"] else []),
        f"ikev2 profile set {prof} traffic-selector local ip-range 0.0.0.0 - 255.255.255.255 "
        "port-range 0 - 65535 protocol 0",
        f"ikev2 profile set {prof} traffic-selector remote ip-range 0.0.0.0 - 255.255.255.255 "
        "port-range 0 - 65535 protocol 0",
        f"ikev2 profile set {prof} tunnel {vif}",
        (f"ikev2 profile set {prof} ike-crypto-alg {ike['ike_enc']} ike-dh {ike['ike_dh']}"
         if "gcm" in ike["ike_enc"] else
         f"ikev2 profile set {prof} ike-crypto-alg {ike['ike_enc']} ike-integ-alg {ike['ike_integ']} "
         f"ike-dh {ike['ike_dh']}"),
        (f"ikev2 profile set {prof} esp-crypto-alg {ike['esp_enc']}"
         if "gcm" in ike["esp_enc"] else
         f"ikev2 profile set {prof} esp-crypto-alg {ike['esp_enc']} esp-integ-alg {ike['esp_integ']}"),
        f"ikev2 profile set {prof} sa-lifetime {life} {jitter} {handover} {ike['maxdata']}",
        *([] if ike.get("natt", True) else [f"ikev2 profile set {prof} disable natt"]),
    ]
    if want.get("out_if"):
        cmds.append(f"ikev2 profile set {prof} responder {want['out_if']} {want['dst']}")
    for c in cmds:
        out = b.vpp(c)
        low = out.lower()
        if "parse error" in low or "unknown" in low or "failed" in low or "error" in low:
            shown = c.replace(psk, "******")
            b.vpp(f"ikev2 profile del {prof}")
            return f"VPP 拒绝 IKE 配置（{shown}）：{out.replace(psk, '******')}"
    return ""


def _apply_liveness(node) -> None:
    """VPP 的 DPD（liveness）是全局参数：取配置了 DPD 的对等体里最小的间隔/次数"""
    d = ensure(node)
    used = set()
    for st in tunnels(node).values():
        pf = d["profiles"].get((st.get("tunnel") or {}).get("profile") or "")
        if pf and pf.get("ike_peer"):
            used.add(pf["ike_peer"])
    peers = [d["ike_peers"][n] for n in used if n in d["ike_peers"] and d["ike_peers"][n].get("dpd")]
    if not peers:
        return
    period = min(int(p.get("dpd_idle") or 30) for p in peers)
    retries = min(int(p.get("dpd_retry") or 3) for p in peers)
    node.backend.vpp(f"ikev2 set liveness {period} {retries}")


def reapply_all(node) -> list[str]:
    """VPP 重启/配置回放后调用：清掉记录的已下发状态，全部重建"""
    out = []
    for name, st in tunnels(node).items():
        st["vpp_applied"] = None
        e = apply_tunnel(node, name)
        if e:
            out.append(f"{name}: {e}")
    return out


# ----------------------------------------------------------------------
# 运行配置

def running_config(node) -> list[str]:
    d = ensure(node)
    lines: list[str] = []
    for pid in sorted(d["ike_proposals"], key=int):
        pr = d["ike_proposals"][pid]
        lines += [f"ike proposal {pid}", f" encryption-algorithm {pr['enc']}", f" dh {pr['dh']}",
                  f" authentication-algorithm {pr['auth']}"]
        if pr.get("integ"):
            lines.append(f" integrity-algorithm {pr['integ']}")
        if pr.get("prf"):
            lines.append(f" prf {pr['prf']}")
        if int(pr.get("duration") or 86400) != 86400:
            lines.append(f" sa duration {pr['duration']}")
        lines.append("#")
    for name in sorted(d["ike_peers"]):
        pe = d["ike_peers"][name]
        lines += [f"ike peer {name}", " undo version 1"]
        if pe.get("psk"):
            lines.append(f" pre-shared-key cipher {pe['psk']}")
        if pe.get("ike_proposal"):
            lines.append(f" ike-proposal {pe['ike_proposal']}")
        if pe.get("local_id_type", "ip") != "ip":
            lines.append(f" local-id-type {pe['local_id_type']}")
        if pe.get("local_id"):
            lines.append(f" local-id {pe['local_id']}")
        if pe.get("remote_id_type", "ip") != "ip":
            lines.append(f" remote-id-type {pe['remote_id_type']}")
        if pe.get("remote_id"):
            lines.append(f" remote-id {pe['remote_id']}")
        if pe.get("local"):
            lines.append(f" local-address {pe['local']}")
        if pe.get("remote"):
            lines.append(f" remote-address {pe['remote']}")
        if pe.get("dpd"):
            lines += [f" dpd type {pe['dpd']}", f" dpd idle-time {pe.get('dpd_idle', 30)}",
                      f" dpd retransmit-interval {pe.get('dpd_retrans', 15)}",
                      f" dpd retry-limit {pe.get('dpd_retry', 3)}"]
        if not pe.get("natt", True):
            lines.append(" undo nat traversal")
        lines.append("#")
    for name in sorted(d["proposals"]):
        pr = d["proposals"][name]
        lines += [f"ipsec proposal {name}", f" esp authentication-algorithm {pr['auth']}",
                  f" esp encryption-algorithm {pr['enc']}"]
        if pr.get("mode", "tunnel") != "tunnel":
            lines.append(f" encapsulation-mode {pr['mode']}")
        lines.append("#")
    for name in sorted(d["profiles"]):
        pf = d["profiles"][name]
        lines.append(f"ipsec profile {name}")
        if pf.get("ike_peer"):
            lines.append(f" ike-peer {pf['ike_peer']}")
        if pf.get("proposal"):
            lines.append(f" proposal {pf['proposal']}")
        if int(pf.get("duration") or 3600) != 3600:
            lines.append(f" sa duration time-based {pf['duration']}")
        if pf.get("traffic_kb"):
            lines.append(f" sa duration traffic-based {pf['traffic_kb']}")
        lines.append("#")
    return lines


def interface_lines(st: dict) -> list[str]:
    """interface TunnelN 块里的隧道相关行（由 node.running_config 插入）"""
    t = st.get("tunnel") or {}
    out = []
    if t.get("protocol"):
        out.append(f" tunnel-protocol {t['protocol']}")
    if t.get("source"):
        out.append(f" source {t['source']}")
    if t.get("destination"):
        out.append(f" destination {t['destination']}")
    if t.get("profile"):
        out.append(f" ipsec profile {t['profile']}")
    return out


# ----------------------------------------------------------------------
# VPP 状态解析

def parse_ike_sas(text: str) -> list[dict]:
    """解析 show ikev2 sa details（不保留任何密钥行）"""
    sas: list[dict] = []
    cur: dict | None = None
    child: dict | None = None
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"iip (\S+) ispi (\S+) rip (\S+) rspi (\S+)", line)
        if m:
            cur = {"iip": m.group(1), "ispi": m.group(2), "rip": m.group(3), "rspi": m.group(4),
                   "children": [], "profile": "", "state": "", "uptime": 0.0, "encr": ""}
            sas.append(cur)
            child = None
            continue
        if cur is None:
            continue
        if line.startswith("encr:") and child is None:
            cur["encr"] = line
        elif line.startswith("profile:"):
            cur["profile"] = line.split(":", 1)[1].strip()
        elif line.startswith("state:"):
            cur["state"] = line.split(":", 1)[1].strip()
        elif line.startswith("uptime:") and child is None:
            cur["uptime"] = _num(line)
        elif line.startswith("child sa"):
            child = {"uptime": 0.0, "encr": "", "spi_i": "", "spi_r": ""}
            cur["children"].append(child)
        elif child is not None and line.startswith("uptime:"):
            child["uptime"] = _num(line)
        elif child is not None and line.startswith("encr:"):
            child["encr"] = line
        elif child is not None and line.startswith("spi(i)"):
            m2 = re.match(r"spi\(i\) (\S+) spi\(r\) (\S+)", line)
            if m2:
                child["spi_i"], child["spi_r"] = m2.group(1), m2.group(2)
        elif line.startswith("identifier (r)") and child is None:
            cur["rid"] = line.split("data", 1)[-1].strip()
        elif line.startswith("identifier (i)") and child is None:
            cur["iid"] = line.split("data", 1)[-1].strip()
        elif line.startswith("Stats:"):
            child = None
    return sas


def _num(line: str) -> float:
    m = re.search(r"([\d.]+)", line)
    return float(m.group(1)) if m else 0.0


def parse_ipsec_sas(text: str) -> dict[int, dict]:
    """show ipsec sa <id> 的详细输出（按 SPI 索引）"""
    out: dict[int, dict] = {}
    cur: dict | None = None
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"\[(\d+)\] sa (\d+) \(\S+\) spi (\d+) \(0x([0-9a-f]+)\) protocol:(\S+) flags:\[([^\]]*)\]", line)
        if m:
            cur = {"idx": int(m.group(1)), "said": int(m.group(2)), "spi": int(m.group(3)),
                   "flags": m.group(6).split(), "tx_pkts": 0, "tx_bytes": 0, "rx_pkts": 0, "rx_bytes": 0,
                   "crypto": "", "integ": "", "errors": {}, "seq": 0, "udp": "udp-encap" in m.group(6)}
            out[cur["spi"]] = cur
            continue
        if cur is None:
            continue
        if line.startswith("crypto alg"):
            cur["crypto"] = line.split()[2]
        elif line.startswith("integrity alg"):
            cur["integ"] = line.split()[2]
        elif line.startswith("outbound seq"):
            cur["seq"] = int(_num(line))
        elif line.startswith("tx/rx:"):
            m3 = re.findall(r"packets:(\d+) bytes:(\d+)", line)
            if m3:
                cur["tx_pkts"], cur["tx_bytes"] = int(m3[0][0]), int(m3[0][1])
                if len(m3) > 1:
                    cur["rx_pkts"], cur["rx_bytes"] = int(m3[1][0]), int(m3[1][1])
        else:
            m4 = re.match(r'"([^"]+)":\[packets:(\d+)', line)
            if m4 and int(m4.group(2)):
                cur["errors"][m4.group(1)] = int(m4.group(2))
    return out


def _ipsec_detail(b) -> dict[int, dict]:
    idx = []
    for line in b.vpp("show ipsec sa").splitlines():
        m = re.match(r"\[(\d+)\]", line.strip())
        if m:
            idx.append(m.group(1))
    text = "\n".join(b.vpp(f"show ipsec sa {i}") for i in idx)
    return parse_ipsec_sas(text)


def status(node) -> dict:
    """每条隧道的 IKE/IPsec 状态（显示与对账共用）"""
    b = node.backend
    sas = parse_ike_sas(b.vpp("show ikev2 sa details")) if tunnels(node) else []
    res: dict[str, dict] = {}
    for name, st in tunnels(node).items():
        ap = st.get("vpp_applied") or {}
        prof = f"tun{ap['no']}" if ap.get("no") else ""
        mine = [s for s in sas if prof and s.get("profile") == prof]
        up = any(s.get("state") == "AUTHENTICATED" and s["children"] for s in mine)
        res[name] = {"applied": ap, "profile_vpp": prof, "ike": mine, "up": up}
    return res


# ----------------------------------------------------------------------
# 显示

def _human_up(sec: float) -> str:
    s = int(sec)
    return f"{s // 86400}d {s % 86400 // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 86400 else \
        f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def handle_display(shell, what: str) -> str | None:
    node = shell.node
    w = what.split()
    if not w:
        return None
    if w[0] not in ("ike", "ipsec") and w[:2] != ["interface", "tunnel"]:
        return None
    node.require("ipsec") if w[0] in ("ike", "ipsec") else None
    d = ensure(node)
    if w[:2] == ["ike", "proposal"]:
        sel = [str(int(w[3]))] if len(w) >= 4 else sorted(d["ike_proposals"], key=int)
        if not sel:
            return "Info: 没有配置 IKE 提议"
        out = []
        for pid in sel:
            pr = d["ike_proposals"].get(pid)
            if not pr:
                return f"Error: IKE 提议 {pid} 不存在"
            out += [" -------------------------------------------",
                    f" IKE Proposal: {pid}",
                    f"   Authentication method      : pre-shared",
                    f"   Authentication algorithm   : {pr['auth'].upper()}",
                    f"   Encryption algorithm       : {pr['enc'].upper()}",
                    f"   DH group                   : {pr['dh'].upper().replace('GROUP', 'DH group ')}",
                    f"   SA duration                : {pr.get('duration', 86400)}",
                    f"   Integrity algorithm        : {(pr.get('integ') or ('HMAC-' + pr['auth'])).upper()}",
                    f"   PRF                        : {(pr.get('prf') or ('HMAC-' + pr['auth'])).upper()}",
                    f"   VPP                        : {IKE_ENC[pr['enc']]} / "
                    f"{'(AEAD)' if 'gcm' in pr['enc'] else INTEG.get(pr.get('integ') or pr['auth'])} / {DH[pr['dh']]}"]
        return "\n".join(out + [" -------------------------------------------"])
    if w[:2] == ["ike", "peer"]:
        name = w[w.index("name") + 1] if "name" in w else ""
        sel = [name] if name else sorted(d["ike_peers"])
        if name and name not in d["ike_peers"]:
            return f"Error: IKE 对等体 {name} 不存在"
        if "verbose" not in w and not name:
            out = ["Number of IKE peers: %d" % len(sel), "",
                   "Peer name        Exchange   Remote-name      VPN instance     Pre-shared-key",
                   "                 mode",
                   "-" * 80]
            for n in sel:
                pe = d["ike_peers"][n]
                out.append(f"{n:<16} {'-':<10} {pe.get('remote') or '-':<16} {'-':<16} "
                           f"{'configured' if pe.get('psk') else 'not configured'}")
            return "\n".join(out)
        out = []
        for n in sel:
            pe = d["ike_peers"][n]
            used = [p for p, pf in d["profiles"].items() if pf.get("ike_peer") == n]
            out += ["  ------------------------------------------------",
                    f"  Peer name                 : {n}",
                    f"  IKE version               : v2",
                    f"  VPN instance              : -",
                    f"  Remote IP                 : {pe.get('remote') or '-'}",
                    f"  Local IP                  : {pe.get('local') or '-'}",
                    f"  Authentic IP address      : -",
                    f"  Proposal                  : {pe.get('ike_proposal') or 'default'}",
                    f"  Local ID type             : {pe.get('local_id_type', 'ip').upper()}",
                    f"  Local ID                  : {pe.get('local_id') or '-'}",
                    f"  Remote ID type            : {pe.get('remote_id_type', 'ip').upper()}",
                    f"  Remote ID                 : {pe.get('remote_id') or '-'}",
                    f"  Pre-shared-key            : {'%^%#********%^%#' if pe.get('psk') else '-'}",
                    f"  DPD                       : {'Enable' if pe.get('dpd') else 'Disable'}",
                    f"  DPD mode                  : {pe.get('dpd') or '-'}",
                    f"  DPD idle time             : {pe.get('dpd_idle', 30)}",
                    f"  DPD retransmit interval   : {pe.get('dpd_retrans', 15)}",
                    f"  DPD retry limit           : {pe.get('dpd_retry', 3)}",
                    f"  NAT traversal             : {'Enable' if pe.get('natt', True) else 'Disable'}",
                    f"  Referenced by profile     : {', '.join(used) or '-'}"]
        return "\n".join(out + ["  ------------------------------------------------"])
    if w[:2] == ["ipsec", "proposal"]:
        name = w[w.index("name") + 1] if "name" in w else ""
        sel = [name] if name else sorted(d["proposals"])
        if name and name not in d["proposals"]:
            return f"Error: IPsec 提议 {name} 不存在"
        if not sel:
            return "Info: 没有配置 IPsec 提议"
        out = [f"Number of proposals: {len(sel)}", ""]
        for n in sel:
            pr = d["proposals"][n]
            out += [f"IPSec proposal name: {n}",
                    f" Encapsulation mode: {pr.get('mode', 'tunnel').capitalize()}",
                    f" Transform         : esp-new",
                    f" ESP protocol      : Authentication {pr['auth'].upper()}"
                    + ("" if "gcm" not in pr["enc"] else " (AEAD 内含)"),
                    f"                     Encryption     {pr['enc'].upper()}", ""]
        return "\n".join(out)
    if w[:2] == ["ipsec", "profile"]:
        name = w[w.index("name") + 1] if "name" in w else ""
        sel = [name] if name else sorted(d["profiles"])
        if name and name not in d["profiles"]:
            return f"Error: 安全框架 {name} 不存在"
        if not sel:
            return "Info: 没有配置 IPsec 安全框架"
        out = []
        for n in sel:
            pf = d["profiles"][n]
            ifs = [t for t, st in tunnels(node).items() if (st.get("tunnel") or {}).get("profile") == n]
            out += ["===========================================",
                    f"IPSec profile : {n}",
                    f"Using interface : {', '.join(ifs) or '-'}",
                    "===========================================",
                    f"  IPSec profile name     : {n}",
                    f"  Proposal               : {pf.get('proposal') or '-'}",
                    f"  IKE peer               : {pf.get('ike_peer') or '-'}",
                    f"  Perfect forward secrecy: None",
                    f"  SA duration time-based : {pf.get('duration', 3600)} seconds",
                    f"  SA duration traffic-based : {pf.get('traffic_kb') or 'unlimited'}"
                    + (" kilobytes" if pf.get("traffic_kb") else "")]
        return "\n".join(out)
    if w[:2] == ["ike", "sa"]:
        stt = status(node)
        rows = []
        conn = 0
        for name, s in sorted(stt.items()):
            for sa in s["ike"]:
                conn += 1
                peer = sa["rip"] if sa["iip"] == (s["applied"] or {}).get("src") else sa["iip"]
                flag = "RD|ST" if sa["state"] == "AUTHENTICATED" else "NEG"
                rows.append((conn, f"{peer}:500", flag, "v2:1", sa))
                for ch in sa["children"]:
                    conn += 1
                    rows.append((conn, f"{peer}:500", flag, "v2:2", sa))
        if "verbose" in w:
            out = []
            for name, s in sorted(stt.items()):
                for sa in s["ike"]:
                    ap = s["applied"] or {}
                    out += ["   -----------------------------------------------",
                            f"   Interface          : {name}",
                            f"   Profile            : {(ap.get('ike') or {}).get('profile', '-')}",
                            f"   Peer               : {(ap.get('ike') or {}).get('peer', '-')}",
                            f"   Initiator          : {sa['iip']}   Responder : {sa['rip']}",
                            f"   Initiator cookie   : {sa['ispi']}",
                            f"   Responder cookie   : {sa['rspi']}",
                            f"   State              : {sa['state'] or '-'}",
                            f"   Algorithms         : {sa['encr'].replace('encr:', '')}",
                            f"   Remote ID          : {sa.get('rid') if sa['iip'] == ap.get('src') else sa.get('iid', '-')}",
                            f"   Uptime             : {_human_up(sa['uptime'])}",
                            f"   Child SAs          : {len(sa['children'])}"]
            return "\n".join(out) if out else "Info: 没有 IKE SA"
        out = ["IKE SA information :",
               "    Conn-ID    Peer                    VPN    Flag(s)    Phase   RemoteType  RemoteID",
               "  " + "-" * 82]
        for conn_id, peer, flag, phase, sa in rows:
            rid = sa.get("rid") or "-"
            out.append(f"    {conn_id:<10} {peer:<23} {'-':<6} {flag:<10} {phase:<7} {'IP':<11} {rid}")
        out += ["", f"  Number of IKE SA : {len(rows)}", "  " + "-" * 82,
                "  Flag Description:",
                "  RD--READY   ST--STAYALIVE   RL--REPLACED   FD--FADING   TO--TIMEOUT",
                "  HRT--HEARTBEAT   LKG--LAST KNOWN GOOD SEQ NO.   BCK--BACKED UP",
                "  M--ACTIVE   S--STANDBY   A--ALONE  NEG--NEGOTIATING"]
        return "\n".join(out)
    if w[:2] == ["ipsec", "sa"]:
        stt = status(node)
        det = _ipsec_detail(node.backend) if any(s["ike"] for s in stt.values()) else {}
        if "brief" in w:
            out = ["Number of SAs: %d" % sum(2 * len(sa["children"]) for s in stt.values() for sa in s["ike"]),
                   "     Src address     Dst address        SPI     VPN  Protocol    Algorithm",
                   "  " + "-" * 78]
            for name, s in sorted(stt.items()):
                ap = s["applied"] or {}
                for sa in s["ike"]:
                    for ch in sa["children"]:
                        for spi_hex, src, dst in ((_out_spi(sa, ch, ap), ap.get("src"), ap.get("dst")),
                                                  (_in_spi(sa, ch, ap), ap.get("dst"), ap.get("src"))):
                            spi = int(spi_hex, 16) if spi_hex else 0
                            dsa = det.get(spi) or {}
                            alg = f"E:{(dsa.get('crypto') or '?').upper()} A:{(dsa.get('integ') or 'AEAD').upper()}"
                            out.append(f"  {src:<15} {dst:<15} {spi:<12} {'-':<4} {'ESP':<10} {alg}")
            return "\n".join(out)
        out = []
        for name, s in sorted(stt.items()):
            ap = s["applied"] or {}
            if not (ap.get("ike") or s["ike"]):
                continue
            out += ["", "===============================", f"Interface: {name}",
                    "===============================", "",
                    "  -----------------------------",
                    f"  IPSec profile        : {(ap.get('ike') or {}).get('profile', '-')}",
                    "  Mode                 : PROF-ISAKMP",
                    "  -----------------------------"]
            if not s["ike"]:
                out.append("    （无 SA：协商尚未完成，见 display ike sa / display alarm active）")
            cid = 0
            for sa in s["ike"]:
                for ch in sa["children"]:
                    cid += 1
                    o = det.get(int(_out_spi(sa, ch, ap) or "0", 16)) or {}
                    i = det.get(int(_in_spi(sa, ch, ap) or "0", 16)) or {}
                    out += [f"    Connection ID      : {cid}",
                            "    Encapsulation mode : Tunnel",
                            f"    Tunnel local       : {ap.get('src')}",
                            f"    Tunnel remote      : {ap.get('dst')}",
                            "    Flow source        : 0.0.0.0/0.0.0.0 0/0",
                            "    Flow destination   : 0.0.0.0/0.0.0.0 0/0",
                            f"    SA uptime          : {_human_up(ch['uptime'])}",
                            "",
                            "    [Outbound ESP SAs]"]
                    out += _sa_lines(o, ap)
                    out += ["    [Inbound ESP SAs]"]
                    out += _sa_lines(i, ap)
        return "\n".join(out).strip("\n") or "Info: 没有 IPsec SA"
    if w[:2] == ["ipsec", "statistics"]:
        det = _ipsec_detail(node.backend)
        tx_p = sum(v["tx_pkts"] for v in det.values())
        tx_b = sum(v["tx_bytes"] for v in det.values())
        rx_p = sum(v["rx_pkts"] for v in det.values())
        rx_b = sum(v["rx_bytes"] for v in det.values())
        errs: dict[str, int] = {}
        for v in det.values():
            for k, n in v["errors"].items():
                errs[k] = errs.get(k, 0) + n
        base = _stat_base(node)
        out = [" IPSec packet statistics:",
               f"   input/output security packets: {rx_p - base.get('rx_p', 0)}/{tx_p - base.get('tx_p', 0)}",
               f"   input/output security bytes: {rx_b - base.get('rx_b', 0)}/{tx_b - base.get('tx_b', 0)}",
               f"   input/output dropped security packets: "
               f"{sum(errs.values()) - base.get('drop', 0)}/0",
               "   dropped security packet detail:"]
        for k, n in sorted(errs.items()):
            out.append(f"     {k}: {n}")
        if not errs:
            out.append("     none")
        stt = status(node)
        out += ["", f" Number of IKE SA: {sum(len(s['ike']) for s in stt.values())}",
                f" Number of tunnels up: {sum(1 for s in stt.values() if s['up'])}/{len(stt)}"]
        return "\n".join(out)
    if w[:2] == ["interface", "tunnel"]:
        return _display_tunnels(node)
    return None


def _out_spi(sa: dict, ch: dict, ap: dict) -> str:
    # 本端发出用的是对端分配的 SPI：本端是发起方时为 spi(r)
    return ch["spi_r"] if sa["iip"] == ap.get("src") else ch["spi_i"]


def _in_spi(sa: dict, ch: dict, ap: dict) -> str:
    return ch["spi_i"] if sa["iip"] == ap.get("src") else ch["spi_r"]


def _sa_lines(sa: dict, ap: dict) -> list[str]:
    if not sa:
        return ["      （VPP 里没有对应 SA）"]
    ike = ap.get("ike") or {}
    life = ike.get("life", 3600)
    return [f"      SPI: {sa['spi']} (0x{sa['spi']:x})",
            f"      Proposal: ESP-ENCRYPT-{sa['crypto'].upper()} ESP-AUTH-{(sa['integ'] or 'AEAD').upper()}",
            f"      SA duration (kilobytes/sec): {ike.get('maxdata', 0) // 1024 or 'unlimited'}/{life}",
            f"      Max sent/received sequence-number: {sa['seq']}",
            f"      Packets/bytes: tx {sa['tx_pkts']}/{sa['tx_bytes']}  rx {sa['rx_pkts']}/{sa['rx_bytes']}",
            f"      Anti-replay: {'Enable' if 'anti-replay' in sa['flags'] else 'Disable'}  "
            f"ESN: {'Y' if 'esn' in sa['flags'] else 'N'}",
            f"      UDP encapsulation used for NAT traversal: {'Y' if sa['udp'] else 'N'}"]


def _stat_base(node) -> dict:
    p = node.root / "ipsec-stat-base.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _display_tunnels(node) -> str:
    stt = status(node) if tunnels(node) else {}
    out = ["Interface    Protocol  Source           Destination      State  IPsec profile    SA"]
    for name, st in sorted(tunnels(node).items()):
        t = st.get("tunnel") or {}
        s = stt.get(name) or {}
        ap = st.get("vpp_applied") or {}
        state = "up" if ap and (t.get("protocol") != "ipsec" or not t.get("profile") or s.get("up")) else "down"
        out.append(f"{name:<12} {t.get('protocol') or '-':<9} {(ap.get('src') or t.get('source') or '-'):<16} "
                   f"{t.get('destination') or '-':<16} {state:<6} {t.get('profile') or '-':<16} "
                   f"{'up' if s.get('up') else ('-' if not t.get('profile') else 'none')}")
    return "\n".join(out)


def handle_user(shell, parts: list[str]) -> str | None:
    """reset ike sa / reset ipsec sa / reset ipsec statistics"""
    node = shell.node
    if parts[:1] != ["reset"] or len(parts) < 3 or parts[1] not in ("ike", "ipsec"):
        return None
    node.require("ipsec")
    b = node.backend
    if parts[1:3] == ["ipsec", "statistics"]:
        det = _ipsec_detail(b)
        base = {"tx_p": sum(v["tx_pkts"] for v in det.values()), "tx_b": sum(v["tx_bytes"] for v in det.values()),
                "rx_p": sum(v["rx_pkts"] for v in det.values()), "rx_b": sum(v["rx_bytes"] for v in det.values()),
                "drop": sum(sum(v["errors"].values()) for v in det.values())}
        (node.root / "ipsec-stat-base.json").write_text(json.dumps(base), encoding="utf-8")
        return ""
    want_peer = parts[parts.index("peer") + 1] if "peer" in parts else ""
    want_prof = parts[parts.index("profile") + 1] if "profile" in parts else ""
    n = 0
    for name, s in status(node).items():
        ike = (s["applied"] or {}).get("ike") or {}
        if want_peer and ike.get("peer") != want_peer:
            continue
        if want_prof and ike.get("profile") != want_prof:
            continue
        # VPP 没有按 SA 删除的 CLI：重建该隧道的 ikev2 profile（删除 profile 会删掉其 SA），随后由对账重新协商
        ap = node.ifs[name].get("vpp_applied")
        if ap and ap.get("ike"):
            with _Lock(node):
                b.vpp(f"ikev2 profile del {_prof(ap)}")
                err = _program_ike(node, ap, ap.get("vif") or _vpp_ifname(ap))
            if err:
                return f"Error: {err}"
            n += 1
    node.save()
    return f"Info: 已清除 {n} 条隧道的 IKE/IPsec SA，将自动重新协商" if n else "Info: 没有匹配的 SA"


# ----------------------------------------------------------------------
# 常驻对账服务

INITIATE_EVERY = 10
LOSER_DELAY = 15


class IpsecService:
    def __init__(self, name: str, root: Path):
        self.name = name
        self.root = root
        self.down_since: dict[str, float] = {}
        self.last_try: dict[str, float] = {}
        self.was_up: dict[str, bool] = {}
        self.last_err: dict[str, str] = {}
        self.tries: dict[str, int] = {}

    def _node(self):
        from .cli import attach

        return attach(self.name).node

    def run(self) -> None:
        events = alarms.subscribe(64)
        root = str(self.root)
        while True:
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001
                try:
                    with (self.root / "ipsec-service.log").open("a", encoding="utf-8") as fh:
                        fh.write(f"{time.strftime('%F %T')} tick error {exc!r}\n")
                except OSError:
                    pass
            alarms.wait_saved(events, root, 3)  # 配置保存即刻对账，否则 3 秒一轮

    def tick(self) -> None:
        st = json.loads((self.root / "state.json").read_text(encoding="utf-8"))
        tuns = {k: v for k, v in (st.get("ifs") or {}).items()
                if v.get("kind") == "tunnel" and (v.get("tunnel") or {}).get("profile")}
        if not tuns:
            return
        from . import hub

        with hub.locked(self.name):  # 与命令行会话串行：先总线锁，再 IPsec 文件锁（与命令行同序，不会死锁）
            self._tick(tuns)

    def _tick(self, tuns: dict) -> None:
        node = self._node()
        # VPP 里 profile/隧道接口不见了（VPP 被重启、手工删除）：按配置重下，不等协商失败
        with _Lock(node):
            node = self._node()  # 拿锁后重读，命令行刚改过的以最新为准
            have_prof = set(re.findall(r"^profile (\S+)", node.backend.vpp("show ikev2 profile"), re.M))
            healed = False
            for name in tuns:
                ap = (node.ifs.get(name) or {}).get("vpp_applied") or {}
                if ap.get("ike") and not ap.get("ike_error") and f"tun{ap['no']}" not in have_prof:
                    node.ifs[name]["vpp_applied"] = None
                    _apply_tunnel(node, name)
                    healed = True
            if healed:
                node.save()
        stt = status(node)
        now = time.time()
        report = {}
        for name in tuns:
            s = stt.get(name) or {}
            ap = s.get("applied") or {}
            up = bool(s.get("up"))
            if not ap.get("ike"):
                # 配置不完整或 VPP 里没有（VPP 刚重启）：交给 reapply
                want, why = desired(node, name)
                if want and want.get("ike") and not ap:
                    apply_tunnel(node, name)
                    node.save()
                report[name] = {"up": False, "reason": why or "VPP 未下发"}
                continue
            if up:
                self.down_since.pop(name, None)
                self.tries.pop(name, None)
                if not self.was_up.get(name):
                    node.clear_alarm(f"ipsec-down-{name}")
                    node.note(f"IPsec tunnel {name} up")
                    _syslog(self.root, "notification", f"IPSEC/5/TUNNEL_UP: {name} {ap['src']}<->{ap['dst']} up")
                self.was_up[name] = True
                report[name] = {"up": True}
                continue
            first = self.down_since.setdefault(name, now)
            if self.was_up.get(name):
                node.raise_alarm(f"ipsec-down-{name}", f"IPsec 隧道 {name} 到 {ap['dst']} 中断，正在重新协商")
                _syslog(self.root, "warning", f"IPSEC/4/TUNNEL_DOWN: {name} {ap['src']}<->{ap['dst']} down")
                self.was_up[name] = False
            # 地址小的一端立即发起；大的一端等 LOSER_DELAY 秒对端没发起再兜底
            winner = ipaddress.IPv4Address(ap["src"]) < ipaddress.IPv4Address(ap["dst"])
            if not winner and now - first < LOSER_DELAY:
                report[name] = {"up": False, "reason": "等待对端发起"}
                continue
            # 退避：10、20、40…最长 120 秒发起一次。每次发起都会在对端留下半开 SA，发得太勤对端会
            # 启用 COOKIE 防护（VPP 不支持 COOKIE）或忽略我们，反而更难建起来
            n_try = self.tries.get(name, 0)
            gap = min(120, INITIATE_EVERY * (2 ** min(n_try, 4)))
            if now - self.last_try.get(name, 0) < gap:
                report[name] = {"up": False, "reason": self.last_err.get(name, "协商中")}
                continue
            # 已有正在协商的 SA（对端发起或上一次发起未完成）：不再发起，避免碰撞
            if any(sa.get("state") and sa.get("state") != "AUTHENTICATED" for sa in s.get("ike") or []):
                report[name] = {"up": False, "reason": "协商中"}
                continue
            self.last_try[name] = now
            self.tries[name] = n_try + 1
            out = node.backend.vpp(f"ikev2 initiate sa-init {_prof(ap)}")
            self.last_err[name] = out.strip() or "已发起协商"
            if "unknown profile" in out:
                # VPP 里 profile 丢了（VPP 重启后回放前、或被手工删除）：整条隧道重下
                node.ifs[name]["vpp_applied"] = None
                apply_tunnel(node, name)
                node.save()
            if name not in self.was_up:
                # 从没 up 过：配置后一直协商不起来，也要告警（一般是密钥/提议/ID 不一致或对端不可达）
                if now - first > 60:
                    node.raise_alarm(f"ipsec-down-{name}", f"IPsec 隧道 {name} 到 {ap['dst']} 60 秒内未能建立："
                                     f"{self.last_err[name]}")
            report[name] = {"up": False, "reason": self.last_err[name]}
        (self.root / "ipsec-status.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")


def _syslog(root: Path, level: str, text: str) -> None:
    try:
        from .oam import syslog

        syslog(root, level, "IPSEC", text)
    except Exception:  # noqa: BLE001
        pass


def start(name: str, root: Path) -> IpsecService:
    svc = IpsecService(name, root)
    threading.Thread(target=svc.run, name="ipsec", daemon=True).start()
    return svc
