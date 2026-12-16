"""运维面：SNMP（v2c/v3、Trap、IF-MIB）、Syslog（info-center loghost）、NTP、时区。

配置命令写进 node.oam，网元常驻进程里的 OamService 每 3 秒对账：
- SNMP：生成 snmpd.conf，在管理命名空间里拉起本网元自己的 snmpd；IF-MIB 的 ifTable/ifXTable
  由 pass_persist（ge_ne.snmp_if）从 VPP 取接口状态与计数；接口 up/down、告警产生/恢复发 Trap。
- Syslog：命令审计、登录、告警按级别发到 loghost（UDP，RFC 3164 格式）。
- NTP：按 unicast-server 周期做 SNTP 查询，记录层数/偏差；宿主机方式下偏差超过 1 秒时校正系统时钟
  （容器里没有改时钟的权限，只报告状态）。

口令与团体名按华为习惯以 cipher 形式保存与显示：用网元自己的密钥（/var/lib/whitebox/<网元>/oam.key）
可逆加密，startup-config 回放时解密。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

from . import alarms

SEVERITY = {"emergencies": 0, "alert": 1, "critical": 2, "error": 3, "warning": 4,
            "notification": 5, "informational": 6, "debugging": 7}
FACILITY = {f"local{i}": 16 + i for i in range(8)}

SYSTEM_PATTERNS = [
    "snmp-agent",
    "undo snmp-agent",
    "snmp-agent sys-info version { v1 | v2c | v3 | all } [ { v1 | v2c | v3 } ] [ { v1 | v2c | v3 } ]",
    "snmp-agent sys-info contact <TEXT>",
    "snmp-agent sys-info location <TEXT>",
    "undo snmp-agent sys-info { contact | location }",
    "snmp-agent community { read | write } [ cipher ] <STRING> [ acl <2000-2999> ]",
    "undo snmp-agent community [ cipher ] <STRING>",
    "snmp-agent group v3 <SNMP-GROUP> { authentication | privacy | noauthentication } "
    "[ read-view <STRING> ] [ write-view <STRING> ]",
    "undo snmp-agent group v3 <SNMP-GROUP>",
    "snmp-agent usm-user v3 <SNMP-USER> group <SNMP-GROUP>",
    "snmp-agent usm-user v3 <SNMP-USER> authentication-mode { sha | sha2-256 | md5 } [ cipher ] <STRING>",
    "snmp-agent usm-user v3 <SNMP-USER> privacy-mode { aes128 | des56 } [ cipher ] <STRING>",
    "undo snmp-agent usm-user v3 <SNMP-USER>",
    "snmp-agent target-host trap address udp-domain <IPADDR> [ udp-port <1-65535> ] params securityname "
    "[ cipher ] <STRING> [ { v2c | v3 } ] [ { authentication | privacy } ]",
    "undo snmp-agent target-host trap address udp-domain <IPADDR> [ udp-port <1-65535> ]",
    "snmp-agent trap enable",
    "undo snmp-agent trap enable",
    "snmp-agent udp-port <1-65535>",
    "info-center enable",
    "undo info-center enable",
    "info-center loghost <IPADDR> [ udp-port <1-65535> ] [ facility { local0 | local1 | local2 | local3 | "
    "local4 | local5 | local6 | local7 } ] [ level { emergencies | alert | critical | error | warning | "
    "notification | informational | debugging } ]",
    "undo info-center loghost <IPADDR>",
    "ntp-service enable",
    "undo ntp-service enable",
    "ntp-service unicast-server <IPADDR> [ preference ]",
    "undo ntp-service unicast-server <IPADDR>",
    "clock timezone <STRING> { add | minus } <TEXT>",
    "undo clock timezone",
]
DISPLAY_PATTERNS = [
    "display snmp-agent sys-info [ { contact | location | version } ]",
    "display snmp-agent community [ { read | write } ]",
    "display snmp-agent usm-user [ v3 ]",
    "display snmp-agent target-host",
    "display snmp-agent statistics",
    "display info-center",
    "display logbuffer [ size <1-1024> ]",
    "display ntp-service status",
    "display ntp-service sessions [ verbose ]",
]
KW_HELP = {
    "snmp-agent": "SNMP 代理", "sys-info": "系统信息", "community": "团体名", "usm-user": "SNMPv3 用户",
    "target-host": "Trap 目标", "udp-domain": "UDP 传输", "securityname": "团体名/安全名",
    "info-center": "信息中心（日志）", "loghost": "日志主机", "facility": "日志设施", "level": "日志级别",
    "ntp-service": "NTP 服务", "unicast-server": "NTP 服务器", "timezone": "时区",
}


# ----------------------------------------------------------------------
# 可逆加密（cipher）


def _fernet(root: Path):
    from cryptography.fernet import Fernet

    p = root / "oam.key"
    if not p.exists():
        p.write_bytes(Fernet.generate_key())
        os.chmod(p, 0o600)
    return Fernet(p.read_bytes())


def encrypt(root: Path, text: str) -> str:
    return "%^%#" + _fernet(root).encrypt(text.encode()).decode() + "%^%#"


def decrypt(root: Path, text: str) -> str:
    if text.startswith("%^%#") and text.endswith("%^%#"):
        return _fernet(root).decrypt(text[4:-4].encode()).decode()
    return text


def is_cipher(text: str) -> bool:
    return text.startswith("%^%#") and text.endswith("%^%#") and len(text) > 8


def ensure_oam(node) -> dict:
    o = getattr(node, "oam", None)
    if not isinstance(o, dict):
        o = {}
    o.setdefault("snmp", {"enabled": False, "versions": ["v2c"], "contact": "", "location": "",
                          "communities": {}, "groups": {}, "users": {}, "targets": [], "trap": False, "port": 161})
    o.setdefault("syslog", {"enabled": True, "hosts": []})
    o.setdefault("ntp", {"enabled": True, "servers": []})
    o.setdefault("timezone", None)
    node.oam = o
    # 兼容旧字段
    if getattr(node, "snmp_community", "") and not o["snmp"]["communities"]:
        o["snmp"]["communities"][node.snmp_community] = {"access": "read", "cipher": encrypt(node.root, node.snmp_community)}
        node.snmp_community = ""
    if getattr(node, "ntp_server", "") and not o["ntp"]["servers"]:
        o["ntp"]["servers"].append({"ip": node.ntp_server, "preference": False})
        node.ntp_server = ""
    for h in list(getattr(node, "syslog", []) or []):
        if isinstance(h, str) and not any(x["ip"] == h for x in o["syslog"]["hosts"]):
            o["syslog"]["hosts"].append({"ip": h, "port": 514, "facility": "local7", "level": "informational"})
    node.syslog = []
    return o


# ----------------------------------------------------------------------
# 配置命令


def handle_config(shell, parts: list[str]) -> str | None:
    if shell.view != "system":
        return None
    node = shell.node
    undo = parts[0] == "undo"
    p = parts[1:] if undo else parts
    if not p or p[0] not in ("snmp-agent", "info-center", "ntp-service", "clock"):
        return None
    o = ensure_oam(node)
    s = o["snmp"]
    root = node.root

    def done(applied: str = "") -> str:
        if applied:
            shell._applied_line = applied
        node.save()
        return ""

    if p == ["snmp-agent"]:
        s["enabled"] = not undo
        return done()
    if p[0] == "snmp-agent":
        node.require("snmp")
        s["enabled"] = True if not undo else s["enabled"]
        if p[1:3] == ["sys-info", "version"]:
            s["versions"] = sorted(set(["v1", "v2c", "v3"] if "all" in p[3:] else p[3:]))
            return done()
        if p[1:3] in (["sys-info", "contact"], ["sys-info", "location"]):
            s[p[2]] = "" if undo else " ".join(p[3:])
            return done()
        if p[1] == "community":
            if undo:
                name = p[-1]
                for k, v in list(s["communities"].items()):
                    if k == name or v.get("cipher") == name:
                        s["communities"].pop(k)
                        return done()
                return f"Error: 团体名 {name} 不存在"
            access = p[2]
            rest = p[3:]
            acl = ""
            if "acl" in rest:
                acl = rest[rest.index("acl") + 1]
                rest = rest[:rest.index("acl")]
            cipher = rest[0] == "cipher"
            val = rest[-1]
            plain = decrypt(root, val) if is_cipher(val) else val
            if not cipher and not is_cipher(val):
                if len(plain) < 8 or plain.lower() in ("public", "private"):
                    return "Error: 团体名至少 8 个字符，且不能用 public/private 这类缺省值"
            enc = encrypt(root, plain)
            s["communities"][plain] = {"access": access, "cipher": enc, "acl": acl}
            return done(f"snmp-agent community {access} cipher {enc}" + (f" acl {acl}" if acl else ""))
        if p[1:3] == ["group", "v3"]:
            if undo:
                s["groups"].pop(p[3], None)
                return done()
            g = {"level": p[4], "read": "", "write": ""}
            if "read-view" in p:
                g["read"] = p[p.index("read-view") + 1]
            if "write-view" in p:
                g["write"] = p[p.index("write-view") + 1]
            s["groups"][p[3]] = g
            return done()
        if p[1:3] == ["usm-user", "v3"]:
            user = p[3]
            if undo:
                s["users"].pop(user, None)
                return done()
            u = s["users"].setdefault(user, {"group": "", "auth": "", "auth_key": "", "priv": "", "priv_key": ""})
            if p[4] == "group":
                u["group"] = p[5]
                if p[5] not in s["groups"]:
                    return "Error: 先配置 snmp-agent group v3 " + p[5]
                return done()
            mode = p[5]
            val = p[-1]
            plain = decrypt(root, val) if is_cipher(val) else val
            if len(plain) < 8:
                return "Error: 认证/加密口令至少 8 个字符"
            enc = encrypt(root, plain)
            if p[4] == "authentication-mode":
                u["auth"], u["auth_key"] = mode, enc
                return done(f"snmp-agent usm-user v3 {user} authentication-mode {mode} cipher {enc}")
            u["priv"], u["priv_key"] = mode, enc
            return done(f"snmp-agent usm-user v3 {user} privacy-mode {mode} cipher {enc}")
        if p[1:3] == ["target-host", "trap"]:
            ip = p[p.index("udp-domain") + 1]
            port = int(p[p.index("udp-port") + 1]) if "udp-port" in p else 162
            if undo:
                s["targets"] = [t for t in s["targets"] if not (t["ip"] == ip and t["port"] == port)]
                return done()
            i = p.index("securityname") + 1
            if p[i] == "cipher":
                i += 1
            name = decrypt(root, p[i]) if is_cipher(p[i]) else p[i]
            ver = "v3" if "v3" in p[i + 1:] else "v2c"
            lvl = "privacy" if "privacy" in p else ("authentication" if "authentication" in p else "")
            enc = encrypt(root, name)
            s["targets"] = [t for t in s["targets"] if not (t["ip"] == ip and t["port"] == port)]
            s["targets"].append({"ip": ip, "port": port, "name": enc, "version": ver, "level": lvl})
            return done(f"snmp-agent target-host trap address udp-domain {ip} udp-port {port} params "
                        f"securityname cipher {enc} {ver}" + (f" {lvl}" if lvl else ""))
        if p[1:3] == ["trap", "enable"]:
            s["trap"] = not undo
            return done()
        if p[1] == "udp-port":
            s["port"] = 161 if undo else int(p[2])
            return done()
        return None
    if p[0] == "info-center":
        sy = o["syslog"]
        if p[1:] == ["enable"]:
            sy["enabled"] = not undo
            return done()
        if p[1] == "loghost":
            ip = p[2]
            sy["hosts"] = [h for h in sy["hosts"] if h["ip"] != ip]
            if not undo:
                h = {"ip": ip, "port": 514, "facility": "local7", "level": "informational"}
                for k in ("udp-port", "facility", "level"):
                    if k in p:
                        v = p[p.index(k) + 1]
                        h["port" if k == "udp-port" else k] = int(v) if k == "udp-port" else v
                sy["hosts"].append(h)
            return done()
        return None
    if p[0] == "ntp-service":
        n = o["ntp"]
        if p[1:] == ["enable"]:
            n["enabled"] = not undo
            return done()
        if p[1] == "unicast-server":
            ip = p[2]
            n["servers"] = [x for x in n["servers"] if x["ip"] != ip]
            if not undo:
                n["servers"].append({"ip": ip, "preference": "preference" in p})
            return done()
        return None
    if p[:2] == ["clock", "timezone"]:
        if undo:
            o["timezone"] = None
            return done()
        m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", p[4] if len(p) > 4 else "")
        if not m:
            return "Error: 偏移格式 HH:MM:SS"
        sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3) or 0)
        o["timezone"] = {"name": p[2], "offset": sec if p[3] == "add" else -sec}
        return done()
    return None


def running_config(node) -> list[str]:
    o = ensure_oam(node)
    s = o["snmp"]
    lines: list[str] = []
    tz = o.get("timezone")
    if tz:
        off = abs(tz["offset"])
        lines.append(f"clock timezone {tz['name']} {'add' if tz['offset'] >= 0 else 'minus'} "
                     f"{off // 3600:02d}:{off % 3600 // 60:02d}:{off % 60:02d}")
    # 与华为一样每个功能一段，段之间用 # 分隔
    def _end():
        if lines and lines[-1] != "#":
            lines.append("#")
    _end()
    if not o["syslog"]["enabled"]:
        lines.append("undo info-center enable")
    for h in o["syslog"]["hosts"]:
        lines.append(f"info-center loghost {h['ip']}" + (f" udp-port {h['port']}" if h["port"] != 514 else "")
                     + f" facility {h['facility']} level {h['level']}")
    _end()
    if s["enabled"]:
        lines.append("snmp-agent")
        for name, c in s["communities"].items():
            lines.append(f"snmp-agent community {c['access']} cipher {c['cipher']}" + (f" acl {c['acl']}" if c.get("acl") else ""))
        lines.append(f"snmp-agent sys-info version {' '.join(s['versions'])}")
        if s.get("contact"):
            lines.append(f"snmp-agent sys-info contact {s['contact']}")
        if s.get("location"):
            lines.append(f"snmp-agent sys-info location {s['location']}")
        if s.get("port", 161) != 161:
            lines.append(f"snmp-agent udp-port {s['port']}")
        for g, v in s["groups"].items():
            lines.append(f"snmp-agent group v3 {g} {v['level']}" + (f" read-view {v['read']}" if v.get("read") else "")
                         + (f" write-view {v['write']}" if v.get("write") else ""))
        for u, v in s["users"].items():
            if v.get("group"):
                lines.append(f"snmp-agent usm-user v3 {u} group {v['group']}")
            if v.get("auth"):
                lines.append(f"snmp-agent usm-user v3 {u} authentication-mode {v['auth']} cipher {v['auth_key']}")
            if v.get("priv"):
                lines.append(f"snmp-agent usm-user v3 {u} privacy-mode {v['priv']} cipher {v['priv_key']}")
        for t in s["targets"]:
            lines.append(f"snmp-agent target-host trap address udp-domain {t['ip']}"
                         + (f" udp-port {t['port']}" if t["port"] != 162 else "")
                         + f" params securityname cipher {t['name']} {t['version']}" + (f" {t['level']}" if t.get("level") else ""))
        if s["trap"]:
            lines.append("snmp-agent trap enable")
    _end()
    if not o["ntp"]["enabled"]:
        lines.append("undo ntp-service enable")
    for x in o["ntp"]["servers"]:
        lines.append(f"ntp-service unicast-server {x['ip']}" + (" preference" if x.get("preference") else ""))
    _end()
    return lines


# ----------------------------------------------------------------------
# Syslog 发送（任何进程里都可调用）


_SYSLOG_SOCK: dict = {}


def _udp_sock(v6: bool) -> socket.socket:
    key = "6" if v6 else "4"
    if key in _SYSLOG_SOCK:
        return _SYSLOG_SOCK[key]
    from .sshd import mgmt_netns

    box: dict = {}
    ns = mgmt_netns()

    def work():
        try:
            if ns:
                import ctypes

                fd = os.open(f"/run/netns/{ns}", os.O_RDONLY)
                try:
                    ctypes.CDLL("libc.so.6", use_errno=True).setns(fd, 0x40000000)
                finally:
                    os.close(fd)
            box["s"] = socket.socket(socket.AF_INET6 if v6 else socket.AF_INET, socket.SOCK_DGRAM)
        except Exception as exc:  # noqa: BLE001
            box["e"] = exc

    t = threading.Thread(target=work)
    t.start()
    t.join()
    if "e" in box:
        raise box["e"]
    _SYSLOG_SOCK[key] = box["s"]
    return box["s"]


def local_now(oam_cfg: dict | None = None):
    """按 clock timezone（state.json 里 oam.timezone）给出本地时间；没配置时用系统时区"""
    import datetime as _dt

    tz = (oam_cfg or {}).get("timezone") or None
    if tz:
        return _dt.datetime.now(_dt.timezone(_dt.timedelta(seconds=int(tz.get("offset", 0)))))
    return _dt.datetime.now().astimezone()


def local_now_root(root: Path):
    try:
        st = json.loads((root / "state.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        st = {}
    return local_now(st.get("oam"))


def syslog(root: Path, severity: str, module: str, text: str, state: dict | None = None) -> None:
    """按 info-center 配置把一条日志发给各 loghost，并记到本地日志缓冲"""
    sev = SEVERITY.get(severity, 6)
    try:
        st = state if state is not None else json.loads((root / "state.json").read_text(encoding="utf-8"))
    except Exception:
        st = {}
    o = st.get("oam") or {}
    sy = o.get("syslog") or {"enabled": True, "hosts": []}
    host = st.get("sysname") or "WhiteBox"
    ts = local_now(o).strftime("%b %d %Y %H:%M:%S")
    line = f"{ts} {host} %%01{module}/{sev}/LOG({severity[0].upper()}):{text}"
    try:
        with (root / "logbuffer.log").open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        p = root / "logbuffer.log"
        if p.stat().st_size > 2 * 1024 * 1024:
            data = p.read_text(encoding="utf-8").splitlines()[-5000:]
            p.write_text("\n".join(data) + "\n", encoding="utf-8")
    except Exception:
        pass
    if not sy.get("enabled", True):
        return
    for h in sy.get("hosts") or []:
        if sev > SEVERITY.get(h.get("level", "informational"), 6):
            continue
        pri = FACILITY.get(h.get("facility", "local7"), 23) * 8 + sev
        msg = f"<{pri}>{ts} {host} %%01{module}/{sev}/LOG:{text}".encode("utf-8")
        try:
            v6 = ":" in h["ip"]
            _udp_sock(v6).sendto(msg, (h["ip"], int(h.get("port", 514))))
        except Exception:
            pass


# ----------------------------------------------------------------------
# NTP（SNTP 查询）


def sntp_query(server: str, timeout: float = 2.0) -> dict:
    v6 = ":" in server
    s = socket.socket(socket.AF_INET6 if v6 else socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        pkt = bytearray(48)
        pkt[0] = 0x23  # LI=0 VN=4 Mode=3
        t1 = time.time()
        tx = int(t1 + 2208988800)
        struct.pack_into("!II", pkt, 40, tx, int((t1 % 1) * 2 ** 32))
        s.sendto(bytes(pkt), (server, 123))
        data, _ = s.recvfrom(512)
        t4 = time.time()
    finally:
        s.close()
    if len(data) < 48:
        raise OSError("短包")
    stratum = data[1]
    if stratum == 0:
        raise OSError("Kiss-o'-Death")
    def ts(off):
        sec, frac = struct.unpack_from("!II", data, off)
        return sec - 2208988800 + frac / 2 ** 32
    t2, t3 = ts(32), ts(40)
    offset = ((t2 - t1) + (t3 - t4)) / 2
    delay = (t4 - t1) - (t3 - t2)
    refid = data[12:16]
    ref = ".".join(str(b) for b in refid) if stratum > 1 else refid.decode("ascii", "replace").strip("\x00")
    return {"server": server, "stratum": stratum, "offset": offset, "delay": delay, "ref": ref,
            "poll": data[2], "precision": struct.unpack("!b", data[3:4])[0], "ts": time.time()}


# ----------------------------------------------------------------------
# 常驻服务


class OamService:
    def __init__(self, name: str, root: Path):
        self.name = name
        self.root = root
        self.snmpd: subprocess.Popen | None = None
        self.snmp_hash = ""
        self.last_if: dict = {}
        self.last_alarms: dict = {}
        self.ntp_next = 0.0

    def run(self) -> None:
        events = alarms.subscribe(64)
        root = str(self.root)
        while True:
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001
                try:
                    (self.root / "oam.err").write_text(str(exc), encoding="utf-8")
                except Exception:
                    pass
            alarms.wait_saved(events, root, 3)  # 配置保存即刻对账，否则 3 秒一轮

    def _state(self) -> dict:
        return json.loads((self.root / "state.json").read_text(encoding="utf-8"))

    def tick(self) -> None:
        st = self._state()
        o = st.get("oam") or {}
        self._snmp(st, o.get("snmp") or {})
        self._watch(st, o)
        ntp_cfg = json.dumps(o.get("ntp") or {}, sort_keys=True)
        if time.time() >= self.ntp_next or ntp_cfg != getattr(self, "ntp_cfg", None):
            self.ntp_cfg = ntp_cfg
            self._ntp(o.get("ntp") or {})

    # -------- SNMP --------
    def _snmp_conf(self, st: dict, s: dict) -> str:
        root = self.root
        addr = f"udp:{s.get('port', 161)}" + ("" if getattr(self, "no_v6", False) else f",udp6:{s.get('port', 161)}")
        lines = [f"agentAddress {addr}",
                 f"sysName {st.get('sysname', '')}",
                 f"sysDescr WhiteBox-NE {__import__('ge_ne').__version__} ({st.get('profile', '')})",
                 f"sysContact {s.get('contact') or '-'}", f"sysLocation {s.get('location') or '-'}",
                 "sysServices 6", "view all included .1"]
        vers = s.get("versions") or ["v2c"]
        if "v2c" in vers or "v1" in vers:
            for name, c in (s.get("communities") or {}).items():
                lines.append(f"{'rwcommunity' if c['access'] == 'write' else 'rocommunity'} {name} default -V all")
                lines.append(f"{'rwcommunity6' if c['access'] == 'write' else 'rocommunity6'} {name} default -V all")
        if "v3" in vers:
            for u, v in (s.get("users") or {}).items():
                if not v.get("auth_key"):
                    continue
                auth = {"sha": "SHA", "sha2-256": "SHA-256", "md5": "MD5"}.get(v["auth"], "SHA")
                line = f'createUser {u} {auth} "{decrypt(root, v["auth_key"])}"'
                if v.get("priv_key"):
                    line += f' {"AES" if v["priv"] == "aes128" else "DES"} "{decrypt(root, v["priv_key"])}"'
                lines.append(line)
                g = (s.get("groups") or {}).get(v.get("group"), {"level": "privacy"})
                lvl = {"privacy": "priv", "authentication": "auth", "noauthentication": "noauth"}[g["level"]]
                lines.append(f"{'rwuser' if g.get('write') else 'rouser'} {u} {lvl}")
        py = f"{os.environ.get('PYTHONPATH', '')}"
        lines.append(f"pass_persist .1.3.6.1.2.1.2 /usr/bin/env PYTHONPATH={py} python3 -m ge_ne.snmp_if {self.name}")
        lines.append(f"pass_persist .1.3.6.1.2.1.31.1.1 /usr/bin/env PYTHONPATH={py} python3 -m ge_ne.snmp_if {self.name}")
        return "\n".join(lines) + "\n"

    def _snmp(self, st: dict, s: dict) -> None:
        want = bool(s.get("enabled")) and (s.get("communities") or s.get("users"))
        conf = self._snmp_conf(st, s) if want else ""
        h = hashlib.sha256(conf.encode()).hexdigest()
        alive = self.snmpd is not None and self.snmpd.poll() is None
        if h == self.snmp_hash and (alive or not want):
            return
        if self.snmpd is not None and self.snmpd.poll() is None:
            self.snmpd.terminate()
            try:
                self.snmpd.wait(5)
            except subprocess.TimeoutExpired:
                self.snmpd.kill()
        self.snmpd = None
        self.snmp_hash = h
        status = {"running": False, "error": ""}
        if want:
            exe = "/usr/sbin/snmpd"
            if not os.path.exists(exe):
                status["error"] = "snmpd 未安装"
            else:
                cf = self.root / "snmpd.conf"
                cf.write_text(conf, encoding="utf-8")
                os.chmod(cf, 0o600)
                pdir = self.root / "snmp-persist"
                pdir.mkdir(exist_ok=True)
                for f in pdir.glob("snmpd.conf"):
                    f.unlink()  # 让 createUser 每次按当前口令重新生成
                from .sshd import mgmt_netns

                ns = mgmt_netns()
                argv = [exe, "-f", "-Lf", str(self.root / "snmpd.log"), "-C", "-c", str(cf),
                        "-I", "-ifTable,ifXTable,interfaces,ifTable_and_ifXTable",
                        "-p", str(self.root / "snmpd.pid")]
                if ns:
                    argv = ["ip", "netns", "exec", ns] + argv
                env = dict(os.environ, SNMP_PERSISTENT_DIR=str(pdir), MIBS="")
                self.snmpd = subprocess.Popen(argv, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                time.sleep(0.8)
                if self.snmpd.poll() is not None and not getattr(self, "no_v6", False):
                    try:
                        log = (self.root / "snmpd.log").read_text(encoding="utf-8")[-400:]
                    except Exception:
                        log = ""
                    if "udp6" in log:
                        # 管理命名空间没开 IPv6：只听 IPv4，下一轮对账重启
                        self.no_v6 = True
                        self.snmp_hash = ""
                        return
                status["running"] = self.snmpd.poll() is None
                if not status["running"]:
                    status["error"] = "snmpd 启动失败，见 snmpd.log（端口被占用？宿主机自带的 snmpd 服务需停用）"
        (self.root / "snmp-status.json").write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")

    def _trap(self, st: dict, oid: str, varbinds: list[tuple[str, str, str]]) -> None:
        s = (st.get("oam") or {}).get("snmp") or {}
        if not (s.get("enabled") and s.get("trap")) or not os.path.exists("/usr/bin/snmptrap"):
            return
        for t in s.get("targets") or []:
            name = decrypt(self.root, t["name"])
            if t.get("version") == "v3":
                u = (s.get("users") or {}).get(name) or {}
                args = ["-v", "3", "-u", name, "-l", "authPriv" if u.get("priv_key") else "authNoPriv"]
                if u.get("auth_key"):
                    args += ["-a", {"sha": "SHA", "sha2-256": "SHA-256", "md5": "MD5"}.get(u["auth"], "SHA"),
                             "-A", decrypt(self.root, u["auth_key"])]
                if u.get("priv_key"):
                    args += ["-x", "AES" if u["priv"] == "aes128" else "DES", "-X", decrypt(self.root, u["priv_key"])]
            else:
                args = ["-v", "2c", "-c", name]
            target = f"udp6:[{t['ip']}]:{t['port']}" if ":" in t["ip"] else f"{t['ip']}:{t['port']}"
            cmd = ["/usr/bin/snmptrap", *args, target, "", oid]
            for vb in varbinds:
                cmd += list(vb)
            from .sshd import mgmt_netns

            ns = mgmt_netns()
            if ns:
                cmd = ["ip", "netns", "exec", ns] + cmd
            subprocess.run(cmd, capture_output=True, timeout=10, env=dict(os.environ, MIBS=""))

    # -------- 接口与告警变化：Trap + Syslog --------
    def _watch(self, st: dict, o: dict) -> None:
        from .cli import attach
        from .hwdisplay import vpp_ifs

        try:
            node = attach(self.name).node
            cur = {k: v.get("oper") for k, v in vpp_ifs(node).items()}
            idx = {k: v.get("ifindex") for k, v in vpp_ifs(node).items()}
        except Exception:
            return
        if self.last_if:
            for name, state in cur.items():
                old = self.last_if.get(name)
                if old and old != state:
                    up = state == "up"
                    syslog(self.root, "warning" if not up else "notification", "IFNET",
                           f"The state of interface {name} changed to {'UP' if up else 'DOWN'}.", st)
                    i = (idx.get(name) or 0) + 1
                    self._trap(st, "1.3.6.1.6.3.1.1.5.4" if up else "1.3.6.1.6.3.1.1.5.3",
                               [(f"1.3.6.1.2.1.2.2.1.1.{i}", "i", str(i)),
                                (f"1.3.6.1.2.1.2.2.1.7.{i}", "i", "1"),
                                (f"1.3.6.1.2.1.2.2.1.8.{i}", "i", "1" if up else "2"),
                                (f"1.3.6.1.2.1.2.2.1.2.{i}", "s", name)])
        self.last_if = cur
        from . import alarms as _alarms

        alarms = _alarms.read(self.root)
        for k, v in alarms.items():
            if k not in self.last_alarms:
                syslog(self.root, "error" if v.get("severity") in ("critical", "major") else "warning", "ALARM",
                       f"Alarm raised: {k} {v.get('text', '')}", st)
                self._trap(st, "1.3.6.1.4.1.8072.4.0.2", [("1.3.6.1.2.1.1.5.0", "s", f"{k}: {v.get('text', '')}")])
        for k in self.last_alarms:
            if k not in alarms:
                syslog(self.root, "notification", "ALARM", f"Alarm cleared: {k}", st)
        self.last_alarms = alarms

    # -------- NTP --------
    def _ntp(self, n: dict) -> None:
        self.ntp_next = time.time() + 64
        servers = n.get("servers") or []
        status = {"servers": [], "synced": None, "ts": time.time(), "note": ""}
        if not n.get("enabled", True) or not servers:
            (self.root / "ntp-status.json").write_text(json.dumps(status), encoding="utf-8")
            return
        servers = sorted(servers, key=lambda x: not x.get("preference"))
        for sv in servers:
            try:
                r = sntp_query_ns(sv["ip"])
                r["reach"] = True
            except Exception as exc:  # noqa: BLE001
                r = {"server": sv["ip"], "reach": False, "error": str(exc)}
            status["servers"].append(r)
        best = next((r for r in status["servers"] if r.get("reach")), None)
        if best:
            status["synced"] = best["server"]
            if abs(best["offset"]) > 1.0:
                if os.environ.get("NE_IN_CONTAINER") == "1" or os.environ.get("NE_NTP_SET_CLOCK") == "0":
                    status["note"] = "偏差超过 1 秒；当前运行方式不允许修改系统时钟"
                else:
                    try:
                        t = time.time() + best["offset"]
                        time.clock_settime(time.CLOCK_REALTIME, t)
                        status["note"] = f"已按 {best['server']} 校正系统时钟 {best['offset']:+.3f}s"
                    except Exception as exc:  # noqa: BLE001
                        status["note"] = f"校正系统时钟失败: {exc}"
        (self.root / "ntp-status.json").write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")


def sntp_query_ns(server: str) -> dict:
    """在管理命名空间里做 SNTP 查询"""
    from .sshd import mgmt_netns

    ns = mgmt_netns()
    if not ns:
        return sntp_query(server)
    box: dict = {}

    def work():
        try:
            import ctypes

            fd = os.open(f"/run/netns/{ns}", os.O_RDONLY)
            try:
                ctypes.CDLL("libc.so.6", use_errno=True).setns(fd, 0x40000000)
            finally:
                os.close(fd)
            box["r"] = sntp_query(server)
        except Exception as exc:  # noqa: BLE001
            box["e"] = exc

    t = threading.Thread(target=work)
    t.start()
    t.join()
    if "e" in box:
        raise box["e"]
    return box["r"]


def start(name: str, root: Path) -> OamService:
    svc = OamService(name, root)
    threading.Thread(target=svc.run, name="oam", daemon=True).start()
    return svc


# ----------------------------------------------------------------------
# display


def handle_display(shell, what: str) -> str | None:
    node = shell.node
    w = what.split()
    if not w or w[0] not in ("snmp-agent", "info-center", "logbuffer", "ntp-service"):
        return None
    o = ensure_oam(node)
    s = o["snmp"]
    root = node.root
    if w[:2] == ["snmp-agent", "sys-info"]:
        st = {}
        try:
            st = json.loads((root / "snmp-status.json").read_text(encoding="utf-8"))
        except Exception:
            pass
        return "\n".join([
            "   The contact person for this managed node:", f"           {s.get('contact') or '-'}", "",
            "   The physical location of this node:", f"           {s.get('location') or '-'}", "",
            "   SNMP version running in the system:", f"           SNMP{' '.join(x.upper() for x in s['versions'])}", "",
            f"   SNMP agent : {'enabled' if s['enabled'] else 'disabled'}, UDP port {s.get('port', 161)}, "
            f"process {'running' if st.get('running') else 'not running'}" + (f" ({st['error']})" if st.get("error") else ""),
        ])
    if w[:2] == ["snmp-agent", "community"]:
        rows = []
        for name, c in s["communities"].items():
            if len(w) > 2 and c["access"] != w[2]:
                continue
            rows += [f"   Community name: {c['cipher']}", "       Group name: -", f"       Acl: {c.get('acl') or '-'}",
                     "       Storage-type: nonVolatile", f"       Access: {c['access']}", ""]
        return "\n".join(rows) or "Info: 没有配置团体名"
    if w[:2] == ["snmp-agent", "usm-user"]:
        rows = []
        for u, v in s["users"].items():
            rows += [f"   User name: {u}", f"       Engine ID: local", f"       Group name: {v.get('group') or '-'}",
                     f"       Authentication mode: {v.get('auth') or 'none'}, Privacy mode: {v.get('priv') or 'none'}",
                     "       Storage-type: nonVolatile", "       User status: active", ""]
        return "\n".join(rows) or "Info: 没有配置 SNMPv3 用户"
    if w[:2] == ["snmp-agent", "target-host"]:
        rows = []
        for t in s["targets"]:
            rows += [f"   Target-host NAME: {t['ip']}", f"   IP-address: {t['ip']}", f"   Domain: UDP  Port: {t['port']}",
                     f"   Security name: {t['name']}", f"   Version: {t['version']}  Level: {t.get('level') or 'No authentication and privacy'}",
                     f"   Trap enable: {'yes' if s['trap'] else 'no'}", ""]
        return "\n".join(rows) or "Info: 没有配置 Trap 目标"
    if w[:2] == ["snmp-agent", "statistics"]:
        return (subprocess.run(["sh", "-c", f"tail -n 20 {root / 'snmpd.log'}"], capture_output=True, text=True).stdout
                or "Info: snmpd 日志为空")
    if w[0] == "info-center":
        sy = o["syslog"]
        rows = [f"Information Center:{'enabled' if sy['enabled'] else 'disabled'}", "Log host:"]
        for h in sy["hosts"]:
            rows.append(f"    {h['ip']} port {h['port']}, channel number : 2, channel name : loghost")
            rows.append(f"    language : english , host facility : {h['facility']}, level : {h['level']}")
        rows += ["Console:", "    channel number : 0, channel name : console", "Monitor:",
                 "    channel number : 1, channel name : monitor",
                 f"Log buffer:", f"    enabled, max buffer size 1024, current buffer size "
                 f"{len(_logbuf(root))}, channel number : 4, channel name : logbuffer"]
        return "\n".join(rows)
    if w[0] == "logbuffer":
        size = int(w[2]) if len(w) > 2 and w[1] == "size" else 1024
        buf = _logbuf(root)
        return "\n".join([f"Logging buffer configuration and contents : enabled",
                          f"Allowed max buffer size : 1024", f"Actual buffer size : {min(size, len(buf))}",
                          "Channel number : 4 , Channel name : logbuffer", "Dropped messages : 0",
                          "Overwritten messages : 0", f"Current messages : {len(buf)}"] + list(reversed(buf[-size:])))
    if w[:2] == ["ntp-service", "status"]:
        try:
            st = json.loads((root / "ntp-status.json").read_text(encoding="utf-8"))
        except Exception:
            st = {}
        best = next((r for r in st.get("servers") or [] if r.get("server") == st.get("synced")), None)
        if not best:
            return "\n".join([" clock status: unsynchronized", " clock stratum: 16", " reference clock ID: none",
                              f" nominal frequency: 100.0000 Hz", " clock offset: 0.0000 ms",
                              f" configured servers: {', '.join(x['ip'] for x in o['ntp']['servers']) or '-'}"])
        return "\n".join([" clock status: synchronized", f" clock stratum: {best['stratum'] + 1}",
                          f" reference clock ID: {best['server']}", " nominal frequency: 100.0000 Hz",
                          f" clock offset: {best['offset'] * 1000:.4f} ms", f" root delay: {best['delay'] * 1000:.2f} ms",
                          f" last update: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st.get('ts', 0)))}"]
                         + ([f" note: {st['note']}"] if st.get("note") else []))
    if w[:2] == ["ntp-service", "sessions"]:
        try:
            st = json.loads((root / "ntp-status.json").read_text(encoding="utf-8"))
        except Exception:
            st = {}
        rows = ["      clock source: server", "      ------------------------------------------------------------------"]
        for r in st.get("servers") or []:
            if r.get("reach"):
                rows += [f"      source: {r['server']}", f"      stratum: {r['stratum']}  reference: {r['ref']}",
                         f"      offset: {r['offset'] * 1000:.4f} ms  delay: {r['delay'] * 1000:.2f} ms",
                         f"      state: {'sys.peer' if r['server'] == st.get('synced') else 'candidate'}", ""]
            else:
                rows += [f"      source: {r['server']}", f"      state: unreachable ({r.get('error', '')})", ""]
        rows.append(f"      Total sessions : {len(st.get('servers') or [])}")
        return "\n".join(rows)
    return None


def _logbuf(root: Path) -> list[str]:
    try:
        return (root / "logbuffer.log").read_text(encoding="utf-8").splitlines()[-1024:]
    except Exception:
        return []
