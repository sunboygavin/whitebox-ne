"""数联 CPE 接口命名。D 列：10 个光口 + 8 个电口。"""

from __future__ import annotations

import re

OPTICAL_PORTS = 10
COPPER_PORTS = 8
TOTAL_PORTS = OPTICAL_PORTS + COPPER_PORTS

_GE = re.compile(
    r"^(?:GE|GigabitEthernet)(?P<slot>\d+)/(?P<sub>\d+)/(?P<port>\d+)(?:\.(?P<vlan>\d+))?$",
    re.IGNORECASE,
)


def linux_ge(slot: int, sub: int, port: int) -> str:
    # 内核接口名限制 15 字符，且避免部分数据面拒掉下划线。槽位固定 0/0。
    del slot, sub
    return f"ge{port:03d}"


def parse_interface(name: str) -> dict:
    raw = name.strip()
    m = _GE.match(raw)
    if m:
        slot, sub, port = int(m.group("slot")), int(m.group("sub")), int(m.group("port"))
        vlan = int(m.group("vlan")) if m.group("vlan") else None
        if port >= TOTAL_PORTS or slot != 0 or sub != 0:
            raise ValueError(
                f"接口 {raw} 超出数联CPE 端口规格（GE0/0/0–GE0/0/{TOTAL_PORTS - 1}，"
                f"前 {OPTICAL_PORTS} 个光口，后 {COPPER_PORTS} 个电口）"
            )
        base = linux_ge(slot, sub, port)
        linux = base if vlan is None else f"{base}.{vlan}"
        parent_vpp = f"host-{base}"
        vpp = parent_vpp if vlan is None else f"{parent_vpp}.{vlan}"
        return {
            "key": raw.upper().replace("GIGABITETHERNET", "GE"),
            "kind": "ge",
            "huawei": f"GE{slot}/{sub}/{port}" + (f".{vlan}" if vlan else ""),
            "linux": linux,
            "linux_parent": base,
            "vpp": vpp,
            "vpp_parent": parent_vpp,
            "vlan": vlan,
            "index": port,
            "media": "optical" if port < OPTICAL_PORTS else "copper",
        }
    low = raw.lower()
    if low.startswith("loopback"):
        n = raw[8:] or "0"
        linux = f"loopb{n}"
        return {
            "key": f"LoopBack{n}",
            "kind": "loopback",
            "huawei": f"LoopBack{n}",
            "linux": linux,
            "vpp": f"host-{linux}",
            "vlan": None,
            "index": int(n) if str(n).isdigit() else 0,
            "media": "loopback",
        }
    if low.startswith("vlanif"):
        n = raw[6:]
        linux = f"vlanif{n}"
        return {
            "key": f"Vlanif{n}",
            "kind": "vlanif",
            "huawei": f"Vlanif{n}",
            "linux": linux,
            "vpp": f"host-{linux}",
            "vlan": int(n),
            "index": int(n),
            "media": "vlanif",
        }
    if low.startswith("tunnel"):
        n = raw[6:] or "0"
        linux = f"tun{n}"
        return {
            "key": f"Tunnel{n}",
            "kind": "tunnel",
            "huawei": f"Tunnel{n}",
            "linux": linux,
            "vpp": f"gre{n}",
            "vlan": None,
            "index": int(n) if str(n).isdigit() else 0,
            "media": "tunnel",
        }
    raise ValueError(f"无法识别的接口名 {raw}")


def all_ge_ports() -> list[dict]:
    return [parse_interface(f"GE0/0/{i}") for i in range(TOTAL_PORTS)]
