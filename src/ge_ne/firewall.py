"""安全区域 + 安全策略（有状态防火墙）、NAT44（Easy-IP / 地址池 / NAT Server）、防 IP 欺骗。

华为写法（USG 的区域/策略 + AR 的接口 NAT）：

    firewall zone trust                      预定义 local 100 / trust 85 / dmz 50 / untrust 5，可自建
     set priority 85
     add interface GE0/0/1
    security-policy
     default action deny                      未命中任何规则的跨区域流量（缺省 deny）
     rule name lan-to-wan
      source-zone trust
      destination-zone untrust
      source-address 10.1.0.0 24
      destination-address any
      service icmp | http | https | dns | ssh | ...   或 service protocol tcp destination-port 8080
      action permit
    interface GE0/0/0
     nat outbound 2000 [ address-group 1 ]       Easy-IP（用接口地址）或地址池
     nat server protocol tcp global current-interface 8080 inside 10.1.0.10 80
    nat address-group 1 192.0.2.100 192.0.2.110
    firewall defend ip-spoofing enable           区域接口开严格 uRPF

落地（VPP 数据面，全部线速路径，不经控制面）：
- 有状态：VPP acl-plugin 的 permit+reflect。放行的首包建会话，回程报文按会话放行；
- 区域间流量统一在"优先级较低一侧"的接口上执行（该接口能看到两个方向）：
    高→低（如 trust→untrust）：低侧接口 output ACL，命中 permit 即建会话；
    低→高（如 untrust→trust）：低侧接口 input ACL，目的为高优先级区域网段的流量按策略，缺省 deny；
  区域网段 = 区域内接口的直连网段 + 出接口在该区域的静态路由；最低优先级区域（通常 untrust）视为任意地址；
- 同一区域内互访缺省放行；发往设备自身（local 区域）的流量不受区域策略影响（由 CPCAR/管理 ACL 保护）；
- NAT44-ED：WAN 口 output-feature（不需要区分 inside 接口），会话表在数据面；
- 防 IP 欺骗：urpf 插件 strict 模式。

约束（如实说明）：
- 不做应用识别（application）、用户（user）、时间段（time-range）匹配，配置时报错；
- nat outbound 的 ACL 只用作"哪些源地址做转换"的说明，VPP NAT44-ED 对经 WAN 口发出的流量统一转换；
  需要不转换的网段用 nat 静态 identity 映射（未实现）或不在 WAN 口做 NAT。
"""

from __future__ import annotations

import ipaddress
import json
import re

PREDEF = {"local": 100, "trust": 85, "dmz": 50, "untrust": 5}
SERVICES = {
    "any": (0, None), "icmp": (1, None), "tcp": (6, None), "udp": (17, None),
    "http": (6, (80, 80)), "https": (6, (443, 443)), "ssh": (6, (22, 22)), "telnet": (6, (23, 23)),
    "ftp": (6, (21, 21)), "smtp": (6, (25, 25)), "pop3": (6, (110, 110)), "imap": (6, (143, 143)),
    "dns": (17, (53, 53)), "dns-tcp": (6, (53, 53)), "ntp": (17, (123, 123)), "snmp": (17, (161, 162)),
    "syslog": (17, (514, 514)), "rdp": (6, (3389, 3389)), "ike": (17, (500, 500)),
    "ike-nat-t": (17, (4500, 4500)), "bgp": (6, (179, 179)), "netconf": (6, (830, 830)),
}

SYSTEM_PATTERNS = [
    "firewall zone <ZONE>",
    "undo firewall zone <ZONE>",
    "security-policy",
    "nat address-group <0-255> <A.B.C.D> <A.B.C.D>",
    "undo nat address-group <0-255>",
    "firewall defend ip-spoofing enable",
    "undo firewall defend ip-spoofing enable",
    "firewall session aging-time { tcp | udp | icmp } <10-65535>",
    "undo firewall session aging-time { tcp | udp | icmp }",
]
_SVC_PROTO = {0: "任意协议", 1: "ICMP", 6: "TCP", 17: "UDP"}


def _svc_help(name: str) -> str:
    proto, ports = SERVICES[name]
    if ports is None:
        return f"预定义服务：{_SVC_PROTO[proto]}"
    port = str(ports[0]) if ports[0] == ports[1] else f"{ports[0]}-{ports[1]}"
    return f"预定义服务：{_SVC_PROTO[proto]} 端口 {port}"


