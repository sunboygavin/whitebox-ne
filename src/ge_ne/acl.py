"""ACL（IPv4 / IPv6）与接口报文过滤（traffic-filter），华为写法：

    acl number 3000                              基本 ACL 2000-2999（只匹配源地址），高级 ACL 3000-3999
     description 文本
     step 5                                      自动编号步长（缺省 5）
     rule 5 permit tcp source 10.1.0.0 0.0.0.255 destination 10.9.0.0 0.0.255.255 destination-port eq 80
     rule deny ip                                不写编号时按步长自动编号
    acl ipv6 number 3001                         IPv6 ACL，编号空间与 IPv4 独立
     rule 5 deny icmpv6 source 2001:db8:1::/64 destination any
     rule 10 permit tcp source 2001:db8:1:: 64 destination-port range 1000 2000
    interface GE0/0/1
     traffic-filter inbound acl 3000             同一方向可同时挂一个 IPv4 ACL 和一个 IPv6 ACL
     traffic-filter outbound acl ipv6 3001

语义（与华为 AR 一致）：
- 规则按编号从小到大匹配，命中即按 permit / deny 处理；
- 报文过滤里没有命中任何规则的报文放行；IPv4 ACL 只管 IPv4 报文，IPv6 ACL 只管 IPv6 报文；
- 接口同时在安全区域里时，报文要先过 traffic-filter、再过安全策略，两者都放行才转发。

落地：VPP acl-plugin，每个接口每个方向一个 ACL（traffic-filter 与安全策略编译进同一个 ACL：
traffic-filter 的 permit 规则与安全策略规则取交集，deny 规则直接丢弃），线速路径，不经控制面。
"""

from __future__ import annotations

import ipaddress
import re

PROTO = {"ip": 0, "ipv6": 0, "icmp": 1, "igmp": 2, "tcp": 6, "udp": 17, "gre": 47, "esp": 50,
         "ah": 51, "icmpv6": 58, "ospf": 89, "pim": 103, "sctp": 132}
PORT_NAMES = {"ftp": 21, "ssh": 22, "telnet": 23, "smtp": 25, "domain": 53, "dns": 53, "www": 80, "http": 80,
              "pop3": 110, "ntp": 123, "snmp": 161, "bgp": 179, "https": 443, "syslog": 514}

SYSTEM_PATTERNS = [
    "acl [ number ] <2000-3999>",
    "acl ipv6 [ number ] <2000-3999>",
    "undo acl [ number ] <2000-3999>",
    "undo acl ipv6 [ number ] <2000-3999>",
    "undo acl { all | ipv6 all }",
    # 命名 ACL：acl name <名> [ basic | advance | <编号> ]（不写类型为高级 ACL，编号自动分配）
    "acl name <ACL-NAME> [ { basic | advance } ]",
    "acl name <ACL-NAME> <2000-3999>",
    "acl ipv6 name <ACL6-NAME> [ { basic | advance } ]",
    "acl ipv6 name <ACL6-NAME> <2000-3999>",
    "undo acl name <ACL-NAME>",
    "undo acl ipv6 name <ACL6-NAME>",
]
# ICMP 报文类型名（与华为 ACL 的 icmp-type 名一致）：名 -> (类型, 代码)
ICMP_NAMES = {
    "echo": (8, 0), "echo-reply": (0, 0), "fragmentneed-DFset": (3, 4), "host-redirect": (5, 1),
    "host-tos-redirect": (5, 3), "host-unreachable": (3, 1), "information-reply": (16, 0),
    "information-request": (15, 0), "net-redirect": (5, 0), "net-tos-redirect": (5, 2),
    "net-unreachable": (3, 0), "parameter-problem": (12, 0), "port-unreachable": (3, 3),
    "protocol-unreachable": (3, 2), "reassembly-timeout": (11, 1), "source-quench": (4, 0),
    "source-route-failed": (3, 5), "timestamp-reply": (14, 0), "timestamp-request": (13, 0),
    "ttl-exceeded": (11, 0),
}
ICMP6_NAMES = {
    "echo": (128, 0), "echo-reply": (129, 0), "err-Header-field": (4, 0), "frag-time-exceeded": (3, 1),
    "hop-limit-exceeded": (3, 0), "host-admin-prohib": (1, 1), "host-unreachable": (1, 3),
    "neighbor-advertisement": (136, 0), "neighbor-solicitation": (135, 0), "network-unreachable": (1, 0),
    "packet-too-big": (2, 0), "port-unreachable": (1, 4), "redirect": (137, 0),
    "router-advertisement": (134, 0), "router-solicitation": (133, 0), "unknown-ipv6-opt": (4, 2),
    "unknown-next-hdr": (4, 1),
}
PROTO4 = ["ip", "icmp", "igmp", "tcp", "udp", "gre", "esp", "ah", "ospf", "pim", "sctp"]
PROTO6 = ["ipv6", "icmpv6", "tcp", "udp", "gre", "esp", "ah", "ospf", "pim", "sctp"]
PROTO_HELP = {"ip": "所有 IPv4 报文", "ipv6": "所有 IPv6 报文", "icmp": "ICMP（协议号 1）", "igmp": "IGMP（协议号 2）",
              "tcp": "TCP（协议号 6）", "udp": "UDP（协议号 17）", "gre": "GRE（协议号 47）", "esp": "ESP（协议号 50）",
              "ah": "AH（协议号 51）", "icmpv6": "ICMPv6（协议号 58）", "ospf": "OSPF（协议号 89）",
              "pim": "PIM（协议号 103）", "sctp": "SCTP（协议号 132）"}

