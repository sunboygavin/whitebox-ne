"""网元管理总线：主程序是唯一持有和修改配置的进程，所有管理入口都是它的会话前端。

以前每个入口（necli、SSH、NETCONF、Web、SNMP、IPsec 巡检）各自从 state.json 读一份配置、改完整份写回，
两个人同时配置时后保存的会把先保存的冲掉，而 FRR/VPP 上已经生效的命令在配置库里却没有了。
真实路由器只有一份运行配置，由系统统一管理，各登录方式只是会话。这里照此实现：

- 主程序回放完启动配置后 register(name, node)：这个 Node 就是本网元唯一的运行配置。
- 主程序内的入口（SSH、NETCONF、Web、SNMP、IPsec 巡检）经 attach() 拿到 HubShell：每个会话有自己的视图，
  共享同一个 Node；命令在总线锁里串行执行。
- 主程序外的 necli（相当于 Console 口）经本机管理通道（网元目录下的 mgmt.sock，仅 root 可连）把命令交给
  主程序执行，拿回回显与提示符。本地只保留一份只读快照，用于登录认证前读取 Console 认证方式和提示信息。
- 统一会话表：Console、SSH 命令行（VTY）、NETCONF 会话都登记在这里，display users 看到的就是它；
  free user-interface 按它强制下线，configuration exclusive 的配置锁也挂在会话上（会话结束锁自动释放）。
"""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import signal
import socket
import threading
import time
from pathlib import Path

from .cli import Shell

SOCK_NAME = "mgmt.sock"
PROTO = 1


class Hub:
    def __init__(self, name: str, node):
        self.name = name
        self.node = node
        self.lock = threading.RLock()  # 配置串行化：一条命令（或一个 NETCONF 事务）执行完才轮到下一个
        self.server: socket.socket | None = None
        # 统一会话表：key 为 "con:<pid>" / "vty:<会话号>" / "netconf:<会话号>"
        self.sessions: dict[str, dict] = {}
        self.sess_lock = threading.Lock()
        self.cfg_owner: str | None = None  # configuration exclusive 锁的持有会话
        self.cfg_since = ""

    def shell(self) -> "HubShell":
        return HubShell(self)

    # ---- 会话表
    def open_session(self, kind: str, ident, user: str, peer: str = "", level: int = 15, kill=None,
                     auth: str = "pass") -> str:
        """登记一个会话，分配用户界面号（VTY 0、VTY 1 ... 取最小的空闲号，与真实设备一致）"""
        key = f"{kind}:{ident}"
        with self.sess_lock:
            used = {r["ui"] for k, r in self.sessions.items() if r["kind"] == kind and k != key}
            idx = next(i for i in itertools.count() if i not in used)
            self.sessions[key] = {"key": key, "kind": kind, "ident": ident, "ui": idx, "user": user, "peer": peer,
                                  "level": level, "since": time.strftime("%F %T"), "active": time.time(),
                                  "kill": kill, "auth": auth}
        return key

    def touch(self, key: str, user: str | None = None) -> None:
        with self.sess_lock:
            r = self.sessions.get(key)
            if r is not None:
                r["active"] = time.time()
                if user:
                    r["user"] = user

    def close_session(self, key: str) -> None:
        with self.sess_lock:
            r = self.sessions.pop(key, None)
            released = self.cfg_owner == key
            if released:
                self.cfg_owner, self.cfg_since = None, ""
        if r is not None and released:
            self.node.audit("system", f"configuration exclusive released ({ui_name(r)} {r['user']} 会话结束)", "")

    def list_sessions(self) -> list[dict]:
        with self.sess_lock:
            rows = [dict(r) for r in self.sessions.values()]
        order = {"con": 0, "vty": 1, "netconf": 2}
        return sorted(rows, key=lambda r: (order.get(r["kind"], 9), r["ui"]))

    def find_ui(self, kind: str, idx: int) -> dict | None:
        with self.sess_lock:
            for r in self.sessions.values():
                if r["kind"] == kind and r["ui"] == idx:
                    return dict(r)
        return None

    def free(self, key: str) -> bool:
        """强制结束一个会话（free user-interface / NETCONF kill-session）"""
        with self.sess_lock:
            r = self.sessions.get(key)
        if r is None:
            return False
        kill = r.get("kill")
        if kill is not None:
            try:
                kill()
            except Exception:  # noqa: BLE001
                pass
        self.close_session(key)
        return True

    # ---- 配置锁（configuration exclusive）
    def cfg_holder(self) -> dict | None:
        with self.sess_lock:
            if self.cfg_owner and self.cfg_owner not in self.sessions:
                self.cfg_owner, self.cfg_since = None, ""  # 持有者已不在（异常断开）：锁随之释放
            if not self.cfg_owner:
                return None
            return {**self.sessions[self.cfg_owner], "locked_since": self.cfg_since}

    def lock_cfg(self, key: str | None) -> str:
        with self.sess_lock:
            if not key or key not in self.sessions:
                return "Error: 当前会话不能锁定配置（只有 Console、SSH 命令行和 NETCONF 会话可以锁定）。"
        holder = self.cfg_holder()
        if holder and holder["key"] != key:
            return "Error: " + locked_text(holder)
        with self.sess_lock:
            if self.cfg_owner != key:
                self.cfg_owner, self.cfg_since = key, time.strftime("%F %T")
        return ""

    def unlock_cfg(self, key: str | None) -> str:
        holder = self.cfg_holder()
        if not holder:
            return ""
        if holder["key"] != key:
            return "Error: " + locked_text(holder) + "只有锁定者可以解锁；需要时先 free user-interface 把对方下线。"
        with self.sess_lock:
            self.cfg_owner, self.cfg_since = None, ""
        return ""


