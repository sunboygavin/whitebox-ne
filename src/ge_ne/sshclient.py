"""STelnet 客户端：登录网元后，在命令行里再 SSH 登录其他网元（与华为 VRP 的 stelnet 一致）。

    <NE1> stelnet 192.168.10.12
    Please input the username:admin
    Trying 192.168.10.12 ...
    Press CTRL+K to abort
    Connected to 192.168.10.12 ...
    The server is not authenticated. Continue to access it? [Y/N]:y
    Save the server's public key? [Y/N]:y
    The server's public key will be saved with the name 192.168.10.12. Please wait...
    Enter password:
    ...
    <NE2> quit
    Info: The connection to 192.168.10.12 was closed.
    <NE1>

命令（用户视图，0 级即可用，与华为一致）：
    stelnet [ -a 源地址 | -i 源接口 ] 目的地址 [ 端口 ] [ -vpn-instance VPN ]
    stelnet ipv6 [ -a 源地址 | -i 源接口 ] 目的地址 [ 端口 ] [ -vpn-instance VPN ]
系统视图（3 级）：
    ssh client first-time enable                          首次连接时允许确认并保存服务器公钥（缺省关闭）
    ssh client peer <服务器> assign { rsa-key | ecc-key } <公钥名>   绑定已保存的服务器公钥
    display ssh server-info                               查看服务器公钥绑定

走哪张网：
    不带 -a/-i/-vpn-instance：走管理网（各网元的 SSH 服务都在管理网监听）。
    -vpn-instance：走业务面该 VPN；-i：用该业务接口的地址作源（接口在哪个 VPN 就走哪个 VPN）；
    -a：源地址是业务接口地址就走业务面公网（或所在 VPN），否则按管理网地址绑定。

与入方向会话的关系：
    stelnet 在当前会话（SSH 登录的 VTY，或 Console）里进行，输入输出直接转给对端；对端 quit 后回到本网元。
    本会话被 free user-interface 强制下线或断开时，出方向连接随之关闭。
    命令本身和普通命令一样做级别检查、HWTACACS 命令授权和审计；登录对端成功/失败、断开都记日志和审计。
    在对端敲的命令由对端网元自己授权和审计（与真实设备一致）。

实现：Shell 执行 stelnet 只做检查（级别、授权、参数、VPN/接口/源地址），返回 MARK 开头的连接请求；
由持有终端的一方（sshd 的 VTY 会话、necli 的 Console）在总线锁之外建立连接并转发，免得一个人的
远程会话占住全网元的配置锁。服务器公钥存在华为同样的 peer-public-key 库里（随 save 进启动配置）。
"""

from __future__ import annotations

import ipaddress
import json
import os
import select
import socket
import threading
import time
from pathlib import Path

try:
    import paramiko
except ImportError:  # 离线包装 python3-paramiko；缺失时 stelnet 报错说明
    paramiko = None

if paramiko is not None:
    _SSHExc = paramiko.SSHException
    _AuthExc = paramiko.AuthenticationException
    _BadAuthType = paramiko.BadAuthenticationType
else:  # 没装 paramiko 时测试用假传输层，也要有同名异常

    class _SSHExc(Exception):
        pass

    class _AuthExc(_SSHExc):
        pass

    class _BadAuthType(_AuthExc):
        def __init__(self, explanation="", types=None):  # 与 paramiko.BadAuthenticationType 同参数
            super().__init__(explanation)
            self.allowed_types = list(types or [])

MARK = "__STELNET__"
CONNECT_TIMEOUT = 15.0  # TCP 建连与 SSH 握手各自的超时（秒）
AUTH_TRIES = 3

USER_PATTERNS = [
    "stelnet @STELNET <A.B.C.D> [ <1-65535> ] [ -vpn-instance <STRING> ]",
    "stelnet ipv6 @STELNET <X:X::X:X> [ <1-65535> ] [ -vpn-instance <STRING> ]",
]
OPTSET = [
    ("-a", "<IPADDR>", "指定源 IP 地址"),
    ("-i", "<IFNAME>", "指定源接口（用其地址作源）"),
]
SYSTEM_PATTERNS = [
    "ssh client first-time enable",
    "undo ssh client first-time enable",
    "ssh client peer <STRING> assign { rsa-key | ecc-key } <STRING>",
    "undo ssh client peer <STRING> assign { rsa-key | ecc-key }",
]
DISPLAY_PATTERNS = [
    "display ssh server-info",
]
KW_HELP = {
    "client": "SSH 客户端",
    "first-time": "首次连接时确认并保存服务器公钥",
    "server-info": "SSH 客户端保存的服务器公钥绑定",
    "-vpn-instance": "在指定 VPN 实例里连接",
}

