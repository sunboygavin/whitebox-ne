"""集中认证：RADIUS / HWTACACS（报文、认证、授权、命令授权、记账、回落本地）与 SSH 公钥登录。

RADIUS / TACACS+ 服务器用进程内的假服务器（线程），按 RFC 报文格式应答。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, rsa  # noqa: E402

from ge_ne import aaa, radius as R, remoteauth, sshd, sshkey, tacacs as T  # noqa: E402
from ge_ne.backend import DryBackend  # noqa: E402
from ge_ne.cli import Shell  # noqa: E402
from ge_ne.node import Node  # noqa: E402
from ge_ne.profile import load_profile  # noqa: E402

from fakeaaa import FakeRadius, FakeTacacs, dead_port, wait_for  # noqa: E402

_SAVED = {}


def setUpModule():  # noqa: N802
    _SAVED["NE_BOOTSTRAP"] = os.environ.get("NE_BOOTSTRAP")
    os.environ["NE_BOOTSTRAP"] = "empty"


def tearDownModule():  # noqa: N802
    if _SAVED["NE_BOOTSTRAP"] is None:
        os.environ.pop("NE_BOOTSTRAP", None)
    else:
        os.environ["NE_BOOTSTRAP"] = _SAVED["NE_BOOTSTRAP"]


ADMIN_PW = "Root#9876x"


# ------------------------------------------------------------------ 协议客户端
class ProtocolTest(unittest.TestCase):
    def test_radius_accept_level_and_reject(self):
        srv = FakeRadius("s3cret", {"alice": "Pass@1234"}, {"alice": 3})
        self.addCleanup(srv.close)
        r = R.authenticate(("127.0.0.1", srv.port), "s3cret", "alice", "Pass@1234", timeout=1, retries=1)
        self.assertEqual((r.status, r.level), ("accept", 3))
        r = R.authenticate(("127.0.0.1", srv.port), "s3cret", "alice", "nope", timeout=1, retries=1)
        self.assertEqual(r.status, "reject")

    def test_radius_long_password_and_wrong_secret(self):
        pw = "Aa1!" * 10  # 40 字节，跨三个 16 字节分组
        srv = FakeRadius("s3cret", {"u": pw})
        self.addCleanup(srv.close)
        self.assertEqual(R.authenticate(("127.0.0.1", srv.port), "s3cret", "u", pw, timeout=1, retries=1).status,
                         "accept")
        # 共享密钥不一致：回应认证字校验不过，当作无效回应（不是 accept）
        r = R.authenticate(("127.0.0.1", srv.port), "other", "u", pw, timeout=1, retries=1)
        self.assertEqual(r.status, "error")

    def test_radius_requires_message_authenticator(self):
        """防 Blast-RADIUS：回应缺 Message-Authenticator 或校验不过都不认"""
        for kw in ({"with_ma": False}, {"bad_ma": True}):
            srv = FakeRadius("s3cret", {"u": "Pass@1234"}, **kw)
            self.addCleanup(srv.close)
            r = R.authenticate(("127.0.0.1", srv.port), "s3cret", "u", "Pass@1234", timeout=1, retries=1)
            self.assertEqual(r.status, "error", kw)

    def test_radius_no_answer(self):
        r = R.authenticate(("127.0.0.1", dead_port()), "s", "u", "p", timeout=0.3, retries=1)
        self.assertEqual(r.status, "timeout")

    def test_tacacs_authen_author_and_obfuscation(self):
        srv = FakeTacacs("tkey", {"carol": "Carol@123"}, {"carol": 15})
        self.addCleanup(srv.close)
        self.assertEqual(T.authenticate(("127.0.0.1", srv.port), "tkey", "carol", "Carol@123", timeout=2).status,
                         "accept")
        self.assertEqual(T.authenticate(("127.0.0.1", srv.port), "tkey", "carol", "x", timeout=2).status, "reject")
        r = T.authorize(("127.0.0.1", srv.port), "tkey", "carol", ["service=shell", "cmd="], timeout=2)
        self.assertEqual((r.status, r.level), ("accept", 15))
        # 密钥不对：解出来是乱码，按无效回应处理
        self.assertNotEqual(T.authenticate(("127.0.0.1", srv.port), "bad", "carol", "Carol@123", timeout=2).status,
                            "accept")
        self.assertEqual(T.authenticate(("127.0.0.1", dead_port(socket.SOCK_STREAM)), "k", "u", "p",
                                        timeout=1).status, "timeout")

    def test_tacacs_pad_matches_rfc(self):
        # RFC 8907 §4.5：pad = MD5(session_id, key, version, seq_no) 依次串接
        sid, key = 0x01020304, b"k"
        p1 = hashlib.md5(struct.pack("!I", sid) + key + bytes([0xC0, 1])).digest()
        p2 = hashlib.md5(struct.pack("!I", sid) + key + bytes([0xC0, 1]) + p1).digest()
        self.assertEqual(T.pad(sid, key, 0xC0, 1, 20), (p1 + p2)[:20])


# ------------------------------------------------------------------ 配置与登录判定
class RemoteAuthTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wb-ra-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.node = Node(load_profile("routing"), DryBackend(), str(self.root))
        self.sh = Shell(self.node)
        self.rad = FakeRadius("radkey123", {"alice": "Pass@1234", "bob@corp": "Bob@12345", "dave": "Dave@1234"},
                              {"alice": 3})
        self.tac = FakeTacacs("tackey123", {"carol@tacd": "Carol@123", "erin": "Erin@1234"},
                              {"carol@tacd": 15, "erin": 3}, deny_cmds={"reboot"}, deny_author={"erin"})
        self.addCleanup(self.rad.close)
        self.addCleanup(self.tac.close)

    def cfg(self, extra: list[str] | None = None, rad_port: int | None = None) -> str:
        lines = ["system-view",
                 "radius-server template rd1",
                 "radius-server shared-key cipher radkey123",
                 f"radius-server authentication 127.0.0.1 {rad_port or self.rad.port}",
                 f"radius-server accounting 127.0.0.1 {rad_port or self.rad.port}",
                 "radius-server timeout 1", "radius-server retransmit 1", "quit",
                 "hwtacacs-server template tac",
                 f"hwtacacs-server authentication 127.0.0.1 {self.tac.port}",
                 f"hwtacacs-server authorization 127.0.0.1 {self.tac.port}",
                 f"hwtacacs-server accounting 127.0.0.1 {self.tac.port}",
                 "hwtacacs-server shared-key cipher tackey123", "quit",
                 "aaa",
                 f"local-user admin password irreversible-cipher {ADMIN_PW}",
                 "local-user admin service-type ssh terminal", "local-user admin privilege level 15",
                 "authentication-scheme rad", "authentication-mode radius local",
                 "authentication-scheme tac", "authentication-mode hwtacacs local",
                 "authorization-scheme tac", "authorization-mode hwtacacs local",
                 "authorization-cmd 15 hwtacacs local",
                 "accounting-scheme acc", "accounting-mode radius",
                 "accounting-scheme tacc", "accounting-mode hwtacacs",
                 "domain default_admin", "authentication-scheme rad", "accounting-scheme acc", "radius-server rd1",
                 "domain corp", "authentication-scheme rad", "radius-server rd1",
                 "domain tacd", "authentication-scheme tac", "authorization-scheme tac",
                 "accounting-scheme tacc", "hwtacacs-server tac",
                 ] + (extra or []) + ["return"]
        out = self.sh.run_lines(lines)
        self.assertNotIn("Error", out)
        return out

    def auth(self, user, pw):
        return aaa.authenticate(self.root, user, pw, "stelnet", peer="10.0.0.1", via="SSH")

    def test_default_is_local_only(self):
        self.sh.run_lines(["system-view", "aaa", f"local-user admin password irreversible-cipher {ADMIN_PW}",
                           "local-user admin service-type ssh", "return"])
        self.assertTrue(self.auth("admin", ADMIN_PW).ok)
        self.assertEqual(self.auth("admin", ADMIN_PW).method, "local")
        self.assertFalse(self.auth("alice", "Pass@1234").ok)  # 没配方案时不问服务器

    def test_radius_login_level_and_domain(self):
        self.cfg()
        r = self.auth("alice", "Pass@1234")
        self.assertEqual((r.ok, r.level, r.method, r.domain), (True, 3, "radius", "default_admin"))
        r = self.auth("bob@corp", "Bob@12345")
        self.assertEqual((r.ok, r.level, r.domain), (True, 0, "corp"))
        self.assertIn("bob@corp", self.rad.names)  # 缺省带域名发给服务器
        self.assertFalse(self.auth("x@nodomain", "a").ok)

    def test_reject_does_not_fall_back_to_local(self):
        self.cfg()
        r = self.auth("admin", ADMIN_PW)  # 服务器上没有 admin：明确拒绝，不回落本地
        self.assertFalse(r.ok)
        self.assertIn("拒绝", r.reason)

    def test_unreachable_falls_back_to_local(self):
        self.cfg(rad_port=dead_port())
        r = self.auth("admin", ADMIN_PW)
        self.assertEqual((r.ok, r.level, r.method), (True, 15, "local"))
        self.assertFalse(self.auth("alice", "Pass@1234").ok)

    def test_lockout_applies_to_remote_failures(self):
        self.cfg()
        for _ in range(5):
            self.auth("alice", "wrong")
        r = self.auth("alice", "Pass@1234")
        self.assertFalse(r.ok)
        self.assertIn("锁定", r.reason)

    def test_hwtacacs_level_from_authorization(self):
        self.cfg()
        r = self.auth("carol@tacd", "Carol@123")
        self.assertEqual((r.ok, r.level, r.method), (True, 15, "hwtacacs"))
        self.assertFalse(self.auth("carol@tacd", "bad").ok)

    def test_hwtacacs_authorization_reject_fails_login(self):
        self.cfg(["domain tacd2", "authentication-scheme tac", "authorization-scheme tac", "hwtacacs-server tac",
                  "quit", "quit", "hwtacacs-server template tac", "undo hwtacacs-server user-name domain-included"])
        r = self.auth("erin@tacd2", "Erin@1234")  # 去掉域名后 erin 认证通过，但授权被拒
        self.assertFalse(r.ok)
        self.assertIn("拒绝", r.reason)

    def test_strip_domain(self):
        self.cfg(["quit", "quit", "radius-server template rd1", "undo radius-server user-name domain-included"])
        self.rad.users["carl"] = "Carl@1234"
        self.assertTrue(self.auth("carl@corp", "Carl@1234").ok)
        self.assertIn("undo radius-server user-name domain-included", self.node.running_config())

    def test_command_authorization(self):
        self.cfg()
        sh = Shell(self.node)
        sh.user, sh.level = "carol@tacd", 15
        sh.auth = {"user": "carol@tacd", "domain": "tacd", "peer": "10.0.0.1"}
        self.assertNotIn("Error", sh.execute("display version"))
        self.assertIn("命令授权失败", sh.execute("reboot"))
        self.assertEqual(self.tac.cmds[-1][1][:2], ["service=shell", "cmd=reboot"])
        # 服务器不通 + local：按本地级别放行；不带 local：拒绝
        self.tac.close()
        self.assertNotIn("Error", sh.execute("display version"))
        self.sh.run_lines(["system-view", "aaa", "authorization-scheme tac", "authorization-cmd 15 hwtacacs", "return"])
        self.assertIn("无应答", sh.execute("display version"))
        self.assertEqual(sh.execute("quit"), "__EXIT__")  # 退出永远可以

    def test_accounting_start_stop(self):
        self.cfg()
        s = remoteauth.acct_start(self.root, {"user": "alice", "domain": "default_admin", "peer": "1.1.1.1",
                                              "level": 3})
        self.assertTrue(wait_for(lambda: ("alice", 1) in self.rad.acct))
        remoteauth.acct_stop(self.root, s, wait=3)
        self.assertIn(("alice", 2), self.rad.acct)
        s = remoteauth.acct_start(self.root, {"user": "carol@tacd", "domain": "tacd", "level": 15})
        remoteauth.acct_stop(self.root, s, wait=3)
        self.assertTrue(wait_for(lambda: [f for u, f in self.tac.acct if u == "carol@tacd"] == [T.ACCT_START,
                                                                                                  T.ACCT_STOP]))
        self.assertIsNone(remoteauth.acct_start(self.root, {"user": "bob@corp", "domain": "corp"}))  # 没配记账

    def test_secrets_never_in_plain_text(self):
        self.cfg()
        cfg = self.node.running_config()
        state = (self.root / "state.json").read_text(encoding="utf-8")
        audit = "".join(p.read_text(encoding="utf-8") for p in self.root.glob("audit*"))
        for text in (cfg, state, audit, "\n".join(self.node.applied_cli)):
            self.assertNotIn("radkey123", text)
            self.assertNotIn("tackey123", text)
        self.assertIn("radius-server shared-key cipher %^%#", cfg)
        self.assertEqual(aaa.mask_secret("test-aaa alice Pass@1234 radius-template rd1"),
                         "test-aaa alice ****** radius-template rd1")
        self.assertEqual(aaa.mask_secret(" authentication-mode radius local"), " authentication-mode radius local")

    def test_config_survives_reboot(self):
        self.cfg()
        before = self.node.running_config()
        node2 = Node(load_profile("routing"), DryBackend(), str(self.root))
        cmds = list(self.node.applied_cli)
        (self.root / "state.json").unlink()
        node2 = Node(load_profile("routing"), DryBackend(), str(self.root))
        out = Shell(node2).run_lines(cmds, source="startup")
        self.assertNotIn("Error", out)
        self.assertEqual(node2.running_config(), before)

    def test_running_config_replays(self):
        self.cfg()
        cfg = self.node.running_config().splitlines()
        root2 = Path(tempfile.mkdtemp(prefix="wb-ra2-"))
        self.addCleanup(shutil.rmtree, root2, True)
        shutil.copy(self.root / "oam.key", root2 / "oam.key")  # 同一台设备的密钥（密文按本机密钥解）
        node2 = Node(load_profile("routing"), DryBackend(), str(root2))
        out = Shell(node2).run_lines(["system-view"] + [ln for ln in cfg if ln != "return"])
        self.assertNotIn("Error", out)
        self.assertEqual(node2.running_config(), self.node.running_config())

    def test_display_and_test_aaa(self):
        self.cfg()
        self.assertIn("Account test succeeded. (User level: 3)",
                      self.sh.execute("test-aaa alice Pass@1234 radius-template rd1"))
        self.assertIn("failed", self.sh.execute("test-aaa alice nope radius-template rd1"))
        self.assertIn("User level: 15", self.sh.execute("test-aaa carol@tacd Carol@123 hwtacacs-template tac"))
        self.assertIn("Shared-key                    : ******", self.sh.execute("display radius-server configuration"))
        self.assertIn("tacd", self.sh.execute("display domain"))
        self.assertIn("radius local", self.sh.execute("display authentication-scheme rad"))
        self.assertIn("rad (radius local)", self.sh.execute("display aaa configuration"))
        sh = Shell(self.node)
        sh.run_lines(["system-view", "radius-server template rd1"])
        self.assertEqual(sh.prompt(), "[CPE-RT-radius-rd1]")
        sh.run_lines(["quit", "aaa", "domain corp"])
        self.assertEqual(sh.prompt(), "[CPE-RT-aaa-domain-corp]")

    def test_references_guarded(self):
        self.cfg()
        out = self.sh.run_lines(["system-view", "undo radius-server template rd1"])
        self.assertIn("引用", out)
        out = self.sh.run_lines(["system-view", "aaa", "authentication-scheme bad", "authentication-mode local radius"])
        self.assertIn("local 只能放在最后", out)
        out = self.sh.run_lines(["system-view", "aaa", "domain x", "radius-server nosuch"])
        self.assertIn("不存在", out)

    def test_low_level_user_cannot_configure(self):
        sh = Shell(self.node)
        sh.level = 2
        self.assertIn("级别不足", sh.run_lines(["system-view", "radius-server template x"]))
        self.assertIn("级别不足", sh.execute("test-aaa a b radius-template x"))


# ------------------------------------------------------------------ SSH 公钥
def _pub(key) -> str:
    return key.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()


class _Key:
    """paramiko PKey 的替身：sshd 只用 get_name / get_base64"""

    def __init__(self, line: str):
        self.t, self.b = line.split()[:2]

    def get_name(self):
        return self.t

    def get_base64(self):
        return self.b


class SshKeyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rsa = _pub(rsa.generate_private_key(public_exponent=65537, key_size=2048))
        cls.rsa2 = _pub(rsa.generate_private_key(public_exponent=65537, key_size=2048))
        cls.ecc = _pub(ec.generate_private_key(ec.SECP256R1()))

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wb-key-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.node = Node(load_profile("routing"), DryBackend(), str(self.root))
        self.sh = Shell(self.node)
        half = len(self.rsa) // 2
        out = self.sh.run_lines([
            "system-view",
            "rsa peer-public-key k1 encoding-type openssh", "public-key-code begin",
            self.rsa[:half], self.rsa[half:] + " alice@laptop", "public-key-code end", "peer-public-key end",
            "ecc peer-public-key k2 encoding-type openssh", "public-key-code begin", self.ecc,
            "public-key-code end", "peer-public-key end",
            "ssh user alice authentication-type rsa", "ssh user alice assign rsa-key k1",
            "ssh user bob authentication-type password-ecc", "ssh user bob assign ecc-key k2",
            "ssh user carl authentication-type all", "ssh user carl assign rsa-key k1",
            "aaa", f"local-user bob password irreversible-cipher {ADMIN_PW}", "local-user bob service-type ssh",
            "local-user bob privilege level 3",
            f"local-user carl password irreversible-cipher {ADMIN_PW}", "local-user carl service-type ssh",
            "local-user carl privilege level 15",
            "quit", "user-interface vty 0 4", "user privilege level 2", "return"])
        self.assertNotIn("Error", out)
        # 假的 paramiko 常量（本机没有 paramiko；_Server 只用这几个返回值）
        self._orig = sshd.paramiko
        sshd.paramiko = types.SimpleNamespace(AUTH_SUCCESSFUL=0, AUTH_PARTIALLY_SUCCESSFUL=1, AUTH_FAILED=2)
        self.addCleanup(setattr, sshd, "paramiko", self._orig)
        (self.root / "lifecycle.json").write_text(json.dumps({"state": "ready"}), encoding="utf-8")
        from ge_ne import lifecycle

        self._ready = lifecycle.is_ready
        lifecycle.is_ready = lambda root: True
        self.addCleanup(setattr, lifecycle, "is_ready", self._ready)

    def srv(self):
        mgr = types.SimpleNamespace(root=self.root, log=lambda text: None)
        return sshd._Server(mgr, {"cli": True}, "10.9.9.9:4000")

    def test_parse_and_bad_keys(self):
        self.assertIsNone(sshkey.parse_openssh("rsa", self.ecc)[0])
        self.assertIsNone(sshkey.parse_openssh("rsa", "ssh-rsa AAAA!!!")[0])
        t, b = self.rsa.split()[:2]
        self.assertIsNone(sshkey.parse_openssh("rsa", f"{t} {b[:-40]}")[0])  # 截断
        small = _pub(rsa.generate_private_key(public_exponent=65537, key_size=1024))
        self.assertIn("2048", sshkey.parse_openssh("rsa", small)[1])
        rec, err = sshkey.parse_openssh("rsa", self.rsa + " me@host")
        self.assertEqual((rec["key_type"], rec["comment"], err), ("ssh-rsa", "me@host", ""))

    def test_key_only_login(self):
        s = self.srv()
        self.assertEqual(s.get_allowed_auths("alice"), "publickey")
        self.assertEqual(s.check_auth_password("alice", "whatever"), 2)
        self.assertEqual(s.check_auth_publickey("alice", _Key(self.rsa2)), 2)  # 别人的钥匙
        self.assertEqual(s.check_auth_publickey("alice", _Key(self.ecc)), 2)
        self.assertEqual(s.check_auth_publickey("alice", _Key(self.rsa)), 0)
        self.assertEqual(s.check_auth_publickey("alice", _Key(self.rsa)), 0)  # paramiko 会问两次，无副作用
        self.assertEqual(aaa.login_records(self.root).get("alice"), None)
        s.key_login_done()
        self.assertEqual((s.user, s.level), ("alice", 2))  # 没有本地用户：按 vty 级别
        self.assertIn("alice", aaa.login_records(self.root))

    def test_password_and_key_both_required(self):
        s = self.srv()
        self.assertEqual(s.get_allowed_auths("bob"), "password")
        self.assertEqual(s.check_auth_publickey("bob", _Key(self.ecc)), 2)  # 先口令后公钥
        self.assertEqual(s.check_auth_password("bob", "bad"), 2)
        self.assertEqual(s.check_auth_password("bob", ADMIN_PW), 1)  # 部分成功
        self.assertEqual(s.get_allowed_auths("bob"), "publickey")
        self.assertEqual(s.check_auth_publickey("bob", _Key(self.rsa)), 2)
        self.assertEqual(s.check_auth_publickey("bob", _Key(self.ecc)), 0)
        self.assertEqual(s.level, 3)

    def test_all_accepts_either(self):
        s = self.srv()
        self.assertEqual(s.get_allowed_auths("carl"), "publickey,password")
        self.assertEqual(s.check_auth_publickey("carl", _Key(self.rsa)), 0)
        self.assertEqual(s.level, 15)  # 有本地用户：按它的级别
        self.assertEqual(self.srv().check_auth_password("carl", ADMIN_PW), 0)
        self.assertEqual(self.srv().get_allowed_auths("nobody"), "password")

    def test_key_login_respects_block_and_lock(self):
        self.sh.run_lines(["system-view", "aaa", "local-user carl state block", "return"])
        self.assertEqual(self.srv().check_auth_publickey("carl", _Key(self.rsa)), 2)
        self.sh.run_lines(["system-view", "aaa", "local-user carl state active", "return"])
        for _ in range(5):
            aaa.authenticate(self.root, "carl", "bad", "stelnet")
        self.assertEqual(self.srv().check_auth_publickey("carl", _Key(self.rsa)), 2)

    def test_config_display_and_replay(self):
        cfg = self.node.running_config()
        self.assertIn("ssh user alice assign rsa-key k1", cfg)
        self.assertIn("ecc peer-public-key k2 encoding-type openssh", cfg)
        self.assertIn("k1", self.sh.execute("display rsa peer-public-key"))
        self.assertIn("SHA256:", self.sh.execute("display ecc peer-public-key name k2"))
        self.assertIn("Authentication type   : password-ecc", self.sh.execute("display ssh user-information bob"))
        self.assertIn("正被 ssh user", self.sh.run_lines(["system-view", "undo rsa peer-public-key k1"]))
        node2 = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp(prefix="wb-key2-"))
        out = Shell(node2).run_lines(["system-view"] + [ln for ln in cfg.splitlines() if ln != "return"])
        self.assertNotIn("Error", out)
        self.assertEqual(node2.running_config(), cfg)


if __name__ == "__main__":
    unittest.main()
