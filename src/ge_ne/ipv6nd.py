"""接口 IPv6 使能与邻居发现（ND）/路由器通告（RA）。

华为行为：
- ipv6 enable 打开接口 IPv6（生成链路本地地址），可重复下发；undo ipv6 enable 前要先删 IPv6 地址
- RA 缺省不发（ipv6 nd ra halt）。undo ipv6 nd ra halt 后周期发 RA，并自动通告接口上的全局前缀（主机 SLAAC 用）
- ipv6 nd ra max-interval / min-interval（缺省 600 / 200 秒）、ipv6 nd autoconfig managed-address-flag / other-flag（M/O 位）
- ipv6 nd ra prefix <前缀> <长度> <有效期> <首选期> [ no-autoconfig ] [ off-link ]：另加或改写通告的前缀

转发面（VPP）里 IPv6 链路一旦使能就缺省周期发 RA 且不带前缀；这里统一按上面的配置下发，网元重启或转发面热重启后按配置回放。
"""

from __future__ import annotations

import ipaddress

DEFAULT_MAX, DEFAULT_MIN = 600, 200
DEFAULT_VALID, DEFAULT_PREF = 2592000, 604800


def nd(st: dict) -> dict:
    return st.setdefault("nd", {})


def _vpp(node, cmd: str) -> str:
    try:
        return node.backend.vpp(cmd) or ""
    except Exception as exc:  # noqa: BLE001
        return f"error {exc}"


def link_enable(node, spec: dict) -> None:
    """转发面上打开接口 IPv6；已经打开时转发面回 Failed，按成功处理"""
    out = _vpp(node, f"enable ip6 interface {spec['vpp']}")
    if out and "Failed" not in out and "unknown" not in out.lower():
        raise ValueError(f"打开接口 IPv6 失败：{out.strip()}")


def apply(node, spec: dict) -> None:
    """按配置把 RA 参数下发到转发面（接口 IPv6 使能后调用；回放时由各命令重复调用，幂等）"""
    st = node.ifs[spec["huawei"]]
    if not (st.get("ipv6") or st.get("ipv6_enable")) or st.get("kind") == "loopback":
        return
    link_enable(node, spec)
    c = nd(st)
    vif = spec["vpp"]
    if not c.get("ra"):
        _vpp(node, f"ip6 nd {vif} ra-suppress")
    else:
        _vpp(node, f"ip6 nd {vif} no ra-suppress")
        _vpp(node, f"ip6 nd {vif} ra-interval {c.get('max', DEFAULT_MAX)} {c.get('min', DEFAULT_MIN)}")
    _vpp(node, f"ip6 nd {vif} {'' if c.get('managed') else 'no '}ra-managed-config-flag")
    _vpp(node, f"ip6 nd {vif} {'' if c.get('other') else 'no '}ra-other-config-flag")
    want = advertised(st) if c.get("ra") else {}
    had = c.get("applied") or []
    for p in had:
        if p not in want:
            _vpp(node, f"ip6 nd {vif} no prefix {p}")
    for p, o in want.items():
        flags = (" no-autoconfig" if o.get("no_autoconfig") else "") + (" off-link" if o.get("off_link") else "")
        _vpp(node, f"ip6 nd {vif} prefix {p} {o['valid']} {o['pref']}{flags}")
    c["applied"] = list(want)


def advertised(st: dict) -> dict:
    """RA 里通告的前缀：接口全局地址所在网段（/64 等）+ ipv6 nd ra prefix 显式配置（同前缀以显式为准）"""
    out: dict = {}
    if st.get("ipv6"):
        net = str(ipaddress.ip_interface(st["ipv6"]).network)
        if not net.endswith("/128"):
            out[net] = {"valid": DEFAULT_VALID, "pref": DEFAULT_PREF}
    for p, o in (nd(st).get("prefixes") or {}).items():
        out[p] = o
    return out


