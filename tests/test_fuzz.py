"""命令行健壮性：任何输入都不能让命令行抛异常退出（离线，DryBackend）。

做法：在每个视图里，按命令树把每条命令展开成多种输入——完整合法、截断、参数换成非法值、
插入乱码/引号/超长/中文、在各位置加 ?、Tab 补全——逐条执行。命令行内部异常会被 Shell
转成 “Error: 内部错误”，出现即失败，并打印命令与调用栈位置。
"""

from __future__ import annotations

import random
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ge_ne import cmdtree  # noqa: E402
from ge_ne.backend import DryBackend  # noqa: E402
from ge_ne.cli import Shell  # noqa: E402
from ge_ne.node import Node  # noqa: E402
from ge_ne.profile import load_profile  # noqa: E402

GOOD = {
    "<A.B.C.D>": "10.1.1.1", "<IPADDR>": "10.1.1.2", "<X:X::X:X>": "2001:db8::1", "<MASK>": "255.255.255.0",
    "<IFNAME>": "GE0/0/0", "<STRING>": "abc", "<TEXT>": "hello world", "<PREFIX>": "10.0.0.0/8",
    "<PREFIX4>": "10.0.0.0/8", "<PREFIX6>": "2001:db8::/32", "<COLOR>": "101", "<WILDCARD>": "0.0.0.255",
    "<RD>": "1:1", "<RT>": "100:1", "<MAC>": "00e0-fc12-3456", "<HEX>": "ff", "<AS>": "100",
}
BAD = ["", "999.1.1.1", "-1", "0", "4294967296", "x" * 300, "'", '"', "中文", "::::", "GE9/9/9", "a b", "%s%n", "\\", "*"]


def sample(tok: str, bad: bool, rnd: random.Random) -> str:
    if bad:
        return rnd.choice(BAD)
    if tok in GOOD:
        return GOOD[tok]
    m = re.fullmatch(r"<(\d+)-(\d+)>", tok)
    if m:
        return str(rnd.randint(int(m.group(1)), int(m.group(2))))
    if tok.startswith("<"):
        return "1"
    return tok


ENTER = {
    "system": ["system-view"],
    "interface": ["system-view", "interface GE0/0/0"],
    "aaa": ["system-view", "aaa"],
    "netconf": ["system-view", "netconf"],
    "ui-vty": ["system-view", "user-interface vty 0 4"],
    "ike-proposal": ["system-view", "ike proposal 10"],
    "ike-peer": ["system-view", "ike peer HQ"],
    "ipsec-proposal": ["system-view", "ipsec proposal P1"],
    "ipsec-profile": ["system-view", "ipsec profile PF1"],
    "zone": ["system-view", "firewall zone trust"],
    "secpolicy": ["system-view", "security-policy"],
    "sec-rule": ["system-view", "security-policy", "rule name r1"],
    "diagnose": ["system-view", "diagnose"],
}


class CliFuzzTest(unittest.TestCase):
    def _shell(self):
        node = Node(load_profile("routing"), DryBackend(datapath="cpbridge"), tempfile.mkdtemp())
        return Shell(node)

    def _views(self):
        out = dict(ENTER)
        sh = self._shell()
        # 其余视图：在系统视图里找“进入视图”的命令
        for v in cmdtree.VIEWS:
            if v not in out and v != "user":
                out.setdefault(v, None)
        return out

    def _run(self, sh, line, bad_lines):
        for fn in (sh.execute, sh.help, sh.complete):
            try:
                res = fn(line)
            except Exception as exc:  # noqa: BLE001  shell 自己不该再抛
                bad_lines.append(f"{fn.__name__}({line!r}) raised {type(exc).__name__}: {exc}")
                continue
            text = res if isinstance(res, str) else ""
            if "内部错误" in text or "生成失败" in text:
                bad_lines.append(f"{fn.__name__}({line!r}) -> {text[:120]}")

    def test_no_internal_error(self):
        rnd = random.Random(20261212)
        bad_lines: list[str] = []
        total = 0
        for view, pats in cmdtree.VIEWS.items():
            enter = ENTER.get(view, [] if view == "user" else None)
            if enter is None:
                continue
            seqs = []
            for pat in pats + (cmdtree.COMMON if view == "user" else []):
                for seq in cmdtree._expand(pat)[:6]:
                    seq = [t for t in seq if not t.startswith("@")]
                    seqs.append(seq)
            for seq in seqs:
                variants = [
                    [sample(t, False, rnd) for t in seq],
                    [sample(t, False, rnd) for t in seq][: max(1, len(seq) // 2)],
                    [sample(t, t.startswith("<"), rnd) for t in seq],
                    [sample(t, False, rnd) for t in seq] + [rnd.choice(BAD) or "x"],
                ]
                for v in variants:
                    sh = self._shell()
                    for e in enter:
                        sh.execute(e)
                    line = " ".join(v)
                    for cand in (line, line + " ?", line[: len(line) // 2] + "?", line.upper(), "  " + line + "  "):
                        total += 1
                        self._run(sh, cand, bad_lines)
        for junk in ["", " ", "\t", "?", "??", "| include", "display |", "display | include (", "'", '"unterminated',
                     "undo", "undo undo", "x" * 5000, "\x00", "dis cur | i", "ping", "ping -c", "tracert -m",
                     "quit", "return", "display this", "save", "reset", "compare", "startup"]:
            sh = self._shell()
            for view in ("user", "system"):
                if view == "system":
                    sh.execute("system-view")
                total += 1
                self._run(sh, junk, bad_lines)
        print(f"fuzz: {total} inputs, {len(bad_lines)} internal errors")
        self.assertEqual(bad_lines, [], "\n".join(bad_lines[:60]))

    def test_valid_commands_parse(self):
        """每条手写命令按合法取值填好，命令树必须认得（不能报 Wrong parameter / Incomplete）。

        同一位置有多个候选参数时（ipv6 address <PREFIX> 与 <X:X::X:X> <0-128>）要能回溯，
        这类误拒在 2026-12-12 的组网测试里出现过。
        """
        rnd = random.Random(7)
        rejected: list[str] = []
        total = 0
        for view, pats in cmdtree.VIEWS.items():
            for pat in pats:
                for seq in cmdtree._expand(pat):
                    seq = [t for t in seq if not t.startswith("@")]
                    for _ in range(2):
                        line = " ".join(sample(t, False, rnd) for t in seq)
                        total += 1
                        _, err = cmdtree.expand(view, line)
                        if err and ("Wrong parameter" in err or "Incomplete" in err or "Unrecognized" in err):
                            rejected.append(f"[{view}] {line!r}: {err.splitlines()[-1]}")
        print(f"valid: {total} commands, {len(rejected)} rejected")
        self.assertEqual(rejected, [], "\n".join(rejected[:60]))


if __name__ == "__main__":
    unittest.main()