# 规则体按 ACL 类型分成四棵命令树（基本 / 高级 × IPv4 / IPv6），? 只列这类 ACL 能写的东西：
# 基本 ACL 只有源地址；高级 ACL 先选协议，tcp/udp 才有端口，icmp/icmpv6 才有 icmp-type。
_ADDR4 = "{ <A.B.C.D> [ <ACL-WC> ] | <PREFIX4> | any }"
_ADDR6 = "{ <X:X::X:X> [ <0-128> ] | <PREFIX6> | any }"
_PORTS = "{ eq <PORT> | gt <PORT> | lt <PORT> | range <PORT> <PORT> }"


def _icmp_alt(names: dict) -> str:
    return "{ " + " | ".join(names) + " | <0-255> [ <0-255> ] }"


def _optsets() -> dict:
    out = {}
    for fam, addr, icmp in (("4", _ADDR4, ICMP_NAMES), ("6", _ADDR6, ICMP6_NAMES)):
        src = ("source", addr, "源地址（any 表示任意）")
        dst = ("destination", addr, "目的地址（any 表示任意）")
        frag = ("fragment", None, "只匹配分片报文")
        ports = [("source-port", _PORTS, "源端口"), ("destination-port", _PORTS, "目的端口")]
        it = ("icmp-type", _icmp_alt(icmp), "ICMP 报文类型（名字或 类型 代码）")
        out[f"ACL_B{fam}"] = [src, frag]
        out[f"ACL_A{fam}"] = [dst, frag, src]
        out[f"ACL_A{fam}_PORT"] = [dst, ports[1], frag, src, ports[0]]
        out[f"ACL_A{fam}_ICMP"] = [dst, frag, it, src]
        out[f"ACL_A{fam}_ANY"] = [dst, ports[1], frag, it, src, ports[0]]
    return out


OPTSETS = _optsets()
_COMMON_VIEW = [
    "undo rule <0-4294967294>",
    "description <TEXT>",
    "undo description",
    "step <1-20>",
    "undo step",
]
_HEAD = "rule [ <0-4294967294> ] { permit | deny }"


def _adv(fam: str, protos: list[str], icmp: str) -> list[str]:
    plain = [x for x in protos if x not in ("tcp", "udp", icmp)]
    return [f"{_HEAD} {{ tcp | udp }} @ACL_A{fam}_PORT", f"{_HEAD} {icmp} @ACL_A{fam}_ICMP",
            f"{_HEAD} {{ {' | '.join(plain)} }} @ACL_A{fam}", f"{_HEAD} <0-255> @ACL_A{fam}_ANY"]


RULE_VIEWS = {
    "acl-basic": [f"{_HEAD} @ACL_B4"] + _COMMON_VIEW,
    "acl-adv": _adv("4", PROTO4, "icmp") + _COMMON_VIEW,
    "acl6-basic": [f"{_HEAD} @ACL_B6"] + _COMMON_VIEW,
    "acl6-adv": _adv("6", PROTO6, "icmpv6") + _COMMON_VIEW,
}
# 兜底树（不分类型）：分类树不认的规则交给 parse_rule，给出“基本 ACL 只能匹配源地址”这类具体报错
ACL_VIEW_PATTERNS = ["rule [ <0-4294967294> ] { permit | deny } [ <TEXT> ]"] + _COMMON_VIEW


