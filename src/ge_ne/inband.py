"""带内管理：经业务口（公网或 VPN）登录网元，以及从网元经业务口登录别的设备。

合一模式下业务口地址只在转发面（VPP）里，Linux 内核里没有，管理服务（SSH/NETCONF，在管理网命名空间）
收不到业务口来的连接，网元上的 STelnet 客户端也没法用业务口地址或 VPN 发起连接。这里用 VPP 会话层
（VCL，与 bgpd 相同的方式）做一个中继：

  服务端：中继进程以 VCL 在转发面监听 SSH/NETCONF 端口（公网一个进程；每个 VPN 一个进程，
          用绑定该 VPN 转发表的 VPP 应用命名空间），收到连接后转到管理服务的本地 unix 套接字，
          首行带上对端地址（登录记录、display users 显示真实来源）。
  客户端：stelnet -i / -a 业务地址 / -vpn-instance 时，由一个 VCL 中继进程在对应转发表里建连，
          与 STelnet 客户端之间用 socketpair 转发。

对应华为命令（与 V300R019 以后的版本一致：缺省不在任何业务口上提供 SSH，需要显式指定）：
  ssh server-source all-interface         公网所有业务接口
  ssh server-source -i GE0/0/1            只在该接口地址上（接口在 VPN 里就在该 VPN 里监听）
"""

from __future__ import annotations

import argparse
import errno
import glob
import os
import select
import socket
import subprocess
import sys
import time
from pathlib import Path

VCL_LIB = (sorted(glob.glob("/usr/lib/*/libvcl_ldpreload.so")) or ["/usr/lib/x86_64-linux-gnu/libvcl_ldpreload.so"])[0]
SECRET = 0x5EC0  # 应用命名空间口令：只用于区分命名空间，套接字文件本身只有 root 可访问


def unix_path(root: Path) -> Path:
    return Path(root) / "inband.sock"


def _app_ns_dir(name: str) -> str:
    from .startup import cp_paths

    return cp_paths(name)["app_ns"].rsplit("/", 1)[0]


def nsid_of(vrf: str) -> str:
    return f"vrf-{vrf}" if vrf else "default"


def vcl_conf(name: str, vrf: str) -> Path:
    """该命名空间的 VCL 配置文件"""
    d = Path(f"/var/log/whitebox/{name}")
    d.mkdir(parents=True, exist_ok=True)
    nsid = nsid_of(vrf)
    p = d / f"vcl-inband-{nsid}.conf"
    lines = ["vcl {", "  rx-fifo-size 1000000", "  tx-fifo-size 1000000",
             f"  app-socket-api {_app_ns_dir(name)}/{nsid}", "  app-scope-global"]
    if vrf:
        lines += [f"  namespace-id {nsid}", f"  namespace-secret {SECRET}"]
    lines.append("}")
    text = "\n".join(lines) + "\n"
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")
    return p


