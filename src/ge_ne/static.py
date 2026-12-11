"""静态路由（华为 ip route-static / ipv6 route-static）。

ip route-static [vpn-instance V] 目的 {掩码|长度} {下一跳 | 出接口 [下一跳] | NULL0 |
                vpn-instance V2 下一跳} [preference P] [tag T] [description 文本]
ipv6 route-static [vpn-instance V] 目的 长度 {同上}
undo ip route-static [vpn-instance V] 目的 {掩码|长度} [下一跳 | 出接口 [下一跳] | NULL0]

落到 FRR staticd：ip route CIDR {NH [IF] | IF | blackhole} [tag T] [距离] [vrf V] [nexthop-vrf V2]；
合一模式下 zebra 经 VPP API 下发，VPN 路由进 VPN 实例对应的 VPP 表。
"""

from __future__ import annotations

import ipaddress

from .ports import parse_interface


class RouteError(ValueError):
    pass


def _cidr(family: str, dest: str, mask: str) -> str:
    try:
        if family == "ipv6":
            if "/" in dest:
                net = ipaddress.IPv6Network(dest, strict=False)
            else:
                net = ipaddress.IPv6Network(f"{dest}/{int(mask)}", strict=False)
        else:
            if "/" in dest:
                net = ipaddress.IPv4Network(dest, strict=False)
            elif mask.isdigit():
                net = ipaddress.IPv4Network(f"{dest}/{int(mask)}", strict=False)
            else:
                net = ipaddress.IPv4Network(f"{dest}/{mask}", strict=False)
    except ValueError as exc:
        raise RouteError(f"目的地址或掩码错误: {exc}")
    return str(net)


def parse(parts: list[str], node) -> dict:
    """parts 从 ip/ipv6 开始（不含 undo）。返回路由描述"""
    family = "ipv6" if parts[0] == "ipv6" else "ipv4"
    i = 2
    vrf = ""
    if i < len(parts) and parts[i] == "vpn-instance":
        vrf = parts[i + 1]
        if vrf not in node.vrfs:
            raise RouteError(f"The VPN instance {vrf} does not exist.")
        i += 2
    if family == "ipv6" and i < len(parts) and "/" in parts[i]:
        dest, mask = parts[i], ""
        i += 1
    else:
        if i + 1 >= len(parts):
            raise RouteError("Incomplete command found at '^' position.")
        dest, mask = parts[i], parts[i + 1]
        i += 2
    cidr = _cidr(family, dest, mask)
    r = {"family": family, "vrf": vrf, "cidr": cidr, "nh": "", "ifname": "", "nh_vrf": "",
         "preference": 60, "tag": 0, "description": "", "blackhole": False}
    while i < len(parts):
        t = parts[i]
        if t == "preference":
            r["preference"] = int(parts[i + 1])
            if not 1 <= r["preference"] <= 255:
                raise RouteError("preference 取值 1-255")
            i += 2
        elif t == "tag":
            r["tag"] = int(parts[i + 1])
            i += 2
        elif t == "description":
            r["description"] = " ".join(parts[i + 1:])[:80]
            break
        elif t == "vpn-instance":
            r["nh_vrf"] = parts[i + 1]
            if r["nh_vrf"] != "public" and r["nh_vrf"] not in node.vrfs:
                raise RouteError(f"The VPN instance {r['nh_vrf']} does not exist.")
            i += 2
        elif t == "public":
            r["nh_vrf"] = "public"
            i += 1
        elif t.upper() in ("NULL0", "NULL"):
            r["blackhole"] = True
            i += 1
        elif t in ("permanent", "inherit-cost", "no-advertise", "no-install"):
            raise RouteError(f"{t} 暂不支持")
        else:
            try:
                a = ipaddress.ip_address(t)
                if (a.version == 6) != (family == "ipv6"):
                    raise RouteError("下一跳地址族与目的地址不一致")
                if r["nh"]:
                    raise RouteError("Too many parameters found at '^' position.")
                r["nh"] = str(a)
            except ValueError:
                try:
                    spec = parse_interface(t)
                except ValueError as exc:
                    raise RouteError(str(exc))
                if spec["huawei"] not in node.ifs:
                    raise RouteError(f"接口 {spec['huawei']} 不存在")
                r["ifname"] = spec["huawei"]
            i += 1
    return r


def key(r: dict) -> tuple:
    return (r["family"], r.get("vrf", ""), r["cidr"], r.get("nh", ""), r.get("ifname", ""), bool(r.get("blackhole")))


