"""OSPFv3（IPv6 OSPF）：华为写法 → FRR ospf6d。

  ospfv3 1                       → router ospf6
   router-id 1.1.1.1             →  ospf6 router-id 1.1.1.1
   area 0.0.0.0                  （进入区域视图，区域随接口加入而生效）
   import-route { direct | static | isis | bgp }  →  redistribute connected/static/isis/bgp
  interface GE0/0/0
   ospfv3 1 area 0.0.0.0         → ipv6 ospf6 area 0.0.0.0
   ospfv3 cost 10                → ipv6 ospf6 cost 10
   ospfv3 network-type p2p       → ipv6 ospf6 network point-to-point

FRR 8.4 的 ospf6d 只有一个实例，进程号只用于显示；协议报文（IP 协议号 89、组播 FF02::5/6）经合一通道在转发面收发。
"""

from __future__ import annotations

import ipaddress

KW_HELP = {
    "ospfv3": "OSPFv3 协议（IPv6）",
}

SYSTEM_PATTERNS = [
    "ospfv3 <1-65535>",
    "undo ospfv3 <1-65535>",
]
OSPFV3_PATTERNS = [
    "router-id <A.B.C.D>",
    "area <AREA>",
    "import-route { direct | static | isis | bgp }",
    "undo import-route { direct | static | isis | bgp }",
]
OSPFV3_AREA_PATTERNS: list[str] = []
INTERFACE_PATTERNS = [
    "ospfv3 <1-65535> area <AREA>",
    "undo ospfv3 <1-65535> area [ <AREA> ]",
    "ospfv3 cost <1-65535>",
    "undo ospfv3 cost",
    "ospfv3 network-type { p2p | broadcast }",
    "undo ospfv3 network-type",
]

_REDIST = {"direct": "connected", "static": "static", "isis": "isis", "bgp": "bgp"}


def _area(a: str) -> str:
    return str(ipaddress.IPv4Address(int(a))) if a.isdigit() else a


def _cfg(node) -> dict:
    if not getattr(node, "ospfv3", None):
        raise ValueError("请先配置 ospfv3 <进程号>")
    return node.ospfv3


def system(shell, parts: list[str]) -> str | None:
    """系统视图：ospfv3 <pid> 进入视图；undo ospfv3 <pid> 删除"""
    node = shell.node
    if parts[:1] == ["ospfv3"] and len(parts) == 2:
        node.require("ospfv3")
        if node.ospfv3 and node.ospfv3["id"] != parts[1]:
            return f"Error: 已有 OSPFv3 进程 {node.ospfv3['id']}（本设备只支持一个 OSPFv3 进程）"
        if not node.ospfv3:
            node.ospfv3 = {"id": parts[1], "router_id": "", "areas": [], "import": [], "interfaces": {}}
            node.backend.frr_set("router ospf6", "exit")
        shell.ctx["ospfv3"] = parts[1]
        shell.stack.append("ospfv3")
        node.save()
        return ""
    if parts[:2] == ["undo", "ospfv3"] and len(parts) == 3:
        node.require("ospfv3")
        if node.ospfv3 and node.ospfv3["id"] == parts[2]:
            for ifn in list(node.ospfv3["interfaces"]):
                spec = node.spec_of(ifn) if hasattr(node, "spec_of") else None
                if spec:
                    node.backend.frr_set(node.if_frr_ctx(spec), "no ipv6 ospf6 area", "exit")
            node.ospfv3 = None
            node.backend.frr_set("no router ospf6")
            node.save()
        return ""
    return None


def view(shell, parts: list[str]) -> str | None:
    """ospfv3 / ospfv3-area 视图"""
    node = shell.node
    if shell.view == "ospfv3":
        c = _cfg(node)
        if parts[0] == "router-id":
            c["router_id"] = parts[1]
            node.backend.frr_set("router ospf6", f"ospf6 router-id {parts[1]}", "exit")
        elif parts[0] == "area":
            a = _area(parts[1])
            if a not in c["areas"]:
                c["areas"].append(a)
            shell.ctx["ospfv3_area"] = a
            shell.stack.append("ospfv3-area")
        elif parts[0] == "import-route" or parts[:2] == ["undo", "import-route"]:
            undo = parts[0] == "undo"
            proto = parts[2] if undo else parts[1]
            if undo:
                c["import"] = [p for p in c["import"] if p != proto]
            elif proto not in c["import"]:
                c["import"].append(proto)
            node.backend.frr_set("router ospf6", ("no " if undo else "") + f"redistribute {_REDIST[proto]}", "exit")
        else:
            return None
        node.save()
        return ""
    if shell.view == "ospfv3-area":
        return None
    return None


