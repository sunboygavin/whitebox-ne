"""NAT64 与 NAT66（安全 License）：转发面 VPP nat64 / nat66 插件实现，报文真实经过翻译。

NAT64（IPv6 用户访问 IPv4 网络，有状态，RFC 6146 / 6052）：
  nat64 prefix 64:ff9b:: 96                       NAT64 前缀（RFC 6052 知名前缀或自定义，长度 32/40/48/56/64/96）
  nat64 address-group 1 198.51.100.10 198.51.100.20   IPv4 地址池（翻译后的源地址从这里分配）
  interface GE0/0/1                               IPv6 用户侧
   nat64 enable
  interface GE0/0/0                               IPv4 网络侧
   nat64 outbound address-group 1
  上游要把地址池路由到本设备（或地址池与出接口同网段）。
  转发面限制：nat64 outbound 的接口上，除地址池回程以外的 IPv4 报文都被丢弃（VPP nat64-out2in “no translation”），
  所以 NAT64 的 IPv4 出口要用单独的接口或子接口（如 GE0/0/0.64），不要和路由协议、管理、普通转发共用。

NAT66（IPv6 地址一对一静态翻译）：
  nat66 static local 2001:db8:1::10 global 2001:db8:99::10
  interface GE0/0/1      内侧：nat66 inside
  interface GE0/0/0      外侧：nat66 outside

查看：display nat64（前缀、地址池、接口、会话与 BIB 统计）、display nat64 session、display nat66。
"""

from __future__ import annotations

import ipaddress
import re

KW_HELP = {
    "nat64": "NAT64（IPv6 访问 IPv4）",
    "nat66": "NAT66（IPv6 地址静态翻译）",
    "address-group": "地址池",
    "outbound": "出方向（IPv4 网络侧）",
    "inside": "内侧接口",
    "outside": "外侧接口",
    "global": "翻译后的地址",
}

SYSTEM_PATTERNS = [
    "nat64 prefix <X:X::X:X> { 32 | 40 | 48 | 56 | 64 | 96 }",
    "undo nat64 prefix <X:X::X:X> { 32 | 40 | 48 | 56 | 64 | 96 }",
    "nat64 address-group <1-255> <A.B.C.D> [ <A.B.C.D> ]",
    "undo nat64 address-group <1-255>",
    "nat66 static local <X:X::X:X> global <X:X::X:X>",
    "undo nat66 static local <X:X::X:X> [ global <X:X::X:X> ]",
]
INTERFACE_PATTERNS = [
    "nat64 enable",
    "undo nat64 enable",
    "nat64 outbound address-group <1-255>",
    "undo nat64 outbound [ address-group <1-255> ]",
    "nat66 inside",
    "undo nat66 inside",
    "nat66 outside",
    "undo nat66 outside",
]
DISPLAY_PATTERNS = ["display nat64 [ session | bib ]", "display nat66"]


def _cfg(node) -> dict:
    c = getattr(node, "nat6", None)
    if not isinstance(c, dict):
        c = {}
        node.nat6 = c
    c.setdefault("prefixes", [])
    c.setdefault("groups", {})
    c.setdefault("static66", [])
    c.setdefault("ifs", {})
    return c


def _vpp(node, line: str) -> str:
    from .backend import CommandError

    out = node.backend.vpp(line) or ""
    low = out.lower()
    if any(t in low for t in ("unknown input", "parse error", "unknown command", "failed")) and "already" not in low:
        raise CommandError(f"转发面没有接受：{out.strip()[:200]}（命令 {line}）")
    return out


def _enable(node, kind: str) -> None:
    c = _cfg(node)
    if c.get(f"{kind}_on"):
        return
    _vpp(node, f"{kind} plugin enable")
    c[f"{kind}_on"] = True