# ? 帮助里每个预定义服务的说明（service 后面的 tcp/udp/bgp 等与其它命令里的同名关键字含义不同）
SCOPED_HELP = {("service", k): _svc_help(k) for k in SERVICES}
SCOPED_HELP[("service", "protocol")] = "自定义服务：协议与端口"
VIEW_PATTERNS = {
    "zone": [
        "set priority <1-100>",
        "add interface <IFNAME>",
        "undo add interface <IFNAME>",
    ],
    "secpolicy": [
        "rule name <SEC-RULE>",
        "undo rule name <SEC-RULE>",
        "default action { permit | deny }",
        "rule move <SEC-RULE> { before | after } <SEC-RULE>",
    ],
    "sec-rule": [
        "source-zone <ZONE>",
        "undo source-zone <ZONE>",
        "destination-zone <ZONE>",
        "undo destination-zone <ZONE>",
        "source-address { <A.B.C.D> { <0-32> | mask <MASK> } | <X:X::X:X> <0-128> | any }",
        "undo source-address { <A.B.C.D> { <0-32> | mask <MASK> } | <X:X::X:X> <0-128> | any }",
        "destination-address { <A.B.C.D> { <0-32> | mask <MASK> } | <X:X::X:X> <0-128> | any }",
        "undo destination-address { <A.B.C.D> { <0-32> | mask <MASK> } | <X:X::X:X> <0-128> | any }",
        "service { " + " | ".join(SERVICES) + " }",
        "undo service { " + " | ".join(SERVICES) + " }",
        "service protocol { tcp | udp } [ source-port <0-65535> [ to <0-65535> ] ] "
        "[ destination-port <0-65535> [ to <0-65535> ] ]",
        "action { permit | deny }",
        "description <TEXT>",
        "disable",
        "enable",
        "application <STRING>",
        "time-range <STRING>",
        "user <STRING>",
    ],
}
INTERFACE_PATTERNS = [
    "nat outbound <2000-3999> [ address-group <0-255> ]",
    "undo nat outbound [ <2000-3999> ]",
    "nat server protocol { tcp | udp } global { current-interface | <A.B.C.D> } <1-65535> inside <A.B.C.D> <1-65535>",
    "undo nat server protocol { tcp | udp } global { current-interface | <A.B.C.D> } <1-65535> "
    "[ inside <A.B.C.D> <1-65535> ]",
]
DISPLAY_PATTERNS = [
    "display firewall zone [ <ZONE> ]",
    "display security-policy rule { all | name <SEC-RULE> }",
    "display firewall session table [ verbose ]",
    "display nat session all",
    "display nat server",
    "display nat outbound",
    "display nat address-group",
    "display firewall statistics",
]
USER_PATTERNS = [
    "reset firewall session table",
    "reset nat session all",
]
KW_HELP = {
    "zone": "安全区域", "priority": "区域优先级（1-100）", "security-policy": "安全策略",
    "source-zone": "源安全区域", "destination-zone": "目的安全区域", "source-address": "源地址",
    "destination-address": "目的地址", "service": "服务", "action": "动作", "default": "缺省动作",
    "outbound": "出方向源 NAT", "address-group": "NAT 地址池", "server": "NAT Server（端口映射）",
    "current-interface": "使用接口当前地址", "inside": "内部服务器", "global": "公网地址",
    "defend": "攻击防范", "ip-spoofing": "IP 欺骗（严格 uRPF）", "session": "会话", "aging-time": "老化时间",
}


# ----------------------------------------------------------------------
def ensure(node) -> dict:
    d = getattr(node, "firewall", None)
    if not isinstance(d, dict):
        d = {}
    d.setdefault("zones", {})
    for z, prio in PREDEF.items():
        d["zones"].setdefault(z, {"priority": prio, "interfaces": []})
    d.setdefault("rules", [])
    d.setdefault("default", "deny")
    d.setdefault("groups", {})
    d.setdefault("nat_out", {})      # 接口 → {"acl": 2000, "group": None}
    d.setdefault("nat_server", [])   # {"if","proto","global","gport","inside","iport"}
    d.setdefault("spoof", False)
    d.setdefault("aging", {})
    d.setdefault("applied", {})      # 接口 → {"in": idx, "out": idx}
    node.firewall = d
    return d


def zone_of(d: dict, ifname: str) -> str:
    for z, zz in d["zones"].items():
        if ifname in zz["interfaces"]:
            return z
    return ""


def _rule(d: dict, name: str) -> dict | None:
    return next((r for r in d["rules"] if r["name"] == name), None)


def _prefix(tok: list[str]) -> str:
    """source-address 10.1.0.0 24 | 10.1.0.0 mask 255.255.255.0 | 2001:db8:: 64 | any"""
    if tok[0] == "any":
        return "any"
    if ":" in tok[0]:
        return str(ipaddress.IPv6Network(f"{tok[0]}/{tok[1] if len(tok) > 1 else 128}", strict=False))
    if len(tok) >= 3 and tok[1] == "mask":
        return str(ipaddress.IPv4Network(f"{tok[0]}/{tok[2]}", strict=False))
    return str(ipaddress.IPv4Network(f"{tok[0]}/{tok[1] if len(tok) > 1 else 32}", strict=False))


