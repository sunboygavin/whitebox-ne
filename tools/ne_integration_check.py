#!/usr/bin/env python3
"""网元整合检查：用户能不能看出网元里面是 FRR 和 VPP 拼起来的（不需要 VPP/FRR）。

做法：用一个“像真机一样回话”的假后端（FRR 回 FRR 原生格式、带 Linux 接口名，VPP 回 VPP
原生格式、带 VPP 接口名），把命令树里所有 display 命令（含 FRR 全量映射出来的 display 命令）
各执行一遍，看回显里有没有露出内部组件：

  - 组件名与分隔段：“---- FRR ----”“---- VPP ----”“FRRouting”“vpp v26”“vtysh”“vppctl”
  - 内部接口名：Linux 接口名（eth1、veth…）、VPP 接口名（host-eth1、GigabitEthernet0/8/0…）
  - FRR 原生提示：“Codes: K - kernel route”、以 “% ” 开头的报错

另外检查：组件拒绝配置时用户看到的报错、display version、内部组件的原始回显是否只能在
diagnose 视图里看到、用户视图有没有直通 vtysh/vppctl 的命令。

用法：
    python3 tools/ne_integration_check.py [源码目录，缺省 src] [--list]
--list 打印每条露出内部组件的命令。
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
SRC = Path(ARGS[0] if ARGS else Path(__file__).resolve().parents[1] / "src").resolve()
sys.path.insert(0, str(SRC))
os.environ.setdefault("NE_BOOTSTRAP", "empty")

from ge_ne import cmdtree  # noqa: E402
from ge_ne.backend import CommandError, DryBackend  # noqa: E402
from ge_ne.bootstrap import lines as boot_lines  # noqa: E402
from ge_ne.cli import Shell  # noqa: E402
from ge_ne.node import Node  # noqa: E402
from ge_ne.profile import load_profile  # noqa: E402


class FakeLive(DryBackend):
    """像真机一样回话：FRR/VPP 原生格式，接口用内部名。node 由调用方挂上。"""

    node = None

    def _names(self):
        ifs = list((self.node.ifs if self.node else {}).values())
        lx = [st.get("linux") for st in ifs if st.get("linux")] or ["eth1"]
        vp = [st.get("vpp") for st in ifs if st.get("vpp")] or ["GigabitEthernet0/8/0"]
        return lx, vp

    def vtysh(self, *cmds: str) -> str:
        super().vtysh(*cmds)
        cmd = " ".join(cmds)
        lx, _ = self._names()
        if cmd.endswith(" json"):
            return "{}"
        if "show version" in cmd:
            return "FRRouting 8.4.4 (ne1) on Linux(6.1.0).\nCopyright 1996-2005 Kunihiro Ishiguro, et al."
        if "running-config" in cmd:
            return f"frr version 8.4.4\nhostname ne1\n!\ninterface {lx[0]}\n ip address 10.0.0.1/24\nexit\n!"
        if cmd.startswith("show"):
            return ("Codes: K - kernel route, C - connected, S - static, R - RIP,\n"
                    "       O - OSPF, I - IS-IS, B - BGP, > - selected route, * - FIB route\n\n"
                    f"C>* 10.0.0.0/24 is directly connected, {lx[0]}, 00:01:02\n"
                    f"Interface {lx[0]} is up, line protocol is up\n"
                    f"Neighbor 10.0.0.2 Full/DR {lx[0]}:10.0.0.1")
        return ""

    def frr_set(self, *lines: str) -> str:
        super().frr_set(*lines)
        if any("REJECTME" in l for l in lines):
            raise CommandError("% Unknown command: REJECTME\n% Configuration failed.")
        return ""

    def vpp(self, line: str) -> str:
        out = super().vpp(line)
        if not line.startswith("show"):
            return out
        _, vp = self._names()
        if line.startswith("show version"):
            return "vpp v26.10-release built by root on build at 2026-10-01T00:00:00"
        if line.startswith("show interface"):
            return ("              Name               Idx    State  MTU (L3/IP4/IP6/MPLS)     Counter          Count\n"
                    f"{vp[0]}                1      up          9000/0/0/0     rx packets                    10\n"
                    "local0                            0     down          0/0/0/0")
        return f"{vp[0]} (up):\n  L3 10.0.0.1/24\nDBGvpp# show {line}"


LEAK = [
    (re.compile(r"----\s*(FRR|VPP)\s*----"), "组件分隔段"),
    (re.compile(r"FRRouting|\bvpp v\d|\bvtysh\b|\bvppctl\b|DBGvpp#"), "组件名/组件原始回显"),
    (re.compile(r"^Codes: K - kernel", re.M), "FRR 原生图例"),
    (re.compile(r"^% ", re.M), "FRR 原生报错"),
]


def leaks(node, text: str) -> list[str]:
    found = [why for rx, why in LEAK if rx.search(text or "")]
    names = set()
    for st in node.ifs.values():
        for k in ("linux", "vpp"):
            v = st.get(k)
            if v and v != st.get("huawei"):
                names.add(v)
    for nm in sorted(names, key=len, reverse=True):
        if re.search(r"(?<![\w/.-])" + re.escape(nm) + r"(?![\w/-])", text or ""):
            found.append(f"内部接口名 {nm}")
            break
    return found


def boot() -> tuple[Node, Shell]:
    root = tempfile.mkdtemp(prefix="ne-integ-")
    b = FakeLive()
    prof = sys.argv[sys.argv.index("--profile") + 1] if "--profile" in sys.argv else "routing"
    n = Node(load_profile(prof), b, root)
    b.node = n
    sh = Shell(n)
    sh.run_lines(boot_lines(prof, "legacy"), source="startup")
    sh.run_lines(["system-view", "interface GE0/0/1", "ip address 10.0.0.1 255.255.255.0", "quit",
                  "ospf 1", "area 0", "network 10.0.0.0 0.0.0.255", "return"], source="cli")
    return n, sh


FILL = {"<IFNAME>": "GE0/0/1", "<STRING>": "1", "<TEXT>": "x", "<IPADDR>": "10.0.0.2",
        "<A.B.C.D>": "10.0.0.2", "<X:X::X:X>": "2001:db8::1", "<PREFIX>": "10.0.0.0/24",
        "<PREFIX4>": "10.0.0.0/24", "<PREFIX6>": "2001:db8::/64", "<MASK>": "255.255.255.0"}


def fill(tok: str) -> str:
    if tok in FILL:
        return FILL[tok]
    m = re.fullmatch(r"<(\d+)-(\d+)>", tok)
    if m:
        return m.group(1) if int(m.group(1)) > 0 else "1"
    return "1" if tok.startswith("<") else tok


def expand(pattern: str, cap: int = 12) -> list[str]:
    """把 [ 可选 ] 与 { a | b } 展开成若干条具体命令（不追求穷举，覆盖每个分支至少一次）"""
    toks = pattern.split()

    def parse(i):
        seqs = [[]]
        while i < len(toks):
            t = toks[i]
            if t in ("]", "}", "|"):
                return seqs, i
            if t in ("[", "{"):
                close = "]" if t == "[" else "}"
                alts = []
                i += 1
                while True:
                    sub, i = parse(i)
                    alts.extend(sub)
                    if toks[i] == "|":
                        i += 1
                        continue
                    i += 1  # close
                    break
                if close == "]":
                    alts = [[]] + alts
                new = []
                for s in seqs:
                    for a in alts:
                        new.append(s + a)
                seqs = new[:cap]
                continue
            seqs = [s + [fill(t)] for s in seqs]
            i += 1
        return seqs, i

    seqs, _ = parse(0)
    return [" ".join(s) for s in seqs]


def native_displays() -> list[str]:
    pats = [p for p in cmdtree.USER + cmdtree.COMMON if p.startswith("display ")]
    out = []
    for p in pats:
        out.extend(expand(p))
    return sorted(set(out))


def generated_displays() -> list[str]:
    try:
        from ge_ne import frrmap
    except ImportError:
        return []
    out = set()
    for e in frrmap.table().get("entries", []):
        hw = e.get("hw", "")
        if hw.startswith("display ") and not hw.endswith(" json"):
            out.add(" ".join(fill(t) for t in hw.split()))
    return sorted(out)


def main() -> int:
    show_list = "--list" in sys.argv
    n, sh = boot()
    results = []

    def run(cmd: str) -> str:
        try:
            return sh.execute(cmd, source="cli") or ""
        except Exception as exc:  # noqa: BLE001
            return f"Error: internal {exc}"

    for group, cmds in (("原生 display 命令", native_displays()), ("FRR 映射的 display 命令", generated_displays())):
        bad = []
        for c in cmds:
            out = run(c)
            lk = leaks(n, out)
            if lk:
                bad.append((c, lk))
        results.append((group, len(cmds), bad))

    # 组件拒绝配置时的报错：取 OSPF 视图下一条 FRR 映射命令，让假 FRR 拒绝它
    from ge_ne.node import is_error

    errs = []
    sh.execute("system-view", source="cli")
    sh.execute("ospf 1", source="cli")
    probe = ""
    try:
        from ge_ne import frrmap

        for e in frrmap.table().get("entries", []):
            hw = e.get("hw", "")
            if e.get("node") == "OSPF_NODE" and not hw.startswith(("display", "undo")) and "<" not in hw:
                m = cmdtree.match(sh.view, hw.split()) if hasattr(cmdtree, "match") else None
                probe = hw
                break
    except ImportError:
        pass
    b = n.backend
    orig = b.frr_set

    def reject(*lines):
        return orig(*(list(lines) + ["REJECTME"]))

    b.frr_set = reject
    out = run(probe) if probe else "Error: 没有 FRR 映射命令"
    b.frr_set = orig
    sh.execute("return", source="cli")
    errs.append((probe, out, leaks(n, out)))

    ver = run("display version")
    raw_user = [p for p in cmdtree.USER + cmdtree.COMMON + cmdtree.SYSTEM
                if re.search(r"\b(vtysh|vppctl)\b", p)]

    total = 0
    passed = 0
    print("网元整合检查（源码 %s）" % SRC)
    for group, cnt, bad in results:
        total += 1
        ok = not bad
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {group}：{cnt} 条，露出内部组件 {len(bad)} 条")
        if show_list or (bad and len(bad) <= 5):
            for c, lk in bad[: (None if show_list else 5)]:
                print(f"        {c}  ←  {'、'.join(lk)}")
    total += 1
    ok = all(not lk for _, _, lk in errs) and all(is_error(o) for _, o, _ in errs)
    passed += ok
    first = (errs[0][1].strip().splitlines() or ["无输出"])
    print(f"{'PASS' if ok else 'FAIL'}  组件拒绝配置时的报错（{errs[0][0]}）：{' / '.join(l for l in first[:3] if l.strip('^ '))}")
    total += 1
    lk = leaks(n, ver)
    passed += not lk
    print(f"{'PASS' if not lk else 'FAIL'}  display version：{'只显示网元版本' if not lk else '、'.join(lk)}")
    total += 1
    passed += not raw_user
    print(f"{'PASS' if not raw_user else 'FAIL'}  用户视图/系统视图没有直通组件的命令："
          f"{'没有' if not raw_user else '; '.join(raw_user)}")
    # 内部组件原始回显：维护人员仍要能看到（排障），但只在 diagnose 视图、3 级以上
    run("system-view")
    d1 = run("diagnose")
    d2 = run("display component control-plane show version") if not is_error(d1) else d1
    run("return")
    d3 = run("display component control-plane show version")  # 用户视图不应直通
    ok = not is_error(d1) and "FRRouting" in d2 and "FRRouting" not in d3
    total += 1
    passed += ok
    why = "可以，diagnose 视图外看不到" if ok else (
        "没有 diagnose 视图" if is_error(d1) else "diagnose 视图外也能直接看到组件原始回显")
    print(f"{'PASS' if ok else 'FAIL'}  组件原始回显只在 diagnose 视图可看：{why}")
    print(f"\n{passed}/{total} 通过")
    summary = {"checks": total, "passed": passed,
               "native": [results[0][1], len(results[0][2])], "generated": [results[1][1], len(results[1][2])]}
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