def _vppctl(name: str, cmd: str) -> str:
    try:
        r = subprocess.run(["vppctl", "-s", f"/run/vpp/{name}.sock", *cmd.split()], capture_output=True,
                           text=True, timeout=10)
        return (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        return f"error {exc}"


def ensure_ns(name: str, vrf: str, table: int) -> str:
    """VPN 用的 VPP 应用命名空间（绑定该 VPN 的 IPv4/IPv6 转发表）。转发面重启后命名空间没了，调用方每次建连前确认。"""
    if not vrf:
        return ""
    nsid = nsid_of(vrf)
    out = _vppctl(name, "show app ns")
    if f" {nsid} " in out.replace("\x1b", " ") and Path(f"{_app_ns_dir(name)}/{nsid}").exists():
        return ""
    return _vppctl(name, f"app ns add id {nsid} secret {SECRET} ip4-fib-id {table} ip6-fib-id {table}")


def spawn_env(name: str, vrf: str) -> dict:
    env = dict(os.environ)
    env.update({"LD_PRELOAD": VCL_LIB, "VCL_CONFIG": str(vcl_conf(name, vrf)), "LDP_SID_BIT": "12",
                "PYTHONPATH": str(Path(__file__).resolve().parents[1])})
    return env


def cmd_prefix(name: str) -> list[str]:
    from .startup import cp_netns

    ns = cp_netns(name)
    return ["ip", "netns", "exec", ns] if Path(f"/run/netns/{ns}").exists() else []


# ---------------------------------------------------------------------- 客户端：网元经业务面连出去
class InbandSocket:
    """给 STelnet 客户端用的“套接字”：connect 时拉起 VCL 中继进程，之后读写都走 socketpair 的本端"""

    def __init__(self, name: str, vrf: str, table: int, src: str, ipv6: bool):
        self.name, self.vrf, self.table, self.src, self.ipv6 = name, vrf, table, src, ipv6
        self._timeout = None
        self._a, self._b = socket.socketpair()
        self._proc = None

    def settimeout(self, t):
        self._timeout = t
        self._a.settimeout(t)

    def connect(self, addr):
        host, port = addr[0], int(addr[1])
        note = ensure_ns(self.name, self.vrf, self.table)
        if note and "error" in note.lower():
            raise OSError(errno.ENODEV, f"VPN 的转发面会话命名空间建不起来：{note.strip()}")
        args = [sys.executable, "-m", "ge_ne.inband", "connect", "--dst", host, "--port", str(port),
                "--fd", str(self._b.fileno()), "--timeout", str(int(self._timeout or 15))]
        if self.src:
            args += ["--src", self.src]
        self._proc = subprocess.Popen(cmd_prefix(self.name) + args, env=spawn_env(self.name, self.vrf),
                                      pass_fds=(self._b.fileno(),), stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, close_fds=True)
        self._b.close()
        line = b""
        end = time.time() + (self._timeout or 15) + 5
        self._a.settimeout(1.0)
        while not line.endswith(b"\n"):
            if time.time() > end:
                self.close()
                raise TimeoutError("connect timeout")
            try:
                ch = self._a.recv(1)
            except socket.timeout:
                if self._proc.poll() is not None:
                    raise OSError(errno.ECONNABORTED, "业务面中继进程退出") from None
                continue
            if not ch:
                raise OSError(errno.ECONNABORTED, "业务面中继进程退出")
            line += ch
        self._a.settimeout(self._timeout)
        text = line.decode(errors="replace").strip()
        if text == "OK":
            return
        parts = text.split(" ", 2)
        code = int(parts[1]) if len(parts) > 1 and parts[1].lstrip("-").isdigit() else errno.EIO
        raise OSError(code, parts[2] if len(parts) > 2 else text)

    def close(self):
        try:
            self._a.close()
        except OSError:
            pass
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    def __getattr__(self, item):
        return getattr(self._a, item)


# ---------------------------------------------------------------------- 中继进程
def _relay_pairs(pairs: dict, listeners: dict, on_accept=None) -> None:
    """单线程 poll：listeners {fd: sock}，pairs {fd: (sock, peer_sock)}"""
    while True:
        p = select.poll()
        for fd in listeners:
            p.register(fd, select.POLLIN)
        for fd in pairs:
            p.register(fd, select.POLLIN)
        if not listeners and not pairs:
            return
        for fd, ev in p.poll(1000):
            if fd in listeners:
                try:
                    c, a = listeners[fd].accept()
                except OSError:
                    continue
                if on_accept:
                    on_accept(c, a, listeners[fd])
                continue
            if fd not in pairs:
                continue
            s, peer = pairs[fd]
            try:
                data = s.recv(65536) if ev & (select.POLLIN | select.POLLHUP | select.POLLERR) else b""
            except (BlockingIOError, InterruptedError):
                continue
            except OSError:
                data = b""
            if data:
                try:
                    peer.sendall(data)
                    continue
                except OSError:
                    pass
            for x in (s, peer):
                pairs.pop(x.fileno(), None)
                try:
                    x.close()
                except OSError:
                    pass


def serve(args) -> int:
    listeners = {}
    for spec in args.listen:
        host, port = spec.rsplit(":", 1)
        host = host.strip("[]")
        fam = socket.AF_INET6 if ":" in host else socket.AF_INET
        s = socket.socket(fam, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, int(port)))
            s.listen(16)
        except OSError as exc:
            print(f"listen {spec} failed: {exc}", flush=True)
            s.close()
            continue
        listeners[s.fileno()] = s
        print(f"listening {spec}", flush=True)
    if not listeners:
        return 2
    pairs: dict = {}

    def on_accept(c, a, lst):
        lport = lst.getsockname()[1]
        try:
            u = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            u.connect(args.unix)
            u.sendall(f"PEER {a[0]} {a[1]} {lport} {args.vrf or '-'}\n".encode())
        except OSError:
            c.close()
            return
        pairs[c.fileno()] = (c, u)
        pairs[u.fileno()] = (u, c)

    _relay_pairs(pairs, listeners, on_accept)
    return 0


def connect(args) -> int:
    up = socket.socket(fileno=args.fd)
    fam = socket.AF_INET6 if ":" in args.dst else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_STREAM)
    try:
        if args.src:
            s.bind((args.src, 0))
        s.settimeout(args.timeout)
        s.connect((args.dst, args.port))
        s.settimeout(None)
    except OSError as exc:
        code = exc.errno if isinstance(exc.errno, int) else (errno.ETIMEDOUT if isinstance(exc, socket.timeout)
                                                             else errno.EIO)
        up.sendall(f"ERR {code} {exc.strerror or exc}\n".encode())
        return 1
    up.sendall(b"OK\n")
    pairs = {s.fileno(): (s, up), up.fileno(): (up, s)}
    _relay_pairs(pairs, {})
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="ge_ne.inband")
    sub = ap.add_subparsers(dest="mode", required=True)
    a = sub.add_parser("serve")
    a.add_argument("--unix", required=True)
    a.add_argument("--listen", action="append", default=[], help="地址:端口，可多个")
    a.add_argument("--vrf", default="")
    c = sub.add_parser("connect")
    c.add_argument("--dst", required=True)
    c.add_argument("--port", type=int, required=True)
    c.add_argument("--src", default="")
    c.add_argument("--fd", type=int, required=True)
    c.add_argument("--timeout", type=float, default=15)
    args = ap.parse_args()
    return serve(args) if args.mode == "serve" else connect(args)


if __name__ == "__main__":
    sys.exit(main())