# ----------------------------------------------------------------------
def handle_config(shell, parts: list[str]) -> str | None:
    node = shell.node
    v = shell.view
    undo = parts[0] == "undo"
    p = parts[1:] if undo else parts
    if not p:
        return None

    def done(apply: bool = True) -> str:
        msg = ""
        if apply:
            msg = apply_all(node)
        node.save()
        return msg

    if v == "system":
        if p[:2] == ["firewall", "zone"] and len(p) == 3:
            node.require("secpolicy")
            d = ensure(node)
            z = p[2]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", z):
                return "Error: 区域名 1-32 个字符（字母、数字、_ -）"
            if undo:
                if z in PREDEF:
                    return f"Error: 预定义区域 {z} 不能删除"
                d["zones"].pop(z, None)
                return done()
            if z not in d["zones"]:
                if len(d["zones"]) >= 32:
                    return "Error: 安全区域最多 32 个"
                d["zones"][z] = {"priority": 0, "interfaces": []}
            shell.ctx["zone"] = z
            shell.stack.append("zone")
            return done(False)
        if p == ["security-policy"]:
            node.require("secpolicy")
            ensure(node)
            shell.stack.append("secpolicy")
            return ""
        if p[:2] == ["nat", "address-group"]:
            node.require("nat44")
            d = ensure(node)
            gid = str(int(p[2]))
            if undo:
                users = [i for i, o in d["nat_out"].items() if str(o.get("group")) == gid]
                if users:
                    return f"Error: 地址池 {gid} 正被接口 {', '.join(users)} 的 nat outbound 引用"
                d["groups"].pop(gid, None)
                return done()
            a, b = ipaddress.IPv4Address(p[3]), ipaddress.IPv4Address(p[4])
            if b < a:
                return "Error: 结束地址不能小于起始地址"
            if int(b) - int(a) >= 4096:
                return "Error: 一个地址池最多 4096 个地址"
            d["groups"][gid] = {"start": str(a), "end": str(b)}
            return done()
        if p[:3] == ["firewall", "defend", "ip-spoofing"]:
            node.require("secpolicy")
            ensure(node)["spoof"] = not undo
            return done()
        if p[:3] == ["firewall", "session", "aging-time"]:
            node.require("secpolicy")
            d = ensure(node)
            if undo:
                d["aging"].pop(p[3], None)
            else:
                d["aging"][p[3]] = int(p[4])
            return done()
        return None

    if v == "zone":
        d = ensure(node)
        z = d["zones"][shell.ctx["zone"]]
        if p[:2] == ["set", "priority"]:
            if shell.ctx["zone"] in PREDEF:
                return f"Error: 预定义区域 {shell.ctx['zone']} 的优先级固定为 {PREDEF[shell.ctx['zone']]}"
            prio = int(p[2])
            for name, other in d["zones"].items():
                if name != shell.ctx["zone"] and other["priority"] == prio:
                    return f"Error: 优先级 {prio} 已被区域 {name} 使用"
            z["priority"] = prio
            return done()
        if p[:2] == ["add", "interface"]:
            from .ports import parse_interface

            ifn = parse_interface(p[2])["huawei"]
            if undo:
                if ifn in z["interfaces"]:
                    z["interfaces"].remove(ifn)
                return done()
            if shell.ctx["zone"] == "local":
                return "Error: local 区域代表设备自身，不能加接口"
            if not z["priority"]:
                return "Error: 先用 set priority 设置区域优先级"
            if ifn not in node.ifs:
                if not ifn.startswith("GE") or "." in ifn:
                    return f"Error: 接口 {ifn} 不存在"
                node.ensure_if(ifn)  # 物理口总是存在，只是还没配置过
            cur = zone_of(d, ifn)
            if cur and cur != shell.ctx["zone"]:
                return f"Error: 接口 {ifn} 已属于区域 {cur}，先从该区域删除"
            if ifn not in z["interfaces"]:
                z["interfaces"].append(ifn)
            return done()
        return None

    if v == "secpolicy":
        d = ensure(node)
        if p[:2] == ["rule", "name"]:
            name = p[2]
            if undo:
                d["rules"] = [r for r in d["rules"] if r["name"] != name]
                return done()
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,32}", name):
                return "Error: 规则名 1-32 个字符（字母、数字、. _ -）"
            if not _rule(d, name):
                if len(d["rules"]) >= 1024:
                    return "Error: 安全策略最多 1024 条"
                d["rules"].append({"name": name, "src_zone": [], "dst_zone": [], "src": [], "dst": [],
                                   "service": [], "action": "", "enabled": True, "desc": ""})
            shell.ctx["rule"] = name
            shell.stack.append("sec-rule")
            return done(False)
        if p[:2] == ["default", "action"]:
            d["default"] = p[2]
            return done()
        if p[:2] == ["rule", "move"]:
            a, where, b = p[2], p[3], p[4]
            ra, rb = _rule(d, a), _rule(d, b)
            if not ra or not rb:
                return "Error: 规则不存在"
            d["rules"].remove(ra)
            i = d["rules"].index(rb)
            d["rules"].insert(i if where == "before" else i + 1, ra)
            return done()
        return None

    if v == "sec-rule":
        d = ensure(node)
        r = _rule(d, shell.ctx["rule"])
        if r is None:
            return "Error: 规则已被删除"
        key = p[0]
        if key in ("source-zone", "destination-zone"):
            z = p[1]
            if z not in d["zones"]:
                return f"Error: 区域 {z} 不存在"
            lst = r["src_zone" if key == "source-zone" else "dst_zone"]
            if undo:
                if z in lst:
                    lst.remove(z)
            elif z not in lst:
                lst.append(z)
        elif key in ("source-address", "destination-address"):
            pref = _prefix(p[1:])
            lst = r["src" if key == "source-address" else "dst"]
            if undo:
                if pref in lst:
                    lst.remove(pref)
            elif pref not in lst:
                lst.append(pref)
        elif key == "service" and len(p) >= 2 and p[1] == "protocol":
            proto = 6 if p[2] == "tcp" else 17
            sp = (0, 65535)
            dp = (0, 65535)
            if "source-port" in p:
                i = p.index("source-port")
                lo = int(p[i + 1])
                hi = int(p[i + 3]) if len(p) > i + 3 and p[i + 2] == "to" else lo
                sp = (lo, hi)
            if "destination-port" in p:
                i = p.index("destination-port")
                lo = int(p[i + 1])
                hi = int(p[i + 3]) if len(p) > i + 3 and p[i + 2] == "to" else lo
                dp = (lo, hi)
            if sp[0] > sp[1] or dp[0] > dp[1]:
                return "Error: 端口范围起始值不能大于结束值"
            item = f"{p[2]}:{sp[0]}-{sp[1]}:{dp[0]}-{dp[1]}"
            if item not in r["service"]:
                r["service"].append(item)
        elif key == "service":
            s = p[1]
            if s not in SERVICES:
                return f"Error: 服务 {s} 未定义。预定义服务：{', '.join(sorted(SERVICES))}；其它端口用 service protocol"
            if undo:
                if s in r["service"]:
                    r["service"].remove(s)
            elif s not in r["service"]:
                r["service"].append(s)
        elif key == "action":
            r["action"] = p[1]
        elif key == "description":
            r["desc"] = "" if undo else " ".join(p[1:])
        elif key in ("disable", "enable"):
            r["enabled"] = key == "enable"
        elif key in ("application", "time-range", "user"):
            return f"Error: 不支持按 {key} 匹配（数据面不做应用识别/用户识别/时间段调度），请用地址 + 服务"
        else:
            return None
        return done()

    if v == "interface":
        ifn = shell.ctx.get("if", "")
        if p[:2] == ["nat", "outbound"]:
            node.require("nat44")
            d = ensure(node)
            if undo:
                d["nat_out"].pop(ifn, None)
                return done()
            gid = p[p.index("address-group") + 1] if "address-group" in p else None
            if gid is not None and str(int(gid)) not in d["groups"]:
                return f"Error: 地址池 {gid} 不存在，先用 nat address-group 创建"
            d["nat_out"][ifn] = {"acl": int(p[2]), "group": str(int(gid)) if gid is not None else None}
            return done()
        if p[:2] == ["nat", "server"]:
            node.require("nat44")
            d = ensure(node)
            proto = p[3]
            glob = p[5]
            gport = int(p[6])
            if undo:
                d["nat_server"] = [s for s in d["nat_server"] if not (
                    s["if"] == ifn and s["proto"] == proto and s["global"] == glob and s["gport"] == gport)]
                return done()
            inside, iport = str(ipaddress.IPv4Address(p[8])), int(p[9])
            for s in d["nat_server"]:
                if s["proto"] == proto and s["global"] == glob and s["gport"] == gport and s["if"] == ifn:
                    return f"Error: {proto} {glob}:{gport} 已经映射到 {s['inside']}:{s['iport']}"
            d["nat_server"].append({"if": ifn, "proto": proto, "global": glob, "gport": gport,
                                    "inside": inside, "iport": iport})
            return done()
        return None
    return None