def tree_view(ctx: dict) -> str:
    """ACL 视图用哪棵命令树（按当前 ACL 的地址族与编号）"""
    fam = ctx.get("acl_fam") or "ipv4"
    try:
        basic = int(ctx.get("acl") or 3000) < 3000
    except ValueError:
        basic = False
    return ("acl6" if fam == "ipv6" else "acl") + ("-basic" if basic else "-adv")


SCOPED_HELP = {(a, k): v for a in ("permit", "deny") for k, v in PROTO_HELP.items()}
SCOPED_HELP.update({("icmp-type", k): f"类型 {t} 代码 {c}" for k, (t, c) in ICMP_NAMES.items()})
SCOPED_HELP.update({("icmp-type", k): f"类型 {t} 代码 {c}" for k, (t, c) in ICMP6_NAMES.items()
                    if k not in ICMP_NAMES})
INTERFACE_PATTERNS = [
    "traffic-filter { inbound | outbound } acl [ ipv6 ] <2000-3999>",
    "traffic-filter { inbound | outbound } acl { name <ACL-NAME> | ipv6 name <ACL6-NAME> }",
    "undo traffic-filter { inbound | outbound } [ ipv6 ]",
    "undo traffic-filter { inbound | outbound } acl [ ipv6 ] <2000-3999>",
    "undo traffic-filter { inbound | outbound } acl { name <ACL-NAME> | ipv6 name <ACL6-NAME> }",
]
DISPLAY_PATTERNS = [
    "display acl { all | <2000-3999> }",
    "display acl ipv6 { all | <2000-3999> }",
    "display acl name <ACL-NAME>",
    "display acl ipv6 name <ACL6-NAME>",
    "display traffic-filter applied-record [ interface <IFNAME> ]",
]
KW_HELP = {
    "traffic-filter": "报文过滤", "inbound": "入方向", "outbound": "出方向", "step": "规则自动编号步长",
    "source-port": "源端口", "destination-port": "目的端口", "eq": "等于", "gt": "大于", "lt": "小于",
    "range": "范围", "icmp-type": "ICMP 类型", "fragment": "分片报文", "applied-record": "应用记录",
    "icmpv6": "ICMPv6", "any": "任意",
}


class AclError(ValueError):
    pass


def _db(node) -> dict:
    d = getattr(node, "acl", None)
    if not isinstance(d, dict):
        d = {}
        node.acl = d
    d.setdefault("ipv4", {})
    d.setdefault("ipv6", {})
    return d


def by_name(node, fam: str, name: str) -> str | None:
    """命名 ACL 的内部编号（命名 ACL 与编号 ACL 同一张表，名字记在条目上）"""
    for num, a in _db(node)[fam].items():
        if a.get("name") == name:
            return num
    return None


def label(node, fam: str, num: str) -> str:
    """配置与显示里引用 ACL 的写法：命名的写 name <名>，编号的写编号"""
    a = get(node, fam, num) or {}
    return f"name {a['name']}" if a.get("name") else str(num)


def _fam(v6: bool) -> str:
    return "ipv6" if v6 else "ipv4"


def get(node, fam: str, num: str) -> dict | None:
    return _db(node)[fam].get(str(num))


# ---------------------------------------------------------------------- 解析
def _wildcard_prefix(addr: str, wc: str) -> str:
    try:
        w = int(ipaddress.IPv4Address(wc))
    except ValueError:
        raise AclError(f"通配符 {wc} 格式错误")
    inv = ~w & 0xFFFFFFFF
    plen = bin(inv).count("1")
    if inv != (0xFFFFFFFF << (32 - plen)) & 0xFFFFFFFF:
        raise AclError(f"通配符 {wc} 不连续，转发面只支持连续通配符（如 0.0.0.255）")
    return str(ipaddress.IPv4Network(f"{addr}/{plen}", strict=False))


