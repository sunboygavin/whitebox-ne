"""华为格式的 display 输出。数据一律取自运行状态：FRR（vtysh ... json）与 VPP（vppctl）。

handle(shell, what) 返回字符串；不是本模块负责的命令返回 None，交回 cli._display 处理。
"""

from __future__ import annotations

import datetime
import ipaddress
import json
import os
import re
from pathlib import Path
import time

PROTO = {"connected": "Direct", "local": "Direct", "kernel": "Direct", "static": "Static", "ospf": "OSPF",
         "ospf6": "OSPFv3", "rip": "RIP", "ripng": "RIPng", "bgp": "BGP", "isis": "ISIS", "table": "Table",
         "nhrp": "NHRP", "babel": "Babel", "sharp": "Sharp", "openfabric": "OpenFabric", "vnc": "VNC"}
HW_PROTO = {"direct": "connected", "static": "static", "ospf": "ospf", "isis": "isis", "bgp": "bgp",
            "rip": "rip", "ospfv3": "ospf6", "ripng": "ripng", "unr": "kernel"}


# ----------------------------------------------------------------------
# 公共：名字换算、接口状态


def _plane(text: str) -> str:
    from .facade import plane_words

    return plane_words(text)


def _vtysh_json(b, cmd: str):
    out = b.vtysh(cmd + " json") if not cmd.endswith(" json") else b.vtysh(cmd)
    try:
        return json.loads(out or "{}")
    except ValueError:
        return {}


def linux_to_hw(node) -> dict:
    m = {st.get("linux"): name for name, st in node.ifs.items()}
    m.update({st.get("vpp"): name for name, st in node.ifs.items()})
    return m


def ifname(node, linux: str) -> str:
    if not linux:
        return ""
    return linux_to_hw(node).get(linux, linux)


def vpp_ifs(node) -> dict:
    """VPP 接口运行状态与计数：{华为名: {...}}"""
    b = node.backend
    text = b.vpp("show interface")
    hw = b.vpp("show hardware-interfaces")
    v2h = {st.get("vpp"): name for name, st in node.ifs.items()}
    out: dict[str, dict] = {}
    cur = None
    for line in text.splitlines():
        m = re.match(r"^(\S+)\s+(\d+)\s+(up|down)\s+(\S+)\s*(.*)$", line)
        if m and m.group(1) != "Name":
            cur = v2h.get(m.group(1))
            if cur:
                mtu = m.group(4).split("/")[0]
                out[cur] = {"oper": m.group(3), "ifindex": int(m.group(2)), "l3mtu": mtu,
                            "rx_pkts": 0, "rx_bytes": 0, "tx_pkts": 0, "tx_bytes": 0, "drops": 0,
                            "rx_err": 0, "tx_err": 0, "punt": 0, "ip4": 0, "ip6": 0}
            rest = m.group(5)
        else:
            rest = line.strip()
        if not cur or not rest:
            continue
        for pat, keys in ((r"^rx packets\s+(\d+)", "rx_pkts"), (r"^rx bytes\s+(\d+)", "rx_bytes"),
                          (r"^tx packets\s+(\d+)", "tx_pkts"), (r"^tx bytes\s+(\d+)", "tx_bytes"),
                          (r"^drops\s+(\d+)", "drops"), (r"^rx-error\s+(\d+)", "rx_err"),
                          (r"^tx-error\s+(\d+)", "tx_err"), (r"^punt\s+(\d+)", "punt"),
                          (r"^ip4\s+(\d+)", "ip4"), (r"^ip6\s+(\d+)", "ip6")):
            mm = re.match(pat, rest)
            if mm:
                out[cur][keys] = int(mm.group(1))
    hwcur = None
    for line in hw.splitlines():
        m = re.match(r"^(\S+)\s+\d+\s+(up|down)\s", line)
        if m:
            hwcur = v2h.get(m.group(1))
            continue
        m = re.search(r"Ethernet address ([0-9a-f:]{17})", line)
        if m and hwcur in out:
            out[hwcur]["mac"] = m.group(1)
        m = re.search(r"Link speed: (\S+)", line)
        if m and hwcur in out:
            out[hwcur]["speed"] = m.group(1)
    return out


def hwmac(mac: str) -> str:
    """02:fe:4e:fb:69:aa -> 02fe-4efb-69aa"""
    h = mac.replace(":", "").lower()
    return f"{h[0:4]}-{h[4:8]}-{h[8:12]}" if len(h) == 12 else mac


def _uptime() -> float:
    try:
        return float(Path("/proc/uptime").read_text().split()[0])
    except Exception:
        return 0.0


def _dur(sec: float) -> str:
    sec = int(sec)
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    m, _ = divmod(r, 60)
    return f"{d} day{'s' if d != 1 else ''}, {h} hour{'s' if h != 1 else ''}, {m} minute{'s' if m != 1 else ''}"


def _ne_start(node) -> float:
    """网元本次启动的时刻（reboot 后重新计时；热重启、进程拉起不清零）"""
    from . import lifecycle

    started = lifecycle.read(node.root).get("started")
    if started:
        return float(started)
    p = node.root / "runtime.json"
    try:
        return p.stat().st_mtime
    except OSError:
        return time.time()


# ----------------------------------------------------------------------
# 路由表


def _proto_name(node, e: dict) -> str:
    p = e.get("protocol", "")
    if p == "isis":
        lvl = ((node.isis or {}).get("level") or "level-2").replace("level-", "")
        return "ISIS-L1" if lvl == "1" else "ISIS-L2"
    if p == "bgp":
        return "IBGP" if e.get("distance") == 200 else "EBGP"
    if p == "ospf":
        return "O_ASE" if e.get("ospfType", "").startswith("E") else "OSPF"
    return PROTO.get(p, p.upper())


def _route_rows(node, data: dict, vrf: str, steering: dict) -> list[tuple]:
    rows = []
    for prefix in sorted(data, key=_pfx_key):
        for e in data[prefix]:
            if not e.get("selected") and not e.get("destSelected"):
                continue
            proto = _proto_name(node, e)
            nhs = e.get("nexthops") or [{}]
            for i, nh in enumerate(nhs):
                if nh.get("active") is False or nh.get("resolver"):
                    continue
                f = ""
                if nh.get("recursive") or e.get("protocol") == "bgp":
                    f += "R"
                if e.get("installed") or nh.get("fib"):
                    f += "D"
                if nh.get("unreachable") or nh.get("blackhole"):
                    f += "B"
                if vrf and nh.get("vrf") and nh.get("vrf") not in (vrf,):
                    f += "T"
                gw = nh.get("ip") or ("0.0.0.0" if ":" not in prefix else "::")
                if nh.get("directlyConnected"):
                    gw = _local_addr(node, nh.get("interfaceName", ""), prefix) or ("127.0.0.1" if ":" not in prefix else "::1")
                itf = ifname(node, nh.get("interfaceName", ""))
                if itf.startswith("unspec"):  # zebra 对 SRv6 封装路由给的占位出接口
                    itf = ""
                if not itf and e.get("protocol") == "bgp" and vrf:
                    st = steering.get((vrf, prefix))
                    itf = "SRv6-TE" if st and st.get("path") == "te" else "SRv6-BE"
                elif not itf and nh.get("recursive") is not False and nh.get("ip"):
                    itf = _resolve_if(node, nhs[i + 1:] if i + 1 < len(nhs) else [])
                if nh.get("blackhole") or nh.get("unreachable"):
                    itf = "NULL0"
                if (nh.get("seg6local") or {}).get("action") not in (None, "", "unspec"):
                    # 本地 SID（End/End.DT4 等）：显示行为与所属 VPN
                    proto = "SRv6"
                    act = nh["seg6local"].get("action", "")
                    itf = f"{act}({ifname(node, nh.get('interfaceName', '')) or '-'})"
                    gw = "::"
                rows.append((prefix if i == 0 or not rows or rows[-1][0] != prefix else "", proto, e.get("distance", 0),
                             e.get("metric", 0), f, gw, itf))
    return rows


def _resolve_if(node, rest: list) -> str:
    for nh in rest:
        if nh.get("interfaceName"):
            return ifname(node, nh["interfaceName"])
    return ""


