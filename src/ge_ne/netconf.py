"""NETCONF 服务端（RFC 6241 / RFC 6242，SSH 子系统 netconf）。

传输：由 sshd.py 在 SSH 会话上打开 netconf 子系统后调用 Session(...).run()。
帧：先 1.0 的 ]]>]]> 结束符交换 hello，双方都支持 base:1.1 时改用 chunked framing。

操作：get、get-config、edit-config、copy-config、delete-config、lock、unlock、
      close-session、kill-session、commit、discard-changes、validate、get-schema、
      create-subscription（RFC 5277 事件通知，流 NETCONF，可带 subtree 过滤），以及 whitebox-cli:execute-cli。
通知：配置变更（RFC 6470 netconf-config-change，附带 CLI 命令与来源通道）、
      告警产生/恢复（whitebox-cli:alarm-notification）。订阅后会话照常收发 RPC（interleave）。
数据库：running（可写）、candidate、startup。
模型：ietf-system（hostname、NTP）、ietf-interfaces + ietf-ip（描述、开关、MTU、IPv4/IPv6 地址、
      运行状态与统计）、ietf-routing 静态路由（含 RIB 只读）、ietf-netconf-monitoring、
      whitebox-cli（整份华为 CLI 配置 / 任意配置命令 / 执行 CLI）。

所有写操作最终都翻译成华为 CLI 命令交给 Shell 执行，与命令行同一条路径、同一份审计。
"""

from __future__ import annotations

from .node import is_error as _is_error
import copy
import datetime
import ipaddress
import json
import re
import threading
import xml.etree.ElementTree as ET
from pathlib import Path

NS_BASE = "urn:ietf:params:xml:ns:netconf:base:1.0"
NS_IF = "urn:ietf:params:xml:ns:yang:ietf-interfaces"
NS_IANAIFT = "urn:ietf:params:xml:ns:yang:iana-if-type"
NS_IP = "urn:ietf:params:xml:ns:yang:ietf-ip"
NS_SYS = "urn:ietf:params:xml:ns:yang:ietf-system"
NS_RT = "urn:ietf:params:xml:ns:yang:ietf-routing"
NS_V4UR = "urn:ietf:params:xml:ns:yang:ietf-ipv4-unicast-routing"
NS_V6UR = "urn:ietf:params:xml:ns:yang:ietf-ipv6-unicast-routing"
NS_NCM = "urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring"
NS_WB = "urn:whitebox:params:xml:ns:yang:whitebox-cli"
NS_NOTIF = "urn:ietf:params:xml:ns:netconf:notification:1.0"
NS_NCN = "urn:ietf:params:xml:ns:yang:ietf-netconf-notifications"

YANG_DIR = Path(__file__).with_name("data") / "yang"

MODULES = [
    ("ietf-interfaces", "2018-02-20", NS_IF, ""),
    ("ietf-ip", "2018-02-22", NS_IP, ""),
    ("ietf-system", "2014-08-06", NS_SYS, ""),
    ("ietf-routing", "2018-03-13", NS_RT, ""),
    ("ietf-ipv4-unicast-routing", "2018-03-13", NS_V4UR, ""),
    ("ietf-ipv6-unicast-routing", "2018-03-13", NS_V6UR, ""),
    ("ietf-netconf-monitoring", "2010-10-04", NS_NCM, ""),
    ("iana-if-type", "2014-05-08", NS_IANAIFT, ""),
    ("ietf-inet-types", "2013-07-15", "urn:ietf:params:xml:ns:yang:ietf-inet-types", ""),
    ("ietf-yang-types", "2013-07-15", "urn:ietf:params:xml:ns:yang:ietf-yang-types", ""),
    ("ietf-netconf-acm", "2018-02-14", "urn:ietf:params:xml:ns:yang:ietf-netconf-acm", ""),
    ("ietf-netconf-notifications", "2012-02-06", NS_NCN, ""),
    ("whitebox-cli", "2026-12-15", NS_WB, ""),
]

CAPABILITIES = [
    "urn:ietf:params:netconf:base:1.0",
    "urn:ietf:params:netconf:base:1.1",
    "urn:ietf:params:netconf:capability:writable-running:1.0",
    "urn:ietf:params:netconf:capability:candidate:1.0",
    "urn:ietf:params:netconf:capability:validate:1.1",
    "urn:ietf:params:netconf:capability:startup:1.0",
    "urn:ietf:params:netconf:capability:notification:1.0",
    "urn:ietf:params:netconf:capability:interleave:1.0",
] + [f"{ns}?module={m}&revision={r}" for m, r, ns, _ in MODULES]

for _p, _u in (("nc", NS_BASE), ("if", NS_IF), ("ianaift", NS_IANAIFT), ("ip", NS_IP), ("sys", NS_SYS),
               ("rt", NS_RT), ("v4ur", NS_V4UR), ("v6ur", NS_V6UR), ("ncm", NS_NCM), ("wbcli", NS_WB),
               ("ncEvent", NS_NOTIF), ("ncn", NS_NCN)):
    ET.register_namespace(_p, _u)


def q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


def local(tag: str) -> str:
    return tag.split("}", 1)[1] if tag.startswith("{") else tag


def ns_of(tag: str) -> str:
    return tag[1:].split("}", 1)[0] if tag.startswith("{") else ""


class RpcError(Exception):
    def __init__(self, tag: str, message: str, etype: str = "application", info: dict | None = None):
        super().__init__(message)
        self.tag = tag
        self.message = message
        self.etype = etype
        self.info = info or {}


# ======================================================================
# 模型：设备状态 <-> 结构化数据


def _ifkind(name: str) -> str:
    low = name.lower()
    if low.startswith("loopback"):
        return "ianaift:softwareLoopback"
    if "." in name:
        return "ianaift:l2vlan"
    if low.startswith("tunnel") or low.startswith("gre"):
        return "ianaift:tunnel"
    return "ianaift:ethernetCsmacd"


def model_from_state(state: dict) -> dict:
    ifs = {}
    for name, st in (state.get("ifs") or {}).items():
        v4 = []
        if st.get("ipv4"):
            a, l = st["ipv4"].split("/")
            v4.append((a, int(l)))
        v6 = []
        if st.get("ipv6"):
            a, l = st["ipv6"].split("/")
            v6.append((str(ipaddress.ip_address(a)), int(l)))
        ifs[name] = {
            "description": st.get("description") or "",
            "enabled": bool(st.get("admin_up", True)),
            "mtu": st.get("mtu"),
            "ipv4": v4,
            "ipv6": v6,
            "vrf": st.get("vrf") or "",
        }
    routes4, routes6 = {}, {}
    from .static import _norm

    for r in state.get("routes") or []:
        r = _norm(r)
        if r["vrf"]:
            continue  # VPN 实例里的静态路由用 whitebox-cli 查看/配置
        tbl = routes6 if r["family"] == "ipv6" else routes4
        tbl.setdefault(r["cidr"], [])
        nh = "NULL0" if r["blackhole"] else (r["nh"] or r["ifname"])
        if r["nh"] and r["ifname"]:
            nh = r["nh"]
        if nh not in tbl[r["cidr"]]:
            tbl[r["cidr"]].append(nh)
    ntp = state.get("ntp_server") or ""
    return {
        "hostname": state.get("sysname") or "",
        "ntp": [ntp] if ntp else [],
        "ifs": ifs,
        "routes4": routes4,
        "routes6": routes6,
        "cli": [],
    }


def _mask(plen: int) -> str:
    return str(ipaddress.IPv4Network(f"0.0.0.0/{plen}").netmask)