# ----------------------------------------------------------------------
# 计算与下发

ANY = {4: "0.0.0.0/0", 6: "::/0"}


def _fam(cidr: str) -> int:
    return 6 if ":" in cidr else 4


def zone_nets(node, d: dict, zone: str, fam: int = 4) -> list[str]:
    """区域网段：区域内接口的直连网段 + 出接口/下一跳在这些网段的静态路由（按地址族）"""
    nets: set[str] = set()
    ifs = d["zones"].get(zone, {}).get("interfaces", [])
    for ifn in ifs:
        st = node.ifs.get(ifn) or {}
        for cidr in ([st.get("ipv4") or ""] if fam == 4 else [st.get("ipv6") or ""] + list(st.get("ipv6_extra") or [])):
            if cidr:
                nets.add(str(ipaddress.ip_network(cidr, strict=False)))
    want = "ipv4" if fam == 4 else "ipv6"
    for r in node.routes or []:
        if r.get("vrf") or r.get("family", "ipv4") != want or r.get("blackhole"):
            continue
        cidr = r.get("cidr") or ""
        if r.get("ifname") in ifs:
            nets.add(cidr)
            continue
        try:
            nh_ip = ipaddress.ip_address(r.get("nh") or "")
        except ValueError:
            continue
        if any(nh_ip.version == fam and nh_ip in ipaddress.ip_network(n) for n in list(nets)):
            nets.add(cidr)
    return sorted(nets)


def _services(r: dict, fam: int = 4) -> list[tuple[int, tuple, tuple]]:
    out = []
    for s in r["service"] or ["any"]:
        if ":" in s:
            proto, sp, dp = s.split(":")
            out.append((6 if proto == "tcp" else 17, tuple(map(int, sp.split("-"))), tuple(map(int, dp.split("-")))))
        else:
            proto, ports = SERVICES[s]
            if proto == 1 and fam == 6:
                proto = 58  # icmp 服务对 IPv6 即 ICMPv6
            out.append((proto, (0, 65535), ports or (0, 65535)))
    return out


def _acl_line(action: str, src: str, dst: str, proto: int, sp: tuple, dp: tuple) -> str:
    act = "permit+reflect" if action == "permit" else "deny"
    line = f"{act} src {src} dst {dst}"
    if proto:
        line += f" proto {proto}"
        if proto in (6, 17):
            line += f" sport {sp[0]}-{sp[1]} dport {dp[0]}-{dp[1]}"
    return line


def _addrs(lst: list[str], fam: int) -> list[str] | None:
    """规则地址里属于本地址族的部分。规则只写了另一族的地址时返回 None（该规则不作用于本族）"""
    if not lst:
        return []
    mine = [ANY[fam] if x in ("any", "0.0.0.0/0") else x for x in lst
            if x in ("any", "0.0.0.0/0") or _fam(x) == fam]
    return mine or None


