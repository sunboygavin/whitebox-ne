#!/usr/bin/env python3
"""从 FRR 的命令定义（frr.xref）生成华为风格命令表。

用法：python3 tools/gen_frr_cli.py <FRR 源码树>/frr.xref
产物：src/ge_ne/data/frr_cli.json（运行时命令表）

做法：
  1. 解析每条 FRR 命令的语法（<a|b> 多选一、[x] 可选、{a|b} 无序可选、变量 A.B.C.D/WORD/(1-255)…），
     按出现顺序把 FRR 自带的英文说明对应到每个词。
  2. FRR 节点 → 华为视图（router bgp → bgp 视图，address-family ipv4 unicast → ipv4-family unicast，…）。
  3. 词法翻译：show→display、no→undo、neighbor→peer、remote-as→as-number、route-map→route-policy …
     词组规则先于单词规则。同一位置两个 FRR 词翻成同一华为词时保留 FRR 原词，保证可逆。
  4. 展开成线性命令（每条 FRR 命令至多 MAX_EXPAND 条）；超出的复杂尾部收成 <TEXT>，原样交给 FRR 校验。
每条记录保存华为词序与 FRR 模板，执行时按模板还原为 FRR 命令，在对应 FRR 上下文里经 vtysh 下发。
"""

from __future__ import annotations

import json
import re
import sys
from itertools import product
from pathlib import Path

MAX_EXPAND = 48
DAEMONS = {"zebra", "staticd", "bgpd", "ospfd", "ospf6d", "isisd", "bfdd", "ripd", "ripngd", "lib"}

# FRR 节点 → 华为视图。只收本产品实际运行的守护进程（zebra/staticd/bgpd/ospfd/ospf6d/isisd/bfdd/ripd/ripngd）
NODE_VIEW = {
    "VIEW_NODE": "user",
    "ENABLE_NODE": "user",
    "CONFIG_NODE": "system",
    "INTERFACE_NODE": "interface",
    "VRF_NODE": "vpn",
    "BGP_NODE": "bgp",
    "BGP_IPV4_NODE": "bgp-af",
    "BGP_IPV6_NODE": "bgp-af6",
    "BGP_VPNV4_NODE": "bgp-vpnv4",
    "BGP_VPNV6_NODE": "bgp-vpnv6",
    "BGP_EVPN_NODE": "bgp-evpn",
    "BGP_IPV4M_NODE": "bgp-af-mc",
    "BGP_IPV6M_NODE": "bgp-af6-mc",
    "BGP_IPV4L_NODE": "bgp-af-lu",
    "BGP_IPV6L_NODE": "bgp-af6-lu",
    "BGP_FLOWSPECV4_NODE": "bgp-flowspec",
    "BGP_FLOWSPECV6_NODE": "bgp-flowspec6",
    "BGP_SRV6_NODE": "bgp-srv6",
    "OSPF_NODE": "ospf",
    "OSPF6_NODE": "ospfv3",
    "ISIS_NODE": "isis",
    "RIP_NODE": "rip",
    "RIPNG_NODE": "ripng",
    "RMAP_NODE": "route-policy",
    "BFD_NODE": "bfd",
    "BFD_PEER_NODE": "bfd-sess",
    "BFD_PROFILE_NODE": "bfd-profile",
    "SEGMENT_ROUTING_NODE": "frr-segment-routing",
    "SRV6_NODE": "frr-srv6",
    "SRV6_LOCS_NODE": "frr-srv6-locators",
    "SRV6_LOC_NODE": "frr-srv6-locator",
    "KEYCHAIN_NODE": "keychain",
    "KEYCHAIN_KEY_NODE": "keychain-key",
    "LINK_PARAMS_NODE": "link-params",
    "NH_GROUP_NODE": "nexthop-group",
}

# 与产品无关、或 vtysh 自身的命令
SKIP_PREFIX = (
    "configure", "end", "exit", "quit", "list", "find", "do ", "write", "copy", "terminal",
    "who", "echo", "enable", "disable", "service", "line vty", "banner", "password",
    "log ", "no log", "debug", "no debug", "undebug", "show debugging", "show running-config",
    "show startup-config", "show history", "show memory", "show modules", "show thread",
    "show work-queues", "show logging", "show yang", "show configuration", "show error",
    "mpls ldp", "show mpls ldp", "show eigrp", "show babel", "show pbr", "show pathd",
    "show sr-te", "show openfabric", "show vnc", "show rpki", "show bgp vnc", "frr ",
    "rpki", "vnc", "show ip pim", "show ipv6 pim", "show ip igmp", "show ip mroute",
    "show ip msdp", "show nhrp", "show dmvpn", "show vrrp", "show zebra client",
    "zebra ", "show zebra", "table ", "allow-external-route-update", "fpm ", "show fpm",
    "mgmt ", "show mgmt", "show northbound", "northbound", "rfp ", "show rfp",
    "debug ", "clear zebra", "clear log",
)