def _local_addr(node, linux: str, prefix: str) -> str:
    hw = ifname(node, linux)
    st = node.ifs.get(hw) or {}
    v6 = ":" in prefix
    a = st.get("ipv6" if v6 else "ipv4") or ""
    if a and ipaddress.ip_address(a.split("/")[0]) in ipaddress.ip_network(prefix, strict=False):
        return a.split("/")[0]
    return ""


def _pfx_key(p: str):
    try:
        n = ipaddress.ip_network(p, strict=False)
        return (n.version, int(n.network_address), n.prefixlen)
    except ValueError:
        return (9, 0, 0)


def _steering(node) -> dict:
    try:
        st = node.zvpp_status() or {}
    except Exception:
        return {}
    out = {}
    names = {v.get("table"): n for n, v in node.vrfs.items()}
    for r in st.get("steering") or []:
        out[(names.get(r.get("table"), ""), r.get("prefix"))] = r
    return out


def routing_table(node, w: list[str], v6: bool) -> str:
    """w: routing-table 之后的参数"""
    b = node.backend
    vrf = ""
    if w[:1] == ["vpn-instance"]:
        if len(w) < 2:
            return "Error: Incomplete command found at '^' position."
        vrf = w[1]
        if vrf not in node.vrfs:
            return f"Error: The VPN instance {vrf} does not exist."
        w = w[2:]
    fam = "ipv6" if v6 else "ip"
    vrfarg = f" vrf {vrf}" if vrf else ""
    if w[:1] == ["statistics"]:
        return _route_stats(node, vrf, v6)
    verbose = "verbose" in w
    w = [x for x in w if x != "verbose"]
    if w[:1] == ["protocol"]:
        if len(w) < 2:
            return "Error: Incomplete command found at '^' position."
        p = HW_PROTO.get(w[1], w[1])
        data = _vtysh_json(b, f"show {fam} route{vrfarg} {p}")
        title = f"Public routing table : {w[1].upper()}" if not vrf else f"{vrf} routing table : {w[1].upper()}"
        return _render_routes(node, data, vrf, title, verbose, v6)
    if w:
        target = w[0]
        if len(w) > 1 and not v6:
            try:
                target = str(ipaddress.IPv4Network(f"{w[0]}/{w[1]}", strict=False))
            except ValueError:
                return f"Error: 掩码 {w[1]} 不合法"
        elif len(w) > 1 and v6:
            target = f"{w[0]}/{w[1]}"
        data = _vtysh_json(b, f"show {fam} route{vrfarg} {target}")
        if not data:
            return f"Info: 路由表中没有到 {target} 的路由" if "/" in target else f"Info: 没有匹配 {target} 的路由"
        return _render_routes(node, data, vrf, "", True if verbose else False, v6, header=False)
    data = _vtysh_json(b, f"show {fam} route{vrfarg}")
    return _render_routes(node, data, vrf, "", verbose, v6)


def _render_routes(node, data: dict, vrf: str, title: str, verbose: bool, v6: bool, header: bool = True) -> str:
    steering = _steering(node) if vrf else {}
    rows = _route_rows(node, data, vrf, steering)
    dests = len({p for p in data})
    out = ["Route Flags: R - relay, D - download to fib, T - to vpn-instance, B - black hole route",
           "------------------------------------------------------------------------------"]
    out.append(f"Routing Table : {vrf}" if vrf else (title or ("_public_" if v6 else "Routing Tables: Public")))
    if title and vrf:
        out.append(title)
    out.append(f"         Destinations : {dests}        Routes : {len(rows)}")
    out.append("")
    if verbose:
        for prefix in sorted(data, key=_pfx_key):
            for e in data[prefix]:
                for nh in e.get("nexthops") or [{}]:
                    out += [f"Destination: {prefix}", f"     Protocol: {_proto_name(node, e):<15}Process ID: 0",
                            f"   Preference: {e.get('distance', 0):<19}Cost: {e.get('metric', 0)}",
                            f"      NextHop: {nh.get('ip', '-'):<17}Neighbour: {nh.get('ip', '0.0.0.0')}",
                            f"        State: {'Active Adv' if e.get('selected') else 'Inactive'}{' Relied' if nh.get('recursive') else ''}"
                            f"{'':<10}Age: {e.get('uptime', '')}",
                            f"          Tag: {e.get('tag', 0):<19}Priority: medium",
                            f"        Label: {nh.get('labels', ['NULL'])[0] if nh.get('labels') else 'NULL':<19}QoSInfo: 0x0",
                            f"    Interface: {ifname(node, nh.get('interfaceName', '')) or '-'}"]
                    if nh.get("seg6"):
                        out.append(f"     SRv6 SID: {nh['seg6'].get('segs', '')}")
                    out.append("")
        return "\n".join(out)
    if v6:
        for p, proto, pre, cost, flags, gw, itf in rows:
            if p:
                out += [f" Destination  : {p.split('/')[0]:<40}PrefixLength : {p.split('/')[1]}"]
            out += [f" NextHop      : {gw:<40}Preference   : {pre}",
                    f" Cost         : {cost:<40}Protocol     : {proto}",
                    f" RelayNextHop : {'::' :<40}TunnelID     : 0x0",
                    f" Interface    : {itf or '-':<40}Flags        : {flags}", ""]
        return "\n".join(out)
    out.append("Destination/Mask    Proto   Pre  Cost        Flags NextHop         Interface")
    out.append("")
    for p, proto, pre, cost, flags, gw, itf in rows:
        out.append(f"{p:>18}  {proto:<7} {pre:<4} {cost:<11} {flags:<5} {gw:<15} {itf}")
    return "\n".join(out)


def _route_stats(node, vrf: str, v6: bool) -> str:
    data = _vtysh_json(node.backend, f"show {'ipv6' if v6 else 'ip'} route{' vrf ' + vrf if vrf else ''} summary")
    rows = ["Summary Prefixes : {}".format(data.get("routesTotal", 0)),
            "Proto      total      active     added      deleted    freed",
            "           routes     routes     routes     routes     routes"]
    for r in data.get("routes") or []:
        name = PROTO.get(r.get("type", ""), r.get("type", "")).upper()
        tot = r.get("rib", 0)
        rows.append(f"{name:<10} {tot:<10} {r.get('fib', 0):<10} {tot:<10} 0          0")
    rows.append(f"Total      {data.get('routesTotal', 0):<10} {data.get('routesTotalFib', 0):<10}")
    return "\n".join(rows)


# ----------------------------------------------------------------------
# BGP


def _bgp_summary(node, afi: str, vrf: str = "") -> dict:
    data = _vtysh_json(node.backend, f"show bgp {'vrf ' + vrf + ' ' if vrf else ''}{afi} summary")
    if "ipv4Unicast" in data or "ipv6Unicast" in data or "l2VpnEvpn" in data or "ipv4Vpn" in data \
            or "ipv6Vpn" in data:
        data = next(iter(v for k, v in data.items() if isinstance(v, dict) and "peers" in v), {})
    return data


def _bgp_peer_rows(peers: dict) -> list[str]:
    rows = []
    for ip, p in sorted(peers.items()):
        st = p.get("state", "")
        if st in ("Idle (Admin)",):
            st = "Idle(Admin)"
        rows.append(f"  {ip:<15} {p.get('version', 4):<3} {p.get('remoteAs', ''):>9} {p.get('msgRcvd', 0):>8} "
                    f"{p.get('msgSent', 0):>8} {p.get('outq', 0):>5} {p.get('peerUptime', '00:00:00'):>8} "
                    f"{st:>11} {p.get('pfxRcd', 0):>8}")
    return rows


_PEER_HEAD = "  Peer            V          AS  MsgRcvd  MsgSent  OutQ  Up/Down       State  PrefRcv"


def bgp_peer(node, afi: str, label: str) -> str:
    if not node.bgp:
        return "Info: BGP 未配置"
    data = _bgp_summary(node, afi)
    peers = data.get("peers") or {}
    est = sum(1 for p in peers.values() if p.get("state") == "Established")
    out = ["", f" BGP local router ID : {data.get('routerId', node.bgp.get('router_id', ''))}",
           f" Local AS number : {data.get('as', node.bgp.get('asn', ''))}"]
    if label:
        out.append(f" {label}")
    out += [f" Total number of peers : {len(peers):<17} Peers in established state : {est}", "", _PEER_HEAD]
    out += _bgp_peer_rows(peers)
    return "\n".join(out)