def _parse_addr(tok: list[str], i: int, v6: bool) -> tuple[str, int]:
    """返回 (前缀或 'any', 下一个位置)"""
    if i >= len(tok):
        raise AclError("缺少地址")
    a = tok[i]
    if a == "any":
        return "any", i + 1
    if v6:
        if "/" in a:
            try:
                return str(ipaddress.IPv6Network(a, strict=False)), i + 1
            except ValueError:
                raise AclError(f"IPv6 前缀 {a} 格式错误")
        try:
            ipaddress.IPv6Address(a)
        except ValueError:
            raise AclError(f"IPv6 ACL 里的地址 {a} 不是 IPv6 地址")
        if i + 1 < len(tok) and tok[i + 1].isdigit():
            return str(ipaddress.IPv6Network(f"{a}/{tok[i + 1]}", strict=False)), i + 2
        return f"{ipaddress.IPv6Address(a)}/128", i + 1
    if ":" in a:
        raise AclError(f"IPv4 ACL 里不能写 IPv6 地址 {a}，IPv6 用 acl ipv6 number")
    if "/" in a:
        try:
            return str(ipaddress.IPv4Network(a, strict=False)), i + 1
        except ValueError:
            raise AclError(f"前缀 {a} 格式错误")
    try:
        ipaddress.IPv4Address(a)
    except ValueError:
        raise AclError(f"地址 {a} 格式错误")
    if i + 1 < len(tok) and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", tok[i + 1]):
        return _wildcard_prefix(a, tok[i + 1]), i + 2
    if i + 1 < len(tok) and tok[i + 1] == "0":
        return f"{a}/32", i + 2
    return f"{a}/32", i + 1


def _port(t: str) -> int:
    if t.isdigit() and 0 <= int(t) <= 65535:
        return int(t)
    if t in PORT_NAMES:
        return PORT_NAMES[t]
    raise AclError(f"端口 {t} 不合法")


def _parse_ports(tok: list[str], i: int) -> tuple[tuple[int, int], int]:
    op = tok[i] if i < len(tok) else ""
    if op == "eq":
        p = _port(tok[i + 1])
        return (p, p), i + 2
    if op == "gt":
        p = _port(tok[i + 1])
        if p >= 65535:
            raise AclError("gt 65535 没有可匹配的端口")
        return (p + 1, 65535), i + 2
    if op == "lt":
        p = _port(tok[i + 1])
        if p <= 0:
            raise AclError("lt 0 没有可匹配的端口")
        return (0, p - 1), i + 2
    if op == "range":
        a, b = _port(tok[i + 1]), _port(tok[i + 2])
        if a > b:
            raise AclError("range 的起始端口不能大于结束端口")
        return (a, b), i + 3
    raise AclError("端口要写 eq / gt / lt / range")


def parse_rule(words: list[str], v6: bool, basic: bool) -> dict:
    """rule 之后、编号之后的部分：{ permit | deny } [协议] [source ...] ..."""
    if not words or words[0] not in ("permit", "deny"):
        raise AclError("规则要以 permit 或 deny 开头")
    r = {"action": words[0], "proto": 0, "pname": "", "src": "any", "dst": "any", "sport": None,
         "dport": None, "icmp": None, "fragment": False}
    i = 1
    if i < len(words) and words[i] not in ("source", "destination", "source-port", "destination-port",
                                            "icmp-type", "fragment"):
        p = words[i]
        if basic:
            raise AclError("基本 ACL（2000-2999）只能匹配源地址，协议、目的、端口请用高级 ACL（3000-3999）")
        if p in PROTO:
            if p == "icmp" and v6:
                raise AclError("IPv6 ACL 里用 icmpv6")
            if p == "icmpv6" and not v6:
                raise AclError("IPv4 ACL 里用 icmp")
            r["proto"], r["pname"] = PROTO[p], p
        elif p.isdigit() and 0 <= int(p) <= 255:
            r["proto"], r["pname"] = int(p), p
        else:
            raise AclError(f"协议 {p} 不认识（ip/tcp/udp/icmp/icmpv6/gre/esp/ospf 或 0-255）")
        i += 1
    while i < len(words):
        w = words[i]
        if w == "source":
            r["src"], i = _parse_addr(words, i + 1, v6)
        elif w == "destination":
            if basic:
                raise AclError("基本 ACL 只能匹配源地址")
            r["dst"], i = _parse_addr(words, i + 1, v6)
        elif w in ("source-port", "destination-port"):
            if r["proto"] not in (6, 17):
                raise AclError("只有 tcp / udp 规则能匹配端口")
            rng, i = _parse_ports(words, i + 1)
            r["sport" if w == "source-port" else "dport"] = list(rng)
        elif w == "icmp-type":
            if r["proto"] not in (1, 58):
                raise AclError("只有 icmp / icmpv6 规则能匹配 icmp-type")
            if i + 1 >= len(words):
                raise AclError("icmp-type 后面要写类型名或类型号")
            names = ICMP6_NAMES if v6 else ICMP_NAMES
            nm = next((k for k in names if k.lower() == words[i + 1].lower()), None)
            if nm:
                r["icmp"] = list(names[nm])
                r["icmp_name"] = nm
                i += 2
                continue
            if not words[i + 1].isdigit() or int(words[i + 1]) > 255:
                raise AclError(f"ICMP 类型 {words[i + 1]} 不认识（输入 icmp-type ? 查看可选的类型名）")
            t = int(words[i + 1])
            code = int(words[i + 2]) if i + 2 < len(words) and words[i + 2].isdigit() else None
            if code is not None and code > 255:
                raise AclError(f"ICMP 代码 {code} 超出 0-255")
            r["icmp"] = [t, code]
            i += 3 if code is not None else 2
        elif w == "fragment":
            r["fragment"] = True
            i += 1
        else:
            raise AclError(f"无法识别的参数 {w}")
    return r


