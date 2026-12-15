"""网元自带的 SSH 服务：STelnet（华为命令行）与 NETCONF（SSH 子系统 netconf）。

- 监听端口、开关都来自网元配置（stelnet server enable / ssh server port N /
  netconf + protocol inbound ssh port N / snetconf server enable），每 2 秒对账一次。
- 监听套接字建在管理网络命名空间里：宿主机方式为宿主机命名空间（NE_HOST_NETNS，
  缺省 whitebox-host），容器方式就是容器自己的命名空间。网元的数据口命名空间不对外。
- 认证走 AAA（aaa.py）：本地用户，或按域的认证方案用 RADIUS / HWTACACS 服务器；也支持公钥登录
  （ssh user X authentication-type rsa/ecc/password-rsa/password-ecc/all，sshkey.py）。
  STelnet 会话按用户级别限制命令，配了 authorization-cmd 时每条命令再问 HWTACACS 服务器。
- 主机密钥首次启动生成，存在 /var/lib/whitebox/<网元>/ssh_host_*_key。
"""

from __future__ import annotations

import ctypes
import json
import os
import socket
import sys
import subprocess
import threading
import time
from pathlib import Path

try:
    import paramiko
except ImportError:  # 离线包装 python3-paramiko；缺失时服务不启动，display 里说明
    paramiko = None

from . import aaa, alarms

CLONE_NEWNET = 0x40000000
_STATUS: dict = {}


LOGIN_TIMEOUT = 60  # 秒：连上后这么久没登录成功就断开
AUTH_RETRIES = 3  # 口令错这么多次断开


