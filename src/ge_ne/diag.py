"""华为 ping / tracert。

参数与输出按华为 VRP 的习惯；探测本身由 VPP cpbridge 插件的 `cpb probe` 在指定
FIB 表里发出（支持 VPN 实例、TTL、TOS、DF、指定源），回包在 VPP 里按会话收。

ping [ip] [-a src] [-c count] [-f] [-h ttl] [-i if] [-m interval] [-s size]
     [-t timeout] [-tos tos] [-q] [-vpn-instance name] host
ping ipv6 [同上，-h 为 hop-limit] host
tracert [-a src] [-f first-ttl] [-m max-ttl] [-p port] [-q probes] [-w timeout]
        [-vpn-instance name] host
tracert ipv6 [同上] host
"""

from __future__ import annotations

import ipaddress
import re

from .ports import parse_interface

_PING_OPTS = {
    "-a": ("src", str), "-c": ("count", int), "-h": ("ttl", int), "-i": ("intf", str),
    "-m": ("interval", int), "-s": ("size", int), "-t": ("timeout", int),
    "-tos": ("tos", int), "-vpn-instance": ("vpn", str), "-p": ("pattern", str),
}
_PING_FLAGS = {"-f": "df", "-q": "quiet", "-n": "numeric", "-r": "record", "-v": "verbose", "-d": "debug"}
_TRACERT_OPTS = {
    "-a": ("src", str), "-f": ("first", int), "-m": ("max", int), "-p": ("port", int),
    "-q": ("probes", int), "-w": ("timeout", int), "-vpn-instance": ("vpn", str),
    "-i": ("intf", str), "-tos": ("tos", int),
}
_RANGES = {
    "count": (1, 4294967295), "ttl": (1, 255), "interval": (1, 10000), "size": (20, 8100),
    "timeout": (0, 65535), "tos": (0, 255), "first": (1, 255), "max": (1, 255),
    "port": (1, 65535), "probes": (1, 65535),
}


class DiagError(ValueError):
    pass


def _parse(args: list[str], opts: dict, flags: dict) -> dict:
    out: dict = {"ipv6": False}
    i = 0
    if args and args[0] in ("ip", "ipv6"):
        out["ipv6"] = args[0] == "ipv6"
        i = 1
    host = ""
    while i < len(args):
        a = args[i]
        if a in opts:
            if i + 1 >= len(args):
                raise DiagError(f"Error: Incomplete command found at '^' position. ({a} 后缺少参数)")
            key, typ = opts[a]
            try:
                val = typ(args[i + 1])
            except ValueError:
                raise DiagError(f"Error: Wrong parameter found at '^' position. ({a} {args[i + 1]})")
            if key in _RANGES:
                lo, hi = _RANGES[key]
                if not lo <= val <= hi:
                    raise DiagError(f"Error: {a} 取值范围 {lo}-{hi}")
            out[key] = val
            i += 2
        elif a in flags:
            out[flags[a]] = True
            i += 1
        elif a.startswith("-"):
            raise DiagError(f"Error: Unrecognized command found at '^' position. ({a})")
        else:
            if host:
                raise DiagError("Error: Too many parameters found at '^' position.")
            host = a
            i += 1
    if not host:
        raise DiagError("Error: Incomplete command found at '^' position.")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        raise DiagError(f"Error: 无法解析主机 {host}（不支持域名解析，请输入 IP 地址）")
    if out["ipv6"] and addr.version != 6:
        raise DiagError("Error: ping ipv6 / tracert ipv6 需要 IPv6 地址")
    if not out["ipv6"] and addr.version == 6:
        out["ipv6"] = True
    out["host"] = str(addr)
    return out


def parse_ping(args: list[str]) -> dict:
    return _parse(args, _PING_OPTS, _PING_FLAGS)


def parse_tracert(args: list[str]) -> dict:
    return _parse(args, _TRACERT_OPTS, {})


