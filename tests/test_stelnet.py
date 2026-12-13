"""STelnet 客户端：登录网元后在命令行里再 SSH 登录其他网元（与华为 VRP 的 stelnet 一致）。

本机没有 paramiko：TCP 连接是真的（连本机临时端口），SSH 传输层换成假的，
对端是另一个进程内网元（真的 Shell + VrpLineEditor 跑在 socketpair 上），按真实网元的认证规则验用户口令。
真实 SSH 互通在内网两台网元上用 tests/live_stelnet.py 验。
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, rsa  # noqa: E402

from ge_ne import aaa, cmdtree, hub, sshclient, sshd  # noqa: E402
from ge_ne.backend import DryBackend  # noqa: E402
from ge_ne.cli import Shell, VrpLineEditor  # noqa: E402
from ge_ne.node import Node  # noqa: E402
from ge_ne.profile import load_profile  # noqa: E402

_SAVED = {}
PW = "Root#9876x"


def setUpModule():  # noqa: N802
    _SAVED["NE_BOOTSTRAP"] = os.environ.get("NE_BOOTSTRAP")
    os.environ["NE_BOOTSTRAP"] = "empty"


def tearDownModule():  # noqa: N802
    if _SAVED["NE_BOOTSTRAP"] is None:
        os.environ.pop("NE_BOOTSTRAP", None)
    else:
        os.environ["NE_BOOTSTRAP"] = _SAVED["NE_BOOTSTRAP"]


def _pub(key) -> tuple[str, str]:
    t, b = key.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                         serialization.PublicFormat.OpenSSH).decode().split()[:2]
    return t, b


def _node(prefix: str, sysname: str) -> Node:
    root = Path(tempfile.mkdtemp(prefix=prefix))
    n = Node(load_profile("routing"), DryBackend(), str(root))
    out = Shell(n).run_lines(["system-view", f"sysname {sysname}", "aaa",
                              f"local-user admin password irreversible-cipher {PW}",
                              "local-user admin service-type ssh terminal",
                              "local-user admin privilege level 15",
                              "local-user op password irreversible-cipher " + PW,
                              "local-user op service-type ssh", "local-user op privilege level 0",
                              "return"])
    assert "Error" not in out, out
    return n


class _Key:
    def __init__(self, t, b):
        self.t, self.b = t, b

    def get_name(self):
        return self.t

    def get_base64(self):
        return self.b


class _Chan:
    """对端命令行通道：socketpair 一端；另一端跑对端网元的命令行"""

    def __init__(self, remote: "FakeRemote"):
        self.a, self.b = socket.socketpair()
        self.remote = remote
        self.closed = False
        self.pty = None
        self.resized = []

    def get_pty(self, term="vt100", width=80, height=24):
        self.pty = (term, width, height)

    def resize_pty(self, w, h):
        self.resized.append((w, h))

    def invoke_shell(self):
        threading.Thread(target=self.remote.serve, args=(self.b,), daemon=True).start()

    def fileno(self):
        return self.a.fileno()

    def recv(self, n):
        try:
            data = self.a.recv(n)
        except OSError:
            data = b""
        if not data:
            self.closed = True
        return data

    def sendall(self, d):
        self.a.sendall(d)

    def close(self):
        self.closed = True
        self.a.close()


class FakeRemote:
    """对端网元：按它自己的本地用户认证，登录后给一个真的 VRP 命令行"""

    def __init__(self, node: Node, key):
        self.node = node
        self.key = key
        self.user = ""
        self.chan = None

    def serve(self, sock):
        io = sshd._ChanIO(sock)
        sh = Shell(self.node)
        sh.interactive = True
        sh.user, sh.level, sh.source = self.user, 15, f"ssh:{self.user}@10.0.0.1"
        ed = VrpLineEditor(sh, io)
        try:
            while True:
                line = ed.read(sh.prompt())
                res = sh.execute(line.strip(), source=sh.source)
                if res == "__EXIT__":
                    break
                if res:
                    io.write(res.replace("\n", "\r\n") + "\r\n")
        except (EOFError, OSError):
            pass
        finally:
            sock.close()


class FakeTransport:
    def __init__(self, remote: FakeRemote, auth_types=("password",)):
        self.remote = remote
        self.auth_types = auth_types
        self.ok = False
        self.opts = types.SimpleNamespace(key_types=["ssh-ed25519", "ecdsa-sha2-nistp256", "rsa-sha2-512",
                                                     "rsa-sha2-256", "ssh-rsa"])
        self.closed = False
        self.tries = 0

    def get_security_options(self):
        return self.opts

    def set_keepalive(self, n):
        pass

    def start_client(self, timeout=None):
        if getattr(self, "hang", False):  # 对端不回 SSH 版本号（握手卡住）
            while not self.closed:
                time.sleep(0.05)
            raise EOFError

    def get_remote_server_key(self):
        return _Key(*self.remote.key)

    def auth_password(self, user, pw):
        if "password" not in self.auth_types:
            raise sshclient._BadAuthType("Bad authentication type", list(self.auth_types))
        self.tries += 1
        r = aaa.authenticate(self.remote.node.root, user, pw, "ssh", peer="10.0.0.1", via="SSH")
        if not r.ok:
            raise sshclient._AuthExc("Authentication failed.")
        self.ok = True
        self.remote.user = user
        return []

    def is_authenticated(self):
        return self.ok

    def open_session(self, timeout=None):
        self.remote.chan = _Chan(self.remote)
        return self.remote.chan

    def close(self):
        self.closed = True


class _Listener:
    """本机临时端口，让 stelnet 的 TCP 建连是真的"""

    def __init__(self):
        self.s = socket.socket()
        self.s.bind(("127.0.0.1", 0))
        self.s.listen(8)
        self.port = self.s.getsockname()[1]
        self.conns = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            self.conns.append(c)

    def close(self):
        self.s.close()
        for c in self.conns:
            c.close()


class Session:
    """用户一端：socketpair 当终端，sshclient.run 在线程里跑"""

    def __init__(self, req, store, transport):
        self.user_side, term_side = socket.socketpair()
        self.term = sshclient.Term(term_side.fileno, term_side.recv, term_side.sendall, size=lambda: (132, 40))
        self._keep = term_side
        self.out = b""
        self.result = None
        self.resize_cb = None
        self.th = threading.Thread(target=self._run, args=(req, store, transport), daemon=True)
        self.th.start()

    def _run(self, req, store, transport):
        try:
            self.result = sshclient.run(req, self.term, store, transport_factory=lambda s: transport,
                                        on_resize_hook=lambda cb: setattr(self, "resize_cb", cb))
        except sshclient.Aborted as exc:
            self.result = f"ABORTED {exc}"

    def send(self, text: str):
        self.user_side.sendall(text.encode())

    def until(self, needle: str, timeout=5.0) -> str:
        end = time.time() + timeout
        self.user_side.settimeout(0.1)
        while needle.encode() not in self.out and time.time() < end:
            try:
                d = self.user_side.recv(4096)
                if d:
                    self.out += d
            except socket.timeout:
                pass
        text = self.out.decode("utf-8", "replace")
        if needle not in text:
            raise AssertionError(f"没等到 {needle!r}，屏幕：\n{text}")
        return text

    def done(self, timeout=5.0):
        self.th.join(timeout)
        return self.result


class StelnetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key_ecc = _pub(ec.generate_private_key(ec.SECP256R1()))
        cls.key_rsa = _pub(rsa.generate_private_key(public_exponent=65537, key_size=2048))

    def setUp(self):
        self.ne1 = _node("wb-sc1-", "NE1")
        self.ne2 = _node("wb-sc2-", "NE2")
        for n in (self.ne1, self.ne2):
            self.addCleanup(shutil.rmtree, n.root, True)
        self.lis = _Listener()
        self.addCleanup(self.lis.close)
        self.sh = Shell(self.ne1)
        self.sh.interactive = True
        self.sh.user, self.sh.source = "admin", "ssh:admin@10.9.9.9"
        self.remote = FakeRemote(self.ne2, self.key_ecc)

    def req(self, line="stelnet 127.0.0.1 {port}"):
        res = self.sh.execute(line.format(port=self.lis.port))
        r = sshclient.request_of(res)
        self.assertIsNotNone(r, res)
        return r

    def store(self):
        return sshclient.NodeStore(self.ne1, threading.RLock())

    # ---------------------------------------------------------------- 命令检查
    def test_command_checks(self):
        sh = Shell(self.ne1)  # 非交互（脚本 / NETCONF）
        self.assertIn("只能在交互式命令行", sh.execute("stelnet 10.1.1.2"))
        self.assertIn("does not exist", self.sh.execute("stelnet 10.1.1.2 -vpn-instance nope"))
        self.assertIn("Error", self.sh.execute("stelnet 10.1.1.2 70000"))
        self.assertIn("Error", self.sh.execute("stelnet ipv6 10.1.1.2"))
        self.assertIn("Error", self.sh.execute("stelnet -a 1.1.1.1 -i GE0/0/1 10.1.1.2"))
        r = sshclient.request_of(self.sh.execute("stel 10.1.1.2 2222"))
        self.assertEqual((r["host"], r["port"], r["plane"], r["vpn"]), ("10.1.1.2", 2222, "mgmt", ""))
        r = sshclient.request_of(self.sh.execute("stelnet ipv6 2001:db8::2"))
        self.assertEqual((r["host"], r["port"], r["ipv6"]), ("2001:db8::2", 22, True))
        # 系统视图里不是 stelnet 客户端命令（stelnet server enable 照常）
        self.sh.execute("system-view")
        self.assertNotIn("__STELNET__", self.sh.execute("stelnet 10.1.1.2"))
        self.assertIn("STELNET server", self.sh.execute("stelnet server enable"))
        # 不进配置记录，审计写成人看得懂的样子
        self.assertNotIn("stelnet 10", "\n".join(self.ne1.applied_cli))
        log = (self.ne1.root / "audit.log").read_text(encoding="utf-8")
        self.assertIn("发起 STelnet 连接 10.1.1.2:2222（管理网）", log)
        self.assertNotIn("__STELNET__", log)

    def test_levels_and_help(self):
        self.assertTrue(aaa.level_allows(0, "stelnet 10.1.1.2", "user"))
        self.assertFalse(aaa.level_allows(2, "ssh client first-time enable", "system"))
        names = [w for w, _ in cmdtree.help_lines("user", "stelnet ?", "")]
        self.assertEqual(names[:2], ["-a", "-i"])
        names = [w for w, _ in cmdtree.help_lines("user", "stelnet 10.1.1.2 ?", "")]
        self.assertIn("-vpn-instance", names)
        self.assertIn("<1-65535>", names)

    def test_vpn_and_source_interface_plane(self):
        out = self.sh.run_lines(["system-view", "ip vpn-instance cust", "ipv4-family", "quit", "quit",
                                 "interface GE0/0/1", "ip binding vpn-instance cust",
                                 "ip address 10.20.0.1 24", "return"])
        self.assertNotIn("Error", out)
        r = sshclient.request_of(self.sh.execute("stelnet -i GE0/0/1 10.20.0.2"))
        self.assertEqual((r["plane"], r["vpn"], r["src"]), ("data", "cust", "10.20.0.1"))
        r = sshclient.request_of(self.sh.execute("stelnet -a 10.20.0.1 10.20.0.2"))
        self.assertEqual((r["plane"], r["vpn"]), ("data", "cust"))
        r = sshclient.request_of(self.sh.execute("stelnet 10.20.0.2 -vpn-instance cust"))
        self.assertEqual((r["plane"], r["vpn"], r["src"]), ("data", "cust", ""))
        self.sh.run_lines(["system-view", "ip vpn-instance other", "ipv4-family", "return"])
        self.assertIn("不在 VPN 实例", self.sh.execute("stelnet -i GE0/0/1 10.20.0.2 -vpn-instance other"))
        self.assertIn("不是 VPN 实例 other 里的接口地址",
                      self.sh.execute("stelnet -a 10.20.0.1 10.20.0.2 -vpn-instance other"))
        self.assertIn("没有配置 IPv6 地址", self.sh.execute("stelnet ipv6 -i GE0/0/1 2001:db8::2"))
        r = sshclient.request_of(self.sh.execute("stelnet -a 192.168.50.5 10.20.0.2"))
        self.assertEqual(r["plane"], "mgmt")  # 不是业务接口地址：当管理网源地址

    # ---------------------------------------------------------------- 完整登录
    def test_first_time_disabled_by_default(self):
        s = Session(self.req(), self.store(), FakeTransport(self.remote))
        s.until("Please input the username:")
        s.send("admin\r")
        out = s.done()
        self.assertIn("Failed to verify the server's public key", out)
        self.assertIn("ssh client first-time enable", out)
        self.assertIn("login failed", (self.ne1.root / "audit.log").read_text(encoding="utf-8"))

    def test_first_login_saves_key_then_reuses_and_detects_change(self):
        self.sh.run_lines(["system-view", "ssh client first-time enable", "return"])
        tr = FakeTransport(self.remote)
        s = Session(self.req(), self.store(), tr)
        s.until("username:")
        s.send("admin\r")
        s.until("Continue to access it? [Y/N]:")
        self.assertIn("SHA256:", s.out.decode())
        s.send("y\r")
        s.until("Save the server's public key? [Y/N]:")
        s.send("y\r")
        s.until("Enter password:")
        s.send("wrong\r")
        s.until("Password authentication failed")
        s.send(PW + "\r")
        s.until("<NE2>")
        self.assertEqual(self.remote.chan.pty, ("vt100", 132, 40))
        s.send("display current-configuration | include sysname\r")
        s.until("sysname NE2")
        s.resize_cb(100, 30)
        s.send("quit\r")
        self.assertEqual(s.done(), "Info: The connection to 127.0.0.1 was closed.")
        self.assertTrue(tr.closed)
        self.assertEqual(self.remote.chan.resized, [(100, 30)])
        self.assertNotIn(PW, s.out.decode())  # 口令不回显
        # 公钥按服务器地址保存并绑定，进了配置记录，随 save 进启动配置
        cfg = self.ne1.running_config()
        self.assertIn("ecc peer-public-key 127.0.0.1 encoding-type openssh", cfg)
        self.assertIn("ssh client peer 127.0.0.1 assign ecc-key 127.0.0.1", cfg)
        self.assertIn("ssh client first-time enable", cfg)
        self.assertIn("127.0.0.1", self.sh.execute("display ssh server-info"))
        self.assertIn("正被服务器 127.0.0.1 使用",
                      self.sh.run_lines(["system-view", "undo ecc peer-public-key 127.0.0.1", "return"]))
        # 审计：登录成功、退出
        log = (self.ne1.root / "audit.log").read_text(encoding="utf-8")
        self.assertIn("SSH client login succeeded", log)
        self.assertIn("SSH client logout", log)
        self.assertNotIn(PW, log)
        # 配置回放：新网元照这份配置能恢复
        n3 = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp(prefix="wb-sc3-"))
        self.addCleanup(shutil.rmtree, n3.root, True)
        out = Shell(n3).run_lines(["system-view"] + [ln for ln in cfg.splitlines() if ln != "return"])
        self.assertNotIn("Error", out)
        self.assertEqual(sshclient.known_key(n3, "127.0.0.1")["b64"], self.key_ecc[1])

        # 第二次：认得这台服务器，不再问
        s = Session(self.req(), self.store(), FakeTransport(self.remote))
        s.until("username:")
        s.send("op\r")
        s.until("Enter password:")
        self.assertNotIn("Continue to access", s.out.decode())
        s.send(PW + "\r")
        s.until("<NE2>")
        s.send("quit\r")
        self.assertIn("was closed", s.done())

        # 对端换了公钥（重装或被冒充）：拒绝，不问口令
        self.remote.key = self.key_rsa
        s = Session(self.req(), self.store(), FakeTransport(self.remote))
        s.until("username:")
        s.send("admin\r")
        out = s.done()
        self.assertIn("does not match the saved one", out)
        self.assertNotIn("Enter password", s.out.decode())

    def test_three_wrong_passwords_and_cancel(self):
        self.sh.run_lines(["system-view", "ssh client first-time enable", "return"])
        s = Session(self.req(), self.store(), FakeTransport(self.remote))
        s.until("username:")
        s.send("admin\r")
        s.until("[Y/N]:")
        s.send("y\r")
        s.until("Save the server's public key? [Y/N]:")
        s.send("n\r")
        for _ in range(3):
            s.until("Enter password:")
            s.send("bad\r")
            s.out = s.out.replace(b"Enter password:", b"", 1)
        self.assertIn("用户名或口令错误", s.done())
        self.assertIsNone(sshclient.known_key(self.ne1, "127.0.0.1"))  # 选了不保存
        # 在确认处取消
        s = Session(self.req(), self.store(), FakeTransport(self.remote))
        s.until("username:")
        s.send("admin\r")
        s.until("[Y/N]:")
        s.send("n\r")
        self.assertIn("已取消", s.done())

    def test_typed_ahead_input_and_ctrl_k(self):
        self.sh.run_lines(["system-view", "ssh client first-time enable", "return"])
        # 一口气敲完（粘贴）：连接过程中不能吞掉字符
        s = Session(self.req(), self.store(), FakeTransport(self.remote))
        s.send(f"admin\ry\ry\r{PW}\rquit\r")
        self.assertIn("was closed", s.done())
        # 握手卡住时按 Ctrl+K 放弃，连接随之关闭
        tr = FakeTransport(self.remote)
        tr.hang = True
        s = Session(self.req(), self.store(), tr)
        s.send("admin\r")
        s.until("Connected to 127.0.0.1")
        s.send("\x0b")
        self.assertIn("已放弃连接", s.done())
        self.assertTrue(tr.closed)
        # 对端没开服务：连接被拒
        bad = socket.socket()
        bad.bind(("127.0.0.1", 0))  # 不 listen：连接被拒
        port = bad.getsockname()[1]
        bad.close()
        s = Session(self.req(f"stelnet 127.0.0.1 {port}"), self.store(), FakeTransport(self.remote))
        s.until("username:")
        s.send("admin\r")
        self.assertIn("对端拒绝连接", s.done())

    def test_server_only_takes_keys(self):
        self.sh.run_lines(["system-view", "ssh client first-time enable", "return"])
        s = Session(self.req(), self.store(), FakeTransport(self.remote, auth_types=("publickey",)))
        s.until("username:")
        s.send("admin\r")
        s.until("[Y/N]:")
        s.send("y\r")
        s.until("[Y/N]:")
        s.send("n\r")
        s.until("Enter password:")
        s.send("x\r")
        self.assertIn("对端不接受口令认证", s.done())

    def test_local_session_closed_ends_outbound(self):
        self.sh.run_lines(["system-view", "ssh client first-time enable", "return"])
        tr = FakeTransport(self.remote)
        s = Session(self.req(), self.store(), tr)
        s.send(f"admin\ry\rn\r{PW}\r")
        s.until("<NE2>")
        s.user_side.close()  # 本会话断开（或被 free user-interface）
        self.assertIn("ABORTED", s.done())
        self.assertTrue(tr.closed)

    def test_bus_store(self):
        """Console（necli）经管理通道读写公钥"""
        h = types.SimpleNamespace(lock=threading.RLock())
        sh = Shell(self.ne1)
        sh.locked = lambda: h.lock
        self.assertFalse(hub.handle(sh, {"op": "sshc", "action": "first_time"})["value"])
        r = hub.handle(sh, {"op": "sshc", "action": "save", "host": "2001:db8::2", "key_type": self.key_ecc[0],
                            "b64": self.key_ecc[1]})
        self.assertEqual(r["err"], "")
        self.assertEqual(hub.handle(sh, {"op": "sshc", "action": "known", "host": "2001:db8::2"})["key"]["kind"],
                         "ecc")
        hub.handle(sh, {"op": "sshc", "action": "event", "text": "SSH client login succeeded", "ok": True})
        self.assertIn("SSH client login succeeded", (self.ne1.root / "audit.log").read_text(encoding="utf-8"))


class SshServerGapTest(unittest.TestCase):
    """SSH 登录本网元：口令错满 3 次断开、没配 idle-timeout 时按 10 分钟、终端大小记下来"""

    def setUp(self):
        self.ne = _node("wb-sg-", "NE1")
        self.addCleanup(shutil.rmtree, self.ne.root, True)
        self._orig = sshd.paramiko
        sshd.paramiko = types.SimpleNamespace(AUTH_SUCCESSFUL=0, AUTH_PARTIALLY_SUCCESSFUL=1, AUTH_FAILED=2)
        self.addCleanup(setattr, sshd, "paramiko", self._orig)
        from ge_ne import lifecycle

        self._ready = lifecycle.is_ready
        lifecycle.is_ready = lambda root: True
        self.addCleanup(setattr, lifecycle, "is_ready", self._ready)

    def srv(self):
        mgr = types.SimpleNamespace(root=self.ne.root, log=lambda text: None)
        return sshd._Server(mgr, {"cli": True}, "10.9.9.9:4000")

    def test_fail_count_and_size(self):
        s = self.srv()
        for _ in range(3):
            self.assertEqual(s.check_auth_password("admin", "bad"), 2)
        self.assertEqual(s.fails, sshd.AUTH_RETRIES)
        s.check_channel_pty_request(None, b"xterm", 120, 50, 0, 0, b"")
        self.assertEqual(s.pty_size, (120, 50))
        seen = []
        s.on_resize = lambda w, h: seen.append((w, h))
        s.check_channel_window_change_request(None, 90, 20, 0, 0)
        self.assertEqual(seen, [(90, 20)])
        s.check_channel_window_change_request(None, 0, 99999, 0, 0)  # 不合理的值不收
        self.assertEqual(s.pty_size, (90, 20))

    def test_vty_idle_default(self):
        m = types.SimpleNamespace(root=self.ne.root)
        st = json.loads((self.ne.root / "state.json").read_text(encoding="utf-8"))
        st.setdefault("mgmt", {})["vty"] = {"auth": "aaa"}  # 旧配置里没有 idle_timeout
        (self.ne.root / "state.json").write_text(json.dumps(st), encoding="utf-8")
        self.assertEqual(sshd.Manager._vty_idle(m), 600)
        st["mgmt"]["vty"]["idle_timeout"] = 0  # idle-timeout 0 0：不超时
        (self.ne.root / "state.json").write_text(json.dumps(st), encoding="utf-8")
        self.assertEqual(sshd.Manager._vty_idle(m), 0)

    def test_console_typo_no_alarm(self):
        sh = Shell(self.ne)
        sh.execute("system-view", source="console:admin")
        sh.execute("interface NoSuch9/9/9", source="console:admin")
        alarms = json.dumps(getattr(self.ne, "alarms", None) or
                            json.loads((self.ne.root / "state.json").read_text(encoding="utf-8")).get("alarms", {}),
                            ensure_ascii=False)
        self.assertNotIn("console:admin 失败", alarms)


class _InChan:
    """SSH 登录本网元的通道（假的 paramiko Channel：socketpair 一端，可 select）"""

    def __init__(self):
        self.a, self.user = socket.socketpair()
        self.closed = False

    def settimeout(self, t):
        self.a.settimeout(t)

    def fileno(self):
        return self.a.fileno()

    def recv(self, n):
        try:
            d = self.a.recv(n)
        except socket.timeout:
            raise
        except OSError:
            d = b""
        if not d:
            self.closed = True
        return d

    def sendall(self, b):
        self.a.sendall(b)

    def send_exit_status(self, rc):
        pass

    def close(self):
        self.closed = True
        try:
            self.a.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.a.close()


class ViaSshdTest(unittest.TestCase):
    """完整链路：SSH 登录 NE1（sshd 的 VTY 会话、统一会话表）→ stelnet 到 NE2 → quit 回到 NE1。
    验证 VTY 会话里的转发在总线锁之外进行（别的会话照常能执行命令），free user-interface 一并断开出方向连接。"""

    def setUp(self):
        self.ne1 = _node("wb-sv1-", "NE1")
        self.ne2 = _node("wb-sv2-", "NE2")
        for n in (self.ne1, self.ne2):
            self.addCleanup(shutil.rmtree, n.root, True)
        Shell(self.ne1).run_lines(["system-view", "ssh client first-time enable", "return"])
        self.name = f"stelnet{os.getpid()}"
        self.hub = hub.register(self.name, self.ne1)
        self.addCleanup(hub.unregister, self.name)
        self.lis = _Listener()
        self.addCleanup(self.lis.close)
        self.remote = FakeRemote(self.ne2, _pub(ec.generate_private_key(ec.SECP256R1())))
        self.out_tr = []

        def factory(sock):
            t = FakeTransport(self.remote)
            self.out_tr.append(t)
            return t

        self._orig = (sshd.paramiko, sshclient.paramiko)
        sshclient.paramiko = types.SimpleNamespace(Transport=factory)
        self.addCleanup(self._restore)
        self.m = sshd.Manager(self.name, self.ne1.root)
        self.m.keys = []

    def _restore(self):
        sshd.paramiko, sshclient.paramiko = self._orig

    def login(self):
        ch = _InChan()
        ne1 = self.ne1

        class T:
            def __init__(self, conn):
                pass

            def add_server_key(self, k):
                pass

            def start_server(self, server):
                r = aaa.authenticate(ne1.root, "admin", PW, "ssh", peer="10.1.1.9", via="SSH")
                server.user, server.level, server.kind, server.auth = "admin", r.level, "cli", r
                server.pty_size = (100, 30)
                server.event.set()

            def accept(self, t):
                return ch

            def is_active(self):
                return True

            def close(self):
                ch.close()

        sshd.paramiko = types.SimpleNamespace(Transport=T)
        th = threading.Thread(target=self.m._conn, args=(None, "10.1.1.9:5000", 22, {"cli": True}), daemon=True)
        th.start()
        return ch, th

    def read_until(self, ch, needle, buf, timeout=5.0):
        end = time.time() + timeout
        ch.user.settimeout(0.1)
        while needle.encode() not in buf[0] and time.time() < end:
            try:
                d = ch.user.recv(4096)
                if not d:
                    break
                buf[0] += d
            except socket.timeout:
                pass
        text = buf[0].decode("utf-8", "replace")
        if needle not in text:
            raise AssertionError(f"没等到 {needle!r}：\n{text}")
        return text

    def test_jump_and_return(self):
        ch, th = self.login()
        buf = [b""]
        self.read_until(ch, "<NE1>", buf)
        ch.user.sendall(f"stelnet 127.0.0.1 {self.lis.port}\r".encode())
        self.read_until(ch, "username:", buf)
        ch.user.sendall(b"admin\r")
        self.read_until(ch, "Continue to access it? [Y/N]:", buf)
        ch.user.sendall(b"y\r")
        self.read_until(ch, "Save the server's public key? [Y/N]:", buf)
        ch.user.sendall(b"y\r")
        self.read_until(ch, "Enter password:", buf)
        ch.user.sendall((PW + "\r").encode())
        self.read_until(ch, "<NE2>", buf)
        self.assertEqual(self.remote.chan.pty, ("vt100", 100, 30))  # 按登录 NE1 时的终端大小申请
        # 转发期间不占总线锁：另一个会话照常执行命令
        other = self.hub.shell()
        got = {}
        t = threading.Thread(target=lambda: got.setdefault("o", other.execute("display users")))
        t.start()
        t.join(5)
        self.assertIn("VTY", got.get("o", ""))
        ch.user.sendall(b"quit\r")
        self.read_until(ch, "The connection to 127.0.0.1 was closed.", buf)
        self.read_until(ch, "<NE1>", buf)
        self.assertTrue(self.out_tr[0].closed)
        self.assertEqual(sshclient.known_key(self.ne1, "127.0.0.1")["kind"], "ecc")
        ch.user.sendall(b"quit\r")
        th.join(5)
        log = (self.ne1.root / "audit.log").read_text(encoding="utf-8")
        self.assertIn("ssh:admin@10.1.1.9", log)
        self.assertIn("SSH client login succeeded", log)

    def test_free_user_interface_closes_outbound(self):
        ch, th = self.login()
        buf = [b""]
        self.read_until(ch, "<NE1>", buf)
        ch.user.sendall(f"stelnet 127.0.0.1 {self.lis.port}\r".encode())
        ch.user.sendall(f"admin\ry\rn\r{PW}\r".encode())
        self.read_until(ch, "<NE2>", buf)
        admin = self.hub.shell()
        out = admin.execute("free user-interface vty 0")
        self.assertNotIn("Error", out)
        th.join(5)
        self.assertFalse(th.is_alive())
        self.assertTrue(self.out_tr[0].closed)


class ConsoleTest(unittest.TestCase):
    """Console（necli）上 stelnet：终端切 raw 转发，结束后终端设置恢复，提前敲的字符不丢、口令不回显"""

    def test_console_jump(self):
        import pty
        import termios

        ne1, ne2 = _node("wb-con1-", "NE1"), _node("wb-con2-", "NE2")
        for n in (ne1, ne2):
            self.addCleanup(shutil.rmtree, n.root, True)
        Shell(ne1).run_lines(["system-view", "ssh client first-time enable", "return"])
        lis = _Listener()
        self.addCleanup(lis.close)
        remote = FakeRemote(ne2, _pub(ec.generate_private_key(ec.SECP256R1())))
        orig = sshclient.paramiko
        sshclient.paramiko = types.SimpleNamespace(Transport=lambda s: FakeTransport(remote))
        self.addCleanup(setattr, sshclient, "paramiko", orig)
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        saved = sys.stdin, sys.stdout
        self.addCleanup(lambda: (setattr(sys, "stdin", saved[0]), setattr(sys, "stdout", saved[1])))
        sys.stdin = os.fdopen(slave, "r", closefd=False)
        sys.stdout = os.fdopen(slave, "w", closefd=False)
        sh = Shell(ne1)
        sh.interactive = True
        res = sh.execute(f"stelnet 127.0.0.1 {lis.port}")
        out = []

        def feed():
            time.sleep(0.3)  # 等终端进 raw 模式（口令不回显）
            os.write(master, f"admin\ry\ry\r{PW}\r".encode())
            time.sleep(0.8)
            os.write(master, b"display current-configuration | include sysname\r")
            time.sleep(0.5)
            os.write(master, b"quit\r")

        def reader():
            while True:
                try:
                    d = os.read(master, 4096)
                except OSError:
                    return
                if not d:
                    return
                out.append(d)

        threading.Thread(target=feed, daemon=True).start()
        threading.Thread(target=reader, daemon=True).start()
        from ge_ne import cli

        before = termios.tcgetattr(slave)
        r = cli._console_stelnet(sh, res, None)
        after = termios.tcgetattr(slave)
        time.sleep(0.3)
        sys.stdin, sys.stdout = saved
        txt = b"".join(out).decode("utf-8", "replace")
        self.assertEqual(r, "Info: The connection to 127.0.0.1 was closed.")
        self.assertEqual(before, after)
        self.assertIn("sysname NE2", txt)
        self.assertNotIn(PW, txt)


if __name__ == "__main__":
    unittest.main()
