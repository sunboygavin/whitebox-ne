#!/usr/bin/env python3
"""内网两台真实网元上验证：SSH 登录网元 A，在 A 的命令行里 stelnet 登录网元 B，quit 回到 A。

  NE_PW='口令' python3 tests/live_stelnet.py --ne1 192.168.10.11 --ne2 192.168.10.12 [--user admin]
        [--port 22] [--src-intf GE0/0/1 --data-ip 10.1.1.2] [--vpn cust --vpn-ip 10.20.0.2] [--cleanup]

前提：两台网元都开了 stelnet server enable，有同名的 SSH 用户（口令从环境变量 NE_PW 读，不进命令历史）；
跑脚本的机器能 SSH 到 --ne1（需要 paramiko）。脚本会在 A 上执行 ssh client first-time enable，
首次连接时保存 B 的公钥；带 --cleanup 时最后删掉这些配置（不 save）。

逐项验证：
  1. SSH 登录 A 的口令错 3 次被断开（display ssh server status 里的 authentication retries）
  2. 首次连接 B：问是否继续、是否保存公钥；登录后出现 B 的提示符；终端大小照 A 的会话申请
  3. 在 B 上执行命令；quit 后回到 A 的提示符
  4. 第二次连接 B 不再问公钥；display ssh server-info 里有 B
  5. 对 B 口令错 3 次：报错并回到 A
  6. （可选）-i 业务接口 / -vpn-instance 走业务面连接
  7. A 上 display users 在转发期间仍能看到本会话；审计日志里有登录成功/退出记录
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time

import paramiko

PASS = FAIL = 0


def ok(msg):
    global PASS
    PASS += 1
    print(f"  PASS  {msg}", flush=True)


def bad(msg, detail=""):
    global FAIL
    FAIL += 1
    print(f"  FAIL  {msg}" + (f"\n        {detail[-800:]}" if detail else ""), flush=True)


def check(cond, msg, detail=""):
    (ok if cond else lambda m: bad(m, detail))(msg)


class Term:
    def __init__(self, host, port, user, pw, width=120, height=40):
        self.c = paramiko.SSHClient()
        self.c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self.c.connect(host, port=port, username=user, password=pw, look_for_keys=False, allow_agent=False,
                       timeout=15)
        self.ch = self.c.invoke_shell(term="vt100", width=width, height=height)
        self.buf = ""

    def send(self, text):
        self.ch.send(text)

    def until(self, pattern, timeout=30):
        end = time.time() + timeout
        rx = re.compile(pattern)
        while time.time() < end:
            m = rx.search(self.buf)
            if m:
                out, self.buf = self.buf[:m.end()], self.buf[m.end():]
                return out
            if self.ch.recv_ready():
                self.buf += self.ch.recv(65536).decode("utf-8", "replace")
            elif self.ch.closed:
                break
            else:
                time.sleep(0.05)
        raise TimeoutError(f"没等到 /{pattern}/，屏幕尾部：{self.buf[-600:]!r}")

    def cmd(self, line, prompt=r"[<\[][^>\]\r\n]+[>\]]\s*$", timeout=30):
        self.send(line + "\r")
        return self.until(prompt, timeout)

    def close(self):
        self.c.close()


def jump(t, args, extra="", first=False, password=None):
    """在 A 上 stelnet 到 B，返回到 B 的提示符为止的屏幕输出"""
    host = args.ne2
    t.send(f"stelnet {extra}{host}{args.port_suffix}\r")
    out = t.until(r"username:")
    t.send(args.user + "\r")
    if first:
        out += t.until(r"Continue to access it\? \[Y/N\]:")
        t.send("y\r")
        out += t.until(r"Save the server's public key\? \[Y/N\]:")
        t.send("y\r")
    out += t.until(r"Enter password:")
    t.send((password or args.pw) + "\r")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ne1", required=True)
    ap.add_argument("--ne2", required=True)
    ap.add_argument("--user", default="admin")
    ap.add_argument("--port", type=int, default=22)
    ap.add_argument("--src-intf", default="")
    ap.add_argument("--data-ip", default="", help="--src-intf 方向上 B 的业务地址")
    ap.add_argument("--vpn", default="")
    ap.add_argument("--vpn-ip", default="", help="B 在 --vpn 里的地址")
    ap.add_argument("--data-ip6", default="", help="--src-intf 方向上 B 的业务 IPv6 地址（stelnet ipv6 -i）")
    ap.add_argument("--cleanup", action="store_true")
    args = ap.parse_args()
    args.pw = os.environ.get("NE_PW", "")
    args.port_suffix = f" {args.port}" if args.port != 22 else ""  # 两台网元 SSH 端口相同（--port）
    if not args.pw:
        sys.exit("请用环境变量 NE_PW 给出 SSH 口令")

    print("== 1. 登录 A：口令错 3 次断开")
    tr = paramiko.Transport((args.ne1, args.port))
    tr.start_client(timeout=15)
    errs = 0
    for _ in range(4):
        try:
            tr.auth_password(args.user, "Wrong#" + str(time.time()))
        except paramiko.AuthenticationException:
            errs += 1
        except (paramiko.SSHException, EOFError, OSError):
            break
    time.sleep(1.0)  # 错满 3 次后网元不再验口令、0.3 秒内断开：客户端连发的第 4 次会先收到失败，稍等再看连接
    check(not tr.is_active(), "口令错 3 次后连接被断开", f"错误次数 {errs}，连接仍在={tr.is_active()}")
    tr.close()

    print("== 2. 首次 stelnet 到 B")
    t = Term(args.ne1, args.port, args.user, args.pw)
    a_prompt = t.until(r"<[^>\r\n]+>")
    a_name = a_prompt.strip().splitlines()[-1]
    t.cmd("system-view")
    t.cmd("ssh client first-time enable")
    t.cmd("return")
    try:
        jump(t, args, first=True)
        b_out = t.until(r"<[^>\r\n]+>\s*$", 30)
        b_name = b_out.strip().splitlines()[-1]
        check(b_name != a_name, f"登录 B 后提示符是 B 的（{b_name}）", b_out)
    except TimeoutError as exc:
        bad("首次登录 B", str(exc))
        b_name = ""
        if "already" in str(exc) or "does not match" in str(exc):
            print("        （A 上已有 B 的公钥：先在 A 上 undo ssh client peer 并删除旧公钥再跑）")

    print("== 3. 在 B 上执行命令，quit 回到 A")
    out = t.cmd("display version")
    check("Error" not in out, "B 上执行 display version", out)
    t.send("quit\r")
    out = t.until(r"was closed[\s\S]*<[^>\r\n]+>", 30)
    check(out.strip().splitlines()[-1] == a_name, "quit 后回到 A 的提示符", out)

    print("== 4. 第二次连接不再问公钥")
    t.send(f"stelnet {args.ne2}{args.port_suffix}\r")
    t.until(r"username:")
    t.send(args.user + "\r")
    out = t.until(r"Enter password:|Continue to access", 30)
    check("Enter password" in out, "认得 B 的公钥，直接问口令", out)
    t.send(args.pw + "\r")
    t.until(r"<[^>\r\n]+>\s*$", 30)
    t.send("quit\r")
    t.until(r"was closed[\s\S]*<[^>\r\n]+>", 30)
    out = t.cmd("display ssh server-info")
    check(args.ne2 in out, "display ssh server-info 里有 B", out)

    print("== 5. 对 B 口令错 3 次")
    t.send(f"stelnet {args.ne2}{args.port_suffix}\r")
    t.until(r"username:")
    t.send(args.user + "\r")
    for _ in range(3):
        t.until(r"Enter password:")
        t.send("Wrong#pw1\r")
    out = t.until(r"Error:[^\r\n]*[\s\S]*<[^>\r\n]+>", 30)
    check(out.strip().splitlines()[-1] == a_name, "认证失败后回到 A", out)

    if args.src_intf and args.data_ip:
        print("== 6a. -i 业务接口作源")
        t.send(f"stelnet -i {args.src_intf} {args.data_ip}{args.port_suffix}\r")
        t.until(r"username:")
        t.send(args.user + "\r")
        out = t.until(r"Enter password:|Continue to access|Error:[^\r\n]*", 30)
        if "Continue" in out:
            t.send("y\r")
            t.until(r"\[Y/N\]:")
            t.send("n\r")
            out = t.until(r"Enter password:|Error:[^\r\n]*", 30)
        if "Enter password" in out:
            t.send(args.pw + "\r")
            out = t.until(r"<[^>\r\n]+>\s*$", 30)
            check(out.strip().splitlines()[-1] != a_name, "经业务接口登录 B", out)
            t.send("quit\r")
            t.until(r"was closed[\s\S]*<[^>\r\n]+>", 30)
        else:
            bad("经业务接口登录 B", out)
    if args.src_intf and args.data_ip6:
        print("== 6c. stelnet ipv6 -i 业务接口作源")
        t.send(f"stelnet ipv6 -i {args.src_intf} {args.data_ip6}{args.port_suffix}\r")
        t.until(r"username:")
        t.send(args.user + "\r")
        out = t.until(r"Enter password:|Continue to access|Error:[^\r\n]*", 30)
        if "Continue" in out:
            t.send("y\r")
            t.until(r"\[Y/N\]:")
            t.send("n\r")
            out = t.until(r"Enter password:|Error:[^\r\n]*", 30)
        if "Enter password" in out:
            t.send(args.pw + "\r")
            out = t.until(r"<[^>\r\n]+>\s*$", 30)
            check(out.strip().splitlines()[-1] != a_name, "经业务接口 IPv6 登录 B", out)
            t.send("quit\r")
            t.until(r"was closed[\s\S]*<[^>\r\n]+>", 30)
        else:
            bad("经业务接口 IPv6 登录 B", out)
    if args.vpn and args.vpn_ip:
        print("== 6b. -vpn-instance")
        t.send(f"stelnet {args.vpn_ip}{args.port_suffix} -vpn-instance {args.vpn}\r")
        t.until(r"username:")
        t.send(args.user + "\r")
        out = t.until(r"Enter password:|Continue to access|Error:[^\r\n]*", 30)
        if "Continue" in out:
            t.send("y\r")
            t.until(r"\[Y/N\]:")
            t.send("n\r")
            out = t.until(r"Enter password:|Error:[^\r\n]*", 30)
        if "Enter password" in out:
            t.send(args.pw + "\r")
            out = t.until(r"<[^>\r\n]+>\s*$", 30)
            check(out.strip().splitlines()[-1] != a_name, "在 VPN 里登录 B", out)
            t.send("quit\r")
            t.until(r"was closed[\s\S]*<[^>\r\n]+>", 30)
        else:
            bad("在 VPN 里登录 B", out)

    print("== 7. 会话表与审计")
    out = t.cmd("display users")
    check("VTY" in out and args.user in out, "A 的 display users 有本会话", out)
    if args.cleanup:
        t.cmd("system-view")
        out = t.cmd("display current-configuration | include ssh client peer")
        for name, kind in re.findall(r"ssh client peer (\S+) assign (rsa|ecc)-key", out):
            if name == args.ne2:
                t.cmd(f"undo ssh client peer {name} assign {kind}-key")
                t.cmd(f"undo {kind} peer-public-key {name}")
        t.cmd("undo ssh client first-time enable")
        t.cmd("return")
    t.send("quit\r")
    t.close()
    print(f"\n{PASS} 项通过，{FAIL} 项失败")
    print("审计：在 A 上看 <网元目录>/audit.log 里的 'SSH client login succeeded' / 'SSH client logout'。")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
