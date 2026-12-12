#!/usr/bin/env python3
"""测试报告取证：在活网元上真实执行"登录 → 查询配置 → 查询状态"，把原样输出写成 Markdown 片段。

前提：scripts/srv6-evpn-lab.sh --keep 的三网元组网在运行，并且已跑过 tests/live_mgmt.py --name pe1
（配置了 AAA 用户 netadmin / ro、SSH 2201、NETCONF 8301）。
用法：sudo python3 tests/report_capture.py --name pe1 --out build/report-capture.md
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
os.environ["PYTHONPATH"] = str(ROOT / "src")


def necli(name: str, *cmds: str) -> str:
    args = ["python3", "-m", "ge_ne.cli", "--name", name]
    for c in cmds:
        args += ["-c", c]
    return subprocess.run(args, capture_output=True, text=True, timeout=120).stdout


def block(title: str, cmd: str, out: str, lines: int = 0) -> str:
    body = out.rstrip("\n")
    if lines and body.count("\n") > lines:
        keep = body.splitlines()
        body = "\n".join(keep[:lines]) + f"\n...（共 {len(keep)} 行，以下省略）"
    return f"**{title}**\n\n```\n{cmd}\n{body}\n```\n"


def ssh_shell(host: str, port: int, user: str, pw: str, cmds: list[str]) -> str:
    import paramiko

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(host, port, user, pw, look_for_keys=False, allow_agent=False, timeout=10)
    ch = c.invoke_shell(width=160, height=200)
    buf = ""

    def read(wait: float = 1.5) -> str:
        nonlocal buf
        end = time.time() + wait
        out = ""
        while time.time() < end:
            if ch.recv_ready():
                out += ch.recv(65535).decode(errors="replace")
                end = time.time() + 0.6
            time.sleep(0.05)
        return out

    text = read(2.5)
    for cmd in cmds:
        ch.send(cmd + "\r")
        text += read(3)
    c.close()
    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text).replace("\r", "")
    return text


def netconf(host: str, port: int, user: str, pw: str) -> str:
    from ncclient import manager

    with manager.connect(host=host, port=port, username=user, password=pw, hostkey_verify=False,
                         look_for_keys=False, allow_agent=False, timeout=20) as m:
        caps = [c for c in m.server_capabilities if "ietf" in c or "whitebox" in c][:8]
        parts = []
        for flt in ('<system xmlns="urn:ietf:params:xml:ns:yang:ietf-system"><hostname/></system>',
                    '<interfaces xmlns="urn:ietf:params:xml:ns:yang:ietf-interfaces"><interface><name>GE0/0/0</name>'
                    '</interface></interfaces>'):
            parts.append(m.get_config(source="running", filter=("subtree", flt)).xml)
        xml = "\n".join(parts)
        xml = re.sub(r">\s*<", ">\n<", xml)
        return "server capabilities（部分）:\n  " + "\n  ".join(caps) + "\n\nget-config（ietf-system hostname；ietf-interfaces GE0/0/0）:\n" \
            + "\n".join(xml.splitlines()[:60])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="pe1")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--ssh-port", type=int, default=2201)
    ap.add_argument("--nc-port", type=int, default=8301)
    ap.add_argument("--out", default=str(ROOT / "build" / "report-capture.md"))
    a = ap.parse_args()
    n = a.name
    parts: list[str] = [f"<!-- 生成时间 {time.strftime('%F %T')}，网元 {n} -->\n"]

    parts.append("### 登录\n")
    parts.append(block("本机命令行（necli，相当于 Console 口，15 级）", f"$ sudo necli {n}  # 非交互：necli {n} -c '<命令>'",
                       necli(n, "display version")))
    try:
        parts.append(block("SSH 登录命令行（STelnet，AAA 用户 netadmin，15 级）",
                           f"$ ssh -p {a.ssh_port} netadmin@<管理地址>",
                           ssh_shell(a.host, a.ssh_port, "netadmin", "Admin@2026",
                                     ["display users", "display ssh server status", "quit"])))
        parts.append(block("SSH 登录（1 级只读用户 ro：可查询，不能进系统视图）",
                           f"$ ssh -p {a.ssh_port} ro@<管理地址>",
                           ssh_shell(a.host, a.ssh_port, "ro", "Read@2026x",
                                     ["display ip interface brief", "system-view", "quit"])))
    except Exception as exc:  # noqa: BLE001
        parts.append(f"SSH 取证失败：{exc}\n")
    try:
        parts.append(block("NETCONF over SSH（RFC 6241/6242，ncclient 标准客户端）",
                           f"$ python3 -c 'from ncclient import manager; manager.connect(host=..., port={a.nc_port}, ...)'",
                           netconf(a.host, a.nc_port, "netadmin", "Admin@2026")))
    except Exception as exc:  # noqa: BLE001
        parts.append(f"NETCONF 取证失败：{exc}\n")

    parts.append("\n### 查询配置\n")
    for title, cmd, lim in [
        ("整机运行配置", "display current-configuration", 0),
        ("只看某一段（接口 GE0/0/0）", "display current-configuration interface GE0/0/0", 0),
        ("按关键字过滤", "display current-configuration | include isis", 0),
        ("启动配置（save 后才会更新）", "display saved-configuration", 25),
        ("运行配置与启动配置的差异", "compare configuration", 0),
    ]:
        parts.append(block(title, f"<{n.upper()}> {cmd}", necli(n, cmd), lim))

    parts.append("\n### 查询状态\n")
    for cmd, lim in [
        ("display interface brief", 0), ("display ip interface brief", 0), ("display isis peer", 0),
        ("display ip routing-table", 30), ("display bgp evpn peer", 0),
        ("display bgp evpn all routing-table prefix-route", 0), ("display ip vpn-instance verbose", 0),
        ("display ip routing-table vpn-instance vpn1", 0), ("display segment-routing ipv6 local-sid", 0),
        ("display srv6-te policy", 0), ("display srv6-te steering", 0),
        ("ping -vpn-instance vpn1 -a 10.10.1.1 -c 3 10.20.1.10", 0),
        ("tracert -vpn-instance vpn1 10.20.1.10", 0), ("display process", 0), ("display alarm active", 0),
        ("display cpu-usage", 12), ("display memory-usage", 12),
    ]:
        parts.append(block(cmd, f"<{n.upper()}> {cmd}", necli(n, cmd), lim))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("\n".join(parts), encoding="utf-8")
    print(a.out)


if __name__ == "__main__":
    main()