def _probe_base(node, o: dict) -> str:
    """把 vpn / -a / -i 换成 cpb probe 的 table-id / src / source"""
    parts = [f"cpb probe {o['host']}"]
    vpn = o.get("vpn")
    if vpn:
        if vpn not in node.vrfs:
            raise DiagError(f"Error: The VPN instance {vpn} does not exist.")
        parts.append(f"table-id {node.vrfs[vpn]['table']}")
    if o.get("intf"):
        try:
            spec = parse_interface(o["intf"])
        except ValueError as exc:
            raise DiagError(f"Error: {exc}")
        st = node.ifs.get(spec["huawei"])
        if not st:
            raise DiagError(f"Error: 接口 {spec['huawei']} 不存在")
        if (st.get("vrf") or "") != (vpn or ""):
            raise DiagError(f"Error: 接口 {spec['huawei']} 不在 {'VPN 实例 ' + vpn if vpn else '公网'}")
        parts.append(f"source {st.get('vpp') or spec['vpp']}")
    if o.get("src"):
        try:
            sa = ipaddress.ip_address(o["src"])
        except ValueError:
            raise DiagError(f"Error: 源地址 {o['src']} 格式错误")
        if (sa.version == 6) != o["ipv6"]:
            raise DiagError("Error: 源地址与目的地址协议族不一致")
        local = _local_addrs(node, vpn or "")
        if local and str(sa) not in local:
            raise DiagError(f"Error: 源地址 {sa} 不是本{'VPN 实例' if vpn else '设备公网'}接口地址")
        parts.append(f"src {sa}")
    if o.get("tos") is not None:
        parts.append(f"tos {o['tos']}")
    return " ".join(parts)


def _local_addrs(node, vpn: str) -> set[str]:
    out = set()
    for st in node.ifs.values():
        if (st.get("vrf") or "") != vpn:
            continue
        for k in ("ipv4", "ipv6"):
            v = st.get(k) or ""
            if v:
                out.add(v.split("/")[0])
        for v in st.get("ipv6_extra") or []:
            out.add(v.split("/")[0])
    return out


_LINE = re.compile(
    r"probe seq=(?P<seq>\d+) ttl=(?P<ttl>\d+) result=(?P<res>[\w-]+)"
    r"(?: from=(?P<frm>\S+) code=(?P<code>\d+) rtt=(?P<rtt>[\d.]+) bytes=(?P<bytes>\d+) rttl=(?P<rttl>\d+))?"
    r"(?: src=(?P<src>\S+))?"
)


def _run_probe(node, line: str) -> list[dict]:
    out = node.backend.vpp(line)
    rows = [m.groupdict() for m in _LINE.finditer(out)]
    if not rows:
        low = out.lower()
        if "no source address" in low:
            raise DiagError("Error: 找不到可用的源地址，请用 -a 指定源地址或 -i 指定出接口")
        if "no such table" in low:
            raise DiagError("Error: VPN 实例的转发表不存在")
        if "unknown input" in low and "probe" in low:
            raise DiagError("Error: 数据面不支持探测（cpbridge 插件版本过旧）")
        if "busy" in low:
            raise DiagError("Error: 另一个 ping/tracert 正在执行，请稍后再试")
        if not out.strip():
            raise DiagError("Error: 数据面无响应")
        raise DiagError(f"Error: {out.strip()}")
    return rows


def _ms(v: str | None) -> str:
    """华为显示整毫秒；小于 1ms 显示 1"""
    if v is None:
        return "*"
    f = float(v)
    return str(max(1, int(round(f))))


def _unreach_text(code: int, v6: bool) -> str:
    if v6:
        return {0: "no route", 1: "administratively prohibited", 3: "address unreachable",
                4: "port unreachable"}.get(code, f"code {code}")
    return {0: "net unreachable", 1: "host unreachable", 2: "protocol unreachable",
            3: "port unreachable", 4: "fragmentation needed", 13: "administratively prohibited"}.get(code, f"code {code}")