# 服务器公钥类型 → peer-public-key 的种类
_KIND_OF = {"ssh-rsa": "rsa", "ecdsa-sha2-nistp256": "ecc", "ecdsa-sha2-nistp384": "ecc",
            "ecdsa-sha2-nistp521": "ecc"}
_HOSTKEY_ALGS = {"rsa": ["rsa-sha2-512", "rsa-sha2-256", "ssh-rsa"]}


class Aborted(Exception):
    """用户按了 Ctrl+K / Ctrl+C，或会话断开"""


# ------------------------------------------------------------------ 配置（system 视图）与 display
def client_cfg(node) -> dict:
    from . import aaa

    m = aaa.ensure_mgmt(node)
    c = m.get("ssh_client")
    if not isinstance(c, dict):
        c = m["ssh_client"] = {}
    c.setdefault("first_time", False)
    if not isinstance(c.get("peers"), dict):
        c["peers"] = {}
    return c


def handle_config(shell, parts: list[str]) -> str | None:
    if shell.view != "system":
        return None
    undo = parts[0] == "undo"
    p = parts[1:] if undo else parts
    if p[:2] != ["ssh", "client"] or len(p) < 3:
        return None
    node = shell.node
    c = client_cfg(node)
    if p[2:] == ["first-time", "enable"]:
        c["first_time"] = not undo
        node.save()
        return ""
    if p[2] == "peer" and len(p) >= 6 and p[4] == "assign":
        name = p[3]
        kind = p[5].split("-")[0]
        if undo:
            rec = c["peers"].get(name)
            if not rec or rec.get("kind") != kind:
                return f"Error: The server {name} has not been assigned an {kind.upper()} public key."
            c["peers"].pop(name)
            node.save()
            return ""
        if len(p) < 7:
            return None
        from . import sshkey

        k = (sshkey.ensure(node.aaa)["peer_keys"]).get(p[6])
        if not k or k.get("kind") != kind:
            return f"Error: The {kind} public key {p[6]} does not exist."
        if not 1 <= len(name) <= 64 or any(c_ in name for c_ in " \"'?"):
            return "Error: 服务器名称长度 1-64，不能含空格、引号和问号"
        c["peers"][name] = {"kind": kind, "key": p[6]}
        node.save()
        return ""
    return None


def running_config(node) -> list[str]:
    c = client_cfg(node)
    lines = []
    if c["first_time"]:
        lines.append("ssh client first-time enable")
    for name in sorted(c["peers"]):
        r = c["peers"][name]
        lines.append(f"ssh client peer {name} assign {r['kind']}-key {r['key']}")
    return lines


def key_users(node, key: str) -> list[str]:
    """引用这个公钥的服务器（删公钥前检查）"""
    return sorted(n for n, r in client_cfg(node)["peers"].items() if r.get("key") == key)


def handle_display(shell, what: str) -> str | None:
    if what.split() != ["ssh", "server-info"]:
        return None
    from . import sshkey

    c = client_cfg(shell.node)
    keys = sshkey.ensure(shell.node.aaa)["peer_keys"]
    rows = [" Server Name(IP)          Server public key name         Server public key type",
            " ------------------------------------------------------------------------------"]
    for name in sorted(c["peers"]):
        r = c["peers"][name]
        ok = name and (keys.get(r["key"]) or {}).get("kind") == r["kind"]
        rows.append(f" {name:<24} {r['key']:<30} {r['kind'].upper()}{'' if ok else '（公钥已不存在）'}")
    rows.append(f" Total: {len(c['peers'])}")
    rows.append(f" SSH client first-time authentication : {'Enable' if c['first_time'] else 'Disable'}")
    return "\n".join(rows)


# ------------------------------------------------------------------ 执行 stelnet（检查，返回连接请求）
def _err(text: str) -> str:
    return f"Error: {text}"


