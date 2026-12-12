"""snmpd pass_persist：IF-MIB ifTable（.1.3.6.1.2.1.2）与 ifXTable（.1.3.6.1.2.1.31.1.1）。

数据面接口在 VPP 里，宿主机内核看不到，所以由本程序从 VPP 读接口状态与计数。
ifIndex = VPP sw_if_index + 1；ifName/ifDescr 用华为接口名。
用法（snmpd.conf）：pass_persist .1.3.6.1.2.1.2 python3 -m ge_ne.snmp_if <网元名>
"""

from __future__ import annotations

import sys
import time

_CACHE: dict = {"t": 0.0, "rows": {}}


def _oid_key(oid: str) -> tuple:
    return tuple(int(x) for x in oid.strip(".").split(".") if x)


def _table(name: str) -> dict[tuple, tuple[str, str]]:
    if time.time() - _CACHE["t"] < 2:
        return _CACHE["rows"]
    from .cli import attach_direct
    from .hwdisplay import vpp_ifs

    # snmpd 的 pass_persist 子进程在主程序外：经管理通道拿到的只是不带转发面的配置快照（读不到接口计数），
    # 这里只读，直接按 runtime.json 连转发面
    node = attach_direct(name, readonly=True).node
    oper = vpp_ifs(node)
    rows: dict[tuple, tuple[str, str]] = {}
    base = (1, 3, 6, 1, 2, 1, 2)
    xbase = (1, 3, 6, 1, 2, 1, 31, 1, 1, 1)
    items = []
    for hw, o in oper.items():
        st = node.ifs.get(hw, {})
        items.append((o["ifindex"] + 1, hw, st, o))
    rows[base + (1, 0)] = ("integer", str(len(items)))
    for idx, hw, st, o in sorted(items):
        kind = st.get("kind")
        iftype = 24 if kind == "loopback" else (135 if st.get("vlan") else 6)
        admin = 1 if st.get("admin_up", True) else 2
        operst = 1 if o.get("oper") == "up" else 2
        mac = o.get("mac", "")
        speed_mbps = 1000
        try:
            speed_mbps = int(str(st.get("speed") or "1000"))
        except ValueError:
            pass
        mtu = int(st.get("mtu") or o.get("l3mtu") or 1500)
        t = base + (2, 1)
        cols = {
            1: ("integer", str(idx)), 2: ("string", hw), 3: ("integer", str(iftype)), 4: ("integer", str(mtu)),
            5: ("gauge", str(min(4294967295, speed_mbps * 1_000_000))),
            6: ("octet", " ".join(mac.split(":")) if mac else ""),
            7: ("integer", str(admin)), 8: ("integer", str(operst)), 9: ("timeticks", "0"),
            10: ("counter", str(o.get("rx_bytes", 0) % 2 ** 32)), 11: ("counter", str(o.get("rx_pkts", 0) % 2 ** 32)),
            13: ("counter", str(o.get("drops", 0) % 2 ** 32)), 14: ("counter", str(o.get("rx_err", 0) % 2 ** 32)),
            16: ("counter", str(o.get("tx_bytes", 0) % 2 ** 32)), 17: ("counter", str(o.get("tx_pkts", 0) % 2 ** 32)),
            19: ("counter", "0"), 20: ("counter", str(o.get("tx_err", 0) % 2 ** 32)),
        }
        for c, v in cols.items():
            rows[t + (c, idx)] = v
        xc = {1: ("string", hw), 6: ("counter64", str(o.get("rx_bytes", 0))), 7: ("counter64", str(o.get("rx_pkts", 0))),
              10: ("counter64", str(o.get("tx_bytes", 0))), 11: ("counter64", str(o.get("tx_pkts", 0))),
              15: ("gauge", str(speed_mbps)), 16: ("integer", "1"), 17: ("integer", "1"),
              18: ("string", st.get("description") or "")}
        for c, v in xc.items():
            rows[xbase + (c, idx)] = v
    _CACHE.update(t=time.time(), rows=rows)
    return rows


def main() -> int:
    name = sys.argv[1]
    out = sys.stdout
    while True:
        line = sys.stdin.readline()
        if not line:
            return 0
        cmd = line.strip()
        if cmd == "PING":
            out.write("PONG\n")
        elif cmd in ("get", "getnext"):
            oid = sys.stdin.readline().strip()
            try:
                rows = _table(name)
            except Exception:
                rows = {}
            key = _oid_key(oid)
            hit = None
            if cmd == "get":
                if key in rows:
                    hit = key
            else:
                root = (1, 3, 6, 1, 2, 1, 2) if key[:7] == (1, 3, 6, 1, 2, 1, 2) else (1, 3, 6, 1, 2, 1, 31, 1, 1)
                for k in sorted(rows):
                    if k > key and k[:len(root)] == root:
                        hit = k
                        break
            if hit is None:
                out.write("NONE\n")
            else:
                t, v = rows[hit]
                out.write("." + ".".join(map(str, hit)) + "\n" + t + "\n" + v + "\n")
        elif cmd == "set":
            sys.stdin.readline()
            sys.stdin.readline()
            out.write("not-writable\n")
        else:
            out.write("NONE\n")
        out.flush()


if __name__ == "__main__":
    raise SystemExit(main())