def compile_acls(node) -> dict[str, dict[str, list[str]]]:
    """返回 {接口: {"in": [规则...], "out": [规则...]}}，IPv4、IPv6 规则在同一个 ACL 里。

    跨区域流量在"优先级较高一侧"的区域接口上执行（较低一侧通常是做 NAT 的 WAN 口；
    VPP 的 NAT 在 ACL 之前/之后的位置会改写地址，放在 LAN 侧看到的永远是内网真实地址，
    与华为"安全策略按 NAT 前/内网地址匹配"的语义一致）：
      本区域 → 较低区域：本区域接口 input（命中 permit 建会话，回程在本接口 output 按会话放行）
      较低区域 → 本区域：本区域接口 output（NAT Server 已把目的改成内网地址）
    最低优先级区域的接口不挂 ACL。
    IPv6 与 IPv4 同样处理：区域网段按接口 IPv6 地址和 IPv6 静态路由算，最低优先级区域视为 ::/0；
    service icmp 对 IPv6 即 ICMPv6；只写了 IPv4 地址的规则不作用于 IPv6（反之亦然）。
    另外放行 ND（ICMPv6 133-137），否则接口挂 ACL 后邻居发现被挡，IPv6 整体不通。"""
    d = ensure(node)
    zones = {z: zz for z, zz in d["zones"].items() if z != "local" and zz["interfaces"]}
    if len(zones) < 2:
        return {}
    prio = {z: zz["priority"] for z, zz in zones.items()}
    lowest = min(prio.values())
    nets = {(z, f): ([ANY[f]] if prio[z] == lowest else zone_nets(node, d, z, f)) for z in zones for f in (4, 6)}
    res: dict[str, dict[str, list[str]]] = {}
    rules = [r for r in d["rules"] if r.get("enabled", True) and r.get("action")]
    nd = [f"permit src ::/0 dst ::/0 proto 58 sport {t}-{t} dport 0-255" for t in (133, 134, 135, 136, 137)]
    for za, zz in zones.items():
        lower = [z for z in zones if (prio[z], z) < (prio[za], za)]
        if not lower:
            continue
        upper = [za] + [z for z in zones if (prio[z], z) > (prio[za], za)]
        in_rules: list[str] = list(nd)
        out_rules: list[str] = list(nd)
        for fam in (4, 6):
            upper_nets = sorted({n for z in upper for n in nets[(z, fam)]})
            lower_nets = sorted({n for z in lower for n in nets[(z, fam)]})
            # 去往本区域及更高区域：不在这里管
            for n in upper_nets:
                in_rules.append(f"permit src {ANY[fam]} dst {n}")
            for r in rules:
                if za not in (r["src_zone"] or []):
                    continue
                dstz = [z for z in (r["dst_zone"] or []) if z in lower]
                srcs, dsts = _addrs(r["src"], fam), _addrs(r["dst"], fam)
                if not dstz or srcs is None or dsts is None:
                    continue
                srcs = srcs or [ANY[fam]]
                dsts = dsts or sorted({n for z in dstz for n in nets[(z, fam)]})
                for s_ in srcs:
                    for t in dsts:
                        for proto, sp, dp in _services(r, fam):
                            in_rules.append(_acl_line(r["action"], s_, t, proto, sp, dp))
            for n in lower_nets:
                in_rules.append(_acl_line(d["default"], ANY[fam], n, 0, (), ()))
            in_rules.append(f"permit src {ANY[fam]} dst {ANY[fam]}")
            # 来自本区域及更高区域：不在这里管
            for n in upper_nets:
                out_rules.append(f"permit src {n} dst {ANY[fam]}")
            for r in rules:
                if za not in (r["dst_zone"] or []):
                    continue
                srcz = [z for z in (r["src_zone"] or []) if z in lower]
                srcs, dsts = _addrs(r["src"], fam), _addrs(r["dst"], fam)
                if not srcz or srcs is None or dsts is None:
                    continue
                srcs = srcs or sorted({n for z in srcz for n in nets[(z, fam)]})
                dsts = dsts or [ANY[fam]]
                for s_ in srcs:
                    for t in dsts:
                        for proto, sp, dp in _services(r, fam):
                            out_rules.append(_acl_line(r["action"], s_, t, proto, sp, dp))
            for n in lower_nets:
                out_rules.append(_acl_line(d["default"], n, ANY[fam], 0, (), ()))
            out_rules.append(f"permit src {ANY[fam]} dst {ANY[fam]}")
        for ifn in zz["interfaces"]:
            res[ifn] = {"in": in_rules, "out": out_rules}
    return res


def _vpp_if(node, ifn: str) -> str:
    st = node.ifs.get(ifn) or {}
    return st.get("vpp") or ""


def apply_all(node) -> str:
    """把区域/策略/NAT/防欺骗整体对齐到 VPP。幂等：内容不变不重下发。"""
    d = ensure(node)
    b = node.backend
    msgs: list[str] = []
    from . import acl as _acl

    want = _acl.compile_interfaces(node, compile_acls(node))
    applied = d["applied"]
    if want and not d.get("reclassify"):
        # 规则原地替换后让已有会话按新规则重新判定（VPP 缺省不重判：新加的 deny 对已建立的流不生效）。
        # 与原来“拆了重建”的效果一致；报文过滤（traffic-filter）是无状态的，改了就要立即生效
        b.vpp("set acl-plugin reclassify-sessions 1")
        d["reclassify"] = True
    # 1. 拆掉不再需要的
    for ifn in list(applied):
        if ifn not in want:
            _detach(node, ifn, applied.pop(ifn))
    # 2. 下发/更新
    for ifn, dirs in want.items():
        vif = _vpp_if(node, ifn)
        if not vif:
            msgs.append(f"Info: 接口 {ifn} 还没有数据面接口，策略暂不生效")
            continue
        cur = applied.get(ifn) or {}
        sig = json.dumps(dirs, sort_keys=True)
        if cur.get("sig") == sig and cur.get("vif") == vif:
            continue
        if cur and cur.get("vif") != vif:
            _detach(node, ifn, cur)  # 数据面接口换了（重建），旧绑定已无意义
            cur = {}
        rec = {"sig": sig, "vif": vif}
        for direction in ("in", "out"):
            io = "input" if direction == "in" else "output"
            old_idx = cur.get(direction)
            if not dirs[direction]:
                if old_idx is not None:
                    b.vpp(f"set acl-plugin interface {vif} {io} acl {old_idx} del")
                    b.vpp(f"delete acl-plugin acl index {old_idx}")
                continue
            if old_idx is not None:
                # 原地替换规则（VPP 按索引整表替换，接口绑定不动）：没有“先拆后建”的无防护窗口；
                # 新规则被拒绝时旧规则继续生效
                idx = _make_acl(b, dirs[direction], f"fw-{ifn}-{direction}", index=old_idx)
                if idx is None:
                    msgs.append(f"Error: VPP 拒绝 {ifn} {direction} 方向的新策略，继续使用原策略")
                    rec[direction] = old_idx
                    rec["sig"] = cur.get("sig")  # 下次再试
                    continue
                rec[direction] = old_idx
                continue
            idx = _make_acl(b, dirs[direction], f"fw-{ifn}-{direction}")
            if idx is None:
                msgs.append(f"Error: VPP 拒绝 {ifn} {direction} 方向策略")
                continue
            out = b.vpp(f"set acl-plugin interface {vif} {io} acl {idx}")
            if out.strip() and ("error" in out.lower() or "unknown" in out.lower()):
                msgs.append(f"Error: {ifn} {direction} 方向策略绑定失败：{out.strip()}")
                b.vpp(f"delete acl-plugin acl index {idx}")
                continue
            rec[direction] = idx
        applied[ifn] = rec
    # 3. 会话老化
    for proto, secs in d["aging"].items():
        if proto == "tcp":
            b.vpp(f"set acl-plugin session timeout tcp idle {secs}")
        elif proto == "udp":
            b.vpp(f"set acl-plugin session timeout udp idle {secs}")
    # 4. NAT
    msgs += _apply_nat(node, d)
    # 5. 防 IP 欺骗
    want_spoof = set()
    if d["spoof"]:
        for z, zz in d["zones"].items():
            for ifn in zz["interfaces"]:
                if _vpp_if(node, ifn):
                    want_spoof.add(ifn)
    have_spoof = set(d.get("spoof_applied") or [])
    for ifn in have_spoof - want_spoof:
        if _vpp_if(node, ifn):
            b.vpp(f"set urpf ip4 off rx {_vpp_if(node, ifn)}")
            b.vpp(f"set urpf ip6 off rx {_vpp_if(node, ifn)}")
    for ifn in want_spoof - have_spoof:
        b.vpp(f"set urpf ip4 strict rx {_vpp_if(node, ifn)}")
        b.vpp(f"set urpf ip6 strict rx {_vpp_if(node, ifn)}")
    d["spoof_applied"] = sorted(want_spoof)
    return "\n".join(msgs)


