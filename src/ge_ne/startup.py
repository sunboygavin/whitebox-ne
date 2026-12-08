"""启动 / 停止一个虚拟化网元（路由版或安全版）。

进程跑在自己的网络命名空间里：容器里命名空间就是容器本身；
宿主机上由 scripts/start-ne.sh 用 ip netns exec 把本模块包进去。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

from . import __version__
from .backend import LiveBackend
from .bootstrap import lines as bootstrap_lines
from .cli import Shell
from .node import Node
from .ports import all_ge_ports
from .profile import load_profile
from .services import start_background

FRR_DAEMONS = ["zebra", "staticd", "bgpd", "ospfd", "isisd", "bfdd", "ripd", "vrrpd"]
FRR_DAEMONS_MINIMAL = ["zebra", "staticd", "bgpd"]


def _frr_daemons() -> list[str]:
    if os.environ.get("NE_FRR_MINIMAL") == "1":
        return list(FRR_DAEMONS_MINIMAL)
    return list(FRR_DAEMONS)


def _run(argv: list[str], check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, check=check)


def _write_vpp_startup(root: Path, sock: str, prefix: str) -> Path:
    log = root / "vpp.log"
    conf = root / "startup.conf"
    # 约 1.6G 内存：堆 64M/128M 走 core。不能把插件目录指到空路径，
    # 否则 create host-interface 没有 af_packet，policer CLI 也不存在。
    # 默认关掉其余插件，只打开 af_packet 和 policer。SRv6 End.DT 在 vpp 主程序里。
    heap = os.environ.get("NE_VPP_HEAP", "128M")
    plugins_mode = os.environ.get("NE_VPP_PLUGINS", "")
    if not plugins_mode:
        digits = "".join(ch for ch in heap if ch.isdigit()) or "128"
        plugins_mode = "core" if int(digits) <= 128 else "full"
    if plugins_mode == "core":
        plugin_lines = [
            "plugins {",
            "  plugin default { disable }",
            "  plugin dpdk_plugin.so { disable }",
            "  plugin af_packet_plugin.so { enable }",
            "  plugin policer_plugin.so { enable }",
            "}",
        ]
        stat_size = "8M"
    else:
        plugin_lines = [
            "plugins {",
            "  plugin dpdk_plugin.so { disable }",
            "  plugin linux_cp_plugin.so { enable }",
            "  plugin linux_nl_plugin.so { enable }",
            "}",
        ]
        stat_size = "32M"
    conf.write_text(
        "\n".join(
            [
                "unix {",
                "  nodaemon",
                f"  log {log}",
                "  full-coredump",
                f"  cli-listen {sock}",
                "  gid root",
                "  cli-no-pager",
                "}",
                "api-segment {",
                f"  prefix {prefix}",
                "}",
                "memory {",
                f"  main-heap-size {heap}",
                "}",
                *plugin_lines,
                "statseg {",
                f"  size {stat_size}",
                f"  socket-name /run/vpp/{prefix}-stats.sock",
                "}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return conf


def _prepare_frr(name: str) -> None:
    inst = Path(f"/etc/frr/{name}")
    if inst.exists():
        shutil.rmtree(inst, ignore_errors=True)
    inst.mkdir(parents=True, exist_ok=True)
    src = Path("/etc/frr/daemons").read_text(encoding="utf-8")
    enabled = _frr_daemons()
    for daemon in FRR_DAEMONS + ["ospf6d"]:
        src = src.replace(f"{daemon}=no", f"{daemon}=yes" if daemon in enabled else f"{daemon}=no")
    (inst / "daemons").write_text(src, encoding="utf-8")
    (inst / "vtysh.conf").write_text("service integrated-vtysh-config\n", encoding="utf-8")
    (inst / "frr.conf").write_text(
        "frr version 8.4\nfrr defaults traditional\nhostname cpe\nservice integrated-vtysh-config\n",
        encoding="utf-8",
    )
    subprocess.run(["chown", "-R", "frr:frrvty", str(inst)], check=False)
    subprocess.run(["chmod", "750", str(inst)], check=False)
    for child in inst.iterdir():
        subprocess.run(["chmod", "640", str(child)], check=False)


def _start_frr(name: str, log_dir: Path) -> list[int]:
    pids = []
    for daemon in _frr_daemons():
        log = log_dir / f"{daemon}.log"
        proc = subprocess.Popen(
            [
                f"/usr/lib/frr/{daemon}",
                "-N",
                name,
                "-d",
                "--log",
                f"file:{log}",
                "--log-level",
                "info",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        pids.append(proc.pid)
        time.sleep(0.15)
    return pids


def _wait_vtysh(name: str, timeout: float = 20) -> None:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        proc = subprocess.run(
            ["vtysh", "-N", name, "-c", "show version"],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0 and "FRRouting" in (proc.stdout or ""):
            return
        last = (proc.stdout or "") + (proc.stderr or "")
        time.sleep(0.4)
    raise SystemExit(f"FRR 实例 {name} 没有起来: {last}")


def _wait_vpp(sock: str, timeout: float = 20) -> None:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        if Path(sock).exists():
            proc = subprocess.run(
                ["vppctl", "-s", sock, "show version"],
                capture_output=True,
                text=True,
            )
            if proc.returncode == 0 and "vpp" in (proc.stdout or "").lower():
                return
            last = (proc.stdout or "") + (proc.stderr or "")
        time.sleep(0.3)
    raise SystemExit(f"VPP 没有起来 ({sock}): {last}")


def _same_netns_as_pid1() -> bool:
    try:
        return os.readlink("/proc/self/ns/net") == os.readlink("/proc/1/ns/net")
    except OSError:
        return True


def _uplink() -> str | None:
    proc = subprocess.run(["ip", "-o", "route", "show", "default"], capture_output=True, text=True)
    for line in (proc.stdout or "").splitlines():
        parts = line.split()
        if "dev" in parts:
            return parts[parts.index("dev") + 1]
    return None


def _create_ports(backend: LiveBackend) -> str:
    """把每个 GE 口接到外部网络。

    宿主机 netns：veth 一端留在 init 网络命名空间，另一端放进网元。
    容器：在容器出口网卡上做 ipvlan，报文从 eth0 出去。
    """
    mode = "ipvlan" if _same_netns_as_pid1() else "veth-host-peer"
    uplink = _uplink()
    raw_count = (os.environ.get("NE_PORT_COUNT") or "18").strip()
    limit = int(raw_count)
    for spec in all_ge_ports()[:limit]:
        linux = spec["linux"]
        peer = linux + "p"
        if mode == "veth-host-peer":
            try:
                backend.ip("link", "add", linux, "type", "veth", "peer", "name", peer)
            except Exception as exc:
                if "File exists" not in str(exc):
                    raise
            move = subprocess.run(["ip", "link", "set", peer, "netns", "1"], capture_output=True, text=True)
            err = move.stderr or ""
            if move.returncode != 0 and "File exists" not in err and "same name exists" not in err:
                raise SystemExit(f"无法把 {peer} 移到宿主机网络命名空间: {err}")
            up = subprocess.run(
                ["nsenter", "-t", "1", "-n", "ip", "link", "set", peer, "up"],
                capture_output=True,
                text=True,
            )
            if up.returncode != 0:
                raise SystemExit(f"无法在宿主机拉起 {peer}: {up.stderr}")
        else:
            created_external = False
            if uplink:
                try:
                    backend.ip("link", "add", linux, "link", uplink, "type", "ipvlan", "mode", "l2")
                    created_external = True
                except Exception as exc:
                    if "File exists" in str(exc):
                        created_external = True
            if not created_external:
                # 没有 ipvlan 时仍创建接口，双容器脚本会再补一条跨 netns 的 underlay。
                try:
                    backend.ip("link", "add", linux, "type", "veth", "peer", "name", peer)
                except Exception as exc:
                    if "File exists" not in str(exc):
                        raise
                backend.ip("link", "set", peer, "up")
                mode = "veth-internal"
        backend.ip("link", "set", linux, "up")
        created = backend.vpp(f"create host-interface name {linux}").strip()
        if created and "unknown" in created.lower():
            raise SystemExit(f"VPP 无法挂接 {linux}: {created}")
        backend.vpp_ok(f"set interface state {spec['vpp']} up")
    return mode


def start(profile_name: str, name: str, foreground: bool) -> None:
    if os.geteuid() != 0:
        raise SystemExit("启动网元需要 root（容器内默认 root，宿主机请用 sudo）")
    profile = load_profile(profile_name)
    root = Path("/var/lib/whitebox") / name
    log_dir = Path("/var/log/whitebox") / name
    root.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    Path("/run/vpp").mkdir(parents=True, exist_ok=True)
    Path("/var/run/frr").mkdir(parents=True, exist_ok=True)
    subprocess.run(["sysctl", "-w", "net.ipv4.ip_forward=1"], capture_output=True)
    subprocess.run(["sysctl", "-w", "net.ipv6.conf.all.forwarding=1"], capture_output=True)
    subprocess.run(["ip", "link", "set", "lo", "up"], check=False)

    sock = f"/run/vpp/{name}.sock"
    prefix = "".join(ch for ch in name if ch.isalnum())[:16] or "cpe"
    conf = _write_vpp_startup(log_dir, sock, prefix)
    vpp_log = open(log_dir / "vpp.stdout", "w", encoding="utf-8")
    vpp = subprocess.Popen(["vpp", "-c", str(conf)], stdout=vpp_log, stderr=subprocess.STDOUT)
    try:
        _wait_vpp(sock)
    except SystemExit:
        vpp.kill()
        vpp_log.flush()
        tail = (log_dir / "vpp.stdout").read_text(encoding="utf-8", errors="replace")[-2000:]
        raise SystemExit(f"VPP 启动失败\n{tail}")

    # 进程已经在目标 netns 内，backend 不再套一层 ip netns。
    backend = LiveBackend(None, name, sock)
    port_mode = _create_ports(backend)
    _prepare_frr(name)
    frr_pids = _start_frr(name, log_dir)
    _wait_vtysh(name)

    # 宿主机上的 necli 需要知道 netns 名字才能改接口。容器内为空。
    netns = None if os.environ.get("NE_IN_CONTAINER") == "1" else os.environ.get("NE_NETNS", name)
    if os.environ.get("NE_INSIDE") == "1" and os.environ.get("NE_IN_CONTAINER") == "1":
        netns = None
    runtime = {
        "version": __version__,
        "name": name,
        "profile": profile.name,
        "netns": None if os.environ.get("NE_IN_CONTAINER") == "1" else name,
        "vpp_sock": sock,
        "frr": name,
        "vpp_pid": vpp.pid,
        "supervisor_pid": os.getpid(),
        "port_attach": port_mode,
    }
    (root / "runtime.json").write_text(json.dumps(runtime, indent=2), encoding="utf-8")
    (root / "supervisor.pid").write_text(str(os.getpid()), encoding="utf-8")

    node = Node(profile, backend, str(root))
    shell = Shell(node)
    startup_file = root / "startup-config.json"
    restored = False
    cmds = bootstrap_lines(profile.name)
    if os.environ.get("NE_FACTORY_RESET") != "1" and startup_file.exists():
        saved = json.loads(startup_file.read_text(encoding="utf-8"))
        if saved.get("profile") == profile.name and saved.get("applied_cli"):
            cmds = list(saved["applied_cli"])
            restored = True
    text = shell.run_lines(cmds, source="startup")
    (log_dir / "bootstrap.log").write_text(text or "", encoding="utf-8")
    errors = [ln for ln in (text or "").splitlines() if ln.startswith("Error:")]
    if errors:
        raise SystemExit(("恢复启动配置失败" if restored else "初始配置失败") + ":\n" + "\n".join(errors))
    if not restored:
        node.write_startup()
    else:
        node.note("restored startup-config")
    from .mgmt import ensure_credentials

    ensure_credentials(root)
    start_background(name, root, profile.name, profile.is_security)
    pw = (root / "mgmt.password").read_text(encoding="utf-8").strip()
    user = (root / "mgmt.user").read_text(encoding="utf-8").strip()
    print(f"mgmt http://0.0.0.0:8080 user={user} password_file={root / 'mgmt.password'}")
    del pw
    print(f"started {name} profile={profile.name} vpp={sock} frr=-N {name}")
    if not foreground:
        return
    def _stop(signum, frame):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    try:
        while True:
            time.sleep(3600)
    except SystemExit:
        stop(name)


def stop(name: str) -> None:
    root = Path("/var/lib/whitebox") / name
    runtime_path = root / "runtime.json"
    if runtime_path.exists():
        runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
        pid = runtime.get("vpp_pid")
        if pid:
            subprocess.run(["kill", str(pid)], check=False)
        sup = runtime.get("supervisor_pid")
        if sup and sup != os.getpid():
            subprocess.run(["kill", str(sup)], check=False)
    subprocess.run(["pkill", "-f", f"/usr/lib/frr/.* -N {name}"], check=False)
    # pkill -f 正则不一定按上面工作，再按命令行精确扫一次。
    proc = subprocess.run(["ps", "-eo", "pid,cmd"], capture_output=True, text=True)
    for line in (proc.stdout or "").splitlines():
        if (
            f"-N {name}" in line
            or f"/run/vpp/{name}.sock" in line
            or f"/var/log/whitebox/{name}/startup.conf" in line
        ):
            pid = line.split()[0]
            if pid.isdigit() and int(pid) != os.getpid():
                subprocess.run(["kill", pid], check=False)
    sock = Path(f"/run/vpp/{name}.sock")
    if sock.exists():
        sock.unlink()
    netns = name
    # 只有在宿主机命名空间里才能删除 netns。容器里跳过。
    if os.environ.get("NE_IN_CONTAINER") != "1":
        subprocess.run(["ip", "netns", "del", netns], check=False)
    print(f"stopped {name}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="启动数联 CPE 虚拟化网元")
    parser.add_argument("action", choices=["start", "stop"])
    parser.add_argument("--profile", default=os.environ.get("NE_PROFILE", "routing"))
    parser.add_argument("--name", default=os.environ.get("NE_NAME", ""))
    parser.add_argument("--foreground", action="store_true")
    args = parser.parse_args(argv)
    name = args.name or f"cpe-{args.profile}"
    if args.action == "start":
        start(args.profile, name, args.foreground)
    else:
        stop(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