def system(shell, parts: list[str]) -> str | None:
    node = shell.node
    undo = parts[0] == "undo"
    w = parts[1:] if undo else parts
    if w[0] == "nat64":
        node.require("nat64")
    elif w[0] == "nat66":
        node.require("nat66")
    else:
        return None
    c = _cfg(node)
    if w[:2] == ["nat64", "prefix"] and len(w) == 4:
        try:
            net = ipaddress.IPv6Network(f"{w[2]}/{w[3]}")
        except ValueError as exc:
            return f"Error: NAT64 前缀不对：{exc}"
        pfx = str(net)
        if undo:
            if pfx not in c["prefixes"]:
                return f"Error: 没有 NAT64 前缀 {pfx}"
            _vpp(node, f"nat64 add prefix {pfx} del")
            c["prefixes"].remove(pfx)
        else:
            if pfx in c["prefixes"]:
                return ""
            if c["prefixes"]:
                return f"Error: 已配置 NAT64 前缀 {c['prefixes'][0]}，一台设备只用一个，先 undo"
            _enable(node, "nat64")
            _vpp(node, f"nat64 add prefix {pfx}")
            c["prefixes"].append(pfx)
        node.save()
        return ""
    if w[:2] == ["nat64", "address-group"]:
        gid = w[2]
        if undo:
            g = c["groups"].get(gid)
            if not g:
                return f"Error: 地址池 {gid} 不存在"
            users = [i for i, x in c["ifs"].items() if x.get("nat64_out") == gid]
            if users:
                return f"Error: 地址池 {gid} 正被接口 {', '.join(users)} 使用"
            _vpp(node, f"nat64 add pool address {g['start']} - {g['end']} del")
            del c["groups"][gid]
            node.save()
            return ""
        start = w[3]
        end = w[4] if len(w) > 4 else start
        try:
            a, b = ipaddress.IPv4Address(start), ipaddress.IPv4Address(end)
        except ValueError as exc:
            return f"Error: 地址不对：{exc}"
        if int(b) < int(a):
            return "Error: 结束地址小于起始地址"
        if int(b) - int(a) > 65535:
            return "Error: 一个地址池最多 65536 个地址"
        old = c["groups"].get(gid)
        _enable(node, "nat64")
        if old:
            _vpp(node, f"nat64 add pool address {old['start']} - {old['end']} del")
        _vpp(node, f"nat64 add pool address {a} - {b}")
        c["groups"][gid] = {"start": str(a), "end": str(b)}
        node.save()
        return ""
    if w[:3] == ["nat66", "static", "local"]:
        local = str(ipaddress.IPv6Address(w[3]))
        cur = next((x for x in c["static66"] if x["local"] == local), None)
        if undo:
            if not cur:
                return f"Error: 没有本地地址 {local} 的 NAT66 映射"
            _vpp(node, f"nat66 add static mapping local {cur['local']} external {cur['global']} del")
            c["static66"].remove(cur)
            node.save()
            return ""
        glob = str(ipaddress.IPv6Address(w[5]))
        if any(x["global"] == glob and x["local"] != local for x in c["static66"]):
            return f"Error: 地址 {glob} 已映射给别的本地地址"
        _enable(node, "nat66")
        if cur:
            _vpp(node, f"nat66 add static mapping local {cur['local']} external {cur['global']} del")
            c["static66"].remove(cur)
        _vpp(node, f"nat66 add static mapping local {local} external {glob}")
        c["static66"].append({"local": local, "global": glob})
        node.save()
        return ""
    return None


def interface(shell, spec: dict, parts: list[str]) -> str | None:
    node = shell.node
    undo = parts[0] == "undo"
    w = parts[1:] if undo else parts
    if w[:1] not in (["nat64"], ["nat66"]):
        return None
    node.require(w[0])
    c = _cfg(node)
    ic = c["ifs"].setdefault(spec["huawei"], {})
    vif = spec["vpp"]
    if not undo:
        mine = "nat64" if w[0] == "nat64" else "nat66"
        other = [k for k in ic if not k.startswith(mine)]
        if other:
            # 转发面两个功能挂在同一个特性弧上互相干扰（NAT66 先改了源地址，NAT64 不再翻译）
            return f"Error: 接口 {spec['huawei']} 已配置 {'NAT66' if mine == 'nat64' else 'NAT64'}，一个接口只能做其中一种"
    if w == ["nat64", "enable"]:
        if undo:
            if ic.pop("nat64_in", None):
                _vpp(node, f"set interface nat64 in {vif} del")
        else:
            if ic.get("nat64_out"):
                return "Error: 本接口已是 NAT64 IPv4 侧（nat64 outbound），一个接口只能在一侧"
            _enable(node, "nat64")
            if not ic.get("nat64_in"):
                _vpp(node, f"set interface nat64 in {vif}")
            ic["nat64_in"] = True
    elif w[:2] == ["nat64", "outbound"]:
        if undo:
            if ic.pop("nat64_out", None):
                _vpp(node, f"set interface nat64 out {vif} del")
        else:
            gid = w[3]
            if gid not in c["groups"]:
                return f"Error: 地址池 {gid} 不存在（系统视图 nat64 address-group {gid} ...）"
            if ic.get("nat64_in"):
                return "Error: 本接口已是 NAT64 IPv6 侧（nat64 enable），一个接口只能在一侧"
            _enable(node, "nat64")
            if not ic.get("nat64_out"):
                _vpp(node, f"set interface nat64 out {vif}")
            ic["nat64_out"] = gid
            node.save()
            return ("Info: 转发面（VPP nat64）在 NAT64 IPv4 侧接口上只处理地址池的回程报文，其他 IPv4 报文"
                    "（发给本设备的 ping、路由协议、普通转发）会被丢弃；建议 NAT64 出口用单独的子接口或接口")
    elif w[0] == "nat66" and w[1] in ("inside", "outside"):
        key, other = ("nat66_in", "nat66_out") if w[1] == "inside" else ("nat66_out", "nat66_in")
        side = "in" if w[1] == "inside" else "out"
        if undo:
            if ic.pop(key, None):
                _vpp(node, f"set interface nat66 {side} {vif} del")
        else:
            if ic.get(other):
                return "Error: 一个接口只能是 NAT66 的内侧或外侧之一"
            _enable(node, "nat66")
            if not ic.get(key):
                _vpp(node, f"set interface nat66 {side} {vif}")
            ic[key] = True
    else:
        return None
    if not ic:
        c["ifs"].pop(spec["huawei"], None)
    node.save()
    return ""


