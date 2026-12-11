#!/usr/bin/env python3
"""在活网元上逐条执行 tools/audit_cli.txt 里的华为命令，按结果自动粗分类，供人工复核。

用法: PYTHONPATH=src python3 tools/audit_cli.py --name pe1 [--out build/audit-pe1.md]
分类规则（粗分，最终以人工复核为准）:
  ERR   输出以 Error 开头、含 Traceback、或为“不支持”
  EMPTY 输出为空
  RAW   输出明显是 FRR/VPP 原样输出（未转换成华为格式）
  OK    其余
"""

from __future__ import annotations

import os as _os
import sys as _sys
from pathlib import Path as _Path

# 不依赖 PYTHONPATH：sudo 会清掉它。从本文件位置找到 src/ 并传给子进程
_SRC = str(_Path(__file__).resolve().parent.parent / "src")
if _SRC not in _sys.path:
    _sys.path.insert(0, _SRC)
_os.environ["PYTHONPATH"] = _SRC + (_os.pathsep + _os.environ["PYTHONPATH"] if _os.environ.get("PYTHONPATH") else "")

import argparse
import re
import time
from pathlib import Path

RAW_MARKERS = (
    "Codes: K - kernel", "BGP router identifier", "vrf default", "Neighbor        V",
    "show ", "Area ID:", "Level-2 IS-IS", "Name               Idx", "Total number of neighbors",
    "Displayed ", "% Unknown command", "% Command incomplete",
)


def classify(out: str) -> str:
    s = out.strip()
    if not s:
        return "EMPTY"
    if s.startswith("Error") or "Traceback" in s or "不支持" in s:
        return "ERR"
    if any(m in s for m in RAW_MARKERS):
        return "RAW"
    return "OK"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--list", default=str(Path(__file__).with_name("audit_cli.txt")))
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    from ge_ne.cli import attach

    shell = attach(args.name)
    cmds = [l.strip() for l in Path(args.list).read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#")]
    rows, detail = [], []
    for cmd in cmds:
        t0 = time.time()
        try:
            out = shell.execute(cmd)
        except Exception as exc:  # noqa: BLE001
            out = f"Traceback: {exc!r}"
        cls = classify(out)
        first = re.sub(r"\s+", " ", out.strip().splitlines()[0] if out.strip() else "")[:70]
        rows.append(f"| {cls} | `{cmd}` | {time.time() - t0:.1f}s | {first.replace('|', '/')} |")
        detail.append(f"### {cmd}\n\n```\n{out.rstrip()[:3000]}\n```\n")
    summary = {k: sum(1 for r in rows if r.startswith(f"| {k} ")) for k in ("OK", "RAW", "EMPTY", "ERR")}
    text = (f"# CLI 审计 {args.name} {time.strftime('%F %T')}\n\n{summary}\n\n"
            "| 分类 | 命令 | 耗时 | 首行 |\n| --- | --- | --- | --- |\n" + "\n".join(rows)
            + "\n\n## 原始输出\n\n" + "\n".join(detail))
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print("\n".join(rows))
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