def rule_text(r: dict, v6: bool) -> str:
    out = [r["action"]]
    if r.get("pname"):
        out.append(r["pname"])
    for key, kw, pkey, pkw in (("src", "source", "sport", "source-port"),
                               ("dst", "destination", "dport", "destination-port")):
        a = r.get(key, "any")
        if a != "any":
            net = ipaddress.ip_network(a)
            if v6:
                out += [kw, f"{net.network_address}/{net.prefixlen}"]
            else:
                wc = ipaddress.IPv4Address(int(net.hostmask))
                out += [kw, str(net.network_address), "0" if net.prefixlen == 32 else str(wc)]
        if r.get(pkey):
            out += [pkw, *_port_text(r[pkey])]
    if r.get("icmp_name"):
        out += ["icmp-type", r["icmp_name"]]
    elif r.get("icmp"):
        out += ["icmp-type", str(r["icmp"][0])] + ([str(r["icmp"][1])] if r["icmp"][1] is not None else [])
    if r.get("fragment"):
        out.append("fragment")
    return " ".join(out)


def _port_text(rng: list[int]) -> list[str]:
    a, b = rng
    if a == b:
        return ["eq", str(a)]
    if b == 65535:
        return ["gt", str(a - 1)]
    if a == 0:
        return ["lt", str(b + 1)]
    return ["range", str(a), str(b)]