def model_to_xml(m: dict, parent: ET.Element, with_state: dict | None = None, cli_text: str = "") -> None:
    """把模型写成 ietf-* 与 whitebox-cli 节点挂到 parent（<data> 或 <config>）下"""
    sysn = ET.SubElement(parent, q(NS_SYS, "system"))
    ET.SubElement(sysn, q(NS_SYS, "hostname")).text = m["hostname"]
    if m["ntp"]:
        ntp = ET.SubElement(sysn, q(NS_SYS, "ntp"))
        ET.SubElement(ntp, q(NS_SYS, "enabled")).text = "true"
        for s in m["ntp"]:
            srv = ET.SubElement(ntp, q(NS_SYS, "server"))
            ET.SubElement(srv, q(NS_SYS, "name")).text = s
            udp = ET.SubElement(srv, q(NS_SYS, "udp"))
            ET.SubElement(udp, q(NS_SYS, "address")).text = s
    if with_state is not None:
        sst = ET.SubElement(parent, q(NS_SYS, "system-state"))
        plat = ET.SubElement(sst, q(NS_SYS, "platform"))
        for k in ("os-name", "os-release", "os-version", "machine"):
            ET.SubElement(plat, q(NS_SYS, k)).text = str(with_state.get(k, ""))
        clk = ET.SubElement(sst, q(NS_SYS, "clock"))
        now = datetime.datetime.now(datetime.timezone.utc).astimezone()
        ET.SubElement(clk, q(NS_SYS, "current-datetime")).text = now.isoformat(timespec="seconds")
        ET.SubElement(clk, q(NS_SYS, "boot-datetime")).text = with_state.get("boot", now.isoformat(timespec="seconds"))

    ifsn = ET.SubElement(parent, q(NS_IF, "interfaces"))
    opers = (with_state or {}).get("ifs") or {}
    for name in sorted(m["ifs"]):
        it = m["ifs"][name]
        e = ET.SubElement(ifsn, q(NS_IF, "interface"))
        ET.SubElement(e, q(NS_IF, "name")).text = name
        if it["description"]:
            ET.SubElement(e, q(NS_IF, "description")).text = it["description"]
        t = ET.SubElement(e, q(NS_IF, "type"))
        t.text = _ifkind(name)
        t.set("xmlns:ianaift", NS_IANAIFT)
        ET.SubElement(e, q(NS_IF, "enabled")).text = "true" if it["enabled"] else "false"
        v4 = ET.SubElement(e, q(NS_IP, "ipv4"))
        if it.get("mtu"):
            ET.SubElement(v4, q(NS_IP, "mtu")).text = str(it["mtu"])
        for a, l in it["ipv4"]:
            ae = ET.SubElement(v4, q(NS_IP, "address"))
            ET.SubElement(ae, q(NS_IP, "ip")).text = a
            ET.SubElement(ae, q(NS_IP, "prefix-length")).text = str(l)
        v6 = ET.SubElement(e, q(NS_IP, "ipv6"))
        for a, l in it["ipv6"]:
            ae = ET.SubElement(v6, q(NS_IP, "address"))
            ET.SubElement(ae, q(NS_IP, "ip")).text = a
            ET.SubElement(ae, q(NS_IP, "prefix-length")).text = str(l)
        op = opers.get(name)
        if with_state is not None and op:
            ET.SubElement(e, q(NS_IF, "admin-status")).text = "up" if it["enabled"] else "down"
            ET.SubElement(e, q(NS_IF, "oper-status")).text = op.get("oper", "unknown")
            if op.get("ifindex") is not None:
                ET.SubElement(e, q(NS_IF, "if-index")).text = str(op["ifindex"])
            if op.get("mac"):
                ET.SubElement(e, q(NS_IF, "phys-address")).text = op["mac"]
            stats = ET.SubElement(e, q(NS_IF, "statistics"))
            ET.SubElement(stats, q(NS_IF, "discontinuity-time")).text = with_state.get("boot", "")
            for k in ("in-octets", "in-unicast-pkts", "in-discards", "in-errors",
                      "out-octets", "out-unicast-pkts", "out-discards", "out-errors"):
                ET.SubElement(stats, q(NS_IF, k)).text = str(op.get(k, 0))

    rt = ET.SubElement(parent, q(NS_RT, "routing"))
    cpp = ET.SubElement(rt, q(NS_RT, "control-plane-protocols"))
    p = ET.SubElement(cpp, q(NS_RT, "control-plane-protocol"))
    tp = ET.SubElement(p, q(NS_RT, "type"))
    tp.text = "rt:static"
    ET.SubElement(p, q(NS_RT, "name")).text = "static"
    sr = ET.SubElement(p, q(NS_RT, "static-routes"))
    for fam, ns, key in (("routes4", NS_V4UR, "ipv4"), ("routes6", NS_V6UR, "ipv6")):
        if not m[fam]:
            continue
        fe = ET.SubElement(sr, q(ns, key))
        for cidr in sorted(m[fam]):
            r = ET.SubElement(fe, q(ns, "route"))
            ET.SubElement(r, q(ns, "destination-prefix")).text = cidr
            nhs = m[fam][cidr]
            nh = ET.SubElement(r, q(ns, "next-hop"))
            if len(nhs) == 1:
                _nh_leaf(nh, ns, nhs[0])
            else:
                nl = ET.SubElement(nh, q(ns, "next-hop-list"))
                for i, h in enumerate(nhs):
                    ne = ET.SubElement(nl, q(ns, "next-hop"))
                    ET.SubElement(ne, q(ns, "index")).text = str(i)
                    _nh_leaf(ne, ns, h)
    if with_state is not None and with_state.get("ribs"):
        ribs = ET.SubElement(rt, q(NS_RT, "ribs"))
        for rib_name, fam, routes in with_state["ribs"]:
            rib = ET.SubElement(ribs, q(NS_RT, "rib"))
            ET.SubElement(rib, q(NS_RT, "name")).text = rib_name
            af = ET.SubElement(rib, q(NS_RT, "address-family"))
            af.text = f"{'v6ur:ipv6' if fam == 6 else 'v4ur:ipv4'}-unicast"
            rts = ET.SubElement(rib, q(NS_RT, "routes"))
            ns = NS_V6UR if fam == 6 else NS_V4UR
            for r in routes:
                re_ = ET.SubElement(rts, q(NS_RT, "route"))
                ET.SubElement(re_, q(ns, "destination-prefix")).text = r["prefix"]
                ET.SubElement(re_, q(NS_RT, "route-preference")).text = str(r.get("distance", 0))
                nh = ET.SubElement(re_, q(NS_RT, "next-hop"))
                if r.get("nexthop"):
                    ET.SubElement(nh, q(ns, "next-hop-address")).text = r["nexthop"]
                if r.get("interface"):
                    ET.SubElement(nh, q(NS_RT, "outgoing-interface")).text = r["interface"]
                proto = r.get("protocol", "static")
                sp = ET.SubElement(re_, q(NS_RT, "source-protocol"))
                if proto in ("direct", "static"):
                    sp.text = f"rt:{proto}"
                else:
                    sp.text = f"wbcli:{proto}"
                    sp.set("xmlns:wbcli", NS_WB)
                ET.SubElement(re_, q(NS_RT, "active"))

    wb = ET.SubElement(parent, q(NS_WB, "cli-config"))
    if cli_text:
        ET.SubElement(wb, q(NS_WB, "text")).text = cli_text


def _nh_leaf(parent: ET.Element, ns: str, nh: str) -> None:
    if nh == "NULL0":
        ET.SubElement(parent, q(NS_RT, "special-next-hop")).text = "blackhole"
        return
    try:
        ipaddress.ip_address(nh)
        ET.SubElement(parent, q(ns, "next-hop-address")).text = nh
    except ValueError:
        ET.SubElement(parent, q(NS_RT, "outgoing-interface")).text = nh


# ----------------------------------------------------------------------
# edit-config：把 <config> 合并进模型


OPS = ("merge", "replace", "create", "delete", "remove", "none")


def _op(el: ET.Element, inherited: str) -> str:
    v = el.get(q(NS_BASE, "operation")) or inherited
    if v not in OPS:
        raise RpcError("bad-attribute", f"operation {v} 不合法", "protocol",
                       {"bad-attribute": "operation", "bad-element": local(el.tag)})
    return v


def _text(el: ET.Element | None) -> str:
    return (el.text or "").strip() if el is not None else ""


def _child(el: ET.Element, ns: str, tag: str) -> ET.Element | None:
    found = el.find(q(ns, tag))
    if found is None:
        # 宽容：客户端偶尔不带命名空间
        found = el.find(tag)
    return found