class HubShell(Shell):
    """主程序里的一个会话：自己的视图与上下文，共享本网元唯一的运行配置"""

    def __init__(self, hub: Hub):
        super().__init__(hub.node)
        self.hub = hub

    def execute(self, line: str, source: str = "cli") -> str:
        with self.hub.lock:
            return super().execute(line, source)

    def locked(self):
        return self.hub.lock

    def session_key(self) -> str | None:
        return session_key(self.session)

    def _cfg_guard(self, line: str, source: str) -> str:
        """别的会话执行了 configuration exclusive：本会话不能改配置（查看、ping、退出不受影响）"""
        if source in ("startup", "internal", "diag") or not line or line.endswith("?"):
            return ""
        holder = self.hub.cfg_holder()
        if holder is None or holder["key"] == self.session_key():
            return ""
        if not changes_config(self.view, line, self.gview()):
            return ""
        return "Error: " + locked_text(holder)


def session_key(session) -> str | None:
    if not session:
        return None
    return f"{session[0]}:{session[1]}"


def ui_name(r: dict) -> str:
    return {"con": "CON", "vty": "VTY", "netconf": "NETCONF"}.get(r["kind"], r["kind"].upper()) + f" {r['ui']}"


def locked_text(holder: dict) -> str:
    peer = holder.get("peer") or "本机"
    return (f"The configuration has been locked by other user.（{holder['user']} 在 {ui_name(holder)}（{peer}）"
            f"于 {holder.get('locked_since', '')} 执行了 configuration exclusive；"
            "display configuration-occupied user 查看）")


_READ_ONLY_HEADS = ("display", "quit", "return", "ping", "tracert", "screen-length", "compare", "free",
                    "configuration", "reboot", "diagnose")


def changes_config(view: str, line: str, gview=None) -> bool:
    """这条命令会不会改配置（被别人锁定时据此拦截）"""
    from . import cmdtree

    try:
        full, err = cmdtree.expand(view, line, gview)
    except Exception:  # noqa: BLE001
        return view != "user"
    if err:
        full = line
    w = full.split()
    if not w:
        return False
    if view == "user":
        return w[0] in ("system-view", "save") or w[:2] == ["reset", "saved-configuration"] or w[0] == "startup"
    if w[:2] == ["undo", "configuration"]:
        return False
    return w[0] not in _READ_ONLY_HEADS


_HUBS: dict[str, Hub] = {}


def register(name: str, node) -> Hub:
    h = Hub(name, node)
    _HUBS[name] = h
    return h


def get(name: str) -> Hub | None:
    return _HUBS.get(name)


def unregister(name: str) -> None:
    h = _HUBS.pop(name, None)
    if h is not None and h.server is not None:
        try:
            h.server.close()
        except OSError:
            pass


def locked(name: str):
    """主程序内的后台任务（IPsec 巡检等）改配置前取总线锁；不在主程序里时什么也不做"""
    h = _HUBS.get(name)
    return h.lock if h is not None else contextlib.nullcontext()


