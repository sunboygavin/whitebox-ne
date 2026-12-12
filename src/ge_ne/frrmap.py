"""FRR 全量命令的华为化映射（运行时）。

命令表 data/frr_cli.json 由 tools/gen_frr_cli.py 从 FRR 源码的命令定义生成：
每条记录是一条华为词序（hw）及其 FRR 模板（frr）。本模块负责：
  - 把记录挂进各华为视图的命令树（? 帮助、Tab 补全、缩写与原生命令一致）；
  - 执行时按模板还原成 FRR 命令，补上当前华为视图对应的 FRR 上下文，经 vtysh 下发。
原生华为命令（cli.py / cmdtree.py 里手写的）优先；只有原生命令树没有的路径才走这里。
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "frr_cli.json"

# 华为 Shell 视图 -> 生成表里的视图名
VIEW_ALIAS = {
    "bgp-af": None,  # 由地址族决定，见 gen_view()
    "vpn-af": "vpn",
    "sr-sl": None,
    "te-policy": None,
    "te-cp": None,
    "locator": None,
    "srv6": None,
}

# 这些生成命令会进入新的视图（FRR 也进入对应节点）：(视图, 匹配的华为前缀) -> 新视图
ENTER = [
    ("bgp", "ipv4-family vpnv4", "bgp-vpnv4"),
    ("bgp", "ipv6-family vpnv6", "bgp-vpnv6"),
    ("system", "ospfv3", "ospfv3"),
    ("system", "ripng", "ripng"),
    ("system", "rip", "rip"),
    ("system", "key chain", "keychain"),
    ("keychain", "key", "keychain-key"),
    ("interface", "link-params", "link-params"),
    ("bfd", "profile", "bfd-profile"),
    ("system", "nexthop-group", "nexthop-group"),
]


# FRR 的隐藏简写别名（show ip ro = show ip route）。华为没有这个关键字，暴露出来会让
# "dis ip ro" 落到 FRR 原生输出而不是 display ip routing-table
_HIDDEN_ALIASES = {"display ip ro", "display ipv6 ro"}


# 直通组件原生命令行的生成命令（display <任意文字> -> show <任意文字>）：用户面不提供，
# 组件原始回显只能在 diagnose 视图里用 display component control-plane 看
_RAW_PASSTHROUGH = {"display <TEXT>"}


@lru_cache(maxsize=1)
def table() -> dict:
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"entries": [], "help": {}, "stats": {}}


def gen_view(view: str, ctx: dict) -> str | None:
    if view == "bgp-af":
        af = ctx.get("bgp_af", "ipv4")
        return "bgp-af6" if af == "ipv6" else "bgp-af"
    if view in VIEW_ALIAS:
        return VIEW_ALIAS[view]
    return view


@lru_cache(maxsize=64)
def entries_for(gview: str) -> tuple:
    out = []
    for i, e in enumerate(table()["entries"]):
        if e["hw"] in _HIDDEN_ALIASES or e["hw"] in _RAW_PASSTHROUGH:
            continue
        if e["v"] == gview:
            out.append((i, e["hw"]))
        elif e["v"] == "user" and gview != "user" and e["hw"].startswith("display "):
            # display 在任何视图都可用
            out.append((i, e["hw"]))
    if gview == "ospf-area":
        # 华为区域视图：OSPF 的 "area <id> ..." 命令去掉前两个词
        for i, e in enumerate(table()["entries"]):
            if e["v"] == "ospf":
                toks = e["hw"].split()
                if len(toks) > 2 and toks[0] == "area":
                    out.append((i, " ".join(toks[2:])))
    return tuple(out)


def kw_help(word: str) -> str:
    return table()["help"].get(word, "")


def frr_context(node, view: str, ctx: dict) -> list[str]:
    """华为视图 -> 进入对应 FRR 节点的命令序列（在 configure terminal 之后）"""
    bgp = node.bgp or {}
    asn = bgp.get("asn", "")
    if view in ("system", "user"):
        return []
    if view == "interface":
        return [node.if_frr_ctx(ctx["spec"])]
    if view == "bgp":
        return [f"router bgp {asn}"]
    if view == "bgp-af":
        af = ctx.get("bgp_af", "ipv4")
        if af.startswith("vpn-"):
            return [f"router bgp {asn} vrf {af[4:]}", "address-family ipv4 unicast"]
        return [f"router bgp {asn}", f"address-family {af} unicast"]
    if view == "bgp-evpn":
        return [f"router bgp {asn}", "address-family l2vpn evpn"]
    if view == "bgp-vpnv4":
        return [f"router bgp {asn}", "address-family ipv4 vpn"]
    if view == "bgp-vpnv6":
        return [f"router bgp {asn}", "address-family ipv6 vpn"]
    if view == "ospf":
        return ["router ospf"]
    if view == "ospf-area":
        return ["router ospf"]
    if view == "ospfv3":
        return ["router ospf6"]
    if view == "isis":
        return [f"router isis {ctx.get('isis', '1')}"]
    if view == "rip":
        return ["router rip"]
    if view == "ripng":
        return ["router ripng"]
    if view == "route-policy":
        rp = node.route_policies.get(ctx.get("rp", ""), {})
        act = rp.get("nodes", {}).get(ctx.get("rp_node", "10"), {}).get("action", "permit")
        return [f"route-map {ctx.get('rp')} {act} {ctx.get('rp_node', '10')}"]
    if view in ("vpn", "vpn-af"):
        return [f"vrf {ctx.get('vrf')}"]
    if view == "bfd":
        return ["bfd"]
    if view == "bfd-sess":
        spec = node.ensure_if(ctx["bfd_if"])
        return ["bfd", f"peer {ctx['bfd_peer']} interface {spec['linux']}"]
    if view == "keychain":
        return [f"key chain {ctx.get('keychain')}"]
    if view == "keychain-key":
        return [f"key chain {ctx.get('keychain')}", f"key {ctx.get('key')}"]
    if view == "link-params":
        return [node.if_frr_ctx(ctx["spec"]), "link-params"]
    if view == "nexthop-group":
        return [f"nexthop-group {ctx.get('nhg')}"]
    if view == "bfd-profile":
        return ["bfd", f"profile {ctx.get('bfd_profile')}"]
    return []


def _ifname(tok: str) -> str:
    from .ports import parse_interface

    try:
        return parse_interface(tok)["linux"]
    except ValueError:
        return tok


def render(entry_idx: int, hw_pattern: str, tokens: list[str], area: str = "") -> str:
    """按 FRR 模板把用户输入（已展开的华为词）还原成 FRR 命令"""
    e = table()["entries"][entry_idx]
    pat = hw_pattern.split()
    vals: list[str] = []
    rest: list[str] = []
    for i, p in enumerate(pat):
        if p == "<TEXT>":
            rest = tokens[i:]
            break
        tok = tokens[i] if i < len(tokens) else ""
        vals.append(_ifname(tok) if p == "<IFNAME>" else tok)
    full = e["hw"].split()
    # 区域视图里去掉的 "area <id>" 两个词
    offset = len(full) - len(pat)
    if offset:
        vals = [full[0], area] + vals

    def sub(m: re.Match) -> str:
        idx = int(m.group(1))
        if m.group(2):
            tail = rest if not offset else rest
            return " ".join(_ifname(t) if re.match(r"^(GE|LoopBack|Vlanif|Tunnel)", t) else t for t in tail)
        return vals[idx] if idx < len(vals) else ""

    return re.sub(r"\{(\d+)(\*)?\}", sub, e["frr"]).strip()


def is_show(entry_idx: int) -> bool:
    return table()["entries"][entry_idx]["frr"].startswith(("show", "clear"))


def entering(view: str, hw_line: str) -> str | None:
    for v, prefix, new in ENTER:
        if v == view and (hw_line == prefix or hw_line.startswith(prefix + " ")):
            return new
    return None


def translate_error(out: str, line: str) -> str:
    low = out.lower()
    if "% unknown command" in low or "% invalid input" in low:
        return "Error: Unrecognized command found at '^' position.\n" + out.strip()
    if "% command incomplete" in low:
        return "Error: Incomplete command found at '^' position."
    if out.strip().startswith("%"):
        return "Error: " + out.strip().lstrip("% ")
    return out
