"""测试用的假 RADIUS / HWTACACS 服务器（进程内线程），按 RFC 2865/2866 和 RFC 8907 报文格式应答。

tests/test_remoteauth.py 和 tools/ne_behavior_check.py 共用。
"""

from __future__ import annotations

import hashlib
import hmac
import socket
import struct
import threading
import time

from ge_ne import radius as R, tacacs as T

class FakeRadius:
    def __init__(self, secret: str, users: dict, levels: dict | None = None, with_ma: bool = True,
                 bad_ma: bool = False):
        self.secret = secret.encode()
        self.users, self.levels = users, levels or {}
        self.with_ma, self.bad_ma = with_ma, bad_ma
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.acct: list[tuple[str, int]] = []
        self.names: list[str] = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                data, addr = self.sock.recvfrom(4096)
            except OSError:
                return
            try:
                self._one(data, addr)
            except OSError:
                return

    def _one(self, data, addr):
        code, ident, ln = struct.unpack("!BBH", data[:4])
        auth = data[4:20]
        attrs = dict(R.parse_attrs(data[20:ln]))
        user = attrs[R.A_USER_NAME].decode()
        self.names.append(user)
        if code == R.ACCOUNTING_REQUEST:
            self.acct.append((user, struct.unpack("!I", attrs[R.A_ACCT_STATUS])[0]))
            head = struct.pack("!BBH", R.ACCOUNTING_RESPONSE, ident, 20)
            self.sock.sendto(head + hashlib.md5(head + auth + self.secret).digest(), addr)
            return
        hidden, pw, last = attrs[R.A_USER_PASSWORD], b"", auth
        for i in range(0, len(hidden), 16):
            b = hashlib.md5(self.secret + last).digest()
            pw += bytes(x ^ y for x, y in zip(hidden[i:i + 16], b))
            last = hidden[i:i + 16]
        ok = self.users.get(user) == pw.rstrip(b"\0").decode(errors="replace")
        rattrs = b""
        if ok and user in self.levels:
            vsa = struct.pack("!I", 2011) + struct.pack("!BBI", 29, 6, self.levels[user])
            rattrs += struct.pack("!BB", 26, len(vsa) + 2) + vsa
        if self.with_ma:
            rattrs += struct.pack("!BB", 80, 18) + b"\0" * 16
        head = struct.pack("!BBH", R.ACCESS_ACCEPT if ok else R.ACCESS_REJECT, ident, 20 + len(rattrs))
        if self.with_ma:
            mac = hmac.new(self.secret, head + auth + rattrs, hashlib.md5).digest()
            rattrs = rattrs[:-16] + (b"\x01" * 16 if self.bad_ma else mac)
        self.sock.sendto(head + hashlib.md5(head + auth + rattrs + self.secret).digest() + rattrs, addr)

    def close(self):
        self.sock.close()


class FakeTacacs:
    def __init__(self, key: str, users: dict, levels: dict | None = None, deny_cmds=(), deny_author=()):
        self.key = key.encode()
        self.users, self.levels = users, levels or {}
        self.deny, self.deny_author = set(deny_cmds), set(deny_author)
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.acct: list[tuple[str, int]] = []
        self.cmds: list[tuple[str, list[str]]] = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(c,), daemon=True).start()

    def _one(self, c):
        try:
            ver, ptype, seq, sid, body = T.read_packet(c, self.key)
            if ptype == T.T_AUTHEN:
                ul, pl, rl, dl = body[4:8]
                o = 8
                user = body[o:o + ul].decode()
                o += ul + pl + rl
                ok = self.users.get(user) == body[o:o + dl].decode()
                rb = struct.pack("!BBHH", T.AUTHEN_PASS if ok else T.AUTHEN_FAIL, 0, 0, 0)
                c.sendall(T.packet(T.T_AUTHEN, seq + 1, sid, rb, self.key, ver))
            elif ptype == T.T_AUTHOR:
                ul, pl, rl, n = body[4:8]
                lens, o = list(body[8:8 + n]), 8 + n
                user = body[o:o + ul].decode()
                o += ul + pl + rl
                args = []
                for ln in lens:
                    args.append(body[o:o + ln].decode())
                    o += ln
                cmd = [a.split("=", 1)[1] for a in args if a.startswith("cmd=")]
                out: list[bytes] = []
                if cmd and cmd[0]:
                    self.cmds.append((user, args))
                    ok = cmd[0] not in self.deny
                else:
                    ok = user in self.users and user not in self.deny_author
                    out = [f"priv-lvl={self.levels.get(user, 0)}".encode()]
                rb = (struct.pack("!BBHH", T.AUTHOR_PASS_ADD if ok else T.AUTHOR_FAIL, len(out), 0, 0)
                      + bytes(len(x) for x in out) + b"".join(out))
                c.sendall(T.packet(T.T_AUTHOR, seq + 1, sid, rb, self.key, ver))
            elif ptype == T.T_ACCT:
                ul, n = body[5], body[8]
                self.acct.append((body[9 + n:9 + n + ul].decode(), body[0]))
                c.sendall(T.packet(T.T_ACCT, seq + 1, sid, struct.pack("!HHB", 0, 0, T.ACCT_SUCCESS), self.key, ver))
        except Exception:  # noqa: BLE001
            pass
        finally:
            c.close()

    def close(self):
        self.sock.close()


def dead_port(kind=socket.SOCK_DGRAM) -> int:
    s = socket.socket(socket.AF_INET, kind)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_for(cond, t=5.0) -> bool:
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False