def parse(args: list[str]) -> dict:
    """stelnet 后面的参数 → {host, port, ipv6, src, intf, vpn}。语法已由命令树检查过，这里只做取值。"""
    o: dict = {"ipv6": False, "port": 22, "src": "", "intf": "", "vpn": ""}
    i = 0
    if args and args[0] == "ipv6":
        o["ipv6"] = True
        i = 1
    rest = []
    while i < len(args):
        a = args[i]
        if a in ("-a", "-i", "-vpn-instance") and i + 1 < len(args):
            o[{"-a": "src", "-i": "intf", "-vpn-instance": "vpn"}[a]] = args[i + 1]
            i += 2
            continue
        rest.append(a)
        i += 1
    if not rest:
        raise ValueError("Incomplete command found at '^' position.")
    try:
        addr = ipaddress.ip_address(rest[0])
    except ValueError:
        raise ValueError(f"无法解析主机 {rest[0]}（请输入 IP 地址）") from None
    if o["ipv6"] != (addr.version == 6):
        raise ValueError("IPv6 地址请用 stelnet ipv6，IPv4 地址不带 ipv6" if addr.version == 6 or o["ipv6"] else "")
    o["host"] = str(addr)
    if len(rest) > 1:
        o["port"] = int(rest[1])
    if len(rest) > 2:
        raise ValueError("Too many parameters found at '^' position.")
    if o["src"] and o["intf"]:
        raise ValueError("-a 与 -i 只能选一个")
    return o