def run_ping(node, args: list[str]) -> str:
    try:
        o = parse_ping(args)
        base = _probe_base(node, o)
    except DiagError as exc:
        return str(exc)
    count = o.get("count", 5)
    size = o.get("size", 56)
    ttl = o.get("ttl", 255)
    interval = o.get("interval", 500)
    timeout = o.get("timeout", 2000) or 1
    # 数据载荷 = -s（华为 -s 是 ICMP 数据长度）
    line = f"{base} ttl {ttl} size {max(0, size - 0)} count {count} interval {interval} timeout {timeout}"
    if o.get("df"):
        line += " df"
    try:
        rows = _run_probe(node, line)
    except DiagError as exc:
        return str(exc)
    host = o["host"]
    v6 = o["ipv6"]
    head = (f"  PING {host} : {size}  data bytes, press CTRL_C to break" if v6 else
            f"  PING {host}: {size}  data bytes, press CTRL_C to break")
    if o.get("vpn"):
        head = head.replace("press CTRL_C", f"vpn-instance {o['vpn']}, press CTRL_C")
    lines = [head]
    rtts = []
    got = 0
    for r in rows:
        if r["res"] == "reply":
            got += 1
            rtts.append(float(r["rtt"]))
            if not o.get("quiet"):
                if v6:
                    lines.append(f"    Reply from {r['frm']}")
                    lines.append(f"    bytes={r['bytes']} Sequence={r['seq']} hop limit={r['rttl']} time={_ms(r['rtt'])} ms")
                else:
                    lines.append(f"    Reply from {r['frm']}: bytes={r['bytes']} Sequence={r['seq']} ttl={r['rttl']} time={_ms(r['rtt'])} ms")
        elif r["res"] == "ttl-exceeded":
            if not o.get("quiet"):
                lines.append(f"    Reply from {r['frm']}: TTL Timeout (Sequence={r['seq']})")
        elif r["res"] == "unreach":
            if not o.get("quiet"):
                lines.append(f"    Reply from {r['frm']}: Destination Unreachable, {_unreach_text(int(r['code']), v6)} (Sequence={r['seq']})")
        else:
            if not o.get("quiet"):
                lines.append("    Request time out")
    sent = len(rows)
    loss = 100.0 * (sent - got) / sent if sent else 100.0
    lines += ["", f"  --- {'ping ipv6 ' if False else ''}{host} ping statistics ---",
              f"    {sent} packet(s) transmitted", f"    {got} packet(s) received",
              f"    {loss:.2f}% packet loss"]
    if rtts:
        lines.append(f"    round-trip min/avg/max = {_ms(str(min(rtts)))}/{_ms(str(sum(rtts) / len(rtts)))}/{_ms(str(max(rtts)))} ms")
    return "\n".join(lines)


def _srv6_ttl_offset(node, o: dict) -> int:
    """VPN 里经 SRv6 封装出去的目的：转发面封装（H.Encaps）时把内层 TTL 减 1，本机发出的探测在入口 PE
    就少了一跳，不补的话出口 PE 会连续两跳都回超时。这种目的探测 TTL 多给 1，显示的跳数与华为一致。"""
    vpn = o.get("vpn")
    if not vpn or vpn not in getattr(node, "vrfs", {}):
        return 0
    try:
        host = ipaddress.ip_address(o["host"])
        table = node.vrfs[vpn].get("table")
        for r in (node.zvpp_status() or {}).get("steering", []):
            if r.get("table") == table and host in ipaddress.ip_network(r.get("prefix", ""), strict=False):
                return 1
    except (ValueError, AttributeError, TypeError):
        pass
    return 0


def run_tracert(node, args: list[str]) -> str:
    try:
        o = parse_tracert(args)
        base = _probe_base(node, o)
    except DiagError as exc:
        return str(exc)
    first = o.get("first", 1)
    maxttl = o.get("max", 30)
    if first > maxttl:
        return "Error: -f 不能大于 -m"
    port = o.get("port", 33434)
    probes = o.get("probes", 3)
    timeout = o.get("timeout", 5000) or 1
    off = _srv6_ttl_offset(node, o)
    host = o["host"]
    plen = 40 + (20 if o["ipv6"] else 0)
    lines = [f" traceroute to {host}({host}), max hops: {maxttl} ,packet length: {plen},press CTRL_C to break"
             + (f" vpn-instance {o['vpn']}" if o.get("vpn") else "")]
    dport = port
    for ttl in range(first, maxttl + 1):
        line = f"{base} ttl {ttl + off} size 12 count {probes} interval 0 timeout {timeout} udp port {dport}"
        dport += probes
        try:
            rows = _run_probe(node, line)
        except DiagError as exc:
            lines.append(str(exc))
            return "\n".join(lines)
        hop_addr = ""
        cells = []
        done = False
        for r in rows:
            if r["res"] == "timeout":
                cells.append("*")
                continue
            if r["frm"] != hop_addr:
                if hop_addr:
                    cells.append(r["frm"])
                hop_addr = hop_addr or r["frm"]
            cells.append(f"{_ms(r['rtt'])} ms")
            port_unreach = r["res"] == "unreach" and int(r["code"]) == (4 if o["ipv6"] else 3)
            if r["res"] == "reply" or port_unreach or (r["res"] == "unreach" and r["frm"] == host):
                # 端口不可达即到达目的（VPP 设备回的源地址是出接口地址，不一定等于目的）
                done = True
            elif r["res"] == "unreach":
                cells.append(f"!{'N' if int(r['code']) == 0 else 'H' if int(r['code']) == 1 else 'X'}")
                done = True
        lines.append(f" {ttl} {hop_addr + ' ' if hop_addr else ''}{' '.join(cells)} ")
        if done:
            break
    return "\n".join(lines)