def bgp_vpn_peer(node, fam: str, vrf: str = "") -> str:
    """display bgp vpnv4|vpnv6 all peer / vpn-instance <名> peer（VRP 格式：公网 VPN 邻居 + 各 VPN 实例的 CE 邻居）"""
    if not node.bgp:
        return "Info: BGP 未配置"
    key = "vpn6" if fam == "ipv6" else "vpn"
    vrfs = [vrf] if vrf else sorted((node.bgp.get(key) or {}))
    if vrf and vrf not in (node.bgp.get(key) or {}):
        return f"Error: BGP 下没有 {fam}-family vpn-instance {vrf}"
    blocks = []
    total = est = 0
    if not vrf:
        # 公网侧承载 VPN 路由的邻居：VPNv4/VPNv6 邻居与 EVPN 邻居（本设备 VPN 路由经 EVPN 发布）
        pub = dict(_bgp_summary(node, f"{fam} vpn").get("peers") or {})
        pub.update(_bgp_summary(node, "l2vpn evpn").get("peers") or {})
        total += len(pub)
        est += sum(1 for p in pub.values() if p.get("state") == "Established")
        blocks += _bgp_peer_rows(pub)
    for v in vrfs:
        d = _bgp_summary(node, f"{fam} unicast", v)
        peers = d.get("peers") or {}
        total += len(peers)
        est += sum(1 for p in peers.values() if p.get("state") == "Established")
        blocks += ["", f"  Peer of {'IPv6' if fam == 'ipv6' else 'IPv4'}-family for vpn instance :", "",
                   f" VPN-Instance {v}, Router ID {d.get('routerId', node.bgp.get('router_id', ''))}:"]
        blocks += _bgp_peer_rows(peers)
    out = ["", f" BGP local router ID : {node.bgp.get('router_id', '')}",
           f" Local AS number : {node.bgp.get('asn', '')}",
           f" Total number of peers : {total:<17} Peers in established state : {est}", "", _PEER_HEAD]
    return "\n".join(out + blocks)


def bgp_vpn_routes(node, fam: str, vrf: str = "") -> str:
    """display bgp vpnv4|vpnv6 all routing-table / vpn-instance <名> routing-table"""
    if not node.bgp:
        return "Info: BGP 未配置"
    key = "vpn6" if fam == "ipv6" else "vpn"
    have = node.bgp.get(key) or {}
    if vrf and vrf not in have:
        return f"Error: BGP 下没有 {fam}-family vpn-instance {vrf}"
    out = []
    for v in ([vrf] if vrf else sorted(have)):
        body = bgp_routes(node, f"vrf {v} {fam} unicast").splitlines()
        rd = node.vpn_af_eff(v, fam).get("rd") or "-"
        out += ["", f" VPN-Instance {v}, Router ID {node.bgp.get('router_id', '')}, RD {rd}:"] + body[1:]
    return "\n".join(out) if out else "Info: 没有 VPN 实例地址族"


def bgp_routes(node, afi: str, v6: bool = False) -> str:
    data = _vtysh_json(node.backend, f"show bgp {afi}")
    routes = data.get("routes") or {}
    out = ["", f" BGP Local router ID is {data.get('routerId', '')}",
           " Status codes: * - valid, > - best, d - damped, x - best external, a - add path,",
           "               h - history,  i - internal, s - suppressed, S - Stale",
           "               Origin : i - IGP, e - EGP, ? - incomplete", "",
           f" Total Number of Routes: {sum(len(v) for v in routes.values())}", "",
           "        Network            NextHop        MED        LocPrf    PrefVal Path/Ogn", ""]
    for pfx in sorted(routes, key=_pfx_key):
        for p in routes[pfx]:
            code = ("*" if p.get("valid") else " ") + (">" if p.get("bestpath") else " ") + ("i" if p.get("pathFrom") == "internal" else " ")
            nh = (p.get("nexthops") or [{}])[0].get("ip", "0.0.0.0")
            path = (p.get("path") or "").strip()
            ogn = {"IGP": "i", "EGP": "e", "incomplete": "?"}.get(p.get("origin", ""), "?")
            out.append(f" {code} {pfx:<18} {nh:<14} {p.get('metric', ''):<10} {p.get('locPrf', ''):<9} "
                       f"{p.get('weight', 0):<7} {(path + ' ' if path else '')}{ogn}")
    return "\n".join(out)


def bgp_evpn_routes(node, w: list[str]) -> str:
    b = node.backend
    rtype = ""
    if "prefix-route" in w:
        rtype = " route type prefix"
    elif "mac-route" in w:
        rtype = " route type macip"
    elif "inclusive-route" in w:
        rtype = " route type multicast"
    data = _vtysh_json(b, f"show bgp l2vpn evpn{rtype}")
    out = ["", f" BGP Local router ID is {data.get('bgpLocalRouterId') or (node.bgp or {}).get('router_id', '')}",
           " Status codes: * - valid, > - best, d - damped, x - best external, a - add path,",
           "               h - history,  i - internal, s - suppressed, S - Stale",
           "               Origin : i - IGP, e - EGP, ? - incomplete", ""]
    total = 0
    body = []
    steer = {}
    for (vrf, pfx), r in _steering(node).items():
        nh0 = (r.get("nexthops") or [{}])[0]
        steer[pfx] = (nh0.get("endpoint", ""), nh0.get("sid", ""), r.get("path", ""))
    local_sid = {}
    try:
        for ls in (node.zvpp_status() or {}).get("local_sids") or []:
            names = {v.get("table"): n for n, v in node.vrfs.items()}
            local_sid[names.get(ls.get("table"), "")] = ls.get("sid", "")
    except Exception:
        pass
    for rd, ent in data.items():
        if not isinstance(ent, dict) or ":" not in rd:
            continue
        body.append(f" Route Distinguisher: {ent.get('rd', rd)}")
        body.append("")
        body.append("       Network(EthTagId/IpPrefix/IpPrefixLen)                 NextHop")
        for pfx, paths in ent.items():
            if not isinstance(paths, dict):
                continue
            for p in paths.get("paths") or []:
                if isinstance(p, list):
                    p = p[0] if p else {}
                total += 1
                code = ("*" if p.get("valid") else " ") + (">" if p.get("bestpath") else " ") + \
                       ("i" if p.get("pathFrom") == "internal" else " ")
                nh = (p.get("nexthops") or [{}])[0].get("ip", "")
                ipp = f"{p.get('ip', '')}/{p.get('ipLen', '')}"
                sid = ""
                if ipp in steer and p.get("pathFrom") == "internal":
                    nh, sid, path = steer[ipp]
                    sid = f"{sid} ({'SRv6-TE' if path == 'te' else 'SRv6-BE'})"
                elif p.get("pathFrom") != "internal":
                    for v in node.vrfs:
                        if local_sid.get(v):
                            sid = local_sid[v]
                body.append(f" {code}   {pfx:<52} {nh}")
                extra = []
                if p.get("extendedCommunity"):
                    extra.append(f"ExtCommunity: {p['extendedCommunity'].get('string', '')}")
                if sid:
                    extra.append(f"Prefix-sid: {sid}")
                for x in extra:
                    body.append(f"          {x}")
        body.append("")
    out.append(f" EVPN address family:")
    out.append(f"  Number of Ip Prefix Routes: {total}" if rtype == " route type prefix" else f"  Number of Routes: {total}")
    return "\n".join(out + body)


# ----------------------------------------------------------------------
# IGP 邻居