def _frr_line(node, r: dict, undo: bool = False) -> str:
    kw = "ipv6 route" if r["family"] == "ipv6" else "ip route"
    tgt = []
    if r.get("blackhole"):
        tgt.append("blackhole")
    else:
        if r.get("nh"):
            tgt.append(r["nh"])
        if r.get("ifname"):
            tgt.append(node.ifs[r["ifname"]]["linux"] if r["ifname"] in node.ifs else r["ifname"])
    s = f"{'no ' if undo else ''}{kw} {r['cidr']} {' '.join(tgt)}"
    if r.get("tag") and not undo:
        s += f" tag {r['tag']}"
    if not undo:
        s += f" {r.get('preference', 60)}"
    if r.get("vrf"):
        s += f" vrf {r['vrf']}"
    if r.get("nh_vrf"):
        s += f" nexthop-vrf {'default' if r['nh_vrf'] == 'public' else r['nh_vrf']}"
    return s


def add(node, r: dict) -> None:
    node.require("ipv6_static" if r["family"] == "ipv6" else "static")
    if not (r.get("nh") or r.get("ifname") or r.get("blackhole")):
        raise RouteError("缺少下一跳或出接口")
    for old in [x for x in node.routes if key(_norm(x)) == key(r)]:
        node.routes.remove(old)
        node.backend.frr_set(_frr_line(node, _norm(old), undo=True))
    node.backend.frr_set(_frr_line(node, r))
    if not node.cpbridge and not r.get("vrf") and r.get("nh") and not r.get("blackhole"):
        dev = r["ifname"] and node.ifs[r["ifname"]]["vpp"] or node._vpp_if(node._dev_for_nh(r["nh"], r["family"]))
        node.backend.vpp_ok(f"ip route add {r['cidr']} via {r['nh']} {dev}")
    node.routes.append(r)
    node.note(f"route {r.get('vrf') or 'public'} {r['cidr']} -> {r.get('nh') or r.get('ifname') or 'NULL0'}")


def remove(node, r: dict) -> int:
    """undo：给了下一跳/接口只删匹配的，否则删该前缀全部"""
    want_nh = r.get("nh") or r.get("ifname") or r.get("blackhole")
    hit = []
    for x in node.routes:
        x = _norm(x)
        if (x["family"], x["vrf"], x["cidr"]) != (r["family"], r["vrf"], r["cidr"]):
            continue
        if want_nh and (x["nh"], x["ifname"], x["blackhole"]) != (r.get("nh", ""), r.get("ifname", ""), bool(r.get("blackhole"))):
            continue
        hit.append(x)
    if not hit:
        raise RouteError("The route does not exist.")
    for x in hit:
        node.backend.frr_set(_frr_line(node, x, undo=True))
        node.routes = [y for y in node.routes if key(_norm(y)) != key(x)]
    return len(hit)


def _norm(r: dict) -> dict:
    """兼容旧格式（nh 字段可能是接口名）"""
    out = {"family": r.get("family", "ipv4"), "vrf": r.get("vrf", ""), "cidr": r["cidr"], "nh": r.get("nh", ""),
           "ifname": r.get("ifname", ""), "nh_vrf": r.get("nh_vrf", ""), "preference": r.get("preference", 60),
           "tag": r.get("tag", 0), "description": r.get("description", ""), "blackhole": r.get("blackhole", False)}
    if out["nh"] and not out["ifname"]:
        try:
            ipaddress.ip_address(out["nh"])
        except ValueError:
            out["ifname"], out["nh"] = out["nh"], ""
    return out


def config_line(r: dict) -> str:
    r = _norm(r)
    net = ipaddress.ip_network(r["cidr"])
    kw = "ipv6 route-static" if r["family"] == "ipv6" else "ip route-static"
    parts = [kw]
    if r["vrf"]:
        parts += ["vpn-instance", r["vrf"]]
    if net.version == 4:
        parts += [str(net.network_address), str(net.netmask)]
    else:
        parts += [str(net.network_address), str(net.prefixlen)]
    if r["blackhole"]:
        parts.append("NULL0")
    if r["ifname"]:
        parts.append(r["ifname"])
    if r["nh_vrf"]:
        parts += (["public"] if r["nh_vrf"] == "public" else ["vpn-instance", r["nh_vrf"]])
    if r["nh"]:
        parts.append(r["nh"])
    if r["preference"] != 60:
        parts += ["preference", str(r["preference"])]
    if r["tag"]:
        parts += ["tag", str(r["tag"])]
    if r["description"]:
        parts += ["description", r["description"]]
    return " ".join(parts)
