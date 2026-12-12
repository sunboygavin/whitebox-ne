"""TACACS+ 客户端（RFC 8907），华为叫 HWTACACS，与标准 TACACS+ 报文兼容。

- TCP 49，一次连接一个会话；报文体用共享密钥按 MD5 伪随机串异或混淆。
- 认证：START + PAP（minor version 1）。
- 授权：service=shell 取 priv-lvl；命令授权带 cmd / cmd-arg。
- 记账：START / STOP（task_id、elapsed_time、命令记账带 cmd）。
- 结果区分 accept / reject / timeout / error：连不上或超时时 AAA 可回落，拒绝不回落。
"""

from __future__ import annotations

import hashlib
import os
import socket
import struct

T_AUTHEN, T_AUTHOR, T_ACCT = 1, 2, 3
VER_DEFAULT, VER_ONE = 0xC0, 0xC1
FLAG_UNENCRYPTED = 0x01

AUTHEN_LOGIN = 1
AUTHEN_TYPE_ASCII, AUTHEN_TYPE_PAP = 1, 2
AUTHEN_SVC_LOGIN = 1
AUTHEN_METH_TACACSPLUS = 6

AUTHEN_PASS, AUTHEN_FAIL, AUTHEN_ERROR = 1, 2, 7
AUTHOR_PASS_ADD, AUTHOR_PASS_REPL, AUTHOR_FAIL, AUTHOR_ERROR = 1, 2, 0x10, 0x11
ACCT_START, ACCT_STOP = 0x02, 0x04
ACCT_SUCCESS = 1


class Result:
    def __init__(self, status: str, level: int | None = None, reason: str = "", server: str = "",
                 args: list[str] | None = None):
        self.status = status
        self.level = level
        self.reason = reason
        self.server = server
        self.args = args or []


def pad(session_id: int, key: bytes, version: int, seq: int, length: int) -> bytes:
    base = struct.pack("!I", session_id) + key + bytes([version, seq])
    out, last = b"", b""
    while len(out) < length:
        last = hashlib.md5(base + last).digest()
        out += last
    return out[:length]


def crypt(body: bytes, session_id: int, key: bytes, version: int, seq: int) -> bytes:
    if not key:
        return body
    p = pad(session_id, key, version, seq, len(body))
    return bytes(a ^ b for a, b in zip(body, p))


def packet(ptype: int, seq: int, session_id: int, body: bytes, key: bytes, version: int = VER_DEFAULT) -> bytes:
    flags = 0 if key else FLAG_UNENCRYPTED
    head = struct.pack("!BBBBII", version, ptype, seq, flags, session_id, len(body))
    return head + crypt(body, session_id, key, version, seq)


