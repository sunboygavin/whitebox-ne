#!/usr/bin/env python3
"""由 src/ge_ne/data/frr_cli.json 生成《华为命令-FRR 全量对照》附录。

用法：python3 tools/gen_cmd_doc.py > docs/华为命令-FRR全量对照.md
每条 FRR 命令定义一行：所在华为视图、华为写法（最短一种展开 + 变体数）、FRR 原定义、FRR 说明。
"""

from __future__ import annotations

import json
from collections import OrderedDict, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "src/ge_ne/data/frr_cli.json").read_text(encoding="utf-8"))

VIEW_TITLE = OrderedDict([
    ("user", "用户视图 / 任意视图（display、reset）"),
    ("system", "系统视图 [CPE]"),
    ("interface", "接口视图 [CPE-GE0/0/0]"),
    ("vpn", "VPN 实例视图 [CPE-vpn-instance-X]"),
    ("bgp", "BGP 视图 [CPE-bgp]"),
    ("bgp-af", "BGP IPv4 单播 / VPN 实例地址族视图（ipv4-family unicast | vpn-instance X）"),
    ("bgp-af6", "BGP IPv6 单播地址族视图（ipv6-family unicast）"),
    ("bgp-vpnv4", "BGP VPNv4 地址族视图（ipv4-family vpnv4）"),
    ("bgp-vpnv6", "BGP VPNv6 地址族视图（ipv6-family vpnv6）"),
    ("bgp-evpn", "BGP EVPN 地址族视图（l2vpn-family evpn）"),
    ("bgp-af-mc", "BGP IPv4 组播地址族"),
    ("bgp-af6-mc", "BGP IPv6 组播地址族"),
    ("bgp-af-lu", "BGP IPv4 标签单播地址族"),
    ("bgp-af6-lu", "BGP IPv6 标签单播地址族"),
    ("bgp-flowspec", "BGP IPv4 Flowspec 地址族"),
    ("bgp-flowspec6", "BGP IPv6 Flowspec 地址族"),
    ("bgp-srv6", "BGP segment-routing srv6"),
    ("ospf", "OSPF 视图 [CPE-ospf-1]（区域相关命令在区域视图里可省去 area <id>）"),
    ("ospfv3", "OSPFv3 视图（ospfv3）"),
    ("isis", "IS-IS 视图 [CPE-isis-1]"),
    ("rip", "RIP 视图"),
    ("ripng", "RIPng 视图"),
    ("route-policy", "路由策略视图 [CPE-route-policy]"),
    ("bfd", "BFD 视图"),
    ("bfd-sess", "BFD 会话视图"),
    ("bfd-profile", "BFD 模板视图"),
    ("keychain", "Key chain 视图"),
    ("keychain-key", "Key 视图"),
    ("link-params", "接口 link-params 视图"),
    ("nexthop-group", "下一跳组视图"),
    ("frr-segment-routing", "FRR segment-routing 视图（建议用华为 segment-routing ipv6）"),
    ("frr-srv6", "FRR srv6 视图"),
    ("frr-srv6-locators", "FRR srv6 locators 视图"),
    ("frr-srv6-locator", "FRR srv6 locator 视图"),
])


def main() -> None:
    groups: dict[str, OrderedDict] = defaultdict(OrderedDict)
    for e in DATA["entries"]:
        key = e["def"]
        g = groups[e["v"]].setdefault(key, {"forms": [], "src": e["src"], "node": e["node"]})
        g["forms"].append(e["hw"])
    st = DATA["stats"]
    print("# 华为命令 - FRR 全量对照（自动生成）\n")
    print("本文件由 `tools/gen_cmd_doc.py` 从运行时命令表 `src/ge_ne/data/frr_cli.json` 生成，"
          "命令表由 `tools/gen_frr_cli.py` 从 FRR 8.4.4 源码的全部命令定义生成。不要手改。\n")
    print(f"- 产品运行的守护进程里的 FRR 命令定义：{st['frr_commands']} 条（含各节点重复安装）")
    print(f"- 映射为华为命令的定义：{st['exposed']} 条，展开后的华为命令：{st['linear']} 条")
    print(f"- 其中 {st['tail_text']} 条尾部参数组合过多，华为写法里显示为 `<TEXT>`："
          "前面的关键字照常 `?`/Tab，后面的参数按 FRR 原语法写，由 FRR 校验\n")
    print("规则见《华为命令参考》第二章。表中“华为写法”给出最短的一种展开，"
          "`+N` 表示还有 N 种写法（可选参数、多选一），在设备上用 `?` 逐级查看。\n")
    for view, title in VIEW_TITLE.items():
        if view not in groups:
            continue
        rows = groups[view]
        print(f"\n## {title}\n")
        print(f"共 {len(rows)} 条定义。\n")
        print("| 华为写法 | 变体 | FRR 原命令定义 | 进程 |")
        print("| --- | --- | --- | --- |")
        for fdef, g in rows.items():
            forms = sorted(set(g["forms"]), key=lambda x: (len(x.split()), x))
            hw = forms[0].replace("|", "\\|")
            more = f"+{len(forms) - 1}" if len(forms) > 1 else ""
            print(f"| `{hw}` | {more} | `{fdef.replace('|', '¦')}` | {g['src']} |")


if __name__ == "__main__":
    main()