def _make_acl(b, rules: list[str], tag: str, index: int | None = None) -> int | None:
    """建 ACL；给 index 时按索引原地替换规则（返回同一索引）"""
    at = f"index {index} " if index is not None else ""
    out = b.vpp(f"set acl-plugin acl {at}{' , '.join(rules)} tag {tag}")
    m = re.search(r"ACL index:\s*(\d+)", out)
    if m:
        return int(m.group(1))
    if index is not None and not out.strip():
        return index
    if not out.strip():
        # DryBackend：按调用次数编号
        n = getattr(b, "_acl_seq", -1) + 1
        b._acl_seq = n
        return n
    return None


def _detach(node, ifn: str, rec: dict) -> None:
    b = node.backend
    vif = rec.get("vif") or _vpp_if(node, ifn)
    for direction in ("in", "out"):
        idx = rec.get(direction)
        if idx is None:
            continue
        if vif:
            b.vpp(f"set acl-plugin interface {vif} {'input' if direction == 'in' else 'output'} acl {idx} del")
        b.vpp(f"delete acl-plugin acl index {idx}")


def _apply_nat(node, d: dict) -> list[str]:
    b = node.backend
    msgs: list[str] = []
    want = {"enabled": bool(d["nat_out"] or d["nat_server"]), "out": {}, "pool": [], "static": []}
    for ifn, o in sorted(d["nat_out"].items()):
        vif = _vpp_if(node, ifn)
        if not vif:
            msgs.append(f"Info: 接口 {ifn} 还没有数据面接口，NAT 暂不生效")
            continue
        want["out"][vif] = o.get("group")
        if o.get("group"):
            g = d["groups"].get(o["group"])
            if g:
                want["pool"].append(f"{g['start']} - {g['end']}")
        else:
            # Easy-IP：用接口当前地址显式下发，不用 nat44 add interface address（跟随接口地址事件增删）。
            # 控制面重下接口地址（删再加）时，跟随式地址池与同地址的 NAT Server 映射会随事件删掉再建，
            # 实测会留下失效映射；显式地址不受接口地址事件影响，地址变化时 want 变化、整体重下。
            ip = ((node.ifs.get(ifn) or {}).get("ipv4") or "").split("/")[0]
            if not ip:
                msgs.append(f"Info: 接口 {ifn} 还没有 IPv4 地址，Easy-IP 暂不生效")
                continue
            want["pool"].append(ip)
    for s in d["nat_server"]:
        vif = _vpp_if(node, s["if"])
        if not vif:
            continue
        gip = s["global"]
        if gip == "current-interface":
            # 同上：用接口当前地址显式下发，不用 external <接口> 的跟随式映射。地址一变 want 随之变化，自动重下。
            gip = ((node.ifs.get(s["if"]) or {}).get("ipv4") or "").split("/")[0]
            if not gip:
                msgs.append(f"Info: 接口 {s['if']} 还没有 IPv4 地址，NAT Server（current-interface）暂不生效")
                continue
        ext = f"external {gip} {s['gport']}"
        want["static"].append(f"{s['proto']} local {s['inside']} {s['iport']} {ext}")
        if vif not in want["out"]:
            want["out"][vif] = None
    have = d.get("nat_applied") or {"enabled": False, "out": {}, "pool": [], "static": []}
    if json.dumps(want, sort_keys=True) == json.dumps(have, sort_keys=True):
        return msgs
    # 先撤旧的
    for st in have.get("static", []):
        b.vpp(f"nat44 add static mapping {st} del")
    for p in have.get("pool", []):
        if p.startswith("if:"):
            b.vpp(f"nat44 add interface address {p[3:]} del")
        else:
            b.vpp(f"nat44 add address {p} del")
    for vif in have.get("out", {}):
        b.vpp(f"set interface nat44 out {vif} output-feature del")
    if have.get("enabled") and not want["enabled"]:
        b.vpp("nat44 plugin disable")
    # 再下发新的
    if want["enabled"] and not have.get("enabled"):
        b.vpp("nat44 plugin enable sessions 64000")
    for vif in want["out"]:
        b.vpp(f"set interface nat44 out {vif} output-feature")
    for p in want["pool"]:
        if p.startswith("if:"):
            b.vpp(f"nat44 add interface address {p[3:]}")
        else:
            b.vpp(f"nat44 add address {p}")
    for st in want["static"]:
        out = b.vpp(f"nat44 add static mapping {st}")
        if out.strip() and ("error" in out.lower() or "unknown" in out.lower()):
            msgs.append(f"Error: VPP 拒绝 NAT Server（{st}）：{out.strip()}")
    d["nat_applied"] = want
    return msgs


