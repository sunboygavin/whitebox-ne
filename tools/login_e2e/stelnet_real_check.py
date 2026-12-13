#!/usr/bin/env python3
"""真实 SSH 协议（paramiko）下的 STelnet 互跳检查：本机起两台网元的 SSH 服务（127.0.0.1 临时端口），
用真实 SSH 客户端登录 NE1，在 NE1 的命令行里 stelnet 到 NE2，再 quit 回来。不需要 root、VPP、FRR。

用法：python3 tools/login_e2e/stelnet_real_check.py src
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "src"))
os.environ["NE_BOOTSTRAP"] = "empty"
os.environ.pop("NE_MGMT_NETNS", None)
os.environ.pop("NE_HOST_NETNS", None)

import paramiko  # noqa: E402

from ge_ne import hub, lifecycle, sshd  # noqa: E402
from ge_ne.backend import DryBackend  # noqa: E402
from ge_ne.cli import Shell  # noqa: E402
from ge_ne.node import Node  # noqa: E402
from ge_ne.profile import load_profile  # noqa: E402

PW = "Root#9876x"
RES: list[tuple[bool, str, str]] = []
lifecycle.is_ready = lambda root: True
SIZES: list[tuple[str, tuple]] = []
_orig_size = sshd._Server._set_size


def _rec_size(self, w, h):
    _orig_size(self, w, h)
    SIZES.append((self.ctx.name, self.pty_size))


sshd._Server._set_size = _rec_size


def check(ok, title, detail=""):
    RES.append((bool(ok), title, detail))
    print(("PASS " if ok else "FAIL ") + title + ("" if ok else f"\n     {detail[-700:]!r}"), flush=True)


def boot(name, sysname):
    root = Path(tempfile.mkdtemp(prefix=f"rj-{name}-"))
    n = Node(load_profile("routing"), DryBackend(), str(root))
    out = Shell(n).run_lines(["system-view", f"sysname {sysname}", "stelnet server enable", "aaa",
                              f"local-user admin password irreversible-cipher {PW}",
                              "local-user admin service-type ssh terminal", "local-user admin privilege level 15",
                              "return"])
    assert "Error" not in out, out
    hub.register(name, n)
    m = sshd.Manager(name, root)
    m.keys = sshd._host_keys(root)
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(16)
    port = s.getsockname()[1]

    def loop():
        while True:
            try:
                c, a = s.accept()
            except OSError:
                return
            threading.Thread(target=m._conn, args=(c, f"{a[0]}:{a[1]}", port, {"cli": True}), daemon=True).start()

    threading.Thread(target=loop, daemon=True).start()
    return n, m, port, s


class Term:
    def __init__(self, port, w=110, h=33):
        self.c = paramiko.SSHClient()
        self.c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self.c.connect("127.0.0.1", port=port, username="admin", password=PW, look_for_keys=False,
                       allow_agent=False, timeout=10)
        self.ch = self.c.invoke_shell(term="vt100", width=w, height=h)
        self.buf = ""

    def until(self, pat, timeout=15):
        end = time.time() + timeout
        rx = re.compile(pat)
        while time.time() < end:
            m = rx.search(self.buf)
            if m:
                out, self.buf = self.buf[:m.end()], self.buf[m.end():]
                return out
            if self.ch.recv_ready():
                self.buf += self.ch.recv(65536).decode("utf-8", "replace")
            elif self.ch.closed or self.ch.exit_status_ready():
                break
            else:
                time.sleep(0.03)
        raise TimeoutError(f"没等到 /{pat}/：{self.buf[-500:]!r}")

    def send(self, t):
        self.ch.send(t)


def main():
    ne1, m1, p1, _ = boot("rj1", "NE1")
    ne2, m2, p2, s2 = boot("rj2", "NE2")
    try:
        t = Term(p1)
        t.until(r"<NE1>")
        t.send("system-view\rssh client first-time enable\rreturn\r")
        t.until(r"<NE1>\s*$")
        t.send(f"stelnet 127.0.0.1 {p2}\r")
        t.until(r"username:")
        t.send("admin\r")
        out = t.until(r"Continue to access it\? \[Y/N\]:")
        fp = re.search(r"SHA256:\S+ \((\S+)\)", out)
        check(fp is not None, "首次连接显示 NE2 公钥指纹", out)
        t.send("y\r")
        t.until(r"Save the server's public key\? \[Y/N\]:")
        t.send("y\r")
        t.until(r"Enter password:")
        t.send("Wrong#123x\r")
        out = t.until(r"Enter password:")
        check("Password authentication failed" in out, "口令错一次提示后可再输", out)
        t.send(PW + "\r")
        out = t.until(r"<NE2>")
        check("VTY users" in out, "真实 SSH 登录 NE2，出现 NE2 提示符和登录信息", out)
        check(PW not in out, "口令不回显")
        check(any(n == "rj2" and s == (110, 33) for n, s in SIZES), "NE2 按 NE1 会话的终端大小 110x33 分配", str(SIZES))
        t.send("display users\r")
        out = t.until(r"<NE2>\s*$")
        check("VTY" in out and "127.0.0.1" in out, "NE2 的 display users 有从 NE1 来的会话", out)
        t.ch.resize_pty(140, 45)
        time.sleep(0.5)
        check(any(n == "rj2" and s == (140, 45) for n, s in SIZES), "调整窗口大小同步到 NE2", str(SIZES))
        # 转发期间 NE1 的总线锁空闲：别的会话能执行命令
        got = {}
        th = threading.Thread(target=lambda: got.setdefault("o", hub.get("rj1").shell().execute("display users")))
        th.start()
        th.join(5)
        check("VTY" in got.get("o", ""), "转发期间 NE1 其他会话照常执行命令", str(got))
        t.send("quit\r")
        out = t.until(r"<NE1>")
        check("The connection to 127.0.0.1 was closed." in out, "NE2 上 quit 回到 NE1", out)
        key = None
        from ge_ne import sshclient

        key = sshclient.known_key(ne1, "127.0.0.1")
        check(key is not None and key["key_type"] == (fp.group(1) if fp else ""),
              f"NE2 公钥已保存并绑定（{key and key['key_type']}）", str(key))

        # 第二次直接问口令
        t.send(f"stelnet 127.0.0.1 {p2}\r")
        t.until(r"username:")
        t.send("admin\r")
        out = t.until(r"Enter password:|\[Y/N\]")
        check("Enter password" in out, "第二次连接认得 NE2，直接问口令", out)
        t.send(PW + "\r")
        t.until(r"<NE2>")
        # 本会话被强制下线：出方向连接一并断开
        users = hub.get("rj1").shell().execute("display users")
        vty = re.search(r"VTY (\d+)", users)
        before = len([x for x in m2.sessions.values()])
        hub.get("rj1").shell().execute(f"free user-interface vty {vty.group(1) if vty else 0}")
        end = time.time() + 5
        while time.time() < end and m2.sessions:
            time.sleep(0.1)
        check(before == 1 and not m2.sessions, "NE1 会话被 free user-interface，NE2 上的会话随之结束",
              f"{before} -> {len(m2.sessions)}")
        t.c.close()

        # 远程执行（非交互）不能用 stelnet
        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        c.connect("127.0.0.1", port=p1, username="admin", password=PW, look_for_keys=False, allow_agent=False)
        _, so, _ = c.exec_command(f"stelnet 127.0.0.1 {p2}")
        out = so.read().decode()
        check("只能在交互式命令行" in out, "SSH 远程执行里 stelnet 报错", out)
        c.close()

        # NE2 换了主机密钥（重装或被冒充）：拒绝
        for f in ("ssh_host_rsa_key", "ssh_host_ecdsa_key"):
            (ne2.root / f).unlink()
        m2.keys = sshd._host_keys(ne2.root)
        t = Term(p1)
        t.until(r"<NE1>")
        t.send(f"stelnet 127.0.0.1 {p2}\r")
        t.until(r"username:")
        t.send("admin\r")
        out = t.until(r"<NE1>\s*$")
        check("does not match the saved one" in out and "Enter password" not in out,
              "NE2 换了主机密钥：拒绝连接，不问口令", out)
        # 对端没有服务
        dead = socket.socket()
        dead.bind(("127.0.0.1", 0))
        dp = dead.getsockname()[1]
        dead.close()
        t.send(f"stelnet 127.0.0.1 {dp}\r")
        t.until(r"username:")
        t.send("admin\r")
        out = t.until(r"<NE1>\s*$")
        check("对端拒绝连接" in out, "对端没开服务：提示拒绝连接", out)
        t.c.close()

        # SSH 登录 NE1：口令错 3 次断开，之后送来的口令不再验
        lb = ne1.root / "logbuffer.log"
        base = lb.read_text(encoding="utf-8").count("AuthType=password, Reason") if lb.exists() else 0
        tr = paramiko.Transport(("127.0.0.1", p1))
        tr.start_client(timeout=10)
        tries = 0
        for _ in range(6):
            try:
                tries += 1
                tr.auth_password("admin", "Bad#pass1")
            except paramiko.AuthenticationException:
                pass
            except (paramiko.SSHException, EOFError, OSError):
                break
            if not tr.is_active():
                break
        end = time.time() + 3
        while time.time() < end and tr.is_active():
            time.sleep(0.1)
        checked = lb.read_text(encoding="utf-8").count("AuthType=password, Reason") - base
        check(checked == 3 and not tr.is_active(), "SSH 登录口令错 3 次被断开，多送的口令不验",
              f"客户端试 {tries} 次，网元验了 {checked} 次，连接在={tr.is_active()}")
        tr.close()
        log = (ne1.root / "audit.log").read_text(encoding="utf-8")
        check("SSH client login succeeded" in log and "SSH client logout" in log and PW not in log,
              "NE1 审计里有登录成功和退出记录，没有口令")
    finally:
        for n in (ne1, ne2):
            shutil.rmtree(n.root, True)
    ok = sum(1 for r in RES if r[0])
    print(f"\n{ok}/{len(RES)} 通过")
    return 0 if ok == len(RES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
