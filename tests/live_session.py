#!/usr/bin/env python3
"""真实网元上验证“基础网元改造”五轮新功能（需要 root、VPP、FRR、paramiko）。

  sudo ip netns exec whitebox-host python3 tests/live_session.py [--name nf1] [--keep]

自己起一台路由版网元（2 个 veth 口），依次验证：
  运行阶段（启动中 necli 等待/拒绝）、两个 necli 同时配置、SSH 会话表与配置锁与强制下线、登录前后提示、
  SSH 公钥登录、Web 口令与 AAA 一致和按级别限命令、配置一致性巡检、RADIUS/HWTACACS 登录与命令授权、
  reboot（未保存配置丢弃、已保存保留）、License 激活后重启、停止后 necli 拒绝与 --offline 只读。
脚本要在管理命名空间（whitebox-host）里跑：SSH、Web、AAA 服务器都在这里互通。
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import paramiko  # noqa: E402

PASS = FAIL = 0
SSH_PORT, WEB_PORT = 2322, 18443


def ok(msg):
    global PASS
    PASS += 1
    print(f"  PASS  {msg}", flush=True)


def bad(msg, detail=""):
    global FAIL
    FAIL += 1
    print(f"  FAIL  {msg}" + (f"\n        {detail[:600]}" if detail else ""), flush=True)


def check(cond, msg, detail=""):
    (ok if cond else lambda m: bad(m, detail))(msg)


def necli(name, *cmds, extra=(), timeout=120):
    p = subprocess.run([sys.executable, "-m", "ge_ne.cli", "--name", name, *extra,
                        *sum((["-c", c] for c in cmds), [])],
                       capture_output=True, text=True, timeout=timeout, cwd=ROOT / "src",
                       env=dict(os.environ, PYTHONPATH=str(ROOT / "src")))
    return p.returncode, p.stdout + p.stderr


def wait_ready(name, t=240):
    from ge_ne import lifecycle

    end = time.time() + t
    while time.time() < end:
        if lifecycle.state(lifecycle.root_of(name))["phase"] == "ready":
            return True
        time.sleep(1)
    return False


class Sess:
    """交互 SSH 会话"""

    def __init__(self, user, password=None, pkey=None):
        self.c = paramiko.SSHClient()
        self.c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self.c.connect("127.0.0.1", port=SSH_PORT, username=user, password=password, pkey=pkey,
                       look_for_keys=False, allow_agent=False, timeout=15, banner_timeout=15, auth_timeout=15)
        self.banner = self.c.get_transport().get_banner() or b""
        self.ch = self.c.invoke_shell(width=200)
        self.buf = ""
        self.read(2.5)

    def read(self, t=2.0):
        out, end = "", time.time() + t
        while time.time() < end:
            if self.ch.recv_ready():
                out += self.ch.recv(65536).decode("utf-8", "replace")
                end = time.time() + 0.6
            elif self.ch.exit_status_ready() or self.ch.closed:
                break
            else:
                time.sleep(0.05)
        self.buf += out
        return out.replace("\r", "")

    def cmd(self, line, t=2.5):
        self.ch.send(line + "\r")
        return self.read(t)

    def alive(self):
        try:
            self.ch.send("\r")
            self.read(1.0)
            return not (self.ch.closed or self.ch.exit_status_ready())
        except OSError:
            return False

    def close(self):
        try:
            self.c.close()
        except Exception:  # noqa: BLE001
            pass


def web(user, pw, path="/api/alarms", data=None):
    import base64
    import ssl
    import urllib.request

    req = urllib.request.Request(f"https://127.0.0.1:{WEB_PORT}{path}", data=data.encode() if data else None,
                                 method="POST" if data else "GET")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode())
    ctx = ssl._create_unverified_context()
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=10) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def start(name, wait=True):
    log = open(f"/tmp/live-session-{name}.log", "a")
    env = dict(os.environ, NE_DATAPATH="cpbridge", NE_BOOTSTRAP="empty", NE_PORT_COUNT="2",
               NE_PORT_PEER_TAG="n", NE_PORT_ATTACH="veth-host-peer", NE_VPP_HEAP="256M",
               NE_VPP_PLUGINS="core", NE_MGMT_WEB_PORT=str(WEB_PORT), NE_MGMT_PASSWORD="Admin@Init2026")
    subprocess.Popen(["setsid", "nohup", str(ROOT / "scripts/start-ne.sh"), "routing", name], stdout=log,
                     stderr=log, env=env)
    return wait_ready(name) if wait else True


def stop(name):
    subprocess.run([str(ROOT / "scripts/stop-ne.sh"), name], capture_output=True, timeout=120)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="nf1")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    n = a.name
    from ge_ne import lifecycle

    stop(n)
    subprocess.run(["rm", "-rf", f"/var/lib/whitebox/{n}", f"/var/log/whitebox/{n}"])

    print("== 1. 运行阶段：没起来不能登录，启动中等待", flush=True)
    rc, out = necli(n, "display version", extra=["--no-wait"])
    check(rc == 1 and "不存在" in out, "网元不存在时 necli 拒绝（rc=1）", out)
    start(n, wait=False)
    seen_booting = False
    for _ in range(60):
        ph = lifecycle.state(lifecycle.root_of(n))["phase"]
        if ph in lifecycle.BOOTING:
            seen_booting = True
            rc, out = necli(n, "display version", extra=["--no-wait"])
            check(rc == 3 and "请稍候" in out, f"启动中（{ph}）necli --no-wait 报未就绪（rc=3）", out)
            break
        if ph == "ready":
            break
        time.sleep(0.2)
    if not seen_booting:
        print("  NOTE  启动太快，没赶上启动阶段")
    rc, out = necli(n, "display version")
    check(rc == 0 and "VRP" in out or "Version" in out, "necli 等到就绪后进入并执行命令", out)
    check(wait_ready(n), "网元进入 ready")

    print("== 2. 开局：用户、SSH、提示信息", flush=True)
    rc, out = necli(n, "system-view", "sysname NF1", "header login information \"Authorized users only\"",
                    "header shell information \"Welcome to NF1\"", "aaa",
                    "local-user netadmin password irreversible-cipher Huawei@2026",
                    "local-user netadmin privilege level 15", "local-user netadmin service-type ssh terminal http",
                    "local-user bob password irreversible-cipher Qwe#Rty2026x",
                    "local-user bob privilege level 15", "local-user bob service-type ssh terminal",
                    "local-user mon password irreversible-cipher Zxc#Vbn2026x",
                    "local-user mon privilege level 1", "local-user mon service-type ssh http", "quit",
                    "stelnet server enable", f"ssh server port {SSH_PORT}",
                    "ssh user netadmin authentication-type password", "ssh user bob authentication-type password",
                    "ssh user mon authentication-type password",
                    "user-interface vty 0 4", "authentication-mode aaa", "protocol inbound ssh", "quit",
                    "interface GE0/0/0", "ip address 10.91.0.1 255.255.255.0", "quit",
                    "ip route-static 10.99.0.0 255.255.255.0 10.91.0.2", "return", "save")
    check("Error" not in out, "开局配置全部成功", out)

    print("== 3. 两个 necli 同时配置互不覆盖", flush=True)
    procs = [subprocess.Popen([sys.executable, "-m", "ge_ne.cli", "--name", n, "-c", "system-view", "-c",
                               f"interface GE0/0/{i}", "-c", f"description CONCURRENT-{i}", "-c", "return"],
                              cwd=ROOT / "src", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
             for i in (0, 1)]
    for p in procs:
        p.wait(60)
    rc, cfg = necli(n, "display current-configuration interface")
    check("CONCURRENT-0" in cfg and "CONCURRENT-1" in cfg, "两个会话各自的配置都在", cfg)

    print("== 4. SSH 会话表、配置锁、强制下线、提示信息", flush=True)
    try:
        a1 = Sess("netadmin", "Huawei@2026")
        b1 = Sess("bob", "Qwe#Rty2026x")
    except Exception as exc:  # noqa: BLE001
        bad("SSH 登录", repr(exc))
        return finish(n, a.keep)
    check(b"Authorized users only" in a1.banner or "Authorized users only" in a1.buf,
          "登录前提示（header login）", repr(a1.banner) + a1.buf[:300])
    check("Welcome to NF1" in a1.buf, "登录后提示（header shell）", a1.buf[:400])
    out = a1.cmd("display users")
    check("VTY 0" in out and "VTY 1" in out and "+" in out, "display users 列出两个 VTY 并标出本会话", out)
    out = a1.cmd("configuration exclusive")
    check("Error" not in out, "netadmin 锁定配置", out)
    out = b1.cmd("system-view")
    check("locked" in out or "锁定" in out, "bob 进系统视图被配置锁拒绝", out)
    rc, out = necli(n, "system-view", "sysname X")
    check("locked" in out or "锁定" in out, "necli 改配置同样被配置锁拒绝", out)
    out = a1.cmd("display configuration-occupied user")
    check("netadmin" in out, "display configuration-occupied user 显示锁定者", out)
    users = a1.cmd("display users")
    vty_b = "1" if "bob" in [l for l in users.splitlines() if "VTY 1" in l][0] else "0"
    out = a1.cmd(f"free user-interface vty {vty_b}")
    if "[Y/N]" in out:
        out += a1.cmd("y")
    time.sleep(1.5)
    check(not b1.alive(), "free user-interface vty 后 bob 被断开", out)
    out = a1.cmd("undo configuration exclusive")
    check("Error" not in out, "解锁", out)
    out = a1.cmd("display users")
    check("bob" not in out, "会话表里 bob 已经没了", out)
    a1.close()
    b1.close()

    print("== 5. SSH 公钥登录", flush=True)
    key = paramiko.RSAKey.generate(2048)
    other = paramiko.RSAKey.generate(2048)
    pub = f"ssh-rsa {key.get_base64()} ops@lab"
    rc, out = necli(n, "system-view", "rsa peer-public-key opskey encoding-type openssh", "public-key-code begin",
                    pub[:200], pub[200:], "public-key-code end", "peer-public-key end",
                    "aaa", "local-user ops password irreversible-cipher Asd#Fgh2026x", "local-user ops privilege level 3",
                    "local-user ops service-type ssh", "quit",
                    "ssh user ops authentication-type rsa", "ssh user ops assign rsa-key opskey", "return",
                    "display rsa peer-public-key brief")
    check("opskey" in out and "Error" not in out, "导入公钥（分两行粘贴）并绑定到 ops", out)
    try:
        s = Sess("ops", pkey=key)
        out = s.cmd("display users")
        check("ops" in out, "ops 用公钥登录成功", out)
        s.close()
    except Exception as exc:  # noqa: BLE001
        bad("ops 用公钥登录", repr(exc))
    try:
        Sess("ops", pkey=other).close()
        bad("别的钥匙不应该能登录")
    except paramiko.AuthenticationException:
        ok("别的钥匙登录被拒")
    try:
        Sess("ops", password="Asd#Fgh2026x").close()
        bad("authentication-type rsa 时口令不应该能登录")
    except paramiko.AuthenticationException:
        ok("authentication-type rsa 时口令登录被拒")

    print("== 6. Web：口令与 AAA 一致、按级别限命令", flush=True)
    st, _ = web("admin", "Admin@Init2026")
    check(st == 200, f"Web 用 admin 初始口令登录（{st}）")
    rc, out = necli(n, "system-view", "aaa", "local-user admin password irreversible-cipher Qaz#Wsx2026p", "return")
    st_old, _ = web("admin", "Admin@Init2026")
    st_new, _ = web("admin", "Qaz#Wsx2026p")
    check(st_old == 401 and st_new == 200, f"CLI 改了口令：Web 旧口令 {st_old}、新口令 {st_new}")
    st, body = web("mon", "Zxc#Vbn2026x", "/api/cli", "system-view\nsysname HACK")
    rc, cur = necli(n, "display current-configuration | include sysname")
    check("HACK" not in cur, f"1 级用户经 Web 改不了配置（HTTP {st}）", body[:300])

    print("== 7. 配置一致性巡检", flush=True)
    rc, out = necli(n, "display configuration consistency")
    check("不一致 0" in out or "一致" in out and "不一致，" not in out, "正常时一致", out)
    rt = json.loads(Path(f"/var/lib/whitebox/{n}/runtime.json").read_text())
    subprocess.run(["ip", "netns", "exec", f"{n}-cp", "vtysh", "-N", rt["frr"], "-c", "configure terminal", "-c",
                    "no ip route 10.99.0.0/24 10.91.0.2"], capture_output=True)
    subprocess.run(["vppctl", "-s", rt["vpp_sock"], "set", "interface", "ip", "address", "del",
                    _vpp_if(rt, "GE0/0/0"), "10.91.0.1/24"], capture_output=True)
    rc, out = necli(n, "display configuration consistency")
    check("不一致" in out and "10.99.0.0" in out, "底层删掉静态路由后巡检报不一致", out)
    check("10.91.0.1" in out, "底层删掉转发面地址后巡检报不一致", out)
    rc, out = necli(n, "display configuration consistency verbose")
    check("FRR" not in out and "VPP" not in out and "vpp" not in out, "巡检结果不露内部组件名", out)
    # 按配置恢复
    necli(n, "system-view", "undo ip route-static 10.99.0.0 255.255.255.0 10.91.0.2",
          "ip route-static 10.99.0.0 255.255.255.0 10.91.0.2", "interface GE0/0/0", "undo ip address",
          "ip address 10.91.0.1 255.255.255.0", "return")
    rc, out = necli(n, "display configuration consistency")
    check("不一致，" not in out and "不一致 0" in out, "按配置重新下发后恢复一致", out)

    print("== 8. RADIUS / HWTACACS", flush=True)
    import fakeaaa

    rad = fakeaaa.FakeRadius("Rad#Key123", {"alice": "Alice@1234"}, levels={"alice": 3})
    tac = fakeaaa.FakeTacacs("Tac#Key123", {"ops1@ops": "Ops1@1234", "ops1": "Ops1@1234"},
                             levels={"ops1@ops": 15, "ops1": 15}, deny_cmds=("reboot",))
    rc, out = necli(n, "system-view", "radius-server template rd1", "radius-server shared-key cipher Rad#Key123",
                    f"radius-server authentication 127.0.0.1 {rad.port}", f"radius-server accounting 127.0.0.1 {rad.port}",
                    "radius-server timeout 2", "quit",
                    "hwtacacs-server template tac", f"hwtacacs-server authentication 127.0.0.1 {tac.port}",
                    f"hwtacacs-server authorization 127.0.0.1 {tac.port}", "hwtacacs-server shared-key cipher Tac#Key123",
                    "quit", "aaa", "authentication-scheme rad", "authentication-mode radius local", "quit",
                    "authentication-scheme tac", "authentication-mode hwtacacs local", "quit",
                    "authorization-scheme tac", "authorization-mode hwtacacs local", "authorization-cmd 15 hwtacacs local",
                    "quit", "accounting-scheme acc", "accounting-mode radius", "quit",
                    "domain default_admin", "authentication-scheme rad", "accounting-scheme acc", "radius-server rd1", "quit",
                    "domain ops", "authentication-scheme tac", "authorization-scheme tac", "hwtacacs-server tac", "quit",
                    "quit", "ssh user alice authentication-type password", "ssh user ops1@ops authentication-type password",
                    "test-aaa alice Alice@1234 radius-template rd1", "return")
    check("Error" not in out.replace("Error: Account", "") and "succeeded" in out, "配置 RADIUS/HWTACACS，test-aaa 通过", out)
    try:
        s = Sess("alice", "Alice@1234")
        out = s.cmd("display users")
        check("alice" in out, "alice 经 RADIUS 登录（服务器在管理网）", out)
        out = s.cmd("system-view")
        check("Error" not in out or "level" not in out.lower(), "RADIUS 下发级别 3 可以进系统视图", out)
        s.close()
        time.sleep(1.5)
        check(len(rad.acct) >= 2, f"RADIUS 记账开始/结束（{rad.acct}）")
    except Exception as exc:  # noqa: BLE001
        bad("alice 经 RADIUS 登录", repr(exc))
    try:
        Sess("alice", "wrong").close()
        bad("RADIUS 拒绝的口令不应能登录")
    except paramiko.AuthenticationException:
        ok("RADIUS 拒绝时登录失败、不回落本地")
    try:
        s = Sess("ops1@ops", "Ops1@1234")
        out = s.cmd("display version")
        check("Error" not in out, "ops1@ops 经 HWTACACS 登录，命令授权放行 display", out)
        out = s.cmd("reboot")
        check("授权失败" in out or "authorization" in out.lower(), "HWTACACS 拒绝 reboot", out)
        s.close()
    except Exception as exc:  # noqa: BLE001
        bad("ops1@ops 经 HWTACACS 登录", repr(exc))
    rad.close()
    tac.close()
    try:
        s = Sess("netadmin", "Huawei@2026")  # 服务器都停了：回落本地
        ok("AAA 服务器不通时回落本地账号登录")
        check("last login" in s.buf.lower() or "上次" in s.buf, "再次登录时有上次登录提示", s.buf[:600])
        s.close()
    except Exception as exc:  # noqa: BLE001
        bad("服务器不通时回落本地", repr(exc))
    rc, out = necli(n, "display current-configuration | include shared-key")
    check("Rad#Key123" not in out and "Tac#Key123" not in out, "共享密钥只以密文出现在配置里", out)
    audit = Path(f"/var/lib/whitebox/{n}/audit.log").read_text(errors="replace")
    check("Rad#Key123" not in audit and "Alice@1234" not in audit, "审计日志里没有共享密钥和 test-aaa 口令")

    print("== 9. reboot：未保存的丢掉、已保存的保留", flush=True)
    necli(n, "system-view", "aaa", "domain default_admin", "authentication-scheme default", "quit", "quit", "return")
    necli(n, "save")
    necli(n, "system-view", "interface GE0/0/1", "description UNSAVED-CHANGE", "return")
    s = Sess("netadmin", "Huawei@2026")
    out = s.cmd("reboot", 4)
    if "Save it before reboot" in out or "保存" in out and "[Y/N]" in out:
        out += s.cmd("n", 3)
    if "Continue" in out:
        out += s.cmd("y", 3)
    s.close()
    check("reboot" in out.lower(), "reboot 交互确认", out)
    time.sleep(5)
    check(wait_ready(n, 300), "reboot 后网元恢复就绪")
    rc, cfg = necli(n, "display current-configuration")
    check("UNSAVED-CHANGE" not in cfg and "CONCURRENT-0" in cfg and "sysname NF1" in cfg,
          "未保存的描述没了，已保存的配置都在", cfg[:1500])
    rc, out = necli(n, "display local-user")
    check("admin" in out and "netadmin" in out, "reboot 后 admin 和其他本地用户都在", out)

    print("== 10. License：实验室 License 激活后重启", flush=True)
    subprocess.run([sys.executable, str(ROOT / "tools/license_tool.py"), "lab", n], capture_output=True)
    rc, out = necli(n, "display license")
    check("security" in out, "激活前 display license", out)
    rc, out = necli(n, "license active lab-security.lic")
    check("Error" not in out, "license active", out)
    rc, out = necli(n, "display license")
    check("reboot" in out.lower() or "重启" in out, "激活后提示重启生效", out)
    s = Sess("netadmin", "Huawei@2026")
    out = s.cmd("reboot", 4)
    if "[Y/N]" in out and "Save" in out:
        out += s.cmd("y", 4)
    if "Continue" in out:
        out += s.cmd("y", 3)
    s.close()
    time.sleep(5)
    check(wait_ready(n, 300), "重启后就绪")
    rc, out = necli(n, "display license")
    check("Normal" in out and "安全" in out, "重启后按安全款运行", out)
    rc, out = necli(n, "system-view", "firewall zone trust", "add interface GE0/0/1", "return",
                    "display firewall zone")
    check("Error" not in out and "trust" in out, "安全命令可用", out)

    print("== 11. 停止后 necli 拒绝、--offline 只读", flush=True)
    stop(n)
    rc, out = necli(n, "display version", extra=["--no-wait"])
    check(rc == 1 and "未运行" in out, "网元停止后 necli 拒绝（rc=1）", out)
    rc, out = necli(n, "display current-configuration", extra=["--offline"])
    check(rc == 0 and "sysname NF1" in out, "--offline 可以看残留配置", out[:500])
    rc, out = necli(n, "system-view", extra=["--offline"])
    check("Error" in out, "--offline 不能改配置", out)
    return finish(n, True)


def _vpp_if(rt, hw):
    out = subprocess.run(["vppctl", "-s", rt["vpp_sock"], "show", "interface", "addr"], capture_output=True,
                         text=True).stdout
    for line in out.splitlines():
        if line and not line.startswith(" ") and "ge000" in line:
            return line.split()[0]
    return "host-ge000n"


def finish(n, keep):
    if not keep:
        stop(n)
    print(f"\n===== 新功能实网结果：PASS {PASS} FAIL {FAIL} =====")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