def ospf_peer(node, brief: bool) -> str:
    if not node.ospf:
        return "Info: OSPF 未配置"
    data = _vtysh_json(node.backend, "show ip ospf neighbor")
    nbrs = data.get("neighbors") or {}
    rid = (node.ospf or {}).get("router_id", "")
    out = ["", f"          OSPF Process {(node.ospf or {}).get('id', 1)} with Router ID {rid}"]
    if brief:
        out += ["                  Peer Statistic Information",
                " ----------------------------------------------------------------------------",
                " Area Id          Interface                        Neighbor id      State"]
        for nid, lst in nbrs.items():
            for n in lst:
                itf = ifname(node, (n.get("ifaceName") or "").split(":")[0])
                out.append(f" {n.get('areaId', '0.0.0.0'):<16} {itf:<32} {nid:<16} {n.get('nbrState', n.get('state', '')).split('/')[0]}")
        out.append(" ----------------------------------------------------------------------------")
        out.append(f" Total Peer(s):     {sum(len(v) for v in nbrs.values())}")
        return "\n".join(out)
    out.append("                  Neighbors")
    for nid, lst in nbrs.items():
        for n in lst:
            itf = ifname(node, (n.get("ifaceName") or "").split(":")[0])
            state = n.get("nbrState", n.get("state", "")).split("/")[0]
            out += ["", f" Area {n.get('areaId', '0.0.0.0')} interface {n.get('ifaceAddress', '')}({itf})'s neighbors",
                    f" Router ID: {nid:<16} Address: {n.get('ifaceAddress', n.get('address', ''))}",
                    f"   State: {state}  Mode:Nbr is Master  Priority: {n.get('nbrPriority', n.get('priority', 1))}",
                    f"   DR: {n.get('routerDesignatedId', '-')}  BDR: {n.get('routerDesignatedBackupId', '-')}  MTU: 0",
                    f"   Dead timer due in {int(n.get('deadTimeMsecs', 0)) // 1000} sec",
                    f"   Neighbor is up for {n.get('upTime', '-')}"]
    return "\n".join(out)


def isis_peer(node, verbose: bool) -> str:
    if not node.isis:
        return "Info: IS-IS 未配置"
    text = node.backend.vtysh("show isis neighbor" + (" detail" if verbose else ""))
    out = ["", f"                          Peer information for ISIS({node.isis.get('id', 1)})", "",
           "  System Id     Interface          Circuit Id        State HoldTime Type     PRI",
           "--------------------------------------------------------------------------------"]
    n = 0
    for line in text.splitlines():
        m = re.match(r"^\s*(\S+)\s+(\S+)\s+([12])\s+(\S+)\s+(\d+)\s+(\S+)", line)
        if not m or m.group(1) == "System":
            continue
        n += 1
        sysid = m.group(1)
        itf = ifname(node, m.group(2))
        circ = sysid if "." in sysid else sysid
        out.append(f"{sysid:<15} {itf:<18} {circ + '.01':<17} {m.group(4):<5} {m.group(5) + 's':<8} L{m.group(3):<7} --")
    out.append("")
    out.append(f"Total Peer(s): {n}")
    return "\n".join(out)


def _ospf_head(node, title: str) -> list[str]:
    o = node.ospf or {}
    return ["", f"          OSPF Process {o.get('id', 1)} with Router ID {o.get('router_id', '') or '-'}",
            f"                  {title}", ""]


def ospf_brief(node) -> str:
    """display ospf brief"""
    if not node.ospf:
        return "Info: OSPF 未配置"
    d = _vtysh_json(node.backend, "show ip ospf")
    out = _ospf_head(node, "OSPF Protocol Information")
    out += [f" RouterID: {d.get('routerId') or (node.ospf or {}).get('router_id', '-')}",
            f" Spf-schedule-interval: max {d.get('holdtimeMaxMsecs', '-')}ms, start {d.get('spfScheduleDelayMsecs', '-')}ms, "
            f"hold {d.get('holdtimeMinMsecs', '-')}ms",
            f" Number of areas in this router is {len(d.get('areas') or {})}", ""]
    for aid, a in sorted((d.get("areas") or {}).items()):
        out += [f" Area: {aid}" + ("          (Backbone)" if a.get("backbone") else ""),
                f" Interface count: {a.get('areaIfTotalCounter', 0)}  Active: {a.get('areaIfActiveCounter', 0)}"
                f"  Full peers: {a.get('nbrFullAdjacentCounter', 0)}",
                f" LSA count: {a.get('lsaNumber', 0)}  SPF executed: {a.get('spfExecutedCounter', 0)} times", ""]
    return "\n".join(out)


_OSPF_NET = {"BROADCAST": "Broadcast", "POINTOPOINT": "P2P", "POINT_TO_POINT": "P2P", "NBMA": "NBMA",
             "POINTOMULTIPOINT": "P2MP", "LOOPBACK": "P2P"}


def ospf_interface(node) -> str:
    """display ospf interface"""
    if not node.ospf:
        return "Info: OSPF 未配置"
    d = _vtysh_json(node.backend, "show ip ospf interface")
    ifs = d.get("interfaces") if isinstance(d.get("interfaces"), dict) else {
        k: v for k, v in d.items() if isinstance(v, dict) and "area" in v}
    by_area: dict[str, list] = {}
    for lx, v in ifs.items():
        if not v.get("ospfEnabled", True):
            continue
        by_area.setdefault(str(v.get("area", "0.0.0.0")).split()[0], []).append((lx, v))
    out = _ospf_head(node, "Interfaces")
    if not by_area:
        out.append(" Info: 没有接口使能 OSPF")
    for aid in sorted(by_area):
        out += [f" Area: {aid}          (MPLS TE not enabled)",
                " IP Address      Type         State    Cost    Pri   DR              BDR             Interface"]
        for lx, v in sorted(by_area[aid], key=lambda kv: ifname(node, kv[0])):
            typ = _OSPF_NET.get(str(v.get("networkType", "")).upper(), str(v.get("networkType", "-")).title())
            state = str(v.get("state", "-")).replace("DROther", "DROther").split("/")[0]
            out.append(f" {v.get('ipAddress', '-'):<15} {typ:<12} {state:<8} {v.get('cost', '-')!s:<7} "
                       f"{v.get('priority', '-')!s:<5} {v.get('drAddress', '0.0.0.0'):<15} "
                       f"{v.get('bdrAddress', '0.0.0.0'):<15} {ifname(node, lx)}")
        out.append("")
    return "\n".join(out)


_LSA_KIND = [("routerLinkStates", "Router"), ("networkLinkStates", "Network"),
             ("summaryLinkStates", "Sum-Net"), ("asbrSummaryLinkStates", "Sum-Asbr"),
             ("nssaExternalLinkStates", "NSSA"), ("asExternalLinkStates", "External")]


def _lsa_rows(lsas) -> list:
    if isinstance(lsas, dict):
        lsas = [v for v in lsas.values() if isinstance(v, dict)]
    return lsas if isinstance(lsas, list) else []


def ospf_lsdb(node) -> str:
    """display ospf lsdb"""
    if not node.ospf:
        return "Info: OSPF 未配置"
    d = _vtysh_json(node.backend, "show ip ospf database")
    out = _ospf_head(node, "Link State Database")
    hdr = " Type      LinkState ID    AdvRouter          Age  Len   Sequence   Metric"

    def row(kind, l):
        seq = str(l.get("sequenceNumber", "-")).replace("0x", "")
        metric = l.get("metric", l.get("metricType", "-") if kind == "External" else "-")
        return (f" {kind:<9} {l.get('lsId', '-'):<15} {l.get('advertisedRouter', '-'):<18} "
                f"{l.get('lsaAge', '-')!s:<4} {l.get('length', '-')!s:<5} {seq:<10} {metric!s:>6}")

    areas = d.get("areas") or {}
    for aid in sorted(areas):
        a = areas[aid]
        out += [f"                          Area: {aid}", hdr]
        for key, kind in _LSA_KIND[:-1]:
            for l in _lsa_rows(a.get(key)):
                out.append(row(kind, l))
        out.append("")
    ext = _lsa_rows(d.get("asExternalLinkStates"))
    if ext:
        out += ["                 AS External Database", hdr] + [row("External", l) for l in ext] + [""]
    if not areas and not ext:
        out.append(" Info: 链路状态数据库为空")
    return "\n".join(out)


_OSPF_RT = {"N": "Transit", "N IA": "Inter-area", "N E1": "Type1", "N E2": "Type2", "N T": "Transit"}