# 词组规则（FRR 词序列 → 华为词序列），从命令起始处或任意位置匹配
PHRASES = [
    # 显示
    (["show", "ip", "bgp"], ["display", "bgp"]),
    (["show", "bgp"], ["display", "bgp"]),
    (["show", "ip", "route"], ["display", "ip", "routing-table"]),
    (["show", "ipv6", "route"], ["display", "ipv6", "routing-table"]),
    (["show", "ip", "ospf"], ["display", "ospf"]),
    (["show", "ipv6", "ospf6"], ["display", "ospfv3"]),
    (["show", "ip", "rip"], ["display", "rip"]),
    (["show", "ipv6", "ripng"], ["display", "ripng"]),
    (["show", "interface"], ["display", "interface"]),
    (["show", "ip", "prefix-list"], ["display", "ip", "ip-prefix"]),
    (["show", "ipv6", "prefix-list"], ["display", "ip", "ipv6-prefix"]),
    (["show", "route-map"], ["display", "route-policy"]),
    (["show", "bgp", "community-list"], ["display", "ip", "community-filter"]),
    (["clear", "ip", "bgp"], ["reset", "bgp"]),
    (["clear", "bgp"], ["reset", "bgp"]),
    (["clear", "ip", "ospf"], ["reset", "ospf"]),
    (["clear", "isis"], ["reset", "isis"]),
    (["clear"], ["reset"]),
    (["show"], ["display"]),
    # 配置
    (["ip", "route"], ["ip", "route-static"]),
    (["ipv6", "route"], ["ipv6", "route-static"]),
    (["ip", "prefix-list"], ["ip", "ip-prefix"]),
    (["ipv6", "prefix-list"], ["ip", "ipv6-prefix"]),
    (["bgp", "community-list"], ["ip", "community-filter"]),
    (["bgp", "large-community-list"], ["ip", "large-community-filter"]),
    (["bgp", "extcommunity-list"], ["ip", "extcommunity-filter"]),
    (["bgp", "as-path", "access-list"], ["ip", "as-path-filter"]),
    (["bgp", "router-id"], ["router-id"]),
    (["router", "bgp"], ["bgp"]),
    (["router", "ospf6"], ["ospfv3"]),
    (["router", "ospf"], ["ospf"]),
    (["router", "isis"], ["isis"]),
    (["router", "rip"], ["rip"]),
    (["router", "ripng"], ["ripng"]),
    (["address-family", "ipv4", "unicast"], ["ipv4-family", "unicast"]),
    (["address-family", "ipv6", "unicast"], ["ipv6-family", "unicast"]),
    (["address-family", "ipv4", "vpn"], ["ipv4-family", "vpnv4"]),
    (["address-family", "ipv6", "vpn"], ["ipv6-family", "vpnv6"]),
    (["address-family", "l2vpn", "evpn"], ["l2vpn-family", "evpn"]),
    (["ip", "ospf"], ["ospf"]),
    (["ipv6", "ospf6"], ["ospfv3"]),
    (["ip", "router", "isis"], ["isis", "enable"]),
    (["ipv6", "router", "isis"], ["isis", "ipv6", "enable"]),
    (["isis", "network", "point-to-point"], ["isis", "circuit-type", "p2p"]),
    (["ip", "address"], ["ip", "address"]),
    (["match", "ip", "address", "prefix-list"], ["if-match", "ip-prefix"]),
    (["match", "ipv6", "address", "prefix-list"], ["if-match", "ipv6", "address", "prefix-list"]),
    (["set", "metric"], ["apply", "cost"]),
    (["set", "local-preference"], ["apply", "local-preference"]),
    (["set", "weight"], ["apply", "preferred-value"]),
    (["set", "as-path", "prepend"], ["apply", "as-path"]),
    (["soft-reconfiguration", "inbound"], ["keep-all-routes"]),
    (["neighbor"], ["peer"]),
    (["no"], ["undo"]),
]

# 单词规则
WORDS = {
    "remote-as": "as-number",
    "update-source": "connect-interface",
    "ebgp-multihop": "ebgp-max-hop",
    "activate": "enable",
    "next-hop-self": "next-hop-local",
    "route-reflector-client": "reflect-client",
    "maximum-prefix": "route-limit",
    "allowas-in": "allow-as-loop",
    "send-community": "advertise-community",
    "default-originate": "default-route-advertise",
    "redistribute": "import-route",
    "connected": "direct",
    "passive-interface": "silent-interface",
    "route-map": "route-policy",
    "prefix-list": "ip-prefix",
    "match": "if-match",
    "set": "apply",
    "vrf": "vpn-instance",
    "timers": "timer",
    "net": "network-entity",
    "is-type": "is-level",
    "metric-style": "cost-style",
    "level-2-only": "level-2",
    "distance": "preference",
    "access-list": "acl",
    "in": "import",
    "out": "export",
}