def command(node, spec: dict, parts: list[str]) -> str | None:
    """接口视图里的 IPv6 使能与 ND 命令；不是这些命令返回 None"""
    undo = parts[:1] == ["undo"]
    b = parts[1:] if undo else parts
    st = node.ifs[spec["huawei"]]
    if b == ["ipv6", "enable"]:
        node.require("ipv6")
        if undo:
            if st.get("ipv6"):
                return "Error: 请先删除接口上的 IPv6 地址（undo ipv6 address）"
            st["ipv6_enable"] = False
            _vpp(node, f"disable ip6 interface {spec['vpp']}")
            return ""
        st["ipv6_enable"] = True
        apply(node, spec)
        return ""
    if b[:2] != ["ipv6", "nd"]:
        return None
    node.require("ipv6")
    c = nd(st)
    w = b[2:]
    if w == ["ra", "halt"]:
        c["ra"] = bool(undo)  # ipv6 nd ra halt 停发；undo ipv6 nd ra halt 开始发
    elif w[:2] == ["ra", "max-interval"]:
        c["max"] = DEFAULT_MAX if undo else int(w[2])
        if c.get("min", DEFAULT_MIN) > c["max"] * 0.75:
            c["min"] = max(3, int(c["max"] * 0.33))
    elif w[:2] == ["ra", "min-interval"]:
        v = DEFAULT_MIN if undo else int(w[2])
        if v > c.get("max", DEFAULT_MAX) * 0.75:
            return "Error: 最小间隔不能大于最大间隔的 0.75 倍"
        c["min"] = v
    elif w == ["autoconfig", "managed-address-flag"]:
        c["managed"] = not undo
    elif w == ["autoconfig", "other-flag"]:
        c["other"] = not undo
    elif w[:2] == ["ra", "prefix"] and len(w) >= 4:
        net = ipaddress.ip_network(f"{w[2]}/{w[3]}", strict=False)
        key = str(net)
        pfx = c.setdefault("prefixes", {})
        if undo:
            if key not in pfx:
                return f"Error: 没有配置前缀 {key}"
            pfx.pop(key)
        else:
            if len(w) < 6:
                return "Error: 需要有效期与首选期（秒）"
            valid, pref = int(w[4]), int(w[5])
            if pref > valid:
                return "Error: 首选期不能大于有效期"
            pfx[key] = {"valid": valid, "pref": pref, "no_autoconfig": "no-autoconfig" in w, "off_link": "off-link" in w}
    else:
        return f"Error: 接口视图无法识别: {' '.join(parts)}"
    apply(node, spec)
    return ""


def config_lines(st: dict) -> list[str]:
    c = st.get("nd") or {}
    out = []
    if c.get("ra"):
        out.append(" undo ipv6 nd ra halt")
    if c.get("max", DEFAULT_MAX) != DEFAULT_MAX:
        out.append(f" ipv6 nd ra max-interval {c['max']}")
    if c.get("min", DEFAULT_MIN) != DEFAULT_MIN:
        out.append(f" ipv6 nd ra min-interval {c['min']}")
    if c.get("managed"):
        out.append(" ipv6 nd autoconfig managed-address-flag")
    if c.get("other"):
        out.append(" ipv6 nd autoconfig other-flag")
    for p, o in (c.get("prefixes") or {}).items():
        net = ipaddress.ip_network(p)
        flags = (" no-autoconfig" if o.get("no_autoconfig") else "") + (" off-link" if o.get("off_link") else "")
        out.append(f" ipv6 nd ra prefix {net.network_address} {net.prefixlen} {o['valid']} {o['pref']}{flags}")
    return out


def display_lines(node, name: str) -> list[str]:
    st = node.ifs[name]
    c = st.get("nd") or {}
    lines = ["  ND DAD is disabled",
             "  ND reachable time is 30000 milliseconds",
             "  ND retransmit interval is 1000 milliseconds"]
    if c.get("ra"):
        lines.append(f"  ND router advertisements are sent every {c.get('min', DEFAULT_MIN)} to "
                     f"{c.get('max', DEFAULT_MAX)} seconds")
        lines.append("  ND router advertisements live for 1800 seconds")
        for p, o in advertised(st).items():
            lines.append(f"  ND advertised prefix {p.upper()}, valid {o['valid']}s, preferred {o['pref']}s"
                         + (", no-autoconfig" if o.get("no_autoconfig") else "") + (", off-link" if o.get("off_link") else ""))
    else:
        lines.append("  ND router advertisement is halted")
    lines.append("  Hosts use DHCPv6 server for addresses" if c.get("managed")
                 else "  Hosts use stateless autoconfig for addresses")
    if c.get("other"):
        lines.append("  Hosts use DHCPv6 server for other configuration")
    return lines