def ospf_routing(node) -> str:
    """display ospf routing"""
    if not node.ospf:
        return "Info: OSPF 未配置"
    d = _vtysh_json(node.backend, "show ip ospf route")
    rid = (node.ospf or {}).get("router_id", "-")
    out = _ospf_head(node, "Routing Tables")
    out += [" Routing for Network",
            " Destination        Cost  Type       NextHop         AdvRouter       Area"]
    n = 0
    for pfx in sorted((k for k in d if "/" in k), key=_pfx_key):
        v = d[pfx]
        typ = _OSPF_RT.get(str(v.get("routeType", "N")).strip(), "Stub")
        for nh in v.get("nexthops") or [{}]:
            gw = (nh.get("ip") or "").strip()
            if not gw:
                gw = _local_addr(node, nh.get("directlyAttachedTo", nh.get("via", "")), pfx) or "0.0.0.0"
            out.append(f" {pfx:<18} {v.get('cost', '-')!s:<5} {typ:<10} {gw:<15} "
                       f"{nh.get('advertisedRouter', v.get('advertisedRouter', rid)):<15} {v.get('area', '-')}")
            n += 1
    out += ["", f" Total Nets: {n}"]
    return "\n".join(out)


def isis_lsdb(node) -> str:
    """display isis lsdb：从路由协议模块的数据库表头逐行换成华为列"""
    if not node.isis:
        return "Info: IS-IS 未配置"
    text = node.backend.vtysh("show isis database")
    out = ["", f"                        Database information for ISIS({node.isis.get('id', 1)})",
           "                        --------------------------------"]
    total = 0
    for line in text.splitlines():
        m = re.search(r"Level-([12]) link-state database", line, re.I)
        if m:
            out += ["", f"                          Level-{m.group(1)} Link State Database", "",
                    "LSPID                 Seq Num      Checksum      Holdtime      Length  ATT/P/OL",
                    "-------------------------------------------------------------------------------"]
            continue
        m = re.match(r"^\s*(\S+-\d\d)\s+(\*)?\s*(\d+)\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(\d+)\s+(\S+)", line)
        if m:
            lsp = m.group(1) + ("*" if m.group(2) else "")
            out.append(f"{lsp:<21} {m.group(4):<12} {m.group(5):<13} {m.group(6):<13} {m.group(3):<7} {m.group(7)}")
            total += 1
    out += ["", f"Total LSP(s): {total}",
            "    *(In TLV)-Leaking Route, *(By LSPID)-Self LSP, +-Self LSP(Extended),",
            "           ATT-Attached, P-Partition, OL-Overload"]
    return "\n".join(out)


def isis_route(node) -> str:
    """display isis route：IS-IS 学到并选中的路由"""
    if not node.isis:
        return "Info: IS-IS 未配置"
    data = _vtysh_json(node.backend, "show ip route isis")
    out = ["", f"                         Route information for ISIS({node.isis.get('id', 1)})",
           "                         -----------------------------", "",
           f"                        ISIS({node.isis.get('id', 1)}) Forwarding Table",
           "                        --------------------------------", "",
           "IPV4 Destination     IntCost    ExtCost ExitInterface     NextHop         Flags",
           "-------------------------------------------------------------------------------"]
    n = 0
    for pfx in sorted(data, key=_pfx_key):
        for e in data[pfx]:
            if not e.get("selected"):
                continue
            for nh in e.get("nexthops") or [{}]:
                out.append(f"{pfx:<20} {e.get('metric', 0)!s:<10} {'NULL':<7} "
                           f"{ifname(node, nh.get('interfaceName', '')) or '-':<17} {nh.get('ip', 'Direct'):<15} "
                           f"{'A/-/-/-' if e.get('installed') else '-/-/-/-'}")
                n += 1
    out += ["", "     Flags: D-Direct, A-Added to URT, L-Advertised in LSPs, S-IGP Shortcut,",
            "            U-Up/Down Bit Set, LP-Local Prefix-Sid", f"Total Route(s): {n}"]
    return "\n".join(out)


def bfd_session(node, verbose: bool = False) -> str:
    """display bfd session all"""
    data = _vtysh_json(node.backend, "show bfd peers")
    peers = data if isinstance(data, list) else (data.get("peers") or [])
    out = ["(w): State in WTR ", "(*): State is invalid",
           "-" * 78,
           "Local      Remote     PeerIpAddr      State     Type        InterfaceName",
           "-" * 78]
    up = down = 0
    for p in peers:
        st = str(p.get("status", "down")).capitalize()
        up += st == "Up"
        down += st != "Up"
        typ = "M_IP_PEER" if p.get("multihop") else "S_IP_PEER"
        out.append(f"{p.get('id', '-')!s:<10} {p.get('remote-id', '-')!s:<10} {p.get('peer', '-'):<15} {st:<9} "
                   f"{typ:<11} {ifname(node, p.get('interface', '')) or '-'}")
        if verbose:
            out.append(f"    Min Tx Interval: {p.get('transmit-interval', '-')} ms  Min Rx Interval: "
                       f"{p.get('receive-interval', '-')} ms  Detect Mult: {p.get('detect-multiplier', '-')}  "
                       f"Diagnostic: {p.get('diagnostic', '-')}")
    out += ["-" * 78, f"     Total UP/DOWN Session Number : {up}/{down}"]
    return "\n".join(out)


def _vpn_afs(node, name: str) -> list[tuple[str, dict]]:
    """VPN 实例各地址族实际生效的 RD / VPN Target（实例视图通用配置 + 地址族自己的）"""
    v = node.vrfs[name]
    fams = ["ipv4"] + (["ipv6"] if v.get("af6") is not None else [])
    return [(f, node.vpn_af_eff(name, f)) for f in fams]


def vpn_instance(node, verbose: bool) -> str:
    """display ip vpn-instance [verbose]：按地址族列出生效的 RD、VPN Target"""
    if not node.vrfs:
        return "Info: 没有配置 VPN 实例"
    if not verbose:
        rows = [f" Total VPN-Instances configured : {len(node.vrfs)}", "",
                "  VPN-Instance Name               RD                    Address-family"]
        for name in sorted(node.vrfs):
            for fam, eff in _vpn_afs(node, name):
                rows.append(f"  {name:<31} {eff['rd'] or '-':<21} {'IPv4' if fam == 'ipv4' else 'IPv6'}")
        return "\n".join(rows)
    rows = [f" Total VPN-Instances configured : {len(node.vrfs)}"]
    for name, v in sorted(node.vrfs.items()):
        ifs = ", ".join(k for k, st in node.ifs.items() if st.get("vrf") == name) or "-"
        rows += ["", f" VPN-Instance Name and ID : {name}, {v.get('table') or '-'}", f"  Interfaces : {ifs}"]
        for fam, eff in _vpn_afs(node, name):
            exp = list(dict.fromkeys(list(eff.get("rt_export") or []) + list(eff.get("evpn_rt_export") or [])))
            imp = list(dict.fromkeys(list(eff.get("rt_import") or []) + list(eff.get("evpn_rt_import") or [])))
            own = v if fam == "ipv4" else v.get("af6") or {}
            rows += [f"  Address family {fam}",
                     f"  Route Distinguisher : {eff['rd'] or '-（未配置，地址族不可用）'}",
                     f"  Export VPN Targets :  {' '.join(exp) or '-'}",
                     f"  Import VPN Targets :  {' '.join(imp) or '-'}",
                     f"  Import Route Policy : {own.get('import_policy') or v.get('import_policy') or '-'}",
                     f"  Tunnel Policy : {('SRv6-TE color ' + str(v['color'])) if v.get('color') else 'SRv6-BE'}"]
    return "\n".join(rows)


# ----------------------------------------------------------------------
# 接口


def interface_brief(node) -> str:
    oper = vpp_ifs(node)
    out = ["PHY: Physical", "*down: administratively down", "(l): loopback", "(s): spoofing",
           "(b): BFD down", "(e): ETHOAM down", "(d): Dampening Suppressed",
           "InUti/OutUti: input utility/output utility",
           "Interface                   PHY   Protocol  InUti OutUti   inErrors  outErrors"]
    for name in _if_order(node):
        st = node.ifs[name]
        o = oper.get(name, {})
        phy = "*down" if not st.get("admin_up", True) else o.get("oper", "down")
        proto = "up(l)" if st.get("kind") == "loopback" else ("up" if phy == "up" and (st.get("ipv4") or st.get("ipv6")) else ("down" if phy != "up" else "up"))
        out.append(f"{name:<27} {phy:<5} {proto:<9} {'0%':>5} {'0%':>6} {o.get('rx_err', 0):>10} {o.get('tx_err', 0):>10}")
    return "\n".join(out)