# ---------------------------------------------------------------------- 命令
def handle_config(shell, parts: list[str]) -> str | None:
    node = shell.node
    v = shell.view
    undo = parts[0] == "undo"
    p = parts[1:] if undo else parts
    if not p:
        return None
    if v == "system" and p[0] == "acl":
        rest = p[1:]
        v6 = bool(rest) and rest[0] == "ipv6"
        if v6:
            rest = rest[1:]
        if rest[:1] == ["number"]:
            rest = rest[1:]
        if undo and rest == ["all"]:
            _db(node)[_fam(v6)] = {}
            return _done(node)
        if rest[:1] == ["name"] and len(rest) >= 2:
            return _named(shell, node, _fam(v6), rest[1], rest[2] if len(rest) > 2 else "", undo)
        if len(rest) != 1 or not rest[0].isdigit():
            return None
        num = int(rest[0])
        if not 2000 <= num <= 3999:
            return "Error: ACL 编号范围 2000-3999（基本 2000-2999，高级 3000-3999）"
        fam = _fam(v6)
        if undo:
            if str(num) not in _db(node)[fam]:
                return f"Error: ACL {'ipv6 ' if v6 else ''}{num} 不存在"
            _db(node)[fam].pop(str(num))
            return _done(node)
        node.require("acl")
        _db(node)[fam].setdefault(str(num), {"desc": "", "step": 5, "rules": []})
        shell.ctx["acl"] = str(num)
        shell.ctx["acl_fam"] = fam
        shell.stack.append("acl")
        node.save()
        return ""
    if v == "acl" and shell.ctx.get("acl_fam"):
        fam = shell.ctx["acl_fam"]
        a = get(node, fam, shell.ctx["acl"])
        if a is None:
            return "Error: ACL 已被删除"
        v6 = fam == "ipv6"
        if p[0] == "description":
            a["desc"] = "" if undo else " ".join(p[1:]).strip('"')[:127]
            node.save()
            return ""
        if p[0] == "step":
            a["step"] = 5 if undo else int(p[1])
            node.save()
            return ""
        if p[0] == "rule":
            if undo:
                if len(p) < 2 or not p[1].isdigit():
                    return "Error: undo rule 要写规则编号"
                before = len(a["rules"])
                a["rules"] = [r for r in a["rules"] if r["id"] != int(p[1])]
                if len(a["rules"]) == before:
                    return f"Error: 规则 {p[1]} 不存在"
                return _done(node)
            words = p[1:]
            rid = None
            if words and words[0].isdigit():
                rid = int(words[0])
                words = words[1:]
            try:
                r = parse_rule(words, v6, int(shell.ctx["acl"]) < 3000)
            except AclError as exc:
                return f"Error: {exc}"
            except (IndexError, ValueError):
                return "Error: Incomplete command found at '^' position."
            if rid is None:
                top = max((x["id"] for x in a["rules"]), default=0)
                step = a.get("step", 5)
                rid = (top // step + 1) * step
            r["id"] = rid
            a["rules"] = sorted([x for x in a["rules"] if x["id"] != rid] + [r], key=lambda x: x["id"])
            return _done(node)
        return None
    if v == "interface" and p[0] == "traffic-filter":
        spec = shell.ctx["spec"]
        st = node.ifs[spec["huawei"]]
        tf = st.setdefault("traffic_filter", {})
        if len(p) < 2 or p[1] not in ("inbound", "outbound"):
            return None
        dirn = p[1]
        rest = p[2:]
        v6 = "ipv6" in rest
        nums = [x for x in rest if x.isdigit()]
        fam = _fam(v6)
        if "name" in rest:
            nm = rest[rest.index("name") + 1] if rest.index("name") + 1 < len(rest) else ""
            num = by_name(node, fam, nm)
            if num is None:
                return f"Error: ACL {nm} 不存在，先执行 acl {'ipv6 ' if v6 else ''}name {nm}"
            nums = [num]
        if undo:
            cur = (tf.get(dirn) or {}).get(fam)
            if nums and cur and cur != nums[0]:
                return f"Error: 接口 {dirn} 方向挂的是 ACL {cur}，不是 {nums[0]}"
            (tf.get(dirn) or {}).pop(fam, None)
            if not tf.get(dirn):
                tf.pop(dirn, None)
            if not tf:
                st.pop("traffic_filter", None)
            return _done(node)
        node.require("acl")
        if not nums:
            return "Error: Incomplete command found at '^' position."
        tf.setdefault(dirn, {})[fam] = nums[0]
        msg = _done(node)
        if get(node, fam, nums[0]) is None:
            msg = (msg + "\n" if msg else "") + f"Info: ACL {'ipv6 ' if v6 else ''}{nums[0]} 还没有配置，暂按不过滤处理"
        return msg
    return None


def _named(shell, node, fam: str, name: str, kind: str, undo: bool) -> str:
    """acl [ipv6] name <名> [basic | advance | <编号>]：已存在就进入；新建时不写类型为高级 ACL，
    编号从 2999（基本）/ 3999（高级）往下取第一个空闲的"""
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,63}", name):
        return "Error: ACL 名称以字母开头，只能含字母、数字和 _ . -，最长 64 个字符"
    db = _db(node)[fam]
    num = by_name(node, fam, name)
    if undo:
        if num is None:
            return f"Error: ACL {name} 不存在"
        used = [ifn for ifn, st in node.ifs.items()
                for fams in (st.get("traffic_filter") or {}).values() if fams.get(fam) == num]
        if used:
            return f"Error: ACL {name} 正被接口 {', '.join(sorted(set(used)))} 的 traffic-filter 引用，先撤销"
        db.pop(num)
        return _done(node)
    if num is not None:
        want_basic = kind == "basic" or (kind.isdigit() and int(kind) < 3000)
        if kind and (int(num) < 3000) != want_basic and kind != num:
            return f"Error: ACL {name} 已存在且类型为{'基本' if int(num) < 3000 else '高级'}，不能改类型"
        if kind.isdigit() and kind != num:
            return f"Error: ACL {name} 已存在，编号为 {num}"
    else:
        if kind.isdigit():
            if kind in db:
                return f"Error: ACL 编号 {kind} 已被使用"
            num = kind
        else:
            hi = 2999 if kind == "basic" else 3999
            num = next((str(x) for x in range(hi, hi - 1000, -1) if str(x) not in db), None)
            if num is None:
                return "Error: ACL 编号已用完"
        node.require("acl")
        db[num] = {"desc": "", "step": 5, "rules": [], "name": name}
    shell.ctx["acl"] = num
    shell.ctx["acl_fam"] = fam
    shell.stack.append("acl")
    node.save()
    return ""


def _done(node) -> str:
    from . import firewall

    msg = firewall.apply_all(node)
    node.save()
    return msg