VAR_RE = re.compile(r"^[A-Z][A-Z0-9_.:/-]*(\.\.\.)?$")


def tokenize(s: str) -> list[str]:
    s = s.replace("\t", " ")
    out, buf = [], ""
    for ch in s:
        if ch in "<>[]{}|":
            if buf.strip():
                out.append(buf.strip())
            buf = ""
            out.append(ch)
        elif ch == " ":
            if buf.strip():
                out.append(buf.strip())
            buf = ""
        else:
            buf += ch
    if buf.strip():
        out.append(buf.strip())
    return out


class P:
    """语法树：('seq', [..]) ('alt', [..]) ('opt', node) ('set', [..]) ('tok', text, doc)"""


def parse(tokens: list[str], docs: list[str]) -> tuple:
    pos = 0
    di = 0

    def nextdoc() -> str:
        nonlocal di
        d = docs[di] if di < len(docs) else ""
        di += 1
        return d

    def seq(stop: set[str]) -> tuple:
        nonlocal pos
        items = []
        while pos < len(tokens) and tokens[pos] not in stop:
            t = tokens[pos]
            if t == "<":
                pos += 1
                items.append(alts(">"))
            elif t == "[":
                pos += 1
                items.append(("opt", alts("]")))
            elif t == "{":
                pos += 1
                items.append(("set", alts("}")[1]))
            else:
                pos += 1
                text = t.split("$")[0]
                doc = nextdoc()
                if text:
                    items.append(("tok", text, doc))
        return ("seq", items)

    def alts(close: str) -> tuple:
        nonlocal pos
        branches = [seq({"|", close})]
        while pos < len(tokens) and tokens[pos] == "|":
            pos += 1
            branches.append(seq({"|", close}))
        pos += 1  # close
        return ("alt", branches)

    return seq(set())


def expand(node: tuple, limit: int) -> list[list[tuple]] | None:
    """返回线性展开的 [(text, doc), ...] 列表；超出 limit 返回 None"""
    kind = node[0]
    if kind == "tok":
        return [[(node[1], node[2])]]
    if kind == "seq":
        acc: list[list[tuple]] = [[]]
        for it in node[1]:
            sub = expand(it, limit)
            if sub is None:
                return None
            acc = [a + b for a in acc for b in sub]
            if len(acc) > limit:
                return None
        return acc
    if kind == "alt":
        out = []
        for br in node[1]:
            sub = expand(br, limit)
            if sub is None:
                return None
            out += sub
            if len(out) > limit:
                return None
        return out
    if kind == "opt":
        sub = expand(node[1], limit)
        if sub is None:
            return None
        return [[]] + sub
    if kind == "set":
        # 无序可选组：按书写顺序，每项可有可无
        acc = [[]]
        for br in node[1]:
            sub = expand(br, limit)
            if sub is None:
                return None
            acc = [a + b for a in acc for b in ([[]] + sub)]
            if len(acc) > limit:
                return None
        return acc
    return None


def partial(tree: tuple) -> list[list[tuple]]:
    """整条展开超限：展开尽量长的前缀，其余收成 <TEXT>"""
    items = tree[1] if tree[0] == "seq" else [tree]
    best = None
    for cut in range(len(items), 0, -1):
        sub = expand(("seq", items[:cut]), MAX_EXPAND)
        if sub is not None and any(sub):
            best = (cut, sub)
            break
    if not best:
        return []
    cut, sub = best
    if cut == len(items):
        return sub
    tail = ("LINE...", "Remaining arguments (FRR syntax)")
    return [s + [tail] for s in sub if s]


def first_tokens(node: tuple, n: int) -> list[tuple]:
    """复杂命令：取开头的确定词（纯 seq 前缀）"""
    out = []
    if node[0] != "seq":
        return out
    for it in node[1]:
        if it[0] == "tok" and len(out) < n:
            out.append((it[1], it[2]))
        else:
            break
    return out