def _if_order(node) -> list[str]:
    def k(n):
        m = re.match(r"([A-Za-z-]+)(\d+)?/?(\d+)?/?(\d+)?\.?(\d+)?", n)
        if not m:
            return (n, 0, 0, 0, 0)
        return (m.group(1), *(int(x or 0) for x in m.groups()[1:]))
    return sorted(node.ifs, key=k)


def ip_interface_brief(node, v6: bool) -> str:
    oper = vpp_ifs(node)
    rows = []
    up_phy = down_phy = up_pro = down_pro = 0
    for name in _if_order(node):
        st = node.ifs[name]
        o = oper.get(name, {})
        phy = "*down" if not st.get("admin_up", True) else ("up" if st.get("kind") == "loopback" else o.get("oper", "down"))
        addr = st.get("ipv6" if v6 else "ipv4") or ""
        pro = "up(s)" if st.get("kind") == "loopback" else ("up" if phy == "up" and addr else "down")
        up_phy += phy == "up"
        down_phy += phy != "up"
        up_pro += pro.startswith("up")
        down_pro += not pro.startswith("up")
        if v6:
            rows.append(f"{name:<33} {phy:<10} {pro}")
            if addr:
                rows.append(f"[IPv6 Address] {addr}")
            else:
                rows.append("[IPv6 Address] Unassigned")
        else:
            rows.append(f"{name:<33} {addr or 'unassigned':<20} {phy:<10} {pro:<9} {st.get('vrf') or '--'}")
    head = ["*down: administratively down", "^down: standby", "(l): loopback", "(s): spoofing", "(E): E-Trunk down",
            f"The number of interface that is UP in Physical is {up_phy}",
            f"The number of interface that is DOWN in Physical is {down_phy}",
            f"The number of interface that is UP in Protocol is {up_pro}",
            f"The number of interface that is DOWN in Protocol is {down_pro}", ""]
    if v6:
        head.append("Interface                         Physical   Protocol")
    else:
        head.append("Interface                         IP Address/Mask      Physical   Protocol  VPN")
    return "\n".join(head + rows)


def interface_detail(node, names: list[str]) -> str:
    oper = vpp_ifs(node)
    from .oam import local_now

    now = local_now(getattr(node, "oam", None)).strftime("%Y-%m-%d %H:%M:%S")
    blocks = []
    for name in names:
        st = node.ifs[name]
        o = oper.get(name, {})
        admin = st.get("admin_up", True)
        phy = "UP" if (admin and (o.get("oper") == "up" or st.get("kind") == "loopback")) else (
            "Administratively DOWN" if not admin else "DOWN")
        proto = "UP" if phy == "UP" and (st.get("ipv4") or st.get("ipv6") or st.get("kind") == "loopback") else "DOWN"
        mtu = st.get("mtu") or o.get("l3mtu") or 1500
        lines = [f"{name} current state : {phy} (ifindex: {o.get('ifindex', '-')})",
                 f"Line protocol current state : {proto}{' (spoofing)' if st.get('kind') == 'loopback' else ''}",
                 f"Description: {st.get('description') or ''}",
                 f"Route Port,The Maximum Transmit Unit is {mtu}"]
        if st.get("vrf"):
            lines.append(f"Binding vpn-instance: {st['vrf']}")
        if st.get("ipv4"):
            lines.append(f"Internet Address is {st['ipv4']}")
            for s_ in st.get("ipv4_sub") or []:
                lines.append(f"Internet Address is {s_} Sub")
        else:
            lines.append("Internet protocol processing : disabled")
        if st.get("ipv6"):
            lines.append(f"IPv6 Address is {st['ipv6']}")
        if o.get("mac"):
            lines.append(f"IP Sending Frames' Format is PKTFMT_ETHNT_2, Hardware address is {hwmac(o['mac'])}")
        if st.get("kind") == "ge":
            lines.append(f"Speed : {st.get('speed') or o.get('speed') or 'AUTO'},  Loopback: NONE")
            lines.append(f"Duplex: {(st.get('duplex') or 'FULL').upper()},  Negotiation: ENABLE")
        lines.append(f"Current system time: {now}")
        lines += [f"    Input:  {o.get('rx_pkts', 0)} packets, {o.get('rx_bytes', 0)} bytes",
                  f"            {o.get('rx_err', 0)} errors, {o.get('drops', 0)} drops, {o.get('punt', 0)} punt",
                  f"    Output: {o.get('tx_pkts', 0)} packets, {o.get('tx_bytes', 0)} bytes",
                  f"            {o.get('tx_err', 0)} errors"]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def ip_interface(node, name: str) -> str:
    st = node.ifs[name]
    o = vpp_ifs(node).get(name, {})
    phy = "UP" if st.get("admin_up", True) and (o.get("oper") == "up" or st.get("kind") == "loopback") else "DOWN"
    lines = [f"{name} current state : {phy}", f"Line protocol current state : {'UP' if phy == 'UP' and st.get('ipv4') else 'DOWN'}",
             f"The Maximum Transmit Unit : {st.get('mtu') or o.get('l3mtu') or 1500} bytes",
             f"input packets : {o.get('ip4', 0)}, bytes : {o.get('rx_bytes', 0)}, multicasts : 0",
             f"output packets : {o.get('tx_pkts', 0)}, bytes : {o.get('tx_bytes', 0)}, multicasts : 0",
             "Directed-broadcast packets:", " received packets:            0, sent packets:             0",
             " forwarded packets:           0, dropped packets:          0"]
    if st.get("ipv4"):
        net = ipaddress.ip_interface(st["ipv4"]).network
        lines += [f"Internet Address is {st['ipv4']}", f"Broadcast address : {net.broadcast_address}"]
    else:
        lines.append("Internet protocol processing : disabled")
    lines.append(f"TTL being 1 packet number: 0")
    lines.append(f"TTL invalid packet number: 0")
    if st.get("vrf"):
        lines.append(f"Binding vpn-instance : {st['vrf']}")
    return "\n".join(lines)


def ipv6_interface(node, name: str) -> str:
    """display ipv6 interface：链路本地地址、加入的组播组取自转发面，ND/RA 参数取自配置"""
    from . import ipv6nd

    st = node.ifs[name]
    o = vpp_ifs(node).get(name, {})
    raw = ""
    vif = st.get("vpp") or ""
    if not vif:
        try:
            from .ports import parse_interface

            vif = node.spec_for(name)["vpp"] if hasattr(node, "spec_for") else parse_interface(name).get("vpp", "")
        except Exception:  # noqa: BLE001
            vif = ""
    if vif:
        raw = node.backend.vpp(f"show ip6 interface {vif}") or ""
    lls, groups, sect = [], [], ""
    for line in raw.splitlines():
        t = line.strip()
        if t.startswith("Link-local"):
            sect = "ll"
        elif t.startswith("Joined group"):
            sect = "grp"
        elif t.startswith("Global unicast"):
            sect = "glb"
        elif t and ":" in t and " " not in t:
            if sect == "ll":
                lls.append(t.split("/")[0])
            elif sect == "grp":
                groups.append(t.upper())
        elif t:
            sect = ""
    enabled = bool(st.get("ipv6") or st.get("ipv6_enable") or lls)
    if not lls and o.get("mac") and enabled:
        h = o["mac"].split(":")
        b0 = int(h[0], 16) ^ 2
        lls = [str(ipaddress.IPv6Address(f"fe80::{b0:02x}{h[1]}:{h[2]}ff:fe{h[3]}:{h[4]}{h[5]}"))]
    up = o.get("oper") == "up" or st.get("kind") == "loopback"
    lines = [f"{name} current state : {'UP' if up else 'DOWN'}",
             f"IPv6 protocol current state : {'UP' if enabled and up else 'DOWN'}",
             f"IPv6 is {'enabled' if enabled else 'disabled'}, link-local address is {(lls[0].upper() if lls else '-')}",
             "  Global unicast address(es):"]
    if st.get("ipv6"):
        net = ipaddress.ip_interface(st["ipv6"]).network
        lines.append(f"    {st['ipv6'].split('/')[0].upper()}, subnet is {str(net).upper()}")
    lines.append("  Joined group address(es):")
    lines += [f"    {g}" for g in groups] or ["    -"]
    lines.append(f"  MTU is {st.get('mtu') or o.get('l3mtu') or 1500} bytes")
    if st.get("kind") != "loopback":
        lines += ipv6nd.display_lines(node, name)
    return "\n".join(lines)


