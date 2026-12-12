"""RADIUS 客户端（RFC 2865 认证、RFC 2866 记账）。

- Access-Request 带 Message-Authenticator（RFC 3579），回应也必须带且校验通过才认（防 Blast-RADIUS 伪造）。
- 回应认证字校验：MD5(Code+ID+Length+RequestAuth+Attributes+Secret)。
- 用户级别取华为私有属性 Huawei-Exec-Privilege（厂商 2011，类型 29），没有则 0 级（与华为设备一致）。
- 只用标准库。超时/无应答与拒绝要区分：无应答时 AAA 可回落到下一种认证方式，拒绝不回落。
"""

from __future__ import annotations

import hashlib
import hmac
import os
import socket
import struct

ACCESS_REQUEST, ACCESS_ACCEPT, ACCESS_REJECT = 1, 2, 3
ACCOUNTING_REQUEST, ACCOUNTING_RESPONSE = 4, 5

A_USER_NAME, A_USER_PASSWORD, A_NAS_IP, A_SERVICE_TYPE = 1, 2, 4, 6
A_REPLY_MESSAGE, A_VSA, A_CALLING_STATION = 18, 26, 31
A_NAS_IDENTIFIER, A_ACCT_STATUS, A_ACCT_SESSION_ID = 32, 40, 44
A_ACCT_SESSION_TIME, A_ACCT_TERMINATE = 46, 49
A_NAS_PORT_TYPE, A_MESSAGE_AUTH = 61, 80

HUAWEI_VENDOR = 2011
HUAWEI_EXEC_PRIVILEGE = 29
SERVICE_ADMINISTRATIVE = 6
PORT_VIRTUAL = 5


class Result:
    """status: accept / reject / timeout / error"""

    def __init__(self, status: str, level: int | None = None, reason: str = "", server: str = ""):
        self.status = status
        self.level = level
        self.reason = reason
        self.server = server


def _attr(t: int, v: bytes) -> bytes:
    if len(v) > 253:
        raise ValueError("RADIUS 属性过长")
    return struct.pack("!BB", t, len(v) + 2) + v


def _hide_password(password: str, secret: bytes, req_auth: bytes) -> bytes:
    p = password.encode("utf-8")
    if len(p) > 128:
        raise ValueError("口令过长")
    p += b"\0" * (-len(p) % 16 or (16 if not p else 0))
    out, last = b"", req_auth
    for i in range(0, len(p), 16):
        b = hashlib.md5(secret + last).digest()
        c = bytes(x ^ y for x, y in zip(p[i:i + 16], b))
        out += c
        last = c
    return out


def parse_attrs(data: bytes) -> list[tuple[int, bytes]]:
    out, i = [], 0
    while i + 2 <= len(data):
        t, ln = data[i], data[i + 1]
        if ln < 2 or i + ln > len(data):
            raise ValueError("属性长度不对")
        out.append((t, data[i + 2:i + ln]))
        i += ln
    return out


def huawei_level(attrs: list[tuple[int, bytes]]) -> int | None:
    for t, v in attrs:
        if t != A_VSA or len(v) < 6:
            continue
        vendor = struct.unpack("!I", v[:4])[0]
        if vendor != HUAWEI_VENDOR:
            continue
        j = 4
        while j + 2 <= len(v):
            st, sl = v[j], v[j + 1]
            if sl < 2:
                break
            if st == HUAWEI_EXEC_PRIVILEGE and sl == 6:
                lvl = struct.unpack("!I", v[j + 2:j + 6])[0]
                return max(0, min(15, lvl))
            j += sl
    return None


def _nas_attrs(nas_ip: str, nas_id: str) -> bytes:
    out = b""
    if nas_ip:
        try:
            out += _attr(A_NAS_IP, socket.inet_aton(nas_ip))
        except OSError:
            pass
    if nas_id:
        out += _attr(A_NAS_IDENTIFIER, nas_id.encode()[:64])
    return out


def _exchange(server: tuple[str, int], packet: bytes, timeout: float, retries: int) -> bytes | None:
    fam = socket.AF_INET6 if ":" in server[0] else socket.AF_INET
    try:
        from .sshd import mgmt_socket  # 认证服务器在管理网：和 SSH、SNMP、Syslog 一样从管理命名空间发

        s = mgmt_socket(fam, socket.SOCK_DGRAM)
    except Exception:  # noqa: BLE001
        s = socket.socket(fam, socket.SOCK_DGRAM)
    try:
        s.settimeout(timeout)
        for _ in range(max(1, retries)):
            try:
                s.sendto(packet, server)
                while True:
                    data, _src = s.recvfrom(4096)
                    if len(data) >= 20 and data[1] == packet[1]:
                        return data
            except socket.timeout:
                continue
            except OSError:
                return None
        return None
    finally:
        s.close()