def sock_path(root: Path) -> Path:
    return Path(root) / SOCK_NAME


# ---------------------------------------------------------------- 服务端（主程序）


def serve(hub: Hub) -> None:
    """在网元目录下建管理通道，每个连接一个会话线程。只允许 root 连接（文件权限 0600）。"""
    path = sock_path(hub.node.root)
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o177)
    try:
        s.bind(str(path))
    finally:
        os.umask(old)
    os.chmod(path, 0o600)
    s.listen(16)
    hub.server = s
    threading.Thread(target=_accept, args=(hub, s), name="mgmt-bus", daemon=True).start()


def _accept(hub: Hub, s: socket.socket) -> None:
    while True:
        try:
            conn, _ = s.accept()
        except OSError:
            return
        threading.Thread(target=_session, args=(hub, conn), name="mgmt-bus-session", daemon=True).start()


def _peer(conn: socket.socket) -> tuple[bool, int]:
    """(是否 root, 对端进程号)。进程号取自内核（SO_PEERCRED），不信请求里自报的。"""
    try:
        import struct

        creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        pid, uid, _gid = struct.unpack("3i", creds)
        return uid == 0 or uid == os.getuid(), pid
    except (OSError, AttributeError):
        return True, 0  # 拿不到对端身份时靠文件权限把关


def _unique_ident(hub: Hub, kind: str, ident) -> str:
    with hub.sess_lock:
        if f"{kind}:{ident}" not in hub.sessions:
            return str(ident)
        n = 2
        while f"{kind}:{ident}.{n}" in hub.sessions:
            n += 1
        return f"{ident}.{n}"


def _kill_console(conn: socket.socket, pid: int) -> None:
    """free user-interface console：断开管理通道，并让 necli 立即退出（它可能正停在等输入）"""
    if pid > 0 and pid != os.getpid():
        try:
            os.kill(pid, signal.SIGTERM)  # 先发信号：necli 打出“已被结束”再退出
        except OSError:
            pass
    try:
        conn.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _session(hub: Hub, conn: socket.socket) -> None:
    sh = hub.shell()
    f = conn.makefile("rwb")
    root_ok, pid = _peer(conn)
    key = None
    try:
        if not root_ok:
            _send(f, {"ok": False, "error": "只有 root 可以使用网元管理通道"})
            return
        for raw in f:
            try:
                req = json.loads(raw)
            except ValueError:
                _send(f, {"ok": False, "error": "bad request"})
                continue
            con = bool(req.get("session")) and req["session"][0] == "con"
            try:
                if con and key is None:
                    # 会话号用内核给的对端进程号，不信请求里自报的
                    ident = _unique_ident(hub, "con", pid or req["session"][1])
                    auth = ((hub.node.mgmt or {}).get("console") or {}).get("auth", "none")
                    key = hub.open_session("con", ident, req.get("user") or "console", "",
                                           int(req.get("level", 15)),
                                           kill=lambda: _kill_console(conn, pid), auth=auth)
                if con:
                    req["session"] = key.split(":", 1)
                if key is not None and req.get("op") in ("exec", "run"):
                    hub.touch(key, req.get("user"))
                resp = handle(sh, req)
            except Exception as exc:  # noqa: BLE001
                ref = sh._log_internal(f"<bus {req.get('op')}>", exc)
                resp = {"ok": False, "error": f"内部错误（{type(exc).__name__}），详情已记录（{ref}）"}
            _send(f, resp)
            if resp.get("bye"):
                return
    except (OSError, ValueError):
        pass
    finally:
        if key is not None:
            hub.close_session(key)
        try:
            f.close()
            conn.close()
        except OSError:
            pass


def _send(f, obj: dict) -> None:
    f.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
    f.flush()


def _apply_ident(sh: Shell, req: dict) -> None:
    for key in ("user", "level", "source", "interactive", "auth"):
        if key in req:
            setattr(sh, key, req[key])
    if "session" in req:
        sh.session = tuple(req["session"]) if req["session"] else None