# ----------------------------------------------------------------------
# ARP / ND


def _neighbors(node, v6: bool) -> list[dict]:
    """转发面邻居表。Time 列是该表项最后一次更新的转发面时刻（不是年龄），年龄 = 当前时刻 - Time"""
    text = node.backend.vpp("show ip6 neighbors" if v6 else "show ip4 neighbors")
    if not text or "unknown" in text.lower():
        text = node.backend.vpp("show ip neighbors")
    m = re.search(r"Time now ([\d.]+)", node.backend.vpp("show clock") or "")
    now = float(m.group(1)) if m else None
    out = []
    for line in text.splitlines():
        m = re.match(r"^\s*([\d.]+)\s+(\S+)\s+([A-Z]*)\s+([0-9a-f:]{17})\s+(\S+)", line)
        if not m:
            continue
        ip = m.group(2)
        if (":" in ip) != v6:
            continue
        t = float(m.group(1))
        out.append({"age": max(0.0, now - t) if now is not None else t, "ip": ip, "flags": m.group(3),
                    "mac": m.group(4), "if": ifname(node, m.group(5))})
    return out


def arp(node, w: list[str]) -> str:
    vrf = ""
    only_if = ""
    if w[:1] == ["vpn-instance"] and len(w) > 1:
        vrf = w[1]
    if w[:1] == ["interface"] and len(w) > 1:
        from .ports import parse_interface

        only_if = parse_interface(w[1])["huawei"]
    dyn_only = w[:1] == ["dynamic"]
    static_only = w[:1] == ["static"]
    oper = vpp_ifs(node)
    rows = []
    n_if = n_dyn = n_st = 0
    if not dyn_only:
        for name in _if_order(node):
            st = node.ifs[name]
            if not st.get("ipv4") or st.get("kind") == "loopback":
                continue
            if vrf and st.get("vrf") != vrf or only_if and name != only_if:
                continue
            n_if += 1
            if not static_only:
                rows.append(f"{st['ipv4'].split('/')[0]:<15} {hwmac(oper.get(name, {}).get('mac', '')):<15} {'':<9} "
                            f"{'I -':<11} {name:<14} {st.get('vrf') or ''}")
    if not static_only:
        for n in _neighbors(node, False):
            st = node.ifs.get(n["if"], {})
            if vrf and st.get("vrf") != vrf or only_if and n["if"] != only_if:
                continue
            static = "S" in n["flags"]
            n_st += static
            n_dyn += not static
            from .startup import ARP_AGE

            exp = "" if static else str(max(0, -(-(ARP_AGE - int(n["age"])) // 60)))  # 剩余分钟，向上取整
            rows.append(f"{n['ip']:<15} {hwmac(n['mac']):<15} {exp:<9} {('S--' if static else 'D-0'):<11} "
                        f"{n['if']:<14} {st.get('vrf') or ''}")
    out = ["IP ADDRESS      MAC ADDRESS     EXPIRE(M) TYPE        INTERFACE      VPN-INSTANCE",
           "                                          VLAN ",
           "------------------------------------------------------------------------------"]
    out += rows
    out += ["------------------------------------------------------------------------------",
            f"Total:{n_if + n_dyn + n_st:<10}Dynamic:{n_dyn:<8}Static:{n_st:<5}Interface:{n_if}"]
    return "\n".join(out)


def ipv6_neighbors(node) -> str:
    out = []
    for n in _neighbors(node, True):
        st = node.ifs.get(n["if"], {})
        out += ["-" * 79,
                f"IPv6 Address : {n['ip']}",
                f"Link-layer   : {hwmac(n['mac']):<30}State : {'STALE' if n['age'] > 30 else 'REACH'}",
                f"Interface    : {n['if']:<30}Age   : {int(n['age'])}",
                f"VLAN         : -{'':<29}CEVLAN: -",
                f"VPN name     : {st.get('vrf') or '':<30}Is Router: TRUE",
                f"Secure FLAG  : UN-SECURE"]
    out += ["-" * 79, f"Total: {len(_neighbors(node, True))}    Dynamic: {len(_neighbors(node, True))}    Static: 0"]
    return "\n".join(out)


# ----------------------------------------------------------------------
# 设备


def version(node) -> str:
    import platform

    from . import facade

    v = facade.versions(node)
    up = time.time() - _ne_start(node)
    return "\n".join([
        "WhiteBox Versatile Routing Platform Software",
        f"WhiteBox-NE Software, Version {__import__('ge_ne').__version__}",
        "Copyright (C) Unitechs. All rights reserved.",
        f"{node.sysname} uptime is {_dur(up)}",
        f"Host uptime is {_dur(_uptime())}",
        "",
        "Module versions:",
        f"  RM   路由管理模块 : {v['rm'] or '-'}",
        f"  FWD  转发模块     : {v['fwd'] or '-'}",
        f"  MGMT 管理模块     : {__import__('ge_ne').__version__}",
        f"Architecture  : {platform.machine()}  Kernel: {platform.release()}",
        f"Edition       : {'安全款（安全 License 已生效）' if node.profile.is_security else '基础款（未激活安全 License）'}",
    ])


def clock(node=None) -> str:
    """按 clock timezone 配置显示（与华为一致：显示本地时间与时区名、偏移）"""
    tz = ((getattr(node, "oam", None) or {}).get("timezone") if node is not None else None) or None
    if tz:
        sec = int(tz.get("offset", 0))
        zone = datetime.timezone(datetime.timedelta(seconds=sec))
        now = datetime.datetime.now(zone)
        name = tz.get("name") or "UTC"
    else:
        now = datetime.datetime.now().astimezone()
        name = "Default Zone Name"
    off = now.strftime("%z")
    return "\n".join([now.strftime("%Y-%m-%d %H:%M:%S") + f"{off[:3]}:{off[3:]}", now.strftime("%A"),
                      f"Time Zone({name}) : UTC{off[:3]}:{off[3:]}"])


def _cpu_pct() -> float:
    def snap():
        v = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
        return sum(v), v[3] + (v[4] if len(v) > 4 else 0)
    t1, i1 = snap()
    time.sleep(0.2)
    t2, i2 = snap()
    return 100.0 * (1 - (i2 - i1) / max(1, t2 - t1))


def cpu_usage(node) -> str:
    pct = _cpu_pct()
    la = os.getloadavg()
    vec = ""
    rt = node.backend.vpp("show runtime")
    m = re.search(r"vector rates in ([\d.e+-]+), out ([\d.e+-]+)", rt)
    if m:
        vec = f"Data plane vector rate: in {m.group(1)}, out {m.group(2)} pkts/s"
    return "\n".join([
        f"CPU Usage Stat. Cycle: 60 (Second)",
        f"CPU Usage            : {pct:.0f}% Max: {pct:.0f}%",
        f"CPU Usage Stat. Time : {datetime.datetime.now().strftime('%Y-%m-%d  %H:%M:%S')}",
        f"CPU utilization for five seconds: {pct:.0f}%: one minute: {min(100, la[0] * 100 / os.cpu_count()):.0f}%: "
        f"five minutes: {min(100, la[1] * 100 / os.cpu_count()):.0f}%",
        f"Number of CPUs: {os.cpu_count()}  (VPP 主线程为轮询模式，占满一个核属正常)",
        vec,
    ]).rstrip()


def memory_usage(node) -> str:
    mi = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, v = line.split(":", 1)
        mi[k] = int(v.split()[0])
    total = mi.get("MemTotal", 0)
    avail = mi.get("MemAvailable", mi.get("MemFree", 0))
    used = total - avail
    heap = ""
    m = re.search(r"total: ([\d.]+\w), used: ([\d.]+\w)", node.backend.vpp("show memory main-heap"))
    if m:
        heap = f"Data plane main heap: total {m.group(1)}, used {m.group(2)}"
    return "\n".join([
        f"System Total Memory Is: {total * 1024} bytes",
        f"Total Memory Used Is: {used * 1024} bytes",
        f"Memory Using Percentage Is: {100 * used // max(1, total)}%",
        heap,
    ]).rstrip()


# ----------------------------------------------------------------------
# SRv6


def srv6_locator(node, name: str = "") -> str:
    locs = node.srv6.get("locators") or {}
    if not locs and node.srv6.get("locator"):
        locs = {node.srv6["locator"]: {"prefix": node.srv6.get("prefix", ""), "static": 0, "opcodes": node.srv6.get("opcodes", [])}}
    frr = node.backend.vtysh("show segment-routing srv6 locator")
    out = ["Locator Configuration Table", "---------------------------"]
    for i, (ln, loc) in enumerate(locs.items(), 1):
        if name and ln != name:
            continue
        pfx = loc.get("prefix", "")
        addr, _, plen = pfx.partition("/")
        up = re.search(rf"^{re.escape(ln)}\s+\d+\s+\S+\s+(\S+)", frr, re.M)
        out += [f"LocatorName   : {ln:<20} LocatorID     : {i}", f"IPv6Prefix    : {addr:<20} PrefixLength  : {plen}",
                f"StaticLength  : {loc.get('static') or 0:<20} Reference     : {len(loc.get('opcodes') or [])}",
                f"Default       : {'N':<20} ArgsLength    : 0",
                f"Status        : {up.group(1) if up else 'Up'}", ""]
    out.append(f"Total Locator(s): {len(locs) if not name else sum(1 for x in locs if x == name)}")
    return "\n".join(out)


# ----------------------------------------------------------------------
# 分发


def handle(shell, what: str) -> str | None:
    n = shell.node
    w = what.split()
    if not w:
        return None
    try:
        if w[0] == "version":
            return version(n)
        if w[0] == "clock":
            return clock(n)
        if w[0] == "cpu-usage":
            return cpu_usage(n)
        if w[0] == "memory-usage":
            return memory_usage(n)
        if w[:2] == ["ip", "routing-table"]:
            return routing_table(n, w[2:], False)
        if w[:2] == ["ipv6", "routing-table"]:
            return routing_table(n, w[2:], True)
        if w[:2] == ["bgp", "peer"]:
            return bgp_peer(n, "ipv4 unicast", "")
        if w[:3] == ["bgp", "ipv6", "peer"]:
            return bgp_peer(n, "ipv6 unicast", "Address Family:IPv6 Unicast")
        if w[:3] == ["bgp", "evpn", "peer"]:
            return bgp_peer(n, "l2vpn evpn", "Address Family:L2VPN EVPN")
        if w[:2] in (["bgp", "vpnv4"], ["bgp", "vpnv6"]) and len(w) >= 4:
            fam = "ipv6" if w[1] == "vpnv6" else "ipv4"
            vrf = w[3] if w[2] == "vpn-instance" and len(w) >= 5 else ""
            if w[-1] == "peer":
                return bgp_vpn_peer(n, fam, vrf)
            if w[-1] == "routing-table":
                return bgp_vpn_routes(n, fam, vrf)
        if w[:2] == ["bgp", "routing-table"]:
            return bgp_routes(n, "ipv4 unicast")
        if w[:3] == ["bgp", "ipv6", "routing-table"]:
            return bgp_routes(n, "ipv6 unicast")
        if w[:3] == ["bgp", "evpn", "all"] and "routing-table" in w:
            return bgp_evpn_routes(n, w)
        if w[:2] == ["ospf", "peer"]:
            return ospf_peer(n, "brief" in w)
        if w[:2] == ["isis", "peer"]:
            return isis_peer(n, "verbose" in w)
        if w[:2] == ["isis", "lsdb"]:
            return isis_lsdb(n)
        if w[:2] == ["isis", "route"]:
            return isis_route(n)
        if w[:2] == ["ospf", "lsdb"]:
            return ospf_lsdb(n)
        if w[:2] == ["ospf", "interface"]:
            return ospf_interface(n)
        if w[:2] == ["ospf", "routing"]:
            return ospf_routing(n)
        if w in (["ospf"], ["ospf", "brief"]):
            return ospf_brief(n)
        if w[:1] == ["ospfv3"]:
            from .ospfv3 import display as _o3_display

            r = _o3_display(n, w)
            if r is not None:
                return r
        if w[:2] == ["bfd", "session"] or w == ["bfd"]:
            return bfd_session(n, "verbose" in w)
        if w in (["ip", "vpn-instance"], ["ip", "vpn-instance", "verbose"]):
            return vpn_instance(n, "verbose" in w)
        if w == ["interface", "brief"]:
            return interface_brief(n)
        if w == ["interface"]:
            return interface_detail(n, _if_order(n))
        if w[0] == "interface" and len(w) >= 2:
            from .ports import parse_interface

            names = []
            for tok in [" ".join(w[1:])]:
                try:
                    names.append(parse_interface(tok)["huawei"])
                except ValueError as exc:
                    return f"Error: {exc}"
            if names[0] not in n.ifs:
                return f"Error: The interface {names[0]} does not exist."
            return interface_detail(n, names)
        if w[:3] == ["ip", "interface", "brief"]:
            return ip_interface_brief(n, False)
        if w[:3] == ["ipv6", "interface", "brief"]:
            return ip_interface_brief(n, True)
        if w[:2] in (["ip", "interface"], ["ipv6", "interface"]) and len(w) >= 3:
            from .ports import parse_interface

            try:
                name = parse_interface(" ".join(w[2:]))["huawei"]
            except ValueError as exc:
                return f"Error: {exc}"
            if name not in n.ifs:
                return f"Error: The interface {name} does not exist."
            return ip_interface(n, name) if w[0] == "ip" else ipv6_interface(n, name)
        if w[0] == "arp":
            return arp(n, w[1:] if w[1:2] != ["all"] else [])
        if w[:2] == ["ipv6", "neighbors"]:
            return ipv6_neighbors(n)
        if w[:3] == ["segment-routing", "ipv6", "locator"]:
            return srv6_locator(n, w[3] if len(w) > 3 else "")
    except Exception as exc:  # noqa: BLE001
        return f"Error: 读取运行状态失败: {exc}"
    return None


def _local_ts(node, iso: str) -> str:
    """告警时间（UTC ISO）按 clock timezone 转成本地时间显示"""
    try:
        t = datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return iso or "-"
    tz = ((getattr(node, "oam", None) or {}).get("timezone") if node is not None else None) or None
    zone = datetime.timezone(datetime.timedelta(seconds=int(tz.get("offset", 0)))) if tz else None
    return t.astimezone(zone).strftime("%Y-%m-%d %H:%M:%S")


def alarm_active(node) -> str:

    from . import alarms

    data = alarms.read(node.root)
    if not data:
        return "Info: 当前无活动告警"
    rows = ["Sequence  Severity  Date Time            AlarmName                Description",
            "-" * 96]
    for i, (k, v) in enumerate(sorted(data.items(), key=lambda kv: kv[1].get("ts") or ""), 1):
        rows.append(f"{i:<9} {str(v.get('severity') or '-').capitalize():<9} {_local_ts(node, v.get('ts')):<20} "
                    f"{k:<24} {_plane(v.get('text') or '')}")
    rows.append(f"Total {len(data)} active alarm(s)")
    return "\n".join(rows)


def alarm_history(node, limit: int = 50) -> str:
    import json as _json

    path = node.root / "alarm-history.jsonl"
    events = []
    if path.exists():
        for ln in path.read_text(encoding="utf-8").splitlines():
            try:
                events.append(_json.loads(ln))
            except ValueError:
                continue
    if not events:
        return "Info: 没有历史告警记录"
    events = events[-limit:]
    rows = ["Sequence  Event    Severity  Date Time            AlarmName                Description",
            "-" * 104]
    for e in events:
        rows.append(f"{e.get('seq', '-'):<9} {('Raise' if e.get('event') == 'raise' else 'Clear'):<8} "
                    f"{str(e.get('severity') or '-').capitalize():<9} {_local_ts(node, e.get('ts')):<20} "
                    f"{e.get('key', ''):<24} {_plane(e.get('text') or '')}")
    rows.append(f"Total {len(events)} record(s)（最近 {limit} 条）")
    return "\n".join(rows)