def _runtime(root: Path) -> dict:
    try:
        return json.loads((Path(root) / "runtime.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def data_netns(root: Path) -> str:
    """业务面（路由协议所在）命名空间：合一模式是控制面 netns，传统模式是网元 netns，容器里为空（本命名空间）"""
    rt = _runtime(root)
    return rt.get("cp_netns") or rt.get("netns") or ""


def resolve(node, o: dict) -> dict:
    """决定走哪张网、用什么源地址。出错抛 ValueError（文字给用户看）"""
    from .diag import _local_addrs
    from .ports import parse_interface

    vpn, src, fam = o["vpn"], o["src"], 6 if o["ipv6"] else 4
    if vpn and vpn not in (getattr(node, "vrfs", None) or {}):
        raise ValueError(f"The VPN instance {vpn} does not exist.")
    if o["intf"]:
        try:
            spec = parse_interface(o["intf"])
        except ValueError as exc:
            raise ValueError(str(exc)) from None
        st = node.ifs.get(spec["huawei"])
        if not st:
            raise ValueError(f"接口 {spec['huawei']} 不存在")
        ivpn = st.get("vrf") or ""
        if vpn and ivpn != vpn:
            raise ValueError(f"接口 {spec['huawei']} 不在 VPN 实例 {vpn} 里")
        vpn = ivpn
        cidr = st.get("ipv6" if o["ipv6"] else "ipv4") or ""
        if not cidr:
            raise ValueError(f"接口 {spec['huawei']} 没有配置 IPv{fam} 地址，不能作源")
        src = cidr.split("/")[0]
        plane = "data"
    elif src:
        try:
            sa = ipaddress.ip_address(src)
        except ValueError:
            raise ValueError(f"源地址 {src} 格式错误") from None
        if sa.version != fam:
            raise ValueError("源地址与目的地址协议族不一致")
        src = str(sa)
        if vpn:
            if src not in _local_addrs(node, vpn):
                raise ValueError(f"源地址 {src} 不是 VPN 实例 {vpn} 里的接口地址")
            plane = "data"
        else:
            # 业务接口地址（公网或某个 VPN）→ 业务面；否则当作管理网地址，建连时绑定（不是本机地址会报错）
            owner = next((st.get("vrf") or "" for st in node.ifs.values()
                          if src in {(st.get(k) or "").split("/")[0] for k in ("ipv4", "ipv6")}
                          or src in {x.split("/")[0] for x in (st.get("ipv4_sub") or []) + (st.get("ipv6_extra") or [])}),
                         None)
            plane = "mgmt" if owner is None else "data"
            vpn = owner or ""
    else:
        plane = "data" if vpn else "mgmt"
    rt = _runtime(node.root)
    out = {"plane": plane, "src": src, "vpn": vpn, "netns": data_netns(node.root) if plane == "data" else ""}
    if plane == "data" and rt.get("datapath") == "cpbridge":
        # 合一模式：业务口地址只在转发面里，经 VPP 会话层（VCL 中继）建连
        out["inband"] = {"ne": rt.get("name") or "", "table": int((node.vrfs.get(vpn) or {}).get("table") or 0)}
    return out


def handle_user(shell, args: list[str]) -> str:
    try:
        o = parse(args)
        o.update(resolve(shell.node, o))
    except ValueError as exc:
        return _err(str(exc)) if str(exc) else _err("Wrong parameter found at '^' position.")
    if not getattr(shell, "interactive", False):
        # 脚本（necli -c、SSH exec）、NETCONF、Web 没有终端，没法输入对端的用户名口令
        return _err("stelnet 只能在交互式命令行（Console 或 SSH 登录的命令行）里使用。")
    o["who"] = shell.user
    o["source"] = shell.source
    return MARK + json.dumps(o, ensure_ascii=False)


def describe(o: dict) -> str:
    where = f"VPN {o['vpn']}" if o.get("vpn") else ("业务面公网" if o.get("plane") == "data" else "管理网")
    return f"{o['host']}:{o['port']}（{where}{'，源 ' + o['src'] if o.get('src') else ''}）"


def request_of(text: str) -> dict | None:
    if not text or not text.startswith(MARK):
        return None
    try:
        return json.loads(text[len(MARK):])
    except ValueError:
        return None


# ------------------------------------------------------------------ 服务器公钥、事件记录（在配置持有者一侧做）
def known_key(node, host: str) -> dict | None:
    from . import sshkey

    r = client_cfg(node)["peers"].get(host)
    if not r:
        return None
    k = sshkey.ensure(node.aaa)["peer_keys"].get(r["key"])
    if not k or k.get("kind") != r["kind"]:
        return None
    return {"name": r["key"], "kind": r["kind"], "key_type": k["key_type"], "b64": k["b64"]}


def first_time(node) -> bool:
    return bool(client_cfg(node)["first_time"])


def save_server_key(node, host: str, key_type: str, b64: str) -> str:
    """把服务器公钥存成名为 host 的 peer-public-key 并绑定（与华为首次连接时保存的效果一致）。
    走一个内部会话执行等价命令：写进配置记录，save 后重启照样在。返回错误文字，成功返回空串。"""
    from . import sshkey
    from .cli import Shell
    from .node import is_error

    kind = _KIND_OF.get(key_type)
    if not kind:
        return f"服务器公钥类型 {key_type} 不能保存（只支持 RSA 与 ECC）"
    rec, err = sshkey.parse_openssh(kind, f"{key_type} {b64}")
    if err:
        return err
    keys = sshkey.ensure(node.aaa)["peer_keys"]
    cur = keys.get(host)
    if cur and cur.get("kind") != kind:
        return f"已有同名的 {cur['kind']} 公钥 {host}"
    users = [u for u, su in (node.aaa.get("ssh_users") or {}).items() if su.get("key") == host]
    if users:
        return f"同名公钥 {host} 正被 ssh user {', '.join(sorted(users))} 使用"
    sh = Shell(node)
    out = sh.run_lines(["return", "system-view",
                        f"{kind} peer-public-key {host} encoding-type openssh",
                        "public-key-code begin", f"{key_type} {b64}", "public-key-code end",
                        "peer-public-key end",
                        f"ssh client peer {host} assign {kind}-key {host}", "return"], source="internal")
    if is_error(out) or (known_key(node, host) or {}).get("b64") != b64:
        return (out or "保存失败").strip().splitlines()[-1]
    return ""


def record(node_root: Path, source: str, text: str, ok: bool) -> None:
    """登录对端成功/失败、断开：进审计（audit.log）和日志（logbuffer / Syslog）。人在命令行连不上不算告警。"""
    from datetime import datetime, timezone

    root = Path(node_root)
    rec = {"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "source": source or "cli",
           "command": text, "ok": ok, "result": ""}
    try:
        with (root / "audit.log").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass
    try:
        from .oam import syslog

        syslog(root, "notification" if ok else "warning", "SSH", text)
    except Exception:  # noqa: BLE001
        pass


class NodeStore:
    """主程序里（SSH 登录的 VTY）：直接读写唯一的运行配置，改配置时拿总线锁"""

    def __init__(self, node, lock=None):
        self.node = node
        self.lock = lock

    def _locked(self):
        import contextlib

        return self.lock if self.lock is not None else contextlib.nullcontext()

    def known(self, host):
        with self._locked():
            return known_key(self.node, host)

    def first_time(self):
        with self._locked():
            return first_time(self.node)

    def save(self, host, key_type, b64):
        with self._locked():
            return save_server_key(self.node, host, key_type, b64)

    def event(self, source, text, ok):
        record(self.node.root, source, text, ok)


class BusStore:
    """necli（Console）：经管理通道交给主程序做"""

    def __init__(self, remote):
        self.remote = remote

    def known(self, host):
        return self.remote._call("sshc", action="known", host=host).get("key")

    def first_time(self):
        return bool(self.remote._call("sshc", action="first_time").get("value"))

    def save(self, host, key_type, b64):
        return self.remote._call("sshc", action="save", host=host, key_type=key_type, b64=b64).get("err") or ""

    def event(self, source, text, ok):
        self.remote._call("sshc", action="event", source=source, text=text, ok=bool(ok))


def bus_handle(sh, req: dict) -> dict:
    """主程序一侧处理 necli 的 sshc 请求"""
    node = sh.node
    act = req.get("action")
    with sh.locked():
        if act == "known":
            return {"ok": True, "key": known_key(node, str(req.get("host", "")))}
        if act == "first_time":
            return {"ok": True, "value": first_time(node)}
        if act == "save":
            return {"ok": True, "err": save_server_key(node, str(req.get("host", "")), str(req.get("key_type", "")),
                                                       str(req.get("b64", "")))}
    if act == "event":
        record(node.root, str(req.get("source") or sh.source), str(req.get("text", ""))[:500], bool(req.get("ok")))
        return {"ok": True}
    return {"ok": False, "error": f"unknown sshc action {act}"}


def store_for(shell):
    """按会话所在位置选公钥库的访问方式"""
    if getattr(shell, "remote", False):
        return BusStore(shell)
    hub = getattr(shell, "hub", None)
    return NodeStore(shell.node, hub.lock if hub is not None else None)


# ------------------------------------------------------------------ 用户一端的终端
class Term:
    """用户终端的统一接口（SSH 通道 / 本机终端）。按字节收发，可 select。"""

    def __init__(self, fileno, recv, send, size=None, closed=None, pending: bytes = b""):
        self._fileno = fileno
        self._recv = recv
        self._send = send
        self._size = size
        self._closed = closed
        self.buf = pending  # 已经读进来、还没处理的输入（行编辑器预读的字符）

    def fileno(self) -> int:
        return self._fileno()

    def closed(self) -> bool:
        return bool(self._closed and self._closed())

    def size(self) -> tuple[int, int]:
        try:
            w, h = self._size() if self._size else (80, 24)
            return int(w) or 80, int(h) or 24
        except Exception:  # noqa: BLE001
            return 80, 24

    def write(self, data) -> None:
        self._send(data.encode("utf-8") if isinstance(data, str) else data)

    def read_some(self, timeout: float | None) -> bytes | None:
        """有输入返回字节；超时返回 None；对方断开返回 b''"""
        if self.buf:
            b, self.buf = self.buf, b""
            return b
        return self._read_raw(timeout)

    def _read_raw(self, timeout: float | None) -> bytes | None:
        if self.closed():
            return b""
        try:
            r, _, _ = select.select([self.fileno()], [], [], timeout)
        except (OSError, ValueError):
            return b""
        if not r:
            return None
        try:
            return self._recv(4096)
        except socket.timeout:
            return None
        except OSError:
            return b""

    def poll_abort(self, timeout: float) -> str:
        """连接进行中看用户是否按了 Ctrl+K / Ctrl+C。其他提前敲的字符留着（后面的提示要用）。
        返回 'abort'、'closed'（终端断开）或空串。"""
        data = self._read_raw(timeout)
        if data is None:
            return ""
        if not data:
            return "closed"
        if b"\x0b" in data or b"\x03" in data:
            return "abort"
        self.buf += data
        return ""

    def getch(self, timeout: float | None = None) -> str | None:
        """按 UTF-8 取一个字符；超时返回 None；终端断开抛 Aborted"""
        end = None if timeout is None else time.time() + timeout
        data = b""
        while True:
            if not self.buf:
                left = None if end is None else max(0.0, end - time.time())
                chunk = self._read_raw(left)
                if chunk is None:
                    if data and (end is None or time.time() < end):
                        continue
                    return None
                if chunk == b"":
                    raise Aborted("terminal closed")
                self.buf += chunk
            data += self.buf[:1]
            self.buf = self.buf[1:]
            try:
                return data.decode("utf-8")
            except UnicodeDecodeError:
                if len(data) >= 4:
                    data = b""

    def readline(self, prompt: str, secret: bool = False) -> str:
        self.write(prompt)
        buf = ""
        while True:
            ch = self.getch()
            if ch in ("\r", "\n"):
                self.write("\r\n")
                if self.buf[:1] in (b"\n", b"\r") and ch == "\r":
                    self.buf = self.buf[1:]
                return buf
            if ch in ("\x03", "\x0b"):  # Ctrl+C / Ctrl+K 放弃
                self.write("^C\r\n" if ch == "\x03" else "\r\n")
                raise Aborted("cancelled")
            if ch == "\x04" and not buf:
                raise Aborted("eof")
            if ch in ("\x7f", "\x08"):
                if buf:
                    buf = buf[:-1]
                    if not secret:
                        self.write("\b \b")
                continue
            if ch == "\x15":
                if not secret:
                    self.write("\b \b" * len(buf))
                buf = ""
                continue
            if ch.isprintable():
                buf += ch
                if not secret:
                    self.write(ch)

    def yes(self, prompt: str) -> bool:
        return self.readline(prompt).strip().lower() in ("y", "yes")


def chan_term(io, srv=None) -> Term:
    """SSH 登录会话的通道（sshd._ChanIO）。行编辑器预读的字符先交给对端，结束后剩下的还给它。"""
    chan = io.chan
    pending, io.pending = io.pending, b""
    return Term(chan.fileno, chan.recv, chan.sendall,
                size=(lambda: getattr(srv, "pty_size", (80, 24))) if srv is not None else None,
                closed=lambda: bool(getattr(chan, "closed", False)), pending=pending)


def tty_term() -> Term:
    """本机终端（necli Console）"""
    import sys

    fd = sys.stdin.fileno()

    def send(b: bytes) -> None:
        sys.stdout.flush()
        os.write(sys.stdout.fileno(), b)

    def size():
        s = os.get_terminal_size(sys.stdout.fileno())
        return s.columns, s.lines

    return Term(lambda: fd, lambda n: os.read(fd, n), send, size=size)


# ------------------------------------------------------------------ 建连、认证、转发
def open_socket(o: dict) -> socket.socket:
    from . import sshd

    fam = socket.AF_INET6 if o.get("ipv6") else socket.AF_INET
    if o.get("plane") == "data" and o.get("inband"):
        from .inband import InbandSocket

        ib = o["inband"]
        return InbandSocket(ib["ne"], o.get("vpn") or "", ib["table"], o.get("src") or "", bool(o.get("ipv6")))
    ns = sshd.mgmt_netns() if o.get("plane") != "data" else (o.get("netns") or "")
    s = sshd.ns_socket(ns, fam, socket.SOCK_STREAM)
    try:
        if o.get("vpn"):
            # 业务面 VPN：绑到同名 VRF 设备（zebra/本程序按 VPN 实例名建）
            s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_BINDTODEVICE", 25), o["vpn"].encode())
        if o.get("src"):
            s.bind((o["src"], 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        for opt, val in (("TCP_KEEPIDLE", 30), ("TCP_KEEPINTVL", 10), ("TCP_KEEPCNT", 3)):
            if hasattr(socket, opt):
                s.setsockopt(socket.IPPROTO_TCP, getattr(socket, opt), val)
    except OSError:
        s.close()
        raise
    return s


def _abortable(term: Term, work, timeout: float, on_abort=None):
    """在线程里做 work()，期间用户按 Ctrl+K（或 Ctrl+C）放弃；超时抛 TimeoutError"""
    box: dict = {}

    def run():
        try:
            box["r"] = work()
        except BaseException as exc:  # noqa: BLE001
            box["e"] = exc

    th = threading.Thread(target=run, daemon=True)
    th.start()
    end = time.time() + timeout
    while th.is_alive():
        if time.time() >= end:
            if on_abort:
                on_abort()
            raise TimeoutError
        hit = term.poll_abort(0.2)
        if hit:
            if on_abort:
                on_abort()
            raise Aborted("user abort" if hit == "abort" else "terminal closed")
    if "e" in box:
        raise box["e"]
    return box.get("r")


def _reason(exc: BaseException) -> str:
    if isinstance(exc, TimeoutError) or isinstance(exc, socket.timeout):
        return "连接超时"
    if isinstance(exc, ConnectionRefusedError):
        return "对端拒绝连接（对端没有开 STelnet 服务或端口不对）"
    if isinstance(exc, OSError) and exc.errno in (99, 49):
        return "源地址不是本机地址"
    if isinstance(exc, OSError) and exc.errno in (101, 113):
        return "网络不可达"
    if isinstance(exc, OSError) and exc.errno == 19:
        return "VPN 实例在转发面还没有建好"
    return str(exc) or type(exc).__name__


def run(o: dict, term: Term, store, on_activity=None, transport_factory=None, on_resize_hook=None) -> str:
    """交互式完成一次 stelnet。返回一句结束提示（已经写到终端的不再返回）。"""
    host, port = o["host"], int(o.get("port") or 22)
    src_tag = o.get("source") or "cli"
    who = o.get("who") or "-"
    if paramiko is None and transport_factory is None:
        return "Error: python3-paramiko 未安装，STelnet 客户端不可用。"
    if o.get("ipv6"):
        shown = f"[{host}]" if port != 22 else host
    else:
        shown = host

    def ev(text: str, ok: bool) -> None:
        try:
            store.event(src_tag, f"SSH client {text}. (LocalUser={who}, ServerIp={host}, ServerPort={port}, "
                                 f"VpnInstance={o.get('vpn') or ('_public_' if o.get('plane') == 'data' else '_management_')}"
                                 f"{', UserName=' + user if user else ''})", ok)
        except Exception:  # noqa: BLE001
            pass

    user = ""
    try:
        user = term.readline("Please input the username:").strip()
    except Aborted:
        return "Info: 已取消。"
    if not user:
        return "Error: 用户名不能为空。"
    term.write(f"Trying {shown} ...\r\nPress CTRL+K to abort\r\n")
    sock = None
    transport = None
    try:
        try:
            sock = open_socket(o)
        except OSError as exc:
            ev(f"login failed, {_reason(exc)}", False)
            return f"Error: Failed to connect to the remote host.（{_reason(exc)}）"
        try:
            _abortable(term, lambda: (sock.settimeout(CONNECT_TIMEOUT), sock.connect((host, port)),
                                      sock.settimeout(None)), CONNECT_TIMEOUT + 1, on_abort=sock.close)
        except Aborted:
            return "Info: 已放弃连接。"
        except BaseException as exc:  # noqa: BLE001
            ev(f"login failed, {_reason(exc)}", False)
            return f"Error: Failed to connect to the remote host.（{_reason(exc)}）"
        term.write(f"Connected to {shown} ...\r\n")
        known = store.known(host)
        factory = transport_factory or (lambda s: paramiko.Transport(s))
        transport = factory(sock)
        try:
            opts = transport.get_security_options()
            want = (_HOSTKEY_ALGS["rsa"] if known and known["kind"] == "rsa" else
                    [known["key_type"]] if known else
                    ["ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521"] + _HOSTKEY_ALGS["rsa"])
            have = list(opts.key_types)
            pick = [k for k in want if k in have]
            if pick:
                opts.key_types = pick
        except Exception:  # noqa: BLE001
            pass
        try:
            transport.set_keepalive(30)
        except Exception:  # noqa: BLE001
            pass
        try:
            _abortable(term, lambda: transport.start_client(timeout=CONNECT_TIMEOUT), CONNECT_TIMEOUT + 1,
                       on_abort=transport.close)
        except Aborted:
            return "Info: 已放弃连接。"
        except BaseException as exc:  # noqa: BLE001
            ev(f"login failed, SSH negotiation failed: {exc}", False)
            return f"Error: SSH 协商失败（{_reason(exc)}）。对端可能不是 SSH 服务，或没有共同支持的算法。"
        # ---- 服务器公钥
        skey = transport.get_remote_server_key()
        ktype, kb64 = skey.get_name(), skey.get_base64()
        if known:
            if known["key_type"] != ktype or known["b64"] != kb64:
                ev("login failed, server public key mismatch", False)
                return (f"Error: The server's public key does not match the saved one（{host}，公钥名 {known['name']}）。"
                        f"对端可能重装过，也可能被冒充；确认无误后先 undo ssh client peer {host} assign "
                        f"{known['kind']}-key 并删除旧公钥，再重新连接。")
        else:
            if not store.first_time():
                ev("login failed, server not authenticated", False)
                return ("Error: Failed to verify the server's public key.（本设备没有这台服务器的公钥。"
                        "系统视图执行 ssh client first-time enable 后重连，首次连接时确认保存；"
                        f"或先配置它的公钥再 ssh client peer {host} assign rsa-key|ecc-key <公钥名>）")
            from . import sshkey

            term.write(f"Info: Server public key fingerprint is {sshkey.fingerprint(kb64)} ({ktype}).\r\n")
            try:
                if not term.yes("The server is not authenticated. Continue to access it? [Y/N]:"):
                    return "Info: 已取消连接。"
                if term.yes("Save the server's public key? [Y/N]:"):
                    term.write(f"The server's public key will be saved with the name {host}. Please wait...\r\n")
                    err = store.save(host, ktype, kb64)
                    if err:
                        term.write(f"Warning: 服务器公钥没有保存（{err}），本次仍继续连接。\r\n")
            except Aborted:
                return "Info: 已取消连接。"
        # ---- 认证（口令，对端只收 keyboard-interactive 时也能用）
        authed = False
        last_err = ""
        for _ in range(AUTH_TRIES):
            try:
                pw = term.readline("Enter password:", secret=True)
            except Aborted:
                return "Info: 已取消连接。"
            try:
                rest = transport.auth_password(user, pw)
                if transport.is_authenticated():
                    authed = True
                    break
                last_err = (f"对端还要求 {', '.join(rest or [])} 认证，本设备的 STelnet 客户端目前只支持口令认证")
                break
            except _BadAuthType as exc:
                allowed = list(getattr(exc, "allowed_types", []) or [])
                if "keyboard-interactive" in allowed:
                    try:
                        transport.auth_interactive(user, lambda title, instr, prompts: [pw for _ in prompts])
                        if transport.is_authenticated():
                            authed = True
                            break
                    except _AuthExc:
                        term.write("Error: Password authentication failed.\r\n")
                        continue
                last_err = f"对端不接受口令认证（只接受 {', '.join(allowed) or '-'}）"
                break
            except _AuthExc:
                term.write("Error: Password authentication failed.\r\n")
                last_err = "用户名或口令错误"
                continue
            except (_SSHExc, EOFError, OSError) as exc:
                last_err = f"对端断开了连接（{exc or '认证失败次数过多'}）"
                break
        if not authed:
            ev(f"login failed, {last_err or 'authentication failed'}", False)
            return f"Error: 登录 {host} 失败：{last_err or '认证失败'}。"
        # ---- 打开命令行
        try:
            chan = transport.open_session(timeout=10)
            w, h = term.size()
            chan.get_pty(term="vt100", width=w, height=h)
            chan.invoke_shell()
        except Exception as exc:  # noqa: BLE001
            ev(f"login failed, cannot open shell: {exc}", False)
            return f"Error: 对端拒绝打开命令行（{exc}）。对端的 ssh user 可能没有开通 stelnet 服务。"
        ev("login succeeded", True)
        t0 = time.time()
        if on_resize_hook is not None:
            on_resize_hook(lambda w_, h_: _safe(chan.resize_pty, w_, h_))
        why = relay(term, chan, on_activity)
        if on_resize_hook is not None:
            on_resize_hook(None)
        mins = int((time.time() - t0) // 60)
        ev(f"logout, {'session ended by the local user side' if why == 'local' else 'connection closed'}"
           f", duration {mins} minute(s)", True)
        if why == "local":
            raise Aborted("local session closed")
        return f"Info: The connection to {host} was closed."
    finally:
        for x in (transport, sock):
            if x is not None:
                _safe(x.close)


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:  # noqa: BLE001
        return None


def relay(term: Term, chan, on_activity=None) -> str:
    """双向转发，直到对端关闭（返回 'remote'）或本端会话断开（返回 'local'）"""
    last_touch = 0.0
    if term.buf:
        chan.sendall(term.buf)
        term.buf = b""
    cfd = chan.fileno()
    while True:
        if term.closed():
            return "local"
        try:
            r, _, _ = select.select([term.fileno(), cfd], [], [], 1.0)
        except (OSError, ValueError):
            return "local" if term.closed() else "remote"
        if cfd in r:
            try:
                data = chan.recv(32768)
            except (OSError, EOFError):
                data = b""
            if not data:
                return "remote"
            try:
                term.write(data)
            except OSError:
                return "local"
        if term.fileno() in r:
            data = term.read_some(0)
            if data == b"":
                return "local"
            if data:
                try:
                    chan.sendall(data)
                except (OSError, EOFError):
                    return "remote"
                now = time.time()
                if on_activity is not None and now - last_touch > 5:
                    last_touch = now
                    _safe(on_activity)
        if getattr(chan, "closed", False) and cfd not in r:
            return "remote"