def apply_config(m: dict, config: ET.Element, default_op: str) -> dict:
    new = copy.deepcopy(m)
    for top in list(config):
        ns, tag = ns_of(top.tag), local(top.tag)
        op = _op(top, default_op)
        if (ns, tag) == (NS_SYS, "system"):
            _edit_system(new, top, op)
        elif (ns, tag) == (NS_IF, "interfaces"):
            _edit_interfaces(new, top, op)
        elif (ns, tag) == (NS_RT, "routing"):
            _edit_routing(new, top, op)
        elif (ns, tag) == (NS_WB, "cli-config"):
            for c in top:
                if local(c.tag) == "command" and _text(c):
                    new["cli"].append(_text(c))
                elif local(c.tag) == "text":
                    raise RpcError("invalid-value", "cli-config/text 是只读的，请用 command", info={"bad-element": "text"})
        else:
            raise RpcError("unknown-namespace" if ns else "unknown-element",
                           f"不支持的配置节点 {{{ns}}}{tag}", "application",
                           {"bad-element": tag, **({"bad-namespace": ns} if ns else {})})
    return new


def _edit_system(m: dict, el: ET.Element, op: str) -> None:
    for c in el:
        t = local(c.tag)
        cop = _op(c, op)
        if t == "hostname":
            if cop in ("delete", "remove"):
                raise RpcError("operation-not-supported", "hostname 不能删除")
            if cop == "none":
                continue
            v = _text(c)
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,246}", v):
                raise RpcError("invalid-value", f"hostname {v!r} 不合法（1-246 个字母数字 . _ -）",
                               info={"bad-element": "hostname"})
            m["hostname"] = v
        elif t == "ntp":
            if cop in ("delete", "remove"):
                m["ntp"] = []
                continue
            servers = []
            for s in c:
                if local(s.tag) != "server":
                    continue
                sop = _op(s, cop)
                udp = _child(s, NS_SYS, "udp")
                addr = (_text(_child(udp, NS_SYS, "address")) if udp is not None else "") or _text(_child(s, NS_SYS, "name"))
                if sop in ("delete", "remove"):
                    m["ntp"] = [x for x in m["ntp"] if x != addr]
                    continue
                try:
                    ipaddress.ip_address(addr)
                except ValueError:
                    raise RpcError("invalid-value", f"NTP 服务器地址 {addr!r} 不合法", info={"bad-element": "address"})
                servers.append(addr)
            if servers:
                if cop == "replace":
                    m["ntp"] = servers
                else:
                    for s in servers:
                        if s not in m["ntp"]:
                            m["ntp"].append(s)
            if len(m["ntp"]) > 1:
                raise RpcError("operation-not-supported", "当前只支持 1 个 NTP 服务器")
        elif t in ("contact", "location", "clock", "dns-resolver", "authentication", "radius"):
            raise RpcError("operation-not-supported", f"system/{t} 暂不支持", info={"bad-element": t})
        else:
            raise RpcError("unknown-element", f"system/{t} 不存在", info={"bad-element": t})


def _parse_addrs(el: ET.Element | None, v6: bool, op: str, cur: list) -> list:
    if el is None:
        return cur
    out = list(cur)
    for a in el:
        t = local(a.tag)
        if t == "mtu" or t in ("enabled", "forwarding", "autoconf", "dup-addr-detect-transmits", "neighbor"):
            continue
        if t != "address":
            raise RpcError("unknown-element", f"{'ipv6' if v6 else 'ipv4'}/{t} 不支持", info={"bad-element": t})
        aop = _op(a, op)
        ip = _text(_child(a, NS_IP, "ip"))
        plen = _text(_child(a, NS_IP, "prefix-length"))
        if not plen and not v6:
            nm = _text(_child(a, NS_IP, "netmask"))
            if nm:
                plen = str(ipaddress.IPv4Network(f"0.0.0.0/{nm}").prefixlen)
        try:
            ipn = ipaddress.ip_address(ip)
        except ValueError:
            raise RpcError("invalid-value", f"地址 {ip!r} 不合法", info={"bad-element": "ip"})
        if (ipn.version == 6) != v6:
            raise RpcError("invalid-value", f"地址 {ip} 族不符", info={"bad-element": "ip"})
        ip = str(ipn)
        if aop in ("delete", "remove"):
            if aop == "delete" and not any(x[0] == ip for x in out):
                raise RpcError("data-missing", f"地址 {ip} 不存在", info={"bad-element": "address"})
            out = [x for x in out if x[0] != ip]
            continue
        if aop == "create" and any(x[0] == ip for x in out):
            raise RpcError("data-exists", f"地址 {ip} 已存在", info={"bad-element": "address"})
        if not plen.isdigit() or not 0 <= int(plen) <= (128 if v6 else 32):
            raise RpcError("missing-element" if not plen else "invalid-value", f"地址 {ip} 缺少或错误的前缀长度",
                           "protocol" if not plen else "application", {"bad-element": "prefix-length"})
        out = [x for x in out if x[0] != ip] + [(ip, int(plen))]
    return out


def _edit_interfaces(m: dict, el: ET.Element, op: str) -> None:
    for itf in el:
        if local(itf.tag) != "interface":
            raise RpcError("unknown-element", f"interfaces/{local(itf.tag)} 不支持", info={"bad-element": local(itf.tag)})
        iop = _op(itf, op)
        name = _text(_child(itf, NS_IF, "name"))
        if not name:
            raise RpcError("missing-element", "interface 缺少 name", "protocol", {"bad-element": "name"})
        name = _norm_if(name)
        exists = name in m["ifs"]
        if iop in ("delete", "remove"):
            if not exists:
                if iop == "delete":
                    raise RpcError("data-missing", f"接口 {name} 不存在", info={"bad-element": "interface"})
                continue
            if not name.lower().startswith("loopback") and "." not in name:
                raise RpcError("operation-not-supported", f"物理接口 {name} 不能删除，只能清除其配置")
            m["ifs"].pop(name)
            continue
        if iop == "create" and exists:
            raise RpcError("data-exists", f"接口 {name} 已存在", info={"bad-element": "interface"})
        if not exists:
            if not (name.lower().startswith("loopback") or "." in name):
                raise RpcError("invalid-value", f"接口 {name} 不存在（只能新建 LoopBack 与子接口）",
                               info={"bad-element": "name"})
            m["ifs"][name] = {"description": "", "enabled": True, "mtu": None, "ipv4": [], "ipv6": [], "vrf": ""}
        cur = m["ifs"][name]
        if iop == "replace":
            cur.update({"description": "", "enabled": True, "mtu": cur.get("mtu"), "ipv4": [], "ipv6": []})
        for c in itf:
            t, cns = local(c.tag), ns_of(c.tag)
            cop = _op(c, iop)
            if t == "name" or t == "type":
                continue
            if t == "description":
                cur["description"] = "" if cop in ("delete", "remove") else _text(c)
                if len(cur["description"]) > 242:
                    raise RpcError("invalid-value", "description 最长 242 个字符", info={"bad-element": "description"})
            elif t == "enabled":
                v = _text(c).lower()
                if v not in ("true", "false") and cop not in ("delete", "remove"):
                    raise RpcError("invalid-value", "enabled 只能是 true/false", info={"bad-element": "enabled"})
                cur["enabled"] = True if cop in ("delete", "remove") else v == "true"
            elif t == "ipv4" and cns in (NS_IP, ""):
                if cop in ("delete", "remove"):
                    cur["ipv4"] = []
                    cur["mtu"] = None
                    continue
                mtu = _child(c, NS_IP, "mtu")
                if mtu is not None:
                    mv = _text(mtu)
                    if not mv.isdigit() or not 68 <= int(mv) <= 9600:
                        raise RpcError("invalid-value", "mtu 取值 68-9600", info={"bad-element": "mtu"})
                    cur["mtu"] = int(mv)
                cur["ipv4"] = _parse_addrs(c, False, cop, [] if cop == "replace" else cur["ipv4"])
            elif t == "ipv6" and cns in (NS_IP, ""):
                if cop in ("delete", "remove"):
                    cur["ipv6"] = []
                    continue
                cur["ipv6"] = _parse_addrs(c, True, cop, [] if cop == "replace" else cur["ipv6"])
            elif t in ("link-up-down-trap-enable",):
                continue
            else:
                raise RpcError("unknown-element", f"interface/{t} 不支持", info={"bad-element": t})
        if len(cur["ipv4"]) > 1:
            raise RpcError("operation-not-supported", f"{name} 只支持一个 IPv4 地址")
        if len(cur["ipv6"]) > 1:
            raise RpcError("operation-not-supported", f"{name} 只支持一个 IPv6 全局地址")