def handle(sh: Shell, req: dict) -> dict:
    """处理一个总线请求（单独拆出来便于测试）"""
    op = req.get("op")
    _apply_ident(sh, req)
    if op == "hello":
        from . import __version__

        return {"ok": True, "proto": PROTO, "name": sh.node.root.name, "version": __version__}
    if op == "exec":
        out = sh.execute(req.get("line", ""), source=req.get("source") or sh.source)
        return {"ok": True, "out": out, "prompt": sh.prompt()}
    if op == "run":
        out = sh.run_lines(list(req.get("lines") or []), source=req.get("source") or sh.source)
        return {"ok": True, "out": out, "prompt": sh.prompt()}
    if op == "prompt":
        return {"ok": True, "prompt": sh.prompt()}
    if op == "help":
        return {"ok": True, "text": sh.help(req.get("line", ""))}
    if op == "complete":
        return {"ok": True, "cands": sh.complete(req.get("line", ""))}
    if op == "passwd":
        from .mgmtcli import change_own_password

        with sh.locked():
            return {"ok": True, "err": change_own_password(sh, req["user"], req["new"])}
    if op == "sshc":
        from . import sshclient

        return sshclient.bus_handle(sh, req)
    if op == "bye":
        return {"ok": True, "bye": True}
    return {"ok": False, "error": f"unknown op {op}"}


# ---------------------------------------------------------------- 客户端（necli）


class BusError(ConnectionError):
    pass


class RemoteShell:
    """necli 一侧的会话：命令交给主程序执行。接口与 Shell 相同的部分：execute / run_lines / prompt / help /
    complete；node 是只读快照（登录前读 Console 认证方式、提示信息与用户表用），不在本地改配置。"""

    remote = True

    def __init__(self, root: Path, conn: socket.socket):
        self.root = Path(root)
        self._conn = conn
        self._f = conn.makefile("rwb")
        self.user = "console"
        self.level = 15
        self.source = "cli"
        self.interactive = False
        self.session: tuple | None = None
        self.auth: dict | None = None
        self._node = None
        self.info = self._call("hello")

    # ---- 只读快照
    @property
    def node(self):
        if self._node is None:
            self.refresh()
        return self._node

    def refresh(self) -> None:
        from .backend import DryBackend
        from .node import Node
        from .profile import load_profile

        try:
            prof = json.loads((self.root / "state.json").read_text(encoding="utf-8")).get("profile") or "routing"
        except (OSError, ValueError):
            prof = "routing"
        n = Node(load_profile(prof), DryBackend(), str(self.root))
        n.load()
        self._node = n

    # ---- 调用
    def _call(self, op: str, **kw) -> dict:
        req = {"op": op, "user": self.user, "level": self.level, "source": self.source,
               "interactive": self.interactive, "session": list(self.session) if self.session else None,
               "auth": self.auth, **kw}
        try:
            self._f.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
            self._f.flush()
            line = self._f.readline()
        except OSError as exc:
            raise BusError(str(exc)) from exc
        if not line:
            raise BusError("网元主程序断开了管理通道（正在重启或已停止）")
        resp = json.loads(line)
        if not resp.get("ok"):
            raise BusError(resp.get("error") or "管理通道出错")
        return resp

    def execute(self, line: str, source: str | None = None) -> str:
        r = self._call("exec", line=line, **({"source": source} if source else {}))
        return r.get("out") or ""

    def run_lines(self, lines: list[str], source: str = "cli", progress=None) -> str:
        return self._call("run", lines=list(lines), source=source if source != "cli" else self.source).get("out") or ""

    def prompt(self) -> str:
        return self._call("prompt")["prompt"]

    def help(self, line: str) -> str:
        return self._call("help", line=line)["text"]

    def complete(self, line: str) -> list[str]:
        return list(self._call("complete", line=line)["cands"])

    def change_password(self, user: str, new: str) -> str:
        err = self._call("passwd", user=user, new=new).get("err") or ""
        self.refresh()
        return err

    def close(self) -> None:
        try:
            self._call("bye")
        except (BusError, ValueError):
            pass
        try:
            self._f.close()
            self._conn.close()
        except OSError:
            pass


def connect(root: Path, timeout: float = 30) -> RemoteShell | None:
    """连主程序的管理通道；主程序不提供（旧版本、未运行）时返回 None"""
    path = sock_path(root)
    if not path.exists():
        return None
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.connect(str(path))
    except OSError:
        s.close()
        return None
    s.settimeout(None)
    try:
        return RemoteShell(root, s)
    except (BusError, ValueError):
        s.close()
        return None
