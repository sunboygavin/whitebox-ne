"""FRR（vtysh）与 VPP（vppctl）以及 netns 内的 ip 命令。"""

from __future__ import annotations

import os
import subprocess


class CommandError(Exception):
    pass


def _sudo(argv: list[str]) -> list[str]:
    if os.geteuid() == 0 or argv[:1] == ["sudo"]:
        return argv
    return ["sudo", *argv]


# 数据面模式：
#   cpbridge（默认）：FRR 与 VPP 合一。接口由 VPP 上报给 zebra，表项由 zebra 经 VPP API
#                    下发，协议报文经 VPP punt + unix socket 收发，不经过内核。
#   legacy          ：旧路径，FRR 走内核，管理面再往 VPP 补一遍。只给尚未迁移的
#                    EVPN/SRv6 VPN 实验脚本用。
DATAPATH_CPBRIDGE = "cpbridge"
DATAPATH_LEGACY = "legacy"


def default_datapath() -> str:
    value = (os.environ.get("NE_DATAPATH") or DATAPATH_CPBRIDGE).strip().lower()
    return DATAPATH_LEGACY if value == DATAPATH_LEGACY else DATAPATH_CPBRIDGE


class LiveBackend:
    def __init__(self, netns: str | None, frr_instance: str, vpp_sock: str,
                 datapath: str | None = None):
        self.netns = netns
        self.frr_instance = frr_instance
        self.vpp_sock = vpp_sock
        self.datapath = datapath or default_datapath()

    def run(self, argv: list[str], check: bool = False) -> subprocess.CompletedProcess:
        proc = subprocess.run(
            _sudo(argv),
            capture_output=True,
            text=True,
        )
        if check and proc.returncode != 0:
            raise CommandError((proc.stderr or proc.stdout or "").strip())
        return proc

    def ns(self, argv: list[str]) -> list[str]:
        if self.netns:
            return ["ip", "netns", "exec", self.netns, *argv]
        return argv

    def ip(self, *args: str) -> str:
        proc = self.run(self.ns(["ip", *args]))
        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0 and "File exists" not in out:
            raise CommandError(out.strip() or f"ip {' '.join(args)} failed")
        return out

    def ip_out(self, *args: str) -> str:
        proc = self.run(self.ns(["ip", *args]))
        return proc.stdout or ""

    def vtysh(self, *cmds: str) -> str:
        argv = ["vtysh", "-N", self.frr_instance]
        for c in cmds:
            argv += ["-c", c]
        proc = self.run(argv)
        return ((proc.stdout or "") + (proc.stderr or "")).strip()

    def frr_set(self, *lines: str) -> str:
        out = self.vtysh("configure terminal", *lines, "end")
        # 告诉主程序 FRR 配置变了，由它 write memory 落盘（守护进程重启后据此恢复）
        try:
            from pathlib import Path as _P

            _P(f"/var/lib/whitebox/{self.frr_instance}/.frr-dirty").touch()
        except OSError:
            pass
        bad = []
        for line in out.splitlines():
            if "Unknown command" in line or line.strip().startswith("% "):
                bad.append(line)
        if bad:
            raise CommandError("\n".join(bad))
        return out

    def frr_hostname(self, name: str) -> int:
        """把主机名直接下到每个 FRR 守护进程。

        FRR 8.4 的 vtysh 在本地执行 hostname 命令、不转发给守护进程（守护进程一直用系统主机名），
        IS-IS 动态主机名、BGP hostname 能力、日志前缀都因此不对。这里绕过 vtysh，走守护进程自己的
        vty unix socket（vtysh 与守护进程之间的协议：命令以 \\0 结尾，应答以 3 个 \\0 + 状态字节结束）。
        返回成功的守护进程个数。"""
        import glob
        import socket

        ok = 0
        for path in glob.glob(f"/var/run/frr/{self.frr_instance}/*.vty"):
            if path.endswith("/watchfrr.vty") or path.endswith("/mgmtd.vty"):
                continue
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sk:
                    sk.settimeout(3)
                    sk.connect(path)
                    for cmd in ("enable", "configure terminal", f"hostname {name}", "end"):
                        sk.sendall(cmd.encode() + b"\0")
                        buf = b""
                        while not (len(buf) >= 4 and buf[-4:-1] == b"\0\0\0"):
                            chunk = sk.recv(4096)
                            if not chunk:
                                break
                            buf += chunk
                    ok += 1
            except OSError:
                continue
        return ok

    def vpp(self, line: str) -> str:
        proc = self.run(["vppctl", "-s", self.vpp_sock, line])
        return ((proc.stdout or "") + (proc.stderr or "")).strip()

    def vpp_ok(self, line: str) -> str:
        out = self.vpp(line)
        lowered = out.lower()
        if "unknown" in lowered or "parse error" in lowered or "failed" in lowered:
            # "already exists" is not fatal for idempotent config
            if "already" in lowered or "exists" in lowered:
                return out
            raise CommandError(out or line)
        return out


class DryBackend:
    """单测用：记录将要下发的命令，不接触守护进程。"""

    def __init__(self, datapath: str = DATAPATH_LEGACY):
        self.datapath = datapath
        self.netns = None
        self.frr_instance = "dry"
        self.vpp_sock = "/dry.sock"
        self.calls: list[tuple] = []

    def ip(self, *args: str) -> str:
        self.calls.append(("ip", args))
        return ""

    def ip_out(self, *args: str) -> str:
        self.calls.append(("ip_out", args))
        return ""

    def vtysh(self, *cmds: str) -> str:
        self.calls.append(("vtysh", cmds))
        return ""

    def frr_set(self, *lines: str) -> str:
        self.calls.append(("frr", lines))
        return ""

    def frr_hostname(self, name: str) -> int:
        self.calls.append(("frr_hostname", name))
        return 0

    def vpp(self, line: str) -> str:
        self.calls.append(("vpp", line))
        if line.startswith("create host-interface"):
            w = line.split()
            name = w[w.index("name") + 1] if "name" in w else w[-1]
            return f"host-{name}"
        if line.startswith("create sub-interfaces"):
            parts = line.split()
            return f"{parts[-2]}.{parts[-1]}"
        if line.startswith("create gre") or line.startswith("create ipip"):
            kind = "gre" if line.startswith("create gre") else "ipip"
            w = line.split()
            return f"{kind}{w[w.index('instance') + 1]}" if "instance" in w else f"{kind}0"
        if line.startswith("create loopback"):
            self._loops = getattr(self, "_loops", -1) + 1
            return f"loop{self._loops}"
        return ""

    def vpp_ok(self, line: str) -> str:
        return self.vpp(line)