def _edit_routing(m: dict, el: ET.Element, op: str) -> None:
    for c in el.iter():
        if local(c.tag) in ("ribs", "router-id", "interfaces"):
            raise RpcError("operation-not-supported", f"routing/{local(c.tag)} 不可写", info={"bad-element": local(c.tag)})
    for proto in el.iter(q(NS_RT, "control-plane-protocol")):
        pop = _op(proto, op)
        ptype = _text(_child(proto, NS_RT, "type"))
        if ptype and not ptype.endswith("static"):
            raise RpcError("operation-not-supported", f"控制面协议 {ptype} 请用 whitebox-cli 配置")
        sr = _child(proto, NS_RT, "static-routes")
        if sr is None:
            continue
        sop = _op(sr, pop)
        for fam_el in sr:
            fam = local(fam_el.tag)
            if fam not in ("ipv4", "ipv6"):
                continue
            key = "routes6" if fam == "ipv6" else "routes4"
            fop = _op(fam_el, sop)
            if fop == "replace":
                m[key] = {}
            if fop in ("delete", "remove"):
                m[key] = {}
                continue
            for r in fam_el:
                rop = _op(r, fop)
                dest = _text(r.find(f"{{{ns_of(r.tag)}}}destination-prefix")) or _text(r.find("destination-prefix"))
                try:
                    net = ipaddress.ip_network(dest, strict=True)
                except ValueError:
                    raise RpcError("invalid-value", f"destination-prefix {dest!r} 不合法（需网络地址/前缀长度）",
                                   info={"bad-element": "destination-prefix"})
                if (net.version == 6) != (fam == "ipv6"):
                    raise RpcError("invalid-value", f"{dest} 族不符", info={"bad-element": "destination-prefix"})
                dest = str(net)
                if rop in ("delete", "remove"):
                    if rop == "delete" and dest not in m[key]:
                        raise RpcError("data-missing", f"路由 {dest} 不存在", info={"bad-element": "route"})
                    m[key].pop(dest, None)
                    continue
                if rop == "create" and dest in m[key]:
                    raise RpcError("data-exists", f"路由 {dest} 已存在", info={"bad-element": "route"})
                nhs = []
                for nh in r.iter():
                    t = local(nh.tag)
                    if t == "next-hop-address":
                        a = _text(nh)
                        try:
                            ipaddress.ip_address(a)
                        except ValueError:
                            raise RpcError("invalid-value", f"next-hop-address {a!r} 不合法", info={"bad-element": t})
                        nhs.append(a)
                    elif t == "outgoing-interface":
                        nhs.append(_norm_if(_text(nh)))
                    elif t == "special-next-hop":
                        if _text(nh) != "blackhole":
                            raise RpcError("operation-not-supported", f"special-next-hop {_text(nh)} 不支持")
                        nhs.append("NULL0")
                if not nhs:
                    raise RpcError("missing-element", f"路由 {dest} 缺少 next-hop", "protocol", {"bad-element": "next-hop"})
                if rop == "replace" or dest not in m[key]:
                    m[key][dest] = nhs
                else:
                    m[key][dest] = m[key][dest] + [h for h in nhs if h not in m[key][dest]]


def _norm_if(name: str) -> str:
    try:
        from .ports import parse_interface

        return parse_interface(name)["huawei"]
    except Exception:
        return name


# ----------------------------------------------------------------------
# 模型差异 -> 华为 CLI


def diff_to_cli(old: dict, new: dict) -> list[str]:
    cmds: list[str] = []
    if new["hostname"] != old["hostname"]:
        cmds.append(f"sysname {new['hostname']}")
    for s in old["ntp"]:
        if s not in new["ntp"]:
            cmds.append(f"undo ntp-service unicast-server {s}")
    for s in new["ntp"]:
        if s not in old["ntp"]:
            cmds.append(f"ntp-service unicast-server {s}")
    for name in sorted(set(old["ifs"]) - set(new["ifs"])):
        cmds.append(f"undo interface {name}")
    for name in sorted(new["ifs"]):
        n = new["ifs"][name]
        o = old["ifs"].get(name) or {"description": "", "enabled": True, "mtu": None, "ipv4": [], "ipv6": []}
        sub: list[str] = []
        if n["description"] != o["description"]:
            sub.append(f"description {n['description']}" if n["description"] else "undo description")
        if n["enabled"] != o["enabled"]:
            sub.append("undo shutdown" if n["enabled"] else "shutdown")
        if n.get("mtu") != o.get("mtu"):
            sub.append(f"mtu {n['mtu']}" if n.get("mtu") else "undo mtu")
        if n["ipv4"] != o["ipv4"]:
            if o["ipv4"] and not n["ipv4"]:
                sub.append("undo ip address")
            for a, l in n["ipv4"]:
                sub.append(f"ip address {a} {_mask(l)}")
        if n["ipv6"] != o["ipv6"]:
            for a, l in o["ipv6"]:
                if (a, l) not in n["ipv6"]:
                    sub.append(f"undo ipv6 address {a} {l}")
            for a, l in n["ipv6"]:
                if (a, l) not in o["ipv6"]:
                    if not o["ipv6"]:
                        sub.append("ipv6 enable")
                    sub.append(f"ipv6 address {a} {l}")
        if sub or name not in old["ifs"]:
            cmds.append(f"interface {name}")
            cmds.extend(sub)
            cmds.append("quit")
    for key, kw in (("routes4", "ip"), ("routes6", "ipv6")):
        for cidr, nhs in old[key].items():
            for h in nhs:
                if h not in new[key].get(cidr, []):
                    cmds.append(_route_cmd(kw, cidr, h, undo=True))
        for cidr, nhs in new[key].items():
            for h in nhs:
                if h not in old[key].get(cidr, []):
                    cmds.append(_route_cmd(kw, cidr, h))
    cmds.extend(new.get("cli") or [])
    return cmds


def _route_cmd(kw: str, cidr: str, nh: str, undo: bool = False) -> str:
    net = ipaddress.ip_network(cidr)
    dst = f"{net.network_address} {net.netmask}" if net.version == 4 else f"{net.network_address} {net.prefixlen}"
    return f"{'undo ' if undo else ''}{kw} route-static {dst} {nh}"


# ======================================================================
# subtree filter（RFC 6241 6.2）


def subtree_filter(data: ET.Element, flt: ET.Element) -> ET.Element:
    out = ET.Element(data.tag)
    for f in list(flt):
        for d in _matches(list(data), f):
            r = _match(d, f)
            if r is not None:
                out.append(r)
    return out


def _same(dtag: str, ftag: str) -> bool:
    if ns_of(ftag):
        return dtag == ftag
    return local(dtag) == local(ftag)


def _matches(children: list[ET.Element], f: ET.Element) -> list[ET.Element]:
    return [d for d in children if _same(d.tag, f.tag)]


KEYS = {"interface": ["name"], "route": ["destination-prefix"], "address": ["ip"], "server": ["name"],
        "rib": ["name"], "session": ["session-id"], "schema": ["identifier", "version", "format"],
        "control-plane-protocol": ["type", "name"], "next-hop": ["index"]}


def _match(d: ET.Element, f: ET.Element) -> ET.Element | None:
    fch = list(f)
    if not fch:
        text = (f.text or "").strip()
        if text:
            return copy.deepcopy(d) if (d.text or "").strip() == text else None
        return copy.deepcopy(d)
    content = [c for c in fch if len(c) == 0 and (c.text or "").strip()]
    others = [c for c in fch if c not in content]
    for c in content:
        if not any((x.text or "").strip() == (c.text or "").strip() for x in _matches(list(d), c)):
            return None
    if not others:
        return copy.deepcopy(d)
    out = ET.Element(d.tag, d.attrib)
    keys = KEYS.get(local(d.tag), [])
    for k in keys:
        for x in list(d):
            if local(x.tag) == k:
                out.append(copy.deepcopy(x))
    for c in content:
        if local(c.tag) in keys:
            continue
        for x in _matches(list(d), c):
            out.append(copy.deepcopy(x))
    added = False
    for c in others:
        if local(c.tag) in keys and not list(c):
            added = True
            continue
        for x in _matches(list(d), c):
            r = _match(x, c)
            if r is not None:
                out.append(r)
                added = True
    return out if added or not others else None


# ======================================================================
# 会话与服务端状态