def interface(shell, spec: dict, parts: list[str]) -> str | None:
    node = shell.node
    undo = parts[:1] == ["undo"]
    b = parts[1:] if undo else parts
    if b[:1] != ["ospfv3"]:
        return None
    node.require("ospfv3")
    st = node.ifs[spec["huawei"]]
    ctx = node.if_frr_ctx(spec)
    if len(b) >= 3 and b[2] == "area" or (undo and len(b) >= 3 and b[2] == "area"):
        c = _cfg(node)
        if c["id"] != b[1]:
            return f"Error: OSPFv3 进程 {b[1]} 不存在"
        if undo:
            c["interfaces"].pop(spec["huawei"], None)
            node.backend.frr_set(ctx, "no ipv6 ospf6 area", "exit")
        else:
            if not (st.get("ipv6") or st.get("ipv6_enable")):
                return "Error: 请先在接口上使能 IPv6（ipv6 enable）"
            a = _area(b[3])
            old = c["interfaces"].get(spec["huawei"])
            if old and old != a:
                node.backend.frr_set(ctx, "no ipv6 ospf6 area", "exit")
            c["interfaces"][spec["huawei"]] = a
            if a not in c["areas"]:
                c["areas"].append(a)
            node.backend.frr_set(ctx, f"ipv6 ospf6 area {a}", "exit")
    elif b[1:2] == ["cost"]:
        st.setdefault("ospfv3", {})
        if undo:
            st["ospfv3"].pop("cost", None)
            node.backend.frr_set(ctx, "no ipv6 ospf6 cost", "exit")
        else:
            st["ospfv3"]["cost"] = int(b[2])
            node.backend.frr_set(ctx, f"ipv6 ospf6 cost {b[2]}", "exit")
    elif b[1:2] == ["network-type"]:
        st.setdefault("ospfv3", {})
        if undo:
            st["ospfv3"].pop("network", None)
            node.backend.frr_set(ctx, "no ipv6 ospf6 network", "exit")
        else:
            st["ospfv3"]["network"] = b[2]
            node.backend.frr_set(ctx, "ipv6 ospf6 network " + ("point-to-point" if b[2] == "p2p" else "broadcast"), "exit")
    else:
        return None
    node.save()
    return ""


def config_lines(node) -> list[str]:
    c = getattr(node, "ospfv3", None)
    if not c:
        return []
    out = [f"ospfv3 {c['id']}"]
    if c.get("router_id"):
        out.append(f" router-id {c['router_id']}")
    for p in c.get("import") or []:
        out.append(f" import-route {p}")
    for a in c.get("areas") or []:
        out.append(f" area {a}")
    out.append("#")
    return out


def interface_lines(node, st: dict) -> list[str]:
    c = getattr(node, "ospfv3", None)
    out = []
    if c and st["huawei"] in (c.get("interfaces") or {}):
        out.append(f" ospfv3 {c['id']} area {c['interfaces'][st['huawei']]}")
    o = st.get("ospfv3") or {}
    if o.get("cost"):
        out.append(f" ospfv3 cost {o['cost']}")
    if o.get("network"):
        out.append(f" ospfv3 network-type {o['network']}")
    return out


def display(node, w: list[str]) -> str | None:
    """display ospfv3 [ peer | interface | lsdb | routing ]：取 ospf6d 的输出，去掉组件痕迹"""
    if w[:1] != ["ospfv3"]:
        return None
    c = getattr(node, "ospfv3", None)
    if not c:
        return "Info: OSPFv3 没有配置"
    sub = w[1] if len(w) > 1 else ""
    cmd = {"peer": "show ipv6 ospf6 neighbor", "interface": "show ipv6 ospf6 interface",
           "lsdb": "show ipv6 ospf6 database", "routing": "show ipv6 ospf6 route", "": "show ipv6 ospf6"}.get(sub)
    if cmd is None:
        return None
    raw = node.backend.vtysh(cmd) or ""
    head = f"OSPFv3 Process {c['id']} with Router ID {c.get('router_id') or '-'}"
    return head + "\n" + raw.replace("OSPFv3 Routing Process (0)", "").strip("\n")