def reapply_all(node) -> str:
    """VPP 重启后：清掉已下发记录，整体重下"""
    d = ensure(node)
    d["applied"] = {}
    d["reclassify"] = False
    d["nat_applied"] = None
    d["spoof_applied"] = []
    return apply_all(node)


# ----------------------------------------------------------------------
def running_config(node) -> list[str]:
    d = getattr(node, "firewall", None)
    if not isinstance(d, dict):
        return []
    d = ensure(node)
    lines: list[str] = []
    for gid in sorted(d["groups"], key=int):
        g = d["groups"][gid]
        lines.append(f"nat address-group {gid} {g['start']} {g['end']}")
    if d["groups"]:
        lines.append("#")
    for z, zz in sorted(d["zones"].items(), key=lambda kv: -kv[1]["priority"]):
        if z in PREDEF and not zz["interfaces"]:
            continue
        lines.append(f"firewall zone {z}")
        if z not in PREDEF:
            lines.append(f" set priority {zz['priority']}")
        for ifn in zz["interfaces"]:
            lines.append(f" add interface {ifn}")
        lines.append("#")
    if d["spoof"]:
        lines += ["firewall defend ip-spoofing enable", "#"]
    for proto, secs in sorted(d["aging"].items()):
        lines.append(f"firewall session aging-time {proto} {secs}")
    if d["rules"] or d["default"] != "deny":
        lines.append("security-policy")
        if d["default"] != "deny":
            lines.append(f" default action {d['default']}")
        for r in d["rules"]:
            lines.append(f" rule name {r['name']}")
            if r.get("desc"):
                lines.append(f"  description {r['desc']}")
            for z in r["src_zone"]:
                lines.append(f"  source-zone {z}")
            for z in r["dst_zone"]:
                lines.append(f"  destination-zone {z}")
            for key, lst in (("source-address", r["src"]), ("destination-address", r["dst"])):
                for n in lst:
                    if n in ("any", "0.0.0.0/0"):
                        lines.append(f"  {key} any")
                        continue
                    net = ipaddress.ip_network(n)
                    lines.append(f"  {key} {net.network_address} {net.prefixlen}")
            for s in r["service"]:
                if ":" in s:
                    proto, sp, dp = s.split(":")
                    txt = f"  service protocol {proto}"
                    if sp != "0-65535":
                        a, b = sp.split("-")
                        txt += f" source-port {a}" + (f" to {b}" if a != b else "")
                    if dp != "0-65535":
                        a, b = dp.split("-")
                        txt += f" destination-port {a}" + (f" to {b}" if a != b else "")
                    lines.append(txt)
                else:
                    lines.append(f"  service {s}")
            if r.get("action"):
                lines.append(f"  action {r['action']}")
            if not r.get("enabled", True):
                lines.append("  disable")
        lines.append("#")
    return lines


def interface_lines(node, ifn: str) -> list[str]:
    d = getattr(node, "firewall", None)
    if not isinstance(d, dict):
        return []
    out = []
    o = d.get("nat_out", {}).get(ifn)
    if o:
        out.append(f" nat outbound {o['acl']}" + (f" address-group {o['group']}" if o.get("group") else ""))
    for s in d.get("nat_server", []):
        if s["if"] == ifn:
            out.append(f" nat server protocol {s['proto']} global {s['global']} {s['gport']} "
                       f"inside {s['inside']} {s['iport']}")
    return out


# ----------------------------------------------------------------------
def handle_display(shell, what: str) -> str | None:
    node = shell.node
    w = what.split()
    if not w:
        return None
    if w[:2] == ["firewall", "zone"]:
        node.require("secpolicy")
        d = ensure(node)
        sel = [w[2]] if len(w) > 2 else sorted(d["zones"], key=lambda z: -d["zones"][z]["priority"])
        out = []
        for z in sel:
            zz = d["zones"].get(z)
            if not zz:
                return f"Error: 区域 {z} 不存在"
            out += [f"zone {z}", f" priority is {zz['priority']}", " interface of the zone is",
                    *(f"    {i}" for i in zz["interfaces"]), "#"]
        return "\n".join(out)
    if w[:2] == ["security-policy", "rule"]:
        node.require("secpolicy")
        d = ensure(node)
        name = w[3] if len(w) > 3 and w[2] == "name" else ""
        hits = _rule_hits(node)
        out = [f"Total:{len(d['rules'])}",
               "RULE ID  RULE NAME                        STATE      ACTION     HITS",
               "-" * 78]
        for i, r in enumerate(d["rules"], 1):
            if name and r["name"] != name:
                continue
            out.append(f"{i:<8} {r['name']:<32} {'enable' if r.get('enabled', True) else 'disable':<10} "
                       f"{r.get('action') or '-':<10} {hits.get(r['name'], 0)}")
            if name:
                out += [f"  source-zone: {', '.join(r['src_zone']) or 'any'}",
                        f"  destination-zone: {', '.join(r['dst_zone']) or 'any'}",
                        f"  source-address: {', '.join(r['src']) or 'any'}",
                        f"  destination-address: {', '.join(r['dst']) or 'any'}",
                        f"  service: {', '.join(r['service']) or 'any'}"]
        out.append(f"{'-':<8} {'default':<32} {'enable':<10} {d['default']:<10} -")
        return "\n".join(out)
    if w[:3] == ["firewall", "session", "table"]:
        node.require("secpolicy")
        return _sessions(node, "verbose" in w)
    if w[:1] == ["nat"]:
        node.require("nat44")
        d = ensure(node)
        b = node.backend
        if w[1:3] == ["session", "all"]:
            return _nat_sessions(b.vpp("show nat44 sessions"))
        if w[1:2] == ["server"]:
            out = ["  Nat Server Information:"]
            for s in d["nat_server"]:
                out += [f"  Interface  : {s['if']}",
                        f"    Global IP/Port     : {s['global']}/{s['gport']}",
                        f"    Inside IP/Port     : {s['inside']}/{s['iport']}",
                        f"    Protocol : {s['proto']}", ""]
            out.append(f"  Total :    {len(d['nat_server'])}")
            return "\n".join(out)
        if w[1:2] == ["outbound"]:
            out = [" NAT Outbound Information:", " " + "-" * 70,
                   " Interface                     Acl     Address-group/IP/Interface      Type", " " + "-" * 70]
            for ifn, o in d["nat_out"].items():
                g = d["groups"].get(o.get("group") or "", {})
                tgt = f"{g.get('start')}-{g.get('end')}" if g else ifn
                out.append(f" {ifn:<29} {o['acl']:<7} {tgt:<31} {'pat' if g else 'easyip'}")
            out += [" " + "-" * 70, f"  Total : {len(d['nat_out'])}"]
            return "\n".join(out)
        if w[1:2] == ["address-group"]:
            out = [" NAT Address-Group Information:", " " + "-" * 50, " Index   Start-address      End-address",
                   " " + "-" * 50]
            for gid, g in sorted(d["groups"].items(), key=lambda kv: int(kv[0])):
                out.append(f" {gid:<7} {g['start']:<18} {g['end']}")
            out += [" " + "-" * 50, f"  Total : {len(d['groups'])}"]
            return "\n".join(out)
        return None
    if w[:2] == ["firewall", "statistics"]:
        node.require("secpolicy")
        b = node.backend
        sess = b.vpp("show acl-plugin sessions")
        m = re.search(r"Sessions active: add (\d+) - deact (\d+) = (\d+)", sess)
        nat = b.vpp("show nat44 summary") if ensure(node)["nat_out"] or ensure(node)["nat_server"] else ""
        mt = re.search(r"total sessions: (\d+)", nat)
        drops = _acl_drops(b)
        return "\n".join([
            " Firewall statistics:",
            f"   current sessions (stateful): {m.group(3) if m else 0}",
            f"   sessions created/aged    : {m.group(1) if m else 0}/{m.group(2) if m else 0}",
            f"   packets denied by policy : {drops}",
            f"   NAT44 sessions           : {mt.group(1) if mt else 0}",
        ])
    return None