class ServerState:
    """同一网元的全部 NETCONF 会话共享：candidate、锁、会话表、统计"""

    def __init__(self, name: str, root: Path):
        self.name = name
        self.root = root
        self.lock = threading.RLock()
        self.locks: dict[str, int] = {}
        self.candidate: dict | None = None
        self.sessions: dict[int, "Session"] = {}
        self.next_id = 1
        self.start = datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds")
        self.stats = {"in-bad-hellos": 0, "in-sessions": 0, "dropped-sessions": 0, "in-rpcs": 0,
                      "in-bad-rpcs": 0, "out-rpc-errors": 0, "out-notifications": 0}

    def register(self, sess: "Session") -> int:
        with self.lock:
            sid = self.next_id
            self.next_id += 1
            sess.sid = sid
            self.sessions[sid] = sess
            self.stats["in-sessions"] += 1
            self._dump()
            return sid

    def unregister(self, sess: "Session", dropped: bool = False) -> None:
        with self.lock:
            self.sessions.pop(sess.sid, None)
            for ds, owner in list(self.locks.items()):
                if owner == sess.sid:
                    self.locks.pop(ds)
                    if ds == "candidate":
                        self.candidate = None
            if dropped:
                self.stats["dropped-sessions"] += 1
            self._dump()

    def _dump(self) -> None:
        rows = [{"id": s.sid, "user": s.user, "peer": s.peer, "since": s.since, "in_rpcs": s.in_rpcs,
                 "in_bad_rpcs": s.in_bad_rpcs, "out_errors": s.out_errors,
                 "locks": [d for d, o in self.locks.items() if o == s.sid]} for s in self.sessions.values()]
        try:
            p = self.root / "netconf-sessions.json"
            p.write_text(json.dumps({"sessions": rows, "stats": self.stats, "start": self.start},
                                    ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass


_SERVERS: dict[str, ServerState] = {}


def server_state(name: str, root: Path) -> ServerState:
    if name not in _SERVERS:
        _SERVERS[name] = ServerState(name, root)
    return _SERVERS[name]


class FramingError(Exception):
    pass


class Session:
    def __init__(self, chan, name: str, root: Path, user: str, peer: str, level: int = 15, idle: int = 0):
        self.chan = chan
        self.name = name
        self.root = root
        self.user = user
        self.peer = peer
        self.level = level
        self.idle = idle
        self.srv = server_state(name, root)
        self.since = datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds")
        self.chunked = False
        self.buf = b""
        self.in_rpcs = 0
        self.in_bad_rpcs = 0
        self.out_errors = 0
        self.closing = False
        self.send_lock = threading.Lock()
        self.notif_q = None
        self.sid = self.srv.register(self)
        self.hkey = None
        from . import hub

        hb = hub.get(name)
        if hb is not None:  # 统一会话表：display users 能看到、free/kill-session 能下线、配置锁随会话释放
            self.hkey = hb.open_session("netconf", self.sid, user, peer.rsplit(":", 1)[0], level, kill=self._kill)

    # ---------------- 传输 ----------------
    def _recv_more(self) -> bytes:
        data = self.chan.recv(65536)
        if not data:
            raise EOFError
        return data

    def read_msg(self) -> str:
        if not self.chunked:
            while b"]]>]]>" not in self.buf:
                if len(self.buf) > 16 * 1024 * 1024:
                    raise FramingError("message too large")
                self.buf += self._recv_more()
            msg, self.buf = self.buf.split(b"]]>]]>", 1)
            return msg.decode("utf-8", "replace")
        out = b""
        while True:
            while len(self.buf) < 4 or b"\n" not in self.buf[1:]:
                self.buf += self._recv_more()
            if not self.buf.startswith(b"\n#"):
                raise FramingError("bad chunk header")
            if self.buf.startswith(b"\n##\n"):
                self.buf = self.buf[4:]
                return out.decode("utf-8", "replace")
            nl = self.buf.index(b"\n", 2)
            size_txt = self.buf[2:nl]
            if not size_txt.isdigit() or int(size_txt) <= 0 or int(size_txt) > 4294967295:
                raise FramingError("bad chunk size")
            size = int(size_txt)
            while len(self.buf) < nl + 1 + size:
                self.buf += self._recv_more()
            out += self.buf[nl + 1: nl + 1 + size]
            self.buf = self.buf[nl + 1 + size:]
            if len(out) > 16 * 1024 * 1024:
                raise FramingError("message too large")

    def send(self, text: str) -> None:
        data = text.encode("utf-8")
        with self.send_lock:  # 通知线程与 RPC 应答可能同时发
            if self.chunked:
                self.chan.sendall(b"\n#%d\n" % len(data) + data + b"\n##\n")
            else:
                self.chan.sendall(data + b"]]>]]>")

    # ---------------- 主循环 ----------------
    def run(self) -> None:
        dropped = True
        try:
            if self.idle:
                self.chan.settimeout(self.idle)
            hello = ET.Element(q(NS_BASE, "hello"))
            caps = ET.SubElement(hello, q(NS_BASE, "capabilities"))
            for c in CAPABILITIES:
                ET.SubElement(caps, q(NS_BASE, "capability")).text = c
            ET.SubElement(hello, q(NS_BASE, "session-id")).text = str(self.sid)
            self.send('<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(hello, encoding="unicode"))
            client = self.read_msg()
            try:
                ch = ET.fromstring(client)
            except ET.ParseError:
                self.srv.stats["in-bad-hellos"] += 1
                return
            if local(ch.tag) != "hello" or ch.find(f".//{{{NS_BASE}}}session-id") is not None:
                self.srv.stats["in-bad-hellos"] += 1
                return
            ccaps = {_text(c) for c in ch.iter(q(NS_BASE, "capability"))}
            if "urn:ietf:params:netconf:base:1.1" in ccaps:
                self.chunked = True
            elif "urn:ietf:params:netconf:base:1.0" not in ccaps:
                self.srv.stats["in-bad-hellos"] += 1
                return
            while not self.closing:
                msg = self.read_msg()
                self.send(self.handle(msg))
            dropped = False
        except (EOFError, OSError, FramingError):
            pass
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._stop_notifications()
            self.srv.unregister(self, dropped)
            self._hub_close()
            try:
                self.chan.close()
            except Exception:
                pass

    def _kill(self) -> None:
        self._stop_notifications()
        self.closing = True
        try:
            self.chan.close()
        except Exception:  # noqa: BLE001
            pass

    def _hub(self):
        from . import hub

        return hub.get(self.name)

    def _hub_close(self) -> None:
        hb = self._hub()
        if hb is not None and self.hkey:
            hb.close_session(self.hkey)

    # ---------------- RPC ----------------
    def handle(self, msg: str) -> str:
        try:
            rpc = ET.fromstring(msg)
        except ET.ParseError as exc:
            self.in_bad_rpcs += 1
            self.srv.stats["in-bad-rpcs"] += 1
            return self._error_reply({}, RpcError("malformed-message", f"XML 解析失败: {exc}", "rpc"))
        attrs = dict(rpc.attrib)
        if local(rpc.tag) != "rpc" or ns_of(rpc.tag) != NS_BASE:
            self.in_bad_rpcs += 1
            self.srv.stats["in-bad-rpcs"] += 1
            return self._error_reply(attrs, RpcError("unknown-element", "顶层不是 <rpc>", "rpc",
                                                     {"bad-element": local(rpc.tag)}))
        if "message-id" not in attrs:
            self.in_bad_rpcs += 1
            self.srv.stats["in-bad-rpcs"] += 1
            return self._error_reply(attrs, RpcError("missing-attribute", "缺少 message-id", "rpc",
                                                     {"bad-attribute": "message-id", "bad-element": "rpc"}))
        self.in_rpcs += 1
        hb = self._hub()
        if hb is not None and self.hkey:
            hb.touch(self.hkey)
        self.srv.stats["in-rpcs"] += 1
        ops = list(rpc)
        if len(ops) != 1:
            return self._error_reply(attrs, RpcError("malformed-message", "<rpc> 里必须恰好一个操作", "rpc"))
        op = ops[0]
        name = local(op.tag)
        handler = getattr(self, "op_" + name.replace("-", "_"), None)
        if handler is None or ns_of(op.tag) not in (NS_BASE, NS_NCM, NS_WB, NS_NOTIF):
            return self._error_reply(attrs, RpcError("operation-not-supported", f"不支持的操作 {name}", "protocol"))
        if self.level < 3 and name in ("edit-config", "copy-config", "delete-config", "commit", "lock",
                                       "kill-session", "discard-changes"):
            return self._error_reply(attrs, RpcError("access-denied", f"用户级别 {self.level} 无权执行 {name}", "protocol"))
        try:
            with self.srv.lock:
                body = handler(op)
        except RpcError as exc:
            return self._error_reply(attrs, exc)
        except Exception as exc:  # noqa: BLE001
            return self._error_reply(attrs, RpcError("operation-failed", f"内部错误: {exc}"))
        reply = ET.Element(q(NS_BASE, "rpc-reply"), attrs)
        if body is None:
            ET.SubElement(reply, q(NS_BASE, "ok"))
        elif isinstance(body, _Multi):
            for c in list(body):
                reply.append(c)
        else:
            reply.append(body)
        return ET.tostring(reply, encoding="unicode")

    def _error_reply(self, attrs: dict, err: RpcError) -> str:
        self.out_errors += 1
        self.srv.stats["out-rpc-errors"] += 1
        reply = ET.Element(q(NS_BASE, "rpc-reply"), attrs)
        e = ET.SubElement(reply, q(NS_BASE, "rpc-error"))
        ET.SubElement(e, q(NS_BASE, "error-type")).text = err.etype
        ET.SubElement(e, q(NS_BASE, "error-tag")).text = err.tag
        ET.SubElement(e, q(NS_BASE, "error-severity")).text = "error"
        msg = ET.SubElement(e, q(NS_BASE, "error-message"))
        msg.text = err.message
        msg.set("{http://www.w3.org/XML/1998/namespace}lang", "zh")
        if err.info:
            info = ET.SubElement(e, q(NS_BASE, "error-info"))
            for k, v in err.info.items():
                ET.SubElement(info, q(NS_BASE, k)).text = str(v)
        return ET.tostring(reply, encoding="unicode")

    # ---------------- 数据源 ----------------
    def _state(self) -> dict:
        return json.loads((self.root / "state.json").read_text(encoding="utf-8"))

    def _running(self) -> dict:
        return model_from_state(self._state())

    def _startup(self) -> dict | None:
        p = self.root / "startup-config.json"
        if not p.exists():
            return None
        return model_from_state(json.loads(p.read_text(encoding="utf-8")))

    def _shell(self):
        from .cli import attach

        sh = attach(self.name)
        sh.session = ("netconf", self.sid)
        sh.user, sh.level = self.user, self.level
        return sh

    def _ds_name(self, el: ET.Element | None, what: str) -> str:
        if el is None or not list(el):
            raise RpcError("missing-element", f"缺少 <{what}>", "protocol", {"bad-element": what})
        ds = local(list(el)[0].tag)
        if ds not in ("running", "candidate", "startup", "config", "url"):
            raise RpcError("invalid-value", f"不支持的数据库 {ds}", "protocol", {"bad-element": ds})
        if ds == "url":
            raise RpcError("operation-not-supported", "不支持 :url", "protocol")
        return ds

    def _model(self, ds: str) -> dict:
        if ds == "running":
            return self._running()
        if ds == "candidate":
            return copy.deepcopy(self.srv.candidate) if self.srv.candidate is not None else self._running()
        if ds == "startup":
            m = self._startup()
            if m is None:
                raise RpcError("data-missing", "没有启动配置（先 copy-config running->startup 或 CLI save）")
            return m
        raise RpcError("invalid-value", f"数据库 {ds} 不可读")

    def _cli_text(self, ds: str) -> str:
        if ds == "running":
            sh = self._shell()
            return sh.node.running_config()
        if ds == "startup":
            p = self.root / "startup-config.json"
            return "\n".join(json.loads(p.read_text(encoding="utf-8")).get("applied_cli") or []) if p.exists() else ""
        base = self._cli_text("running")
        pend = (self.srv.candidate or {}).get("cli") or []
        return base + ("\n# 待提交命令\n" + "\n".join(pend) if pend else "")

    def _oper(self) -> dict:
        """接口运行状态与统计、RIB、平台信息"""
        import platform

        sh = self._shell()
        node = sh.node
        b = node.backend
        out = {"ifs": {}, "ribs": [], "os-name": "WhiteBox-NE", "os-release": __import__("ge_ne").__version__,
               "os-version": "VRP-compatible", "machine": platform.machine(), "boot": self.srv.start}
        text = b.vpp("show interface")
        hw = b.vpp("show hardware-interfaces")
        vpp_to_hw = {st.get("vpp"): name for name, st in node.ifs.items()}
        cur = None
        for line in text.splitlines():
            m = re.match(r"^(\S+)\s+(\d+)\s+(up|down)\s+\S+\s*(.*)$", line)
            if m:
                cur = vpp_to_hw.get(m.group(1))
                if cur:
                    out["ifs"][cur] = {"oper": m.group(3), "ifindex": int(m.group(2))}
                rest = m.group(4)
            else:
                rest = line.strip()
            if not cur:
                continue
            m2 = re.match(r"(rx|tx) (packets|bytes)\s+(\d+)", rest)
            if m2:
                key = {("rx", "packets"): "in-unicast-pkts", ("rx", "bytes"): "in-octets",
                       ("tx", "packets"): "out-unicast-pkts", ("tx", "bytes"): "out-octets"}[(m2.group(1), m2.group(2))]
                out["ifs"][cur][key] = int(m2.group(3))
            m3 = re.match(r"(drops|rx-error|tx-error)\s+(\d+)", rest)
            if m3:
                key = {"drops": "in-discards", "rx-error": "in-errors", "tx-error": "out-errors"}[m3.group(1)]
                out["ifs"][cur][key] = int(m3.group(2))
        hwcur = None
        for line in hw.splitlines():
            m = re.match(r"^(\S+)\s+\d+\s+(up|down)\s", line)
            if m:
                hwcur = vpp_to_hw.get(m.group(1))
                continue
            m = re.search(r"Ethernet address ([0-9a-f:]{17})", line)
            if m and hwcur and hwcur in out["ifs"]:
                out["ifs"][hwcur]["mac"] = m.group(1)
        linux_to_hw = {st.get("linux"): name for name, st in node.ifs.items()}
        for fam, cmd in ((4, "show ip route json"), (6, "show ipv6 route json")):
            try:
                data = json.loads(b.vtysh(cmd) or "{}")
            except Exception:
                data = {}
            routes = []
            for prefix, entries in data.items():
                for e in entries:
                    if not e.get("selected"):
                        continue
                    nh = (e.get("nexthops") or [{}])[0]
                    routes.append({"prefix": prefix, "distance": e.get("distance", 0),
                                   "protocol": {"kernel": "direct", "connected": "direct", "local": "direct"}.get(
                                       e.get("protocol"), e.get("protocol", "static")),
                                   "nexthop": nh.get("ip", ""),
                                   "interface": linux_to_hw.get(nh.get("interfaceName", ""), nh.get("interfaceName", ""))})
            out["ribs"].append((f"ipv{fam}-master", fam, routes))
        return out

    def _build_data(self, ds: str, with_state: bool, flt: ET.Element | None, root_tag: str) -> ET.Element:
        m = self._model(ds)
        data = ET.Element(q(NS_BASE, root_tag))
        want_cli = flt is None or any(ns_of(c.tag) == NS_WB for c in list(flt))
        oper = self._oper() if with_state else None
        model_to_xml(m, data, oper, self._cli_text(ds) if want_cli else "")
        if with_state:
            data.append(self._monitoring())
        if flt is not None:
            ftype = flt.get("type", "subtree")
            if ftype != "subtree":
                raise RpcError("operation-not-supported", f"不支持 {ftype} 过滤，请用 subtree", "protocol")
            data = subtree_filter(data, flt)
        return data

    def _monitoring(self) -> ET.Element:
        st = ET.Element(q(NS_NCM, "netconf-state"))
        caps = ET.SubElement(st, q(NS_NCM, "capabilities"))
        for c in CAPABILITIES:
            ET.SubElement(caps, q(NS_NCM, "capability")).text = c
        dss = ET.SubElement(st, q(NS_NCM, "datastores"))
        for d in ("running", "candidate", "startup"):
            de = ET.SubElement(dss, q(NS_NCM, "datastore"))
            ET.SubElement(de, q(NS_NCM, "name")).text = d
            if d in self.srv.locks:
                lk = ET.SubElement(de, q(NS_NCM, "locks"))
                gl = ET.SubElement(lk, q(NS_NCM, "global-lock"))
                ET.SubElement(gl, q(NS_NCM, "locked-by-session")).text = str(self.srv.locks[d])
                ET.SubElement(gl, q(NS_NCM, "locked-time")).text = self.since
        sch = ET.SubElement(st, q(NS_NCM, "schemas"))
        for mod, rev, ns, _ in MODULES:
            s = ET.SubElement(sch, q(NS_NCM, "schema"))
            ET.SubElement(s, q(NS_NCM, "identifier")).text = mod
            ET.SubElement(s, q(NS_NCM, "version")).text = rev
            ET.SubElement(s, q(NS_NCM, "format")).text = "yang"
            ET.SubElement(s, q(NS_NCM, "namespace")).text = ns
            ET.SubElement(s, q(NS_NCM, "location")).text = "NETCONF"
        ses = ET.SubElement(st, q(NS_NCM, "sessions"))
        for s in self.srv.sessions.values():
            se = ET.SubElement(ses, q(NS_NCM, "session"))
            ET.SubElement(se, q(NS_NCM, "session-id")).text = str(s.sid)
            ET.SubElement(se, q(NS_NCM, "transport")).text = "ncm:netconf-ssh"
            ET.SubElement(se, q(NS_NCM, "username")).text = s.user
            ET.SubElement(se, q(NS_NCM, "source-host")).text = s.peer.rsplit(":", 1)[0]
            ET.SubElement(se, q(NS_NCM, "login-time")).text = s.since
            for k, v in (("in-rpcs", s.in_rpcs), ("in-bad-rpcs", s.in_bad_rpcs), ("out-rpc-errors", s.out_errors),
                         ("out-notifications", 0)):
                ET.SubElement(se, q(NS_NCM, k)).text = str(v)
        stats = ET.SubElement(st, q(NS_NCM, "statistics"))
        ET.SubElement(stats, q(NS_NCM, "netconf-start-time")).text = self.srv.start
        for k, v in self.srv.stats.items():
            ET.SubElement(stats, q(NS_NCM, k)).text = str(v)
        return st

    # ---------------- 操作 ----------------
    def op_get(self, op: ET.Element) -> ET.Element:
        return self._build_data("running", True, _child(op, NS_BASE, "filter"), "data")

    def op_get_config(self, op: ET.Element) -> ET.Element:
        ds = self._ds_name(_child(op, NS_BASE, "source"), "source")
        return self._build_data(ds, False, _child(op, NS_BASE, "filter"), "data")

    def _check_lock(self, ds: str) -> None:
        owner = self.srv.locks.get(ds)
        if owner is not None and owner != self.sid:
            raise RpcError("in-use", f"{ds} 已被会话 {owner} 锁定", "protocol", {"session-id": owner})
        hb = self._hub()
        if ds in ("running", "candidate") and hb is not None:
            holder = hb.cfg_holder()
            if holder is not None and holder["key"] != self.hkey:
                from .hub import locked_text

                raise RpcError("in-use", locked_text(holder), "protocol", {"session-id": 0})

    def _apply(self, cmds: list[str], error_option: str = "stop-on-error") -> None:
        if not cmds:
            return
        sh = self._shell()
        errors = []
        with sh.locked():  # 一个 edit-config 里的命令连续执行，不与其他会话交错
            sh.execute("system-view", source=f"netconf:{self.user}")
            for c in cmds:
                res = sh.execute(c, source=f"netconf:{self.user}")
                if res and _is_error(res):
                    errors.append(f"{c}: {res.splitlines()[-1]}")
                    if error_option == "stop-on-error":
                        break
            sh.execute("return", source=f"netconf:{self.user}")
        if errors:
            raise RpcError("operation-failed", "；".join(errors), info={"bad-element": "config"})

    def op_edit_config(self, op: ET.Element) -> None:
        ds = self._ds_name(_child(op, NS_BASE, "target"), "target")
        if ds == "startup":
            raise RpcError("operation-not-supported", "startup 只能 copy-config", "protocol")
        default_op = _text(_child(op, NS_BASE, "default-operation")) or "merge"
        if default_op not in ("merge", "replace", "none"):
            raise RpcError("invalid-value", "default-operation 只能是 merge/replace/none", "protocol")
        test = _text(_child(op, NS_BASE, "test-option")) or "test-then-set"
        if test not in ("test-then-set", "set", "test-only"):
            raise RpcError("invalid-value", "test-option 不合法", "protocol")
        erropt = _text(_child(op, NS_BASE, "error-option")) or "stop-on-error"
        if erropt not in ("stop-on-error", "continue-on-error"):
            raise RpcError("operation-not-supported", f"error-option {erropt} 不支持", "protocol")
        cfg = _child(op, NS_BASE, "config")
        if cfg is None:
            raise RpcError("missing-element", "缺少 <config>", "protocol", {"bad-element": "config"})
        self._check_lock(ds)
        base = self._model(ds)
        if default_op == "replace":
            base = {"hostname": base["hostname"], "ntp": [], "routes4": {}, "routes6": {}, "cli": [],
                    "ifs": {n: {**v, "description": "", "enabled": True, "mtu": v.get("mtu"), "ipv4": [], "ipv6": []}
                            for n, v in base["ifs"].items() if not n.lower().startswith("loopback")}}
        new = apply_config(base, cfg, default_op if default_op != "replace" else "merge")
        if test == "test-only":
            return None
        if ds == "candidate":
            self.srv.candidate = new
            return None
        self._apply(diff_to_cli(self._running(), new), erropt)
        return None

    def op_copy_config(self, op: ET.Element) -> None:
        tgt = self._ds_name(_child(op, NS_BASE, "target"), "target")
        src_el = _child(op, NS_BASE, "source")
        src = self._ds_name(src_el, "source")
        self._check_lock(tgt)
        if tgt == "startup":
            if src not in ("running",):
                raise RpcError("operation-not-supported", "startup 只能从 running 复制", "protocol")
            self._shell().node.write_startup()
            return None
        if tgt == "candidate":
            if src == "config":
                cfg = list(src_el)[0]
                self.srv.candidate = apply_config(self._running(), cfg, "merge")
            else:
                self.srv.candidate = self._model(src)
            return None
        if tgt == "running":
            if src == "candidate":
                return self.op_commit(op)
            if src == "startup":
                self._apply(diff_to_cli(self._running(), self._model("startup")))
                return None
            if src == "config":
                cfg = list(src_el)[0]
                self._apply(diff_to_cli(self._running(), apply_config(self._running(), cfg, "merge")))
                return None
        raise RpcError("operation-not-supported", f"copy-config {src}->{tgt} 不支持", "protocol")

    def op_delete_config(self, op: ET.Element) -> None:
        tgt = self._ds_name(_child(op, NS_BASE, "target"), "target")
        if tgt != "startup":
            raise RpcError("operation-not-supported", "只能删除 startup", "protocol")
        self._check_lock("startup")
        p = self.root / "startup-config.json"
        if p.exists():
            p.unlink()
        return None

    def op_lock(self, op: ET.Element) -> None:
        ds = self._ds_name(_child(op, NS_BASE, "target"), "target")
        owner = self.srv.locks.get(ds)
        if owner is not None:
            raise RpcError("lock-denied", f"{ds} 已被会话 {owner} 锁定", "protocol", {"session-id": owner})
        if ds == "candidate" and self.srv.candidate is not None and self.srv.candidate != self._running():
            raise RpcError("lock-denied", "candidate 有未提交的修改，先 discard-changes", "protocol", {"session-id": 0})
        hb = self._hub()
        if ds == "running" and hb is not None and self.hkey:
            # running 锁与命令行 configuration exclusive 是同一把锁：一边锁了另一边就改不了
            err = hb.lock_cfg(self.hkey)
            if err:
                raise RpcError("lock-denied", err.removeprefix("Error: "), "protocol", {"session-id": 0})
        self.srv.locks[ds] = self.sid
        self.srv._dump()
        return None

    def op_unlock(self, op: ET.Element) -> None:
        ds = self._ds_name(_child(op, NS_BASE, "target"), "target")
        if self.srv.locks.get(ds) != self.sid:
            raise RpcError("operation-failed", f"{ds} 未被本会话锁定", "protocol")
        self.srv.locks.pop(ds)
        if ds == "candidate":
            self.srv.candidate = None
        hb = self._hub()
        if ds == "running" and hb is not None and self.hkey:
            hb.unlock_cfg(self.hkey)
        self.srv._dump()
        return None

    def op_commit(self, op: ET.Element) -> None:
        if _child(op, NS_BASE, "confirmed") is not None:
            raise RpcError("operation-not-supported", "不支持 confirmed-commit", "protocol")
        self._check_lock("running")
        if self.srv.candidate is None:
            return None
        cmds = diff_to_cli(self._running(), self.srv.candidate)
        try:
            self._apply(cmds)
        finally:
            self.srv.candidate = None
        return None

    def op_discard_changes(self, op: ET.Element) -> None:
        self.srv.candidate = None
        return None

    def op_validate(self, op: ET.Element) -> None:
        src_el = _child(op, NS_BASE, "source")
        src = self._ds_name(src_el, "source")
        if src == "config":
            apply_config(self._running(), list(src_el)[0], "merge")
        else:
            self._model(src)
        return None

    def op_close_session(self, op: ET.Element) -> None:
        self.closing = True
        return None

    def op_kill_session(self, op: ET.Element) -> None:
        sid_txt = _text(_child(op, NS_BASE, "session-id"))
        if not sid_txt.isdigit():
            raise RpcError("missing-element", "缺少 session-id", "protocol", {"bad-element": "session-id"})
        sid = int(sid_txt)
        if sid == self.sid:
            raise RpcError("invalid-value", "不能 kill 自己", "protocol")
        target = self.srv.sessions.get(sid)
        if not target:
            raise RpcError("invalid-value", f"会话 {sid} 不存在", "protocol")
        target.closing = True
        try:
            target.chan.close()
        except Exception:
            pass
        self.srv.unregister(target, dropped=True)
        target._hub_close()
        return None

    def op_get_schema(self, op: ET.Element) -> ET.Element:
        ident = _text(_child(op, NS_NCM, "identifier"))
        ver = _text(_child(op, NS_NCM, "version"))
        fmt = _text(_child(op, NS_NCM, "format")) or "yang"
        if fmt not in ("yang", "ncm:yang"):
            raise RpcError("invalid-value", "只提供 yang 格式", "application")
        for mod, rev, _ns, _ in MODULES:
            if mod == ident and (not ver or ver == rev):
                text = (YANG_DIR / f"{mod}@{rev}.yang").read_text(encoding="utf-8")
                d = ET.Element(q(NS_NCM, "data"))
                d.text = text
                return d
        raise RpcError("invalid-value", f"没有模块 {ident}@{ver or '*'}", "application", {"bad-element": "identifier"})

    # ---------------- 事件通知（RFC 5277） ----------------
    def op_create_subscription(self, op: ET.Element) -> None:
        if self.notif_q is not None:
            raise RpcError("operation-failed", "本会话已经订阅过（RFC 5277：一个会话只能有一个订阅）")
        stream = _text(_child(op, NS_NOTIF, "stream")) or "NETCONF"
        if stream != "NETCONF":
            raise RpcError("invalid-value", f"没有事件流 {stream}（只有 NETCONF）", "application",
                           {"bad-element": "stream"})
        if _child(op, NS_NOTIF, "startTime") is not None:
            raise RpcError("operation-not-supported", "不支持事件回放（startTime）；历史告警用 display alarm history",
                           "protocol", {"bad-element": "startTime"})
        if _child(op, NS_NOTIF, "stopTime") is not None:
            raise RpcError("invalid-value", "stopTime 只能与 startTime 一起用", "protocol", {"bad-element": "stopTime"})
        flt = _child(op, NS_NOTIF, "filter")
        if flt is not None and flt.get("type", "subtree") != "subtree":
            raise RpcError("invalid-value", "只支持 subtree 过滤", "protocol", {"bad-attribute": "type"})
        from . import alarms

        self.notif_q = alarms.subscribe()
        threading.Thread(target=self._notify_loop, args=(self.notif_q, flt), name=f"nc-notif-{self.sid}",
                         daemon=True).start()
        return None

    def _stop_notifications(self) -> None:
        q_ = self.notif_q
        if q_ is not None:
            from . import alarms

            alarms.unsubscribe(q_)
            try:
                q_.put_nowait(None)
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def event_xml(ev: dict) -> ET.Element | None:
        """事件 -> 通知内容元素（不含 <notification>/<eventTime>）"""
        if ev.get("kind") == "config":
            src = ev.get("source") or ""
            chan, _, who = src.partition(":")
            user, _, host = who.partition("@")
            el = ET.Element(q(NS_NCN, "netconf-config-change"))
            cb = ET.SubElement(el, q(NS_NCN, "changed-by"))
            if chan in ("cli", "startup", "system") and not user:
                ET.SubElement(cb, q(NS_NCN, "server"))
            else:
                ET.SubElement(cb, q(NS_NCN, "username")).text = user or chan
                ET.SubElement(cb, q(NS_NCN, "session-id")).text = "0"
                if host:
                    ET.SubElement(cb, q(NS_NCN, "source-host")).text = host
            ET.SubElement(el, q(NS_NCN, "datastore")).text = "running"
            ET.SubElement(el, q(NS_WB, "cli-command")).text = ev.get("command") or ""
            ET.SubElement(el, q(NS_WB, "channel")).text = chan or "cli"
            return el
        if ev.get("kind") == "alarm":
            el = ET.Element(q(NS_WB, "alarm-notification"))
            ET.SubElement(el, q(NS_WB, "alarm-name")).text = ev.get("key") or ""
            ET.SubElement(el, q(NS_WB, "event")).text = ev.get("event") or "raise"
            ET.SubElement(el, q(NS_WB, "severity")).text = ev.get("severity") or ""
            ET.SubElement(el, q(NS_WB, "description")).text = ev.get("text") or ""
            if ev.get("seq") is not None:
                ET.SubElement(el, q(NS_WB, "sequence")).text = str(ev["seq"])
            return el
        return None

    def _notify_loop(self, q_, flt) -> None:
        while not self.closing:
            ev = q_.get()
            if ev is None or self.closing:
                return
            body = self.event_xml(ev)
            if body is None:
                continue
            if flt is not None and len(flt):
                holder = ET.Element("holder")
                holder.append(body)
                kept = subtree_filter(holder, flt)
                if not len(kept):
                    continue
                body = list(kept)[0]
            n = ET.Element(q(NS_NOTIF, "notification"))
            ET.SubElement(n, q(NS_NOTIF, "eventTime")).text = ev.get("time") or datetime.datetime.now(
                datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            n.append(body)
            try:
                self.send(ET.tostring(n, encoding="unicode"))
            except Exception:  # noqa: BLE001
                return

    def op_execute_cli(self, op: ET.Element) -> ET.Element:
        cmds = [_text(c) for c in op if local(c.tag) == "command" and _text(c)]
        if not cmds:
            raise RpcError("missing-element", "缺少 command", "protocol", {"bad-element": "command"})
        from . import aaa

        sh = self._shell()
        outs = []
        nerr = 0
        for c in cmds:
            full, _ = sh._resolve(c)
            if not aaa.level_allows(self.level, full, sh.view):
                outs.append(f"Error: 用户级别 {self.level} 无权执行 {c}")
                nerr += 1
                continue
            res = sh.execute(c, source=f"netconf:{self.user}")
            if res == "__EXIT__":
                break
            if res and _is_error(res):
                nerr += 1
            outs.append(f"<{sh.node.sysname}>{c}" if sh.view == "user" else c)
            if res:
                outs.append(res)
        out = ET.Element(q(NS_WB, "output"))
        out.text = "\n".join(outs)
        holder = ET.Element("tmp")
        holder.append(out)
        ec = ET.SubElement(holder, q(NS_WB, "error-count"))
        ec.text = str(nerr)
        return _Multi(list(holder))


class _Multi(ET.Element):
    """op 返回多个兄弟节点时的容器：handle() 把子节点逐个挂到 rpc-reply 下"""

    def __init__(self, items: list[ET.Element]):
        super().__init__("multi")
        self.extend(items)