def config_lines(node) -> list[str]:
    c = getattr(node, "nat6", None) or {}
    out = []
    for p in c.get("prefixes") or []:
        net = ipaddress.IPv6Network(p)
        out.append(f"nat64 prefix {net.network_address} {net.prefixlen}")
    for gid, g in sorted((c.get("groups") or {}).items(), key=lambda kv: int(kv[0])):
        out.append(f"nat64 address-group {gid} {g['start']}" + (f" {g['end']}" if g["end"] != g["start"] else ""))
    for m in c.get("static66") or []:
        out.append(f"nat66 static local {m['local']} global {m['global']}")
    return out + (["#"] if out else [])


def interface_lines(node, ifname: str) -> list[str]:
    ic = ((getattr(node, "nat6", None) or {}).get("ifs") or {}).get(ifname) or {}
    out = []
    if ic.get("nat64_in"):
        out.append(" nat64 enable")
    if ic.get("nat64_out"):
        out.append(f" nat64 outbound address-group {ic['nat64_out']}")
    if ic.get("nat66_in"):
        out.append(" nat66 inside")
    if ic.get("nat66_out"):
        out.append(" nat66 outside")
    return out


def display(node, what: str) -> str:
    c = _cfg(node)
    b = node.backend
    if what.startswith("nat64"):
        node.require("nat64")
        sub = what.split()[1] if len(what.split()) > 1 else ""
        if sub == "session":
            return (b.vpp("show nat64 session table all") or "").strip() or "Info: 没有 NAT64 会话"
        if sub == "bib":
            return (b.vpp("show nat64 bib all") or "").strip() or "Info: 没有 NAT64 BIB 表项"
        rows = [f"  NAT64 prefix      : {', '.join(c['prefixes']) or '-（缺省不翻译，先配 nat64 prefix）'}"]
        for gid, g in sorted(c["groups"].items(), key=lambda kv: int(kv[0])):
            rows.append(f"  Address-group {gid:<4}: {g['start']} - {g['end']}")
        for i, x in sorted(c["ifs"].items()):
            if x.get("nat64_in"):
                rows.append(f"  Interface {i:<8}: IPv6 侧（nat64 enable）")
            if x.get("nat64_out"):
                rows.append(f"  Interface {i:<8}: IPv4 侧（address-group {x['nat64_out']}）")
        bib = b.vpp("show nat64 bib all") or ""
        ses = b.vpp("show nat64 session table all") or ""
        rows.append(f"  BIB entries       : {len(re.findall(r'(?m)^ .* protocol ', bib))}")
        rows.append(f"  Sessions          : {len(re.findall(r'(?m)^ .* protocol ', ses))}")
        return "\n".join(rows)
    node.require("nat66")
    rows = ["  Local address                           Global address"]
    for m in c["static66"]:
        rows.append(f"  {m['local']:<39} {m['global']}")
    for i, x in sorted(c["ifs"].items()):
        if x.get("nat66_in") or x.get("nat66_out"):
            rows.append(f"  Interface {i}: {'inside' if x.get('nat66_in') else 'outside'}")
    raw = (b.vpp("show nat66 static mappings") or "").strip()
    if raw:
        rows += ["", "  转发面映射：", *("  " + ln for ln in raw.splitlines())]
    return "\n".join(rows)