# ---------------------------------------------------------------------- 编译
_RULE_RE = re.compile(r"^(?P<act>\S+) src (?P<src>\S+) dst (?P<dst>\S+)"
                      r"(?: proto (?P<proto>\d+)(?: sport (?P<sp>\d+-\d+) dport (?P<dp>\d+-\d+))?)?$")


def _vpp_rule(act: str, src: str, dst: str, proto: int, sp, dp) -> str:
    line = f"{act} src {src} dst {dst}"
    if proto:
        line += f" proto {proto}"
        if sp is not None or dp is not None:
            sp = sp or (0, 65535)
            dp = dp or (0, 65535)
            line += f" sport {sp[0]}-{sp[1]} dport {dp[0]}-{dp[1]}"
    return line


def _any(fam: str) -> str:
    return "::/0" if fam == "ipv6" else "0.0.0.0/0"


def _tf_rules(node, fam: str, num: str) -> list[tuple]:
    """ACL → [(动作, src, dst, proto, sport, dport)]（icmp-type 用 sport/dport 承载类型/代码）"""
    a = get(node, fam, num)
    out = []
    for r in (a or {}).get("rules", []):
        src = _any(fam) if r["src"] == "any" else r["src"]
        dst = _any(fam) if r["dst"] == "any" else r["dst"]
        sp, dp = r.get("sport"), r.get("dport")
        if r.get("icmp"):
            t, c = r["icmp"]
            sp, dp = (t, t), ((c, c) if c is not None else (0, 255))
        out.append((r["action"], src, dst, r["proto"], tuple(sp) if sp else None, tuple(dp) if dp else None))
    return out


def _isect_net(a: str, b: str) -> str | None:
    na, nb = ipaddress.ip_network(a), ipaddress.ip_network(b)
    if na.version != nb.version:
        return None
    if na.subnet_of(nb):
        return a
    if nb.subnet_of(na):
        return b
    return None


def _isect_rng(a, b):
    if a is None:
        return b
    if b is None:
        return a
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    return (lo, hi) if lo <= hi else False


def _parse_fw(line: str):
    m = _RULE_RE.match(line)
    if not m:
        return None
    sp = tuple(map(int, m["sp"].split("-"))) if m["sp"] else None
    dp = tuple(map(int, m["dp"].split("-"))) if m["dp"] else None
    return (m["act"], m["src"], m["dst"], int(m["proto"] or 0), sp, dp)


def merge(tf: list[tuple], fw: list[str] | None, fams: set[str]) -> list[str]:
    """traffic-filter 规则在前；permit 规则与安全策略规则取交集（两者都放行才放行），
    deny 规则直接丢弃。没有安全策略时 permit 就是放行，最后按华为语义放行未命中的报文。"""
    out: list[str] = []
    fw_t = [x for x in (_parse_fw(l) for l in fw or []) if x]
    for act, src, dst, proto, sp, dp in tf:
        if act == "deny":
            out.append(_vpp_rule("deny", src, dst, proto, sp, dp))
            continue
        if not fw_t:
            out.append(_vpp_rule("permit", src, dst, proto, sp, dp))
            continue
        for fact, fsrc, fdst, fproto, fsp, fdp in fw_t:
            s_, d_ = _isect_net(src, fsrc), _isect_net(dst, fdst)
            if not s_ or not d_:
                continue
            if proto and fproto and proto != fproto:
                continue
            pr = proto or fproto
            if pr in (6, 17, 1, 58):
                sp2, dp2 = _isect_rng(sp, fsp), _isect_rng(dp, fdp)
                if sp2 is False or dp2 is False:
                    continue
            else:
                sp2 = dp2 = None
            out.append(_vpp_rule(fact, s_, d_, pr, sp2, dp2))
    if fw is not None:
        out += list(fw)
    else:
        for fam in ("ipv4", "ipv6"):
            out.append(f"permit src {_any(fam)} dst {_any(fam)}")
    return out


def compile_interfaces(node, fw_want: dict[str, dict[str, list[str]]]) -> dict[str, dict[str, list[str]]]:
    """把各接口的 traffic-filter 合进安全策略编译结果（firewall.apply_all 调用）"""
    res = {k: dict(v) for k, v in fw_want.items()}
    for ifn, st in node.ifs.items():
        tf = st.get("traffic_filter") or {}
        for dirn, key in (("inbound", "in"), ("outbound", "out")):
            fams = tf.get(dirn) or {}
            rules = []
            for fam in ("ipv4", "ipv6"):
                if fams.get(fam):
                    rules += _tf_rules(node, fam, fams[fam])
            if not fams:
                continue
            cur = res.setdefault(ifn, {"in": None, "out": None})
            cur[key] = merge(rules, cur.get(key), set(fams))
    # 只有一个方向有过滤的接口：另一方向保持不挂
    for ifn, dirs in res.items():
        for key in ("in", "out"):
            if dirs.get(key) is None:
                dirs[key] = []
    return res