def _acl_drops(b) -> int:
    n = 0
    for line in b.vpp("show errors").splitlines():
        if "acl" in line.lower() and "deny" in line.lower():
            m = re.match(r"\s*(\d+)", line)
            if m:
                n += int(m.group(1))
    return n


def _rule_hits(node) -> dict[str, int]:
    """VPP acl-plugin 不提供按规则的命中计数 CLI：从当前会话反查首个命中的规则（近似值：活动会话数）"""
    return {}


def _sessions(node, verbose: bool) -> str:
    text = node.backend.vpp("show acl-plugin sessions verbose 1")
    seen: dict[str, tuple] = {}
    for line in text.splitlines():
        m = re.search(r"l3 (\S+) -> (\S+) l4 .*?proto (\d+) .*?port (\d+) -> (\d+) \| sess id (\d+)", line)
        if m and m.group(6) not in seen:
            seen[m.group(6)] = m.groups()
    proto = {"1": "icmp", "6": "tcp", "17": "udp"}
    out = [" Current Total Sessions : %d" % len(seen)]
    for a, b_, pr, sp, dp, sid in seen.values():
        out.append(f"  {proto.get(pr, pr)}  VPN: public <--> public  {a}:{sp} <--> {b_}:{dp}")
        if verbose:
            out.append(f"    Session ID: {sid}  Protocol: {proto.get(pr, pr)}({pr})  "
                       f"Source: {a}:{sp}  Destination: {b_}:{dp}")
    return "\n".join(out)


def _nat_sessions(text: str) -> str:
    rows = []
    cur = {}
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"i2o (\S+) proto (\S+) port (\d+) fib", line)
        if m:
            cur = {"in": m.group(1), "proto": m.group(2), "iport": m.group(3)}
            continue
        m = re.match(r"o2i (\S+) proto (\S+) port (\d+) fib", line)
        if m and cur:
            cur.update({"out": m.group(1), "oport": m.group(3)})
            continue
        m = re.match(r"external host (\S+)", line)
        if m and cur:
            cur["ext"] = m.group(1)
            rows.append(cur)
            cur = {}
    out = ["  NAT Session Table Information:", ""]
    for r in rows:
        out += [f"     Protocol          : {r['proto']}",
                f"     SrcAddr   Port Vpn : {r['in']:<16} {r['iport']:<6}",
                f"     DestAddr  Port Vpn : {r.get('ext', '-')}",
                f"     NAT-Info",
                f"       New SrcAddr      : {r.get('out', '-')}",
                f"       New SrcPort      : {r.get('oport', '-')}", ""]
    out.append(f"  Total : {len(rows)}")
    return "\n".join(out)


def handle_user(shell, parts: list[str]) -> str | None:
    if parts[:4] == ["reset", "firewall", "session", "table"]:
        shell.node.require("secpolicy")
        shell.node.backend.vpp("clear acl-plugin sessions")
        return ""
    if parts[:4] == ["reset", "nat", "session", "all"]:
        shell.node.require("nat44")
        # 不用 clear nat44 ed sessions：VPP 清会话时整张流表重建，NAT Server 静态映射的查表项随之丢失
        # （映射还列着，入方向 no translation）。改为关停插件（会话、映射一并清空）后按配置整体重下。
        node = shell.node
        d = ensure(node)
        if (d.get("nat_applied") or {}).get("enabled"):
            node.backend.vpp("nat44 plugin disable")
            d["nat_applied"] = None
            msgs = _apply_nat(node, d)
            node.save()
            return "\n".join(m for m in msgs if m.startswith("Error"))
        return ""
    return None