def _recv_exact(s: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("对端关闭连接")
        buf += chunk
    return buf


def read_packet(s: socket.socket, key: bytes) -> tuple[int, int, int, int, bytes]:
    head = _recv_exact(s, 12)
    version, ptype, seq, flags, sid, ln = struct.unpack("!BBBBII", head)
    if ln > 65535:
        raise ValueError("TACACS+ 报文过长")
    body = _recv_exact(s, ln)
    if not flags & FLAG_UNENCRYPTED:
        body = crypt(body, sid, key, version, seq)
    return version, ptype, seq, sid, body


def _connect(server: tuple[str, int], timeout: float) -> socket.socket:
    fam = socket.AF_INET6 if ":" in server[0] else socket.AF_INET
    try:
        from .sshd import mgmt_socket  # 认证服务器在管理网：从管理命名空间连

        s = mgmt_socket(fam, socket.SOCK_STREAM)
    except Exception:  # noqa: BLE001
        s = socket.socket(fam, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(server)
    except OSError:
        s.close()
        raise
    return s


def _b(v: str) -> bytes:
    return v.encode("utf-8")[:255]


def authenticate(server: tuple[str, int], key: str, user: str, password: str, *, peer: str = "",
                 port: str = "vty", timeout: float = 5) -> Result:
    k = _b(key) if key else b""
    label = f"{server[0]}:{server[1]}"
    sid = struct.unpack("!I", os.urandom(4))[0]
    u, p, r, d = _b(user), _b(port), _b(peer), _b(password)
    body = struct.pack("!BBBBBBBB", AUTHEN_LOGIN, 1, AUTHEN_TYPE_PAP, AUTHEN_SVC_LOGIN,
                       len(u), len(p), len(r), len(d)) + u + p + r + d
    try:
        s = _connect(server, timeout)
    except OSError as e:
        return Result("timeout", reason=f"HWTACACS 服务器 {label} 连不上（{e.__class__.__name__}）", server=label)
    try:
        s.sendall(packet(T_AUTHEN, 1, sid, body, k, VER_ONE))
        _v, ptype, seq, rsid, rb = read_packet(s, k)
    except socket.timeout:
        return Result("timeout", reason=f"HWTACACS 服务器 {label} 无应答", server=label)
    except (OSError, ValueError, ConnectionError) as e:
        return Result("timeout", reason=f"HWTACACS 服务器 {label} 通信失败（{e}）", server=label)
    finally:
        s.close()
    if ptype != T_AUTHEN or rsid != sid or seq != 2 or len(rb) < 6:
        return Result("error", reason=f"HWTACACS 回应格式不对（共享密钥不一致？）{label}", server=label)
    status, _flags, mlen, dlen = struct.unpack("!BBHH", rb[:6])
    if 6 + mlen + dlen != len(rb):
        return Result("error", reason=f"HWTACACS 回应长度不对（共享密钥不一致？）{label}", server=label)
    msg = rb[6:6 + mlen].decode("utf-8", "replace")
    if status == AUTHEN_PASS:
        return Result("accept", reason=msg, server=label)
    if status == AUTHEN_FAIL:
        return Result("reject", reason=msg or "HWTACACS 服务器拒绝", server=label)
    return Result("error", reason=msg or f"HWTACACS 认证状态 {status}", server=label)


def _args_body(head: bytes, user: str, port: str, peer: str, args: list[str]) -> bytes:
    u, p, r = _b(user), _b(port), _b(peer)
    ab = [_b(a) for a in args][:255]
    return (head + struct.pack("!BBBB", len(u), len(p), len(r), len(ab))
            + bytes(len(a) for a in ab) + u + p + r + b"".join(ab))


def authorize(server: tuple[str, int], key: str, user: str, args: list[str], *, level: int = 1,
              peer: str = "", port: str = "vty", timeout: float = 5) -> Result:
    k = _b(key) if key else b""
    label = f"{server[0]}:{server[1]}"
    sid = struct.unpack("!I", os.urandom(4))[0]
    head = struct.pack("!BBBB", AUTHEN_METH_TACACSPLUS, max(0, min(15, level)), AUTHEN_TYPE_PAP, AUTHEN_SVC_LOGIN)
    body = _args_body(head, user, port, peer, args)
    try:
        s = _connect(server, timeout)
    except OSError as e:
        return Result("timeout", reason=f"HWTACACS 授权服务器 {label} 连不上（{e.__class__.__name__}）", server=label)
    try:
        s.sendall(packet(T_AUTHOR, 1, sid, body, k))
        _v, ptype, seq, rsid, rb = read_packet(s, k)
    except socket.timeout:
        return Result("timeout", reason=f"HWTACACS 授权服务器 {label} 无应答", server=label)
    except (OSError, ValueError, ConnectionError) as e:
        return Result("timeout", reason=f"HWTACACS 授权服务器 {label} 通信失败（{e}）", server=label)
    finally:
        s.close()
    if ptype != T_AUTHOR or rsid != sid or seq != 2 or len(rb) < 6:
        return Result("error", reason=f"HWTACACS 授权回应格式不对 {label}", server=label)
    status, cnt, mlen, dlen = struct.unpack("!BBHH", rb[:6])
    lens = list(rb[6:6 + cnt])
    off = 6 + cnt
    if off + mlen + dlen + sum(lens) != len(rb):
        return Result("error", reason=f"HWTACACS 授权回应长度不对（共享密钥不一致？）{label}", server=label)
    msg = rb[off:off + mlen].decode("utf-8", "replace")
    off += mlen + dlen
    out = []
    for ln in lens:
        out.append(rb[off:off + ln].decode("utf-8", "replace"))
        off += ln
    if status in (AUTHOR_PASS_ADD, AUTHOR_PASS_REPL):
        lvl = None
        for a in out:
            for sep in ("=", "*"):
                if a.startswith("priv-lvl" + sep):
                    try:
                        lvl = max(0, min(15, int(a.split(sep, 1)[1])))
                    except ValueError:
                        pass
        return Result("accept", level=lvl, reason=msg, server=label, args=out)
    if status == AUTHOR_FAIL:
        return Result("reject", reason=msg or "HWTACACS 授权拒绝", server=label)
    return Result("error", reason=msg or f"HWTACACS 授权状态 {status}", server=label)


def account(server: tuple[str, int], key: str, user: str, start: bool, args: list[str], *,
            level: int = 1, peer: str = "", port: str = "vty", timeout: float = 3) -> Result:
    k = _b(key) if key else b""
    label = f"{server[0]}:{server[1]}"
    sid = struct.unpack("!I", os.urandom(4))[0]
    head = struct.pack("!BBBBB", ACCT_START if start else ACCT_STOP, AUTHEN_METH_TACACSPLUS,
                       max(0, min(15, level)), AUTHEN_TYPE_PAP, AUTHEN_SVC_LOGIN)
    body = _args_body(head, user, port, peer, args)
    try:
        s = _connect(server, timeout)
    except OSError as e:
        return Result("timeout", reason=f"HWTACACS 记账服务器 {label} 连不上（{e.__class__.__name__}）", server=label)
    try:
        s.sendall(packet(T_ACCT, 1, sid, body, k))
        _v, ptype, seq, rsid, rb = read_packet(s, k)
    except (OSError, ValueError, ConnectionError):
        return Result("timeout", reason=f"HWTACACS 记账服务器 {label} 无应答", server=label)
    finally:
        s.close()
    if ptype != T_ACCT or rsid != sid or len(rb) < 5:
        return Result("error", reason=f"HWTACACS 记账回应格式不对 {label}", server=label)
    _mlen, _dlen, status = struct.unpack("!HHB", rb[:5])
    return Result("accept" if status == ACCT_SUCCESS else "error", server=label)