# ---------------------------------------------------------------------- 显示与配置
def config_lines(node) -> list[str]:
    d = getattr(node, "acl", None)
    if not isinstance(d, dict):
        return []
    lines = []
    for fam in ("ipv4", "ipv6"):
        for num in sorted(d.get(fam, {}), key=int):
            a = d[fam][num]
            six = "ipv6 " if fam == "ipv6" else ""
            if a.get("name"):
                kind = "basic" if int(num) < 3000 else "advance"
                lines.append(f"acl {six}name {a['name']} {kind}")
            else:
                lines.append(f"acl {six}number {num}")
            if a.get("desc"):
                lines.append(f" description {a['desc']}")
            if a.get("step", 5) != 5:
                lines.append(f" step {a['step']}")
            for r in a.get("rules", []):
                lines.append(f" rule {r['id']} {rule_text(r, fam == 'ipv6')}")
            lines.append("#")
    return lines


def interface_lines(node, ifn: str) -> list[str]:
    tf = (node.ifs.get(ifn) or {}).get("traffic_filter") or {}
    out = []
    for dirn in ("inbound", "outbound"):
        for fam in ("ipv4", "ipv6"):
            num = (tf.get(dirn) or {}).get(fam)
            if num:
                out.append(f" traffic-filter {dirn} acl {'ipv6 ' if fam == 'ipv6' else ''}{label(node, fam, num)}")
    return out


def display(node, w: list[str]) -> str | None:
    """w：display 之后的词"""
    if w[:1] == ["acl"]:
        rest = w[1:]
        fam = "ipv4"
        if rest[:1] == ["ipv6"]:
            fam, rest = "ipv6", rest[1:]
        d = _db(node)[fam]
        if rest[:1] == ["name"] and len(rest) >= 2:
            num = by_name(node, fam, rest[1])
            if num is None:
                return f"Info: ACL {rest[1]} 不存在"
            rest = [num]
        nums = sorted(d, key=int) if rest[:1] == ["all"] or not rest else [rest[0]]
        out = []
        for num in nums:
            a = d.get(num)
            if a is None:
                return f"Info: ACL {'ipv6 ' if fam == 'ipv6' else ''}{num} 不存在"
            kind = "Basic" if int(num) < 3000 else "Advanced"
            nm = f"{a['name']} {num}" if a.get("name") else num
            out.append(f"{kind} {'IPv6 ' if fam == 'ipv6' else ''}ACL {nm}, {len(a['rules'])} rule"
                       f"{'s' if len(a['rules']) != 1 else ''}")
            if a.get("desc"):
                out.append(f"Description: {a['desc']}")
            out.append(f"ACL's step is {a.get('step', 5)}")
            for r in a["rules"]:
                out.append(f" rule {r['id']} {rule_text(r, fam == 'ipv6')}")
            used = [f"{ifn} {dirn}" for ifn, st in node.ifs.items()
                    for dirn, fams in (st.get("traffic_filter") or {}).items() if fams.get(fam) == num]
            if used:
                out.append(f" Applied: traffic-filter {', '.join(used)}")
            out.append("")
        return "\n".join(out) if out else "Info: 没有配置 ACL"
    if w[:2] == ["traffic-filter", "applied-record"]:
        only = ""
        if "interface" in w:
            from .ports import parse_interface

            only = parse_interface(w[w.index("interface") + 1])["huawei"]
        rows = [f"{'Interface':<14}{'Direction':<11}{'AppliedRecord':<22}{'State'}", "-" * 60]
        fw = getattr(node, "firewall", None) or {}
        applied = fw.get("applied") or {}
        for ifn, st in sorted(node.ifs.items()):
            if only and ifn != only:
                continue
            for dirn, fams in (st.get("traffic_filter") or {}).items():
                for fam, num in fams.items():
                    ok = applied.get(ifn, {}).get("in" if dirn == "inbound" else "out") is not None
                    rows.append(f"{ifn:<14}{dirn:<11}{('acl ipv6 ' if fam == 'ipv6' else 'acl ') + label(node, fam, num):<22}"
                                f"{'Success' if ok else 'Pending'}")
        return "\n".join(rows)
    return None