def param_of(text: str) -> str | None:
    if re.match(r"^\(\d+-\d+\)$", text):
        return "<" + text[1:-1] + ">"
    if text in ("A.B.C.D",):
        return "<A.B.C.D>"
    if text in ("A.B.C.D/M",):
        return "<PREFIX4>"
    if text in ("X:X::X:X",):
        return "<X:X::X:X>"
    if text in ("X:X::X:X/M",):
        return "<PREFIX6>"
    if text in ("IFNAME", "INTERFACE", "IF_NAME"):
        return "<IFNAME>"
    if text.endswith("...") or text in ("LINE", ".LINE"):
        return "<TEXT>"
    if VAR_RE.match(text) or text.startswith("(") or ":" in text and text.upper() == text:
        return "<STRING>"
    return None


def translate(frr: list[str]) -> list[tuple[str, list[str]]]:
    """FRR 词序 → [(华为词, [对应 FRR 词...]), ...]"""
    out: list[tuple[str, list[str]]] = []
    i = 0
    while i < len(frr):
        hit = None
        if param_of(frr[i]) is None:
            for src, dst in PHRASES:
                if frr[i:i + len(src)] == src:
                    hit = (src, dst)
                    break
        if hit:
            src, dst = hit
            for j, h in enumerate(dst):
                out.append((h, src if j == 0 else []))
            if len(dst) < len(src) and not dst:
                pass
            i += len(src)
            continue
        t = frr[i]
        out.append((WORDS.get(t, t) if param_of(t) is None else t, [t]))
        i += 1
    return out


def main() -> int:
    xref = json.load(open(sys.argv[1]))
    node_names = []
    src = Path(sys.argv[1]).parent / "lib" / "command.h"
    body = src.read_text()
    body = body[body.index("enum node_type {"):]
    body = body[:body.index("};")]
    for line in body.splitlines()[1:]:
        m = re.match(r"\s*([A-Z0-9_]+)\s*(=\s*\d+)?,", line)
        if m:
            node_names.append(m.group(1))

    entries = []
    helps: dict[str, str] = {}
    seen: dict[tuple, int] = {}
    stats = {"frr_commands": 0, "exposed": 0, "linear": 0, "tail_text": 0}
    for key, defs in sorted(xref["cli"].items()):
        if key.endswith("_vtysh"):
            continue
        for daemon, info in defs.items():
            if daemon.split("/")[0] not in DAEMONS:
                continue
            string = info.get("string") or ""
            doc = (info.get("doc") or "").split("\n")
            for nd in info.get("nodes", []):
                node = node_names[nd["node"]] if nd["node"] < len(node_names) else ""
                view = NODE_VIEW.get(node)
                stats["frr_commands"] += 1
                if not view:
                    continue
                low = string.strip()
                if low.startswith("[no] "):
                    pass
                if any(low.startswith(p) or low.startswith("no " + p) for p in SKIP_PREFIX):
                    continue
                if view == "user" and not (low.startswith("show") or low.startswith("clear")
                                           or low.startswith("ping") or low.startswith("traceroute")):
                    continue
                toks = tokenize(string)
                try:
                    tree = parse(toks, [d for d in doc])
                except Exception:
                    continue
                seqs = expand(tree, MAX_EXPAND)
                tail = False
                if seqs is None:
                    seqs = partial(tree)
                    if not seqs:
                        continue
                    tail = True
                    stats["tail_text"] += 1
                stats["exposed"] += 1
                for seqt in seqs:
                    frr_toks = [t for t, _ in seqt]
                    if not frr_toks:
                        continue
                    for t, d in seqt:
                        if param_of(t) is None and d and t not in helps:
                            helps[t] = d.strip()
                    tr = translate(frr_toks)
                    hw = []
                    tmpl = []
                    idx = 0
                    for h, srcs in tr:
                        p = param_of(h) if srcs == [h] else None
                        if p:
                            hw.append(p)
                            tmpl.append(("{%d*}" % idx) if p == "<TEXT>" else ("{%d}" % idx))
                        else:
                            hw.append(h)
                            tmpl.extend(srcs)
                        idx += 1
                    k = (view, tuple(hw))
                    if k in seen:
                        continue
                    seen[k] = len(entries)
                    entries.append({
                        "v": view,
                        "hw": " ".join(hw),
                        "frr": " ".join(tmpl),
                        "src": daemon.split("/")[0],
                        "node": node,
                        "def": re.sub(r"\s+", " ", string.strip()),
                        "tail": tail,
                    })
                    stats["linear"] += 1
    # 华为关键字说明：FRR 原词的英文说明挂到翻译后的华为词上
    hw_help = {}
    for frr_kw, d in helps.items():
        hw_kw = WORDS.get(frr_kw, frr_kw)
        hw_help.setdefault(hw_kw, d)
    out = {"stats": stats, "help": hw_help, "entries": entries}
    dst = Path(__file__).resolve().parent.parent / "src" / "ge_ne" / "data" / "frr_cli.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps(stats), "->", dst, f"{dst.stat().st_size // 1024} KiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