def authenticate(server: tuple[str, int], secret: str, user: str, password: str, *, peer: str = "",
                 nas_ip: str = "", nas_id: str = "", timeout: float = 5, retries: int = 3) -> Result:
    sec = secret.encode("utf-8")
    ident = os.urandom(1)[0]
    req_auth = os.urandom(16)
    attrs = _attr(A_USER_NAME, user.encode("utf-8"))
    attrs += _attr(A_USER_PASSWORD, _hide_password(password, sec, req_auth))
    attrs += _attr(A_SERVICE_TYPE, struct.pack("!I", SERVICE_ADMINISTRATIVE))
    attrs += _attr(A_NAS_PORT_TYPE, struct.pack("!I", PORT_VIRTUAL))
    if peer:
        attrs += _attr(A_CALLING_STATION, peer.encode()[:64])
    attrs += _nas_attrs(nas_ip, nas_id)
    attrs += _attr(A_MESSAGE_AUTH, b"\0" * 16)
    length = 20 + len(attrs)
    pkt = struct.pack("!BBH", ACCESS_REQUEST, ident, length) + req_auth + attrs
    mac = hmac.new(sec, pkt, hashlib.md5).digest()
    pkt = pkt[:-16] + mac
    label = f"{server[0]}:{server[1]}"
    data = _exchange(server, pkt, timeout, retries)
    if data is None:
        return Result("timeout", reason=f"RADIUS 服务器 {label} 无应答", server=label)
    code, rid, rlen = struct.unpack("!BBH", data[:4])
    if rid != ident or rlen > len(data) or rlen < 20:
        return Result("error", reason="RADIUS 回应格式不对", server=label)
    data = data[:rlen]
    expect = hashlib.md5(data[:4] + req_auth + data[20:] + sec).digest()
    if not hmac.compare_digest(expect, data[4:20]):
        return Result("error", reason=f"RADIUS 回应认证字校验失败（共享密钥不一致？）{label}", server=label)
    try:
        rattrs = parse_attrs(data[20:])
    except ValueError:
        return Result("error", reason="RADIUS 回应属性格式不对", server=label)
    ma = [v for t, v in rattrs if t == A_MESSAGE_AUTH]
    if code in (ACCESS_ACCEPT, ACCESS_REJECT):
        if len(ma) != 1 or len(ma[0]) != 16:
            return Result("error", reason=f"RADIUS 回应缺少 Message-Authenticator（拒收）{label}", server=label)
        # 校验：回应里 Message-Authenticator 置零，认证字换成请求认证字
        i = data.index(bytes([A_MESSAGE_AUTH, 18]) + ma[0], 20)
        z = data[:4] + req_auth + data[20:i + 2] + b"\0" * 16 + data[i + 18:]
        if not hmac.compare_digest(hmac.new(sec, z, hashlib.md5).digest(), ma[0]):
            return Result("error", reason=f"RADIUS 回应 Message-Authenticator 校验失败 {label}", server=label)
    msg = next((v.decode("utf-8", "replace") for t, v in rattrs if t == A_REPLY_MESSAGE), "")
    if code == ACCESS_ACCEPT:
        return Result("accept", level=huawei_level(rattrs), reason=msg, server=label)
    if code == ACCESS_REJECT:
        return Result("reject", reason=msg or "RADIUS 服务器拒绝", server=label)
    return Result("error", reason=f"RADIUS 回应类型 {code} 不支持", server=label)


def account(server: tuple[str, int], secret: str, user: str, status: str, session_id: str, *,
            session_time: int = 0, peer: str = "", nas_ip: str = "", nas_id: str = "",
            timeout: float = 3, retries: int = 2) -> Result:
    """status: start / stop"""
    sec = secret.encode("utf-8")
    ident = os.urandom(1)[0]
    attrs = _attr(A_ACCT_STATUS, struct.pack("!I", 1 if status == "start" else 2))
    attrs += _attr(A_ACCT_SESSION_ID, session_id.encode()[:64])
    attrs += _attr(A_USER_NAME, user.encode("utf-8"))
    attrs += _attr(A_SERVICE_TYPE, struct.pack("!I", SERVICE_ADMINISTRATIVE))
    if peer:
        attrs += _attr(A_CALLING_STATION, peer.encode()[:64])
    if status == "stop":
        attrs += _attr(A_ACCT_SESSION_TIME, struct.pack("!I", max(0, int(session_time))))
        attrs += _attr(A_ACCT_TERMINATE, struct.pack("!I", 1))  # User-Request
    attrs += _nas_attrs(nas_ip, nas_id)
    length = 20 + len(attrs)
    head = struct.pack("!BBH", ACCOUNTING_REQUEST, ident, length)
    req_auth = hashlib.md5(head + b"\0" * 16 + attrs + sec).digest()
    pkt = head + req_auth + attrs
    label = f"{server[0]}:{server[1]}"
    data = _exchange(server, pkt, timeout, retries)
    if data is None:
        return Result("timeout", reason=f"RADIUS 记账服务器 {label} 无应答", server=label)
    rlen = struct.unpack("!H", data[2:4])[0]
    data = data[:rlen]
    expect = hashlib.md5(data[:4] + req_auth + data[20:] + sec).digest()
    if data[0] != ACCOUNTING_RESPONSE or not hmac.compare_digest(expect, data[4:20]):
        return Result("error", reason=f"RADIUS 记账回应校验失败 {label}", server=label)
    return Result("accept", server=label)