def status(root: Path) -> dict:
    try:
        return json.loads((root / "ssh-status.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_status(root: Path, data: dict) -> None:
    try:
        (root / "ssh-status.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def mgmt_netns() -> str:
    if os.environ.get("NE_IN_CONTAINER") == "1":
        return ""
    return os.environ.get("NE_MGMT_NETNS") or os.environ.get("NE_HOST_NETNS") or ""


def mgmt_socket(family: int, kind: int) -> socket.socket:
    """在管理命名空间里建一个客户端套接字（AAA 服务器、Syslog、STelnet 客户端缺省都走管理网）。"""
    return ns_socket(mgmt_netns(), family, kind)


def ns_socket(ns: str, family: int, kind: int) -> socket.socket:
    """在指定网络命名空间里建套接字（空串表示本进程所在的命名空间）。setns 只影响调用线程，
    放到临时线程里做；套接字建好后属于那个命名空间，回到哪个线程用都一样。"""
    if not ns:
        return socket.socket(family, kind)
    box: dict = {}

    def work():
        try:
            fd = os.open(f"/run/netns/{ns}", os.O_RDONLY)
            try:
                if ctypes.CDLL("libc.so.6", use_errno=True).setns(fd, CLONE_NEWNET) != 0:
                    raise OSError(ctypes.get_errno(), f"setns {ns} failed")
            finally:
                os.close(fd)
            box["s"] = socket.socket(family, kind)
        except Exception as exc:  # noqa: BLE001
            box["e"] = exc

    t = threading.Thread(target=work)
    t.start()
    t.join()
    if "e" in box:
        raise box["e"]
    return box["s"]


def _listen(port: int) -> socket.socket:
    """在管理命名空间里建双栈监听套接字（setns 只影响调用线程，所以放到临时线程里做）"""
    ns = mgmt_netns()
    box: dict = {}

    def work():
        try:
            if ns:
                fd = os.open(f"/run/netns/{ns}", os.O_RDONLY)
                try:
                    libc = ctypes.CDLL("libc.so.6", use_errno=True)
                    if libc.setns(fd, CLONE_NEWNET) != 0:
                        raise OSError(ctypes.get_errno(), f"setns {ns} failed")
                finally:
                    os.close(fd)
            try:
                s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
                s.bind(("::", port))
            except OSError as exc:
                # 管理命名空间关闭了 IPv6 时只听 IPv4
                if exc.errno not in (97, 99):  # EAFNOSUPPORT / EADDRNOTAVAIL
                    raise
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("0.0.0.0", port))
            s.listen(16)
            box["sock"] = s
        except Exception as exc:  # noqa: BLE001
            box["err"] = exc

    t = threading.Thread(target=work, name=f"listen-{port}")
    t.start()
    t.join()
    if "err" in box:
        raise box["err"]
    return box["sock"]


def _host_keys(root: Path) -> list:
    keys = []
    p = root / "ssh_host_rsa_key"
    if not p.exists():
        k = paramiko.RSAKey.generate(3072)
        k.write_private_key_file(str(p))
        os.chmod(p, 0o600)
    keys.append(paramiko.RSAKey(filename=str(p)))
    p = root / "ssh_host_ecdsa_key"
    try:
        if not p.exists():
            k = paramiko.ECDSAKey.generate()
            k.write_private_key_file(str(p))
            os.chmod(p, 0o600)
        keys.append(paramiko.ECDSAKey(filename=str(p)))
    except Exception:
        pass
    return keys


def _mgmt(root: Path) -> dict:
    try:
        state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return state.get("mgmt") or {}


def _read_line(io, prompt: str, secret: bool = False) -> str:
    """在 SSH 通道上读一行（口令不回显）。用于登录后修改初始口令。"""
    io.write(prompt)
    buf = ""
    while True:
        ch = io.getch()
        if ch in ("\r", "\n"):
            io.write("\r\n")
            return buf
        if ch == "\x03":
            io.write("\r\n")
            raise KeyboardInterrupt
        if ch == "\x04" and not buf:
            raise EOFError
        if ch in ("\x7f", "\x08"):
            if buf:
                buf = buf[:-1]
                if not secret:
                    io.write("\b \b")
            continue
        if ch.isprintable():
            buf += ch
            if not secret:
                io.write(ch)


def _desired(root: Path) -> dict[int, dict]:
    """从配置算出应当监听的端口及各端口提供的服务"""
    try:
        state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    m = state.get("mgmt") or {}
    out: dict[int, dict] = {}
    if m.get("stelnet"):
        port = int(m.get("ssh_port") or 22)
        out.setdefault(port, {"cli": False, "netconf": False})["cli"] = True
        if m.get("snetconf"):
            out[port]["netconf"] = True
    nc = m.get("netconf") or {}
    if nc.get("enabled") and nc.get("port"):
        port = int(nc["port"])
        out.setdefault(port, {"cli": False, "netconf": False})["netconf"] = True
    return out


class _Server(paramiko.ServerInterface if paramiko else object):
    def __init__(self, ctx: "Manager", services: dict, peer: str):
        self.ctx = ctx
        self.services = services
        self.peer = peer
        self.user = ""
        self.level = 0
        self.kind = ""
        self.event = threading.Event()
        self.exec_cmd = ""
        self.auth = None
        self.pw_ok = ""  # password-rsa/password-ecc：口令已通过、还要验公钥的用户名
        self.pk_user = ""  # 只用公钥登录的用户名
        self.fails = 0  # 口令认证失败次数（满 AUTH_RETRIES 次断开）
        self.pty_size = (80, 24)  # 客户端终端大小（STelnet 到下一台网元时照此申请）
        self.on_resize = None  # STelnet 进行中：客户端窗口变化转给下一台网元

    def get_banner(self):
        """header login information：SSH 认证前发给客户端（SSH_MSG_USERAUTH_BANNER），与华为一致"""
        text = ((_mgmt(self.ctx.root).get("header") or {}).get("login") or "")
        if not text:
            return (None, None)
        return (text.replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n", "")

    def get_allowed_auths(self, username):
        from . import sshkey

        return sshkey.allowed(sshkey.auth_type(self.ctx.root, username), self.pw_ok == username)

    def _ready(self, username) -> bool:
        from . import lifecycle

        if not lifecycle.is_ready(self.ctx.root):
            # 与真实设备一致：系统还没起来（配置没恢复完）不接受登录，免得登进去看到半份配置
            self.ctx.log(f"ssh login {username}@{self.peer} refused: system not ready")
            return False
        return True

    def _log_login(self, username, ok: bool, reason: str, how: str) -> None:
        self.ctx.log(f"ssh login {username}@{self.peer} ({how}) {'ok' if ok else 'fail: ' + reason}")
        try:
            from .oam import syslog

            syslog(self.ctx.root, "notification" if ok else "warning", "SSH",
                   f"SSH user login {'succeeded' if ok else 'failed'}. (UserName={username}, "
                   f"IpAddress={self.peer.rsplit(':', 1)[0]}, AuthType={how}{'' if ok else ', Reason=' + reason})")
        except Exception:
            pass

    def check_auth_publickey(self, username, key):
        """公钥登录：ssh user X authentication-type rsa/ecc/password-rsa/password-ecc/all + assign 的公钥。
        paramiko 会先不带签名问“这把公钥行不行”，再带签名验一次（签名由 paramiko 校验），所以这里不能有副作用：
        登录记录、日志在认证完成后（_conn 里）再写。password-rsa/password-ecc 要求先过口令再验公钥。"""
        from . import sshkey

        if not self._ready(username):
            return paramiko.AUTH_FAILED
        if aaa.locked_for(self.ctx.root, username):
            return paramiko.AUTH_FAILED
        if not sshkey.key_matches(self.ctx.root, username, key.get_name(), key.get_base64()):
            return paramiko.AUTH_FAILED
        mode = sshkey.auth_type(self.ctx.root, username)
        if mode.startswith("password-"):
            if self.pw_ok != username or self.auth is None:
                return paramiko.AUTH_FAILED
            self.user, self.level = username, self.auth.level
            return paramiko.AUTH_SUCCESSFUL
        ok, level, _reason = sshkey.key_login_level(self.ctx.root, username)
        if not ok:
            return paramiko.AUTH_FAILED
        self.user, self.level, self.pk_user = username, level, username
        return paramiko.AUTH_SUCCESSFUL

    def key_login_done(self) -> None:
        """认证完成后（公钥方式）补登录记录与日志"""
        if self.pk_user and self.auth is None:
            self.auth = aaa._login_ok(self.ctx.root, self.pk_user, self.level, self.peer.rsplit(":", 1)[0], "SSH")
            self._log_login(self.pk_user, True, "", "publickey")
        elif self.pw_ok and self.auth is not None:
            self._log_login(self.pw_ok, True, "", "password+publickey")

    def check_auth_password(self, username, password):
        from . import sshkey

        if not self._ready(username) or self.fails >= AUTH_RETRIES:
            # 已错满次数：连接马上会被断开，期间再送来的口令一律不验（不给多试、也不再计入账号锁定）
            return paramiko.AUTH_FAILED
        mode = sshkey.auth_type(self.ctx.root, username)
        if mode in ("rsa", "ecc"):
            self._log_login(username, False, f"ssh user 认证方式为 {mode}，只能用公钥登录", "password")
            return paramiko.AUTH_FAILED
        r = aaa.authenticate(self.ctx.root, username, password, "ssh",
                             peer=self.peer.rsplit(":", 1)[0], via="SSH")
        if r.ok and mode.startswith("password-"):
            # 口令通过，还要验公钥（与华为 password-rsa / password-ecc 一致，两样都要）
            self.ctx.log(f"ssh login {username}@{self.peer} password ok, waiting for public key")
            self.pw_ok, self.auth, self.level = username, r, r.level
            return paramiko.AUTH_PARTIALLY_SUCCESSFUL
        self._log_login(username, r.ok, r.reason, "password")
        if not r.ok:
            self.fails += 1
        if r.ok:
            self.user = username
            self.level = r.level
            self.auth = r
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def _ssh_user_allows(self, svc: str) -> bool:
        try:
            state = json.loads((self.ctx.root / "state.json").read_text(encoding="utf-8"))
        except Exception:
            return False
        su = ((state.get("aaa") or {}).get("ssh_users") or {}).get(self.user)
        return not su or su.get("service") in (svc, "all")

    def check_channel_pty_request(self, channel, term, width, height, *a):
        self._set_size(width, height)
        return True

    def check_channel_window_change_request(self, channel, width, height, *a):
        self._set_size(width, height)
        cb = self.on_resize
        if cb is not None:
            try:
                cb(*self.pty_size)
            except Exception:  # noqa: BLE001
                pass
        return True

    def _set_size(self, width, height) -> None:
        try:
            w, h = int(width), int(height)
        except (TypeError, ValueError):
            return
        if 0 < w <= 1000 and 0 < h <= 1000:
            self.pty_size = (w, h)

    def check_channel_shell_request(self, channel):
        if not self.services.get("cli") or not self._ssh_user_allows("stelnet"):
            return False
        self.kind = "cli"
        self.event.set()
        return True

    def check_channel_exec_request(self, channel, command):
        if not self.services.get("cli") or not self._ssh_user_allows("stelnet"):
            return False
        self.kind = "exec"
        self.exec_cmd = command.decode("utf-8", "replace") if isinstance(command, bytes) else command
        self.event.set()
        return True

    def check_channel_subsystem_request(self, channel, name):
        if name != "netconf" or not self.services.get("netconf") or not self._ssh_user_allows("snetconf"):
            return False
        self.kind = "netconf"
        self.event.set()
        return True


class Manager:
    def __init__(self, name: str, root: Path):
        self.name = name
        self.root = root
        self.listeners: dict[int, dict] = {}
        self.status = {"error": "", "listen": {}, "sessions": []}
        self.sessions: dict[int, dict] = {}
        self.next_sid = 1
        self.lock = threading.Lock()
        self.inband: dict[str, dict] = {}   # VRF（公网为空串）→ {"args", "proc", "vpp_pid", "since"}
        self.unix = None

    def log(self, text: str) -> None:
        try:
            with (self.root / "ssh.log").open("a", encoding="utf-8") as fh:
                fh.write(time.strftime("%F %T ") + text + "\n")
        except Exception:
            pass

    def _dump(self) -> None:
        with self.lock:
            self.status["sessions"] = list(self.sessions.values())
            self.status["netns"] = mgmt_netns() or "(本命名空间)"
            _write_status(self.root, self.status)

    def run(self) -> None:
        if paramiko is None:
            self.status["error"] = "python3-paramiko 未安装，SSH/NETCONF 服务不可用"
            self._dump()
            return
        try:
            self.keys = _host_keys(self.root)
        except Exception as exc:  # noqa: BLE001
            self.status["error"] = f"主机密钥生成失败: {exc}"
            self._dump()
            return
        events = alarms.subscribe(64)
        root = str(self.root)
        while True:
            try:
                self.reconcile()
            except Exception as exc:  # noqa: BLE001
                self.status["error"] = str(exc)
                self._dump()
            # 配置保存后立即对账（开 SSH、改端口即时生效）；没有事件时每 2 秒兜底对账一次
            alarms.wait_saved(events, root, 2)

    def reconcile(self) -> None:
        want = _desired(self.root)
        try:
            self._reconcile_inband(want)
        except Exception as exc:  # noqa: BLE001
            self.status.setdefault("inband", {})["error"] = str(exc)
        for port in list(self.listeners):
            if port not in want:
                self.listeners[port]["sock"].close()
                self.listeners.pop(port)
                self.status["listen"].pop(str(port), None)
                self.log(f"stop listening {port}")
        for port, svc in want.items():
            if port in self.listeners:
                self.listeners[port]["svc"].update(svc)
                self.status["listen"][str(port)] = {**svc, "state": "listening"}
                continue
            try:
                s = _listen(port)
            except OSError as exc:
                self.status["listen"][str(port)] = {**svc, "state": f"failed: {exc.strerror or exc}"}
                continue
            entry = {"sock": s, "svc": dict(svc)}
            self.listeners[port] = entry
            self.status["listen"][str(port)] = {**svc, "state": "listening"}
            threading.Thread(target=self._accept, args=(port, entry), name=f"ssh-{port}", daemon=True).start()
            self.log(f"listening {port} {svc}")
        self._dump()

    # ------------------------------------------------------------------ 带内（业务口）登录
    def _inband_want(self, want: dict[int, dict]) -> dict[str, list[str]]:
        """VRF → 监听列表（地址:端口）。按 ssh server-source 配置算"""
        try:
            state = json.loads((self.root / "state.json").read_text(encoding="utf-8"))
        except Exception:
            return {}
        if (state.get("mgmt") or {}) .get("server_source") is None:
            return {}
        srcs = state["mgmt"]["server_source"] or {}
        ports = sorted(want)
        out: dict[str, list[str]] = {}
        if srcs.get("all"):
            out[""] = [f"0.0.0.0:{p}" for p in ports] + [f"[::]:{p}" for p in ports]
        for ifn in srcs.get("ifs") or []:
            st = (state.get("ifs") or {}).get(ifn) or {}
            vrf = st.get("vrf") or ""
            if vrf == "" and srcs.get("all"):
                continue
            for key in ("ipv4", "ipv6"):
                a = (st.get(key) or "").split("/")[0]
                if not a:
                    continue
                for p in ports:
                    spec = f"[{a}]:{p}" if ":" in a else f"{a}:{p}"
                    if spec not in out.setdefault(vrf, []):
                        out[vrf].append(spec)
        self._vrf_tables = {k: (v or {}).get("table") for k, v in (state.get("vrfs") or {}).items()}
        return {k: v for k, v in out.items() if v}

    def _vpp_pid(self) -> int:
        try:
            return int(json.loads((self.root / "runtime.json").read_text(encoding="utf-8")).get("vpp_pid") or 0)
        except Exception:
            return 0

    def _reconcile_inband(self, want: dict[int, dict]) -> None:
        from . import inband

        targets = self._inband_want(want)
        st = self.status.setdefault("inband", {})
        st.pop("error", None)
        if targets and self.unix is None:
            path = inband.unix_path(self.root)
            try:
                path.unlink()
            except OSError:
                pass
            u = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            u.bind(str(path))
            os.chmod(path, 0o600)
            u.listen(16)
            self.unix = u
            threading.Thread(target=self._accept_unix, args=(u,), name="ssh-inband", daemon=True).start()
        vpp_pid = self._vpp_pid()
        for vrf in list(self.inband):
            cur = self.inband[vrf]
            if vrf not in targets or cur["args"] != targets[vrf] or cur["vpp_pid"] != vpp_pid \
                    or cur["proc"].poll() is not None:
                if cur["proc"].poll() is None:
                    cur["proc"].terminate()
                    try:
                        cur["proc"].wait(3)
                    except Exception:  # noqa: BLE001
                        cur["proc"].kill()
                elif vrf in targets and cur["args"] == targets[vrf] and cur["vpp_pid"] == vpp_pid \
                        and time.time() - cur["since"] < 5:
                    continue  # 刚退出：等几秒再拉，避免转发面没就绪时疯狂重启
                self.inband.pop(vrf)
                st.pop(vrf or "_public_", None)
        for vrf, specs in targets.items():
            if vrf in self.inband:
                continue
            if not vpp_pid:
                continue
            if vrf:
                note = inband.ensure_ns(self.name, vrf, int(self._vrf_tables.get(vrf) or 0))
                if note and "error" in note.lower():
                    st[vrf] = {"listen": specs, "state": f"failed: {note.strip()[:80]}"}
                    continue
            args = [sys.executable, "-m", "ge_ne.inband", "serve", "--unix", str(inband.unix_path(self.root)),
                    "--vrf", vrf] + [x for spec in specs for x in ("--listen", spec)]
            logf = open(self.root / f"inband-{inband.nsid_of(vrf)}.log", "ab")
            proc = subprocess.Popen(inband.cmd_prefix(self.name) + args, env=inband.spawn_env(self.name, vrf),
                                    stdout=logf, stderr=subprocess.STDOUT, close_fds=True)
            logf.close()
            self.inband[vrf] = {"args": specs, "proc": proc, "vpp_pid": vpp_pid, "since": time.time()}
            st[vrf or "_public_"] = {"listen": specs, "state": "running", "pid": proc.pid}
            self.log(f"in-band listener {vrf or '_public_'} {specs} pid {proc.pid}")
        if not targets and self.unix is not None:
            try:
                self.unix.close()
            except OSError:
                pass
            self.unix = None

    def _accept_unix(self, u: socket.socket) -> None:
        while True:
            try:
                conn, _ = u.accept()
            except OSError:
                return
            threading.Thread(target=self._inband_conn, args=(conn,), daemon=True).start()

    def _inband_conn(self, conn: socket.socket) -> None:
        line = b""
        conn.settimeout(5)
        try:
            while not line.endswith(b"\n") and len(line) < 256:
                ch = conn.recv(1)
                if not ch:
                    conn.close()
                    return
                line += ch
        except OSError:
            conn.close()
            return
        conn.settimeout(None)
        w = line.decode(errors="replace").split()
        if len(w) < 5 or w[0] != "PEER":
            conn.close()
            return
        ip, pport, lport, vrf = w[1].removeprefix("::ffff:"), w[2], int(w[3]), w[4]
        entry = self.listeners.get(lport)
        svc = entry["svc"] if entry else (_desired(self.root).get(lport) or {"cli": False, "netconf": False})
        peer = f"{ip}:{pport}"
        if vrf != "-":
            self.log(f"in-band connection from {peer} in vpn-instance {vrf}")
        self._conn(conn, peer, lport, svc)

    def _accept(self, port: int, entry: dict) -> None:
        s = entry["sock"]
        while True:
            try:
                conn, addr = s.accept()
            except OSError:
                return
            peer = f"{addr[0].removeprefix('::ffff:')}:{addr[1]}"
            threading.Thread(target=self._conn, args=(conn, peer, port, entry["svc"]), daemon=True).start()

    def _conn(self, conn: socket.socket, peer: str, port: int, svc: dict) -> None:
        t = paramiko.Transport(conn)
        try:
            t.local_version = "SSH-2.0-WhiteBoxNE"
            for k in self.keys:
                t.add_server_key(k)
            srv = _Server(self, svc, peer)
            t.start_server(server=srv)
            # 与 display ssh server status 一致：60 秒内没登录上、或口令错满 3 次就断开（以前只等 30 秒、不限次数）
            chan = None
            end = time.time() + LOGIN_TIMEOUT
            while chan is None and time.time() < end and t.is_active():
                if srv.fails >= AUTH_RETRIES:
                    self.log(f"session {peer} closed: {srv.fails} failed password attempts")
                    return
                chan = t.accept(0.3)
            if chan is None:
                return
            srv.key_login_done()
            if not srv.event.wait(15):
                chan.close()
                return
            with self.lock:
                if srv.kind in ("cli", "exec"):
                    vty_max = int(_mgmt(self.root).get("max_vty") or 5)
                    vty_now = len([x for x in self.sessions.values() if x["type"] in ("cli", "exec")])
                    if vty_now >= vty_max:
                        busy = True
                    else:
                        busy = False
                else:
                    busy = False
                if not busy:
                    sid = self.next_sid
                    self.next_sid += 1
                    self.sessions[sid] = {"id": sid, "type": srv.kind, "user": srv.user, "peer": peer,
                                          "port": port, "since": time.strftime("%F %T"), "level": srv.level,
                                          "active": time.time()}
            if busy:
                # 与华为 user-interface maximum-vty 一致：VTY 满了拒绝新登录
                self.log(f"session {peer} refused: VTY full ({vty_max})")
                try:
                    chan.sendall(f"Error: The number of VTY users has reached the maximum ({vty_max}). "
                                 "Try again later.\r\n".encode())
                    if srv.kind == "exec":
                        chan.send_exit_status(1)
                    chan.close()
                except Exception:  # noqa: BLE001
                    pass
                return
            srv.sid = sid
            self._dump()
            from . import remoteauth

            acct = remoteauth.acct_start(self.root, self._auth_ctx(srv, peer))
            hkey = None
            hb = _hub_of(self.name)
            if hb is not None and srv.kind in ("cli", "exec"):
                # 统一会话表：display users / free user-interface vty / 配置锁都按它（NETCONF 会话由 netconf 自己登记）
                hkey = hb.open_session("vty", sid, srv.user, peer.rsplit(":", 1)[0], srv.level,
                                       kill=lambda: _drop(chan, t))
            try:
                if srv.kind == "netconf":
                    from .netconf import Session

                    idle = self._netconf_idle()
                    Session(chan, self.name, self.root, srv.user, peer, srv.level, idle).run()
                elif srv.kind == "exec":
                    self._exec(chan, srv)
                else:
                    self._cli(chan, srv, sid)
            finally:
                remoteauth.acct_stop(self.root, acct)
                if hkey is not None:
                    hb.close_session(hkey)
                with self.lock:
                    self.sessions.pop(sid, None)
                self._dump()
        except Exception as exc:  # noqa: BLE001
            self.log(f"session {peer} error: {exc}")
        finally:
            try:
                t.close()
            except Exception:
                pass

    def _netconf_idle(self) -> int:
        try:
            st = json.loads((self.root / "state.json").read_text(encoding="utf-8"))
            return int(((st.get("mgmt") or {}).get("netconf") or {}).get("idle_timeout") or 0)
        except Exception:
            return 0

    def _vty_idle(self) -> int:
        try:
            st = json.loads((self.root / "state.json").read_text(encoding="utf-8"))
            # 没配过 idle-timeout 时按缺省 10 分钟（以前读不到就当 0，永不超时）；显式配 0 才是不超时
            return int(((st.get("mgmt") or {}).get("vty") or {}).get("idle_timeout", 600) or 0)
        except Exception:
            return 600

    @staticmethod
    def _auth_ctx(srv: "_Server", peer: str) -> dict | None:
        if srv.auth is None:
            return None
        return {"user": srv.user, "domain": getattr(srv.auth, "domain", "") or "default_admin",
                "peer": peer.rsplit(":", 1)[0], "level": srv.level, "method": getattr(srv.auth, "method", "local")}

    def _shell(self, srv: _Server):
        from .cli import attach

        sh = attach(self.name)
        sh.user = srv.user
        sh.level = srv.level
        sh.auth = self._auth_ctx(srv, srv.peer)
        sh.source = f"ssh:{srv.user}@{srv.peer.rsplit(':', 1)[0]}"
        return sh

    def _exec(self, chan, srv: _Server) -> None:
        sh = self._shell(srv)
        sh.session = ("vty", getattr(srv, "sid", 0))
        out = []
        rc = 0
        for line in [x.strip() for x in srv.exec_cmd.replace(";", "\n").splitlines() if x.strip()]:
            res = sh.execute(line, source=sh.source)
            if res == "__EXIT__":
                break
            if res:
                out.append(res)
                from .node import is_error

                if is_error(res):
                    rc = 1
        chan.sendall(("\n".join(out) + "\n").replace("\n", "\r\n").encode())
        chan.send_exit_status(rc)
        chan.close()

    def _touch(self, sid: int) -> None:
        with self.lock:
            if sid in self.sessions:
                self.sessions[sid]["active"] = time.time()
        hb = _hub_of(self.name)
        if hb is not None:
            hb.touch(f"vty:{sid}")
        self._dump()

    def _cli(self, chan, srv: _Server, sid: int = 0) -> None:
        from .cli import VrpLineEditor, _change_initial_password

        sh = self._shell(srv)
        sh.interactive = True  # save / reboot 等危险命令要 Y/N 确认
        sh.session = ("vty", sid)
        idle = self._vty_idle()
        chan.settimeout(idle if idle else None)
        io = _ChanIO(chan)
        m = _mgmt(self.root)
        io.write(f"\r\nInfo: The max number of VTY users is {int(m.get('max_vty') or 5)}, the number of current "
                 f"VTY users online is {len([x for x in self.sessions.values() if x['type'] in ('cli', 'exec')])}.\r\n")
        from .oam import local_now

        io.write(f"      The current login time is {local_now(getattr(sh.node, 'oam', None)).strftime('%Y-%m-%d %H:%M:%S')}.\r\n")
        if srv.auth is not None:
            for ln in aaa.login_banner(srv.auth):
                io.write(ln + "\r\n")
            if srv.auth.must_change:
                ok = _change_initial_password(
                    sh, lambda q: _read_line(io, q), lambda q: _read_line(io, q, secret=True),
                    lambda t: io.write(t.replace("\n", "\r\n") + "\r\n"))
                if not ok:
                    chan.close()
                    return
        shdr = (m.get("header") or {}).get("shell")
        if shdr:
            io.write(shdr.replace("\n", "\r\n") + "\r\n")
        editor = VrpLineEditor(sh, io)
        try:
            while True:
                prompt = sh.prompt()
                line = editor.read(prompt)
                self._touch(sid)
                res = sh.execute(line.strip(), source=sh.source)
                if res == "__EXIT__":
                    break
                if res.startswith("__STELNET__"):
                    res = self._stelnet(sh, io, srv, sid, res)
                if res:
                    from .cli import align_caret

                    res = align_caret(prompt, line, res)
                    io.write(res.replace("\n", "\r\n") + "\r\n")
        except socket.timeout:
            try:
                io.write("\r\nInfo: 空闲超时，已断开（user-interface vty 0 4 / idle-timeout 可调整）。\r\n")
            except Exception:  # noqa: BLE001
                pass
        except (EOFError, KeyboardInterrupt, OSError):
            pass
        finally:
            try:
                chan.close()
            except Exception:
                pass


    def _stelnet(self, sh, io, srv: "_Server", sid: int, res: str) -> str:
        """在本 VTY 会话里 STelnet 到下一台网元：在总线锁之外转发，对端 quit 后回到本网元。
        本会话被 free user-interface 或断开时，出方向连接一起关掉。"""
        from . import sshclient

        req = sshclient.request_of(res)
        if req is None:
            return "Error: 内部错误（STelnet 请求格式不对）"
        term = sshclient.chan_term(io, srv)
        try:
            out = sshclient.run(req, term, sshclient.store_for(sh), on_activity=lambda: self._touch(sid),
                                on_resize_hook=lambda cb: setattr(srv, "on_resize", cb))
        except sshclient.Aborted:
            raise EOFError from None
        finally:
            srv.on_resize = None
            io.pending = term.buf + io.pending
        self._touch(sid)
        return out


class _ChanIO:
    """VrpLineEditor 的输入输出：SSH 通道"""

    def __init__(self, chan):
        self.chan = chan
        self.pending = b""

    def getch(self) -> str:
        while True:
            if self.pending:
                # 按 UTF-8 取一个完整字符
                for n in (1, 2, 3, 4):
                    try:
                        ch = self.pending[:n].decode("utf-8")
                        self.pending = self.pending[n:]
                        return ch
                    except UnicodeDecodeError:
                        continue
                if len(self.pending) >= 4:
                    self.pending = self.pending[1:]
                    continue
            data = self.chan.recv(1024)
            if not data:
                raise EOFError
            self.pending += data

    def write(self, text: str) -> None:
        self.chan.sendall(text.encode("utf-8"))


_MANAGERS: dict[str, Manager] = {}


def start(name: str, root: Path) -> Manager:
    m = Manager(name, root)
    _MANAGERS[name] = m
    threading.Thread(target=m.run, name="sshd", daemon=True).start()
    return m


def _hub_of(name: str):
    from . import hub

    return hub.get(name)


def _drop(chan, transport) -> None:
    """free user-interface vty：告诉对方后断开"""
    try:
        chan.sendall(b"\r\nInfo: This session has been freed by the administrator (free user-interface).\r\n")
    except Exception:  # noqa: BLE001
        pass
    for x in (chan, transport):
        try:
            x.close()
        except Exception:  # noqa: BLE001
            pass
