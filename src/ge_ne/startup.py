"""启动 / 停止一个虚拟化网元（路由版或安全版）。

进程跑在自己的网络命名空间里：容器里命名空间就是容器本身；
宿主机上由 scripts/start-ne.sh 用 ip netns exec 把本模块包进去。
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

from . import __version__
from .backend import DATAPATH_CPBRIDGE, LiveBackend, default_datapath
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


SHIM_LIB = "/usr/lib/frr/libcpb_shim.so"
# VCL 库位于多架构目录（amd64: x86_64-linux-gnu，arm64: aarch64-linux-gnu），
# 运行时探测，避免把 x86_64 路径硬编码后在 arm64 上 preload 失败
_vcl_hits = sorted(glob.glob("/usr/lib/*/libvcl_ldpreload.so"))
VCL_LIB = _vcl_hits[0] if _vcl_hits else "/usr/lib/x86_64-linux-gnu/libvcl_ldpreload.so"
# 合一模式下协议进程的报文走 cpbridge；bgpd 的 TCP 走 VPP host stack（VCL）
SHIM_DAEMONS = {"ospfd", "ospf6d", "isisd", "bfdd", "ripd", "ripngd"}


def cp_netns(name: str) -> str:
    """控制面 netns：只放 FRR，里面没有任何数据口。"""
    return f"{name}-cp"[:30]


def cp_paths(name: str) -> dict:
    return {
        "cpb": f"/run/vpp/{name}-cpb.sock",
        "api": f"/run/vpp/{name}-api.sock",
        "runtime": f"/run/vpp/{name}",
        "app_ns": f"/run/vpp/{name}/app_ns_sockets/default",
        # zebra_vpp 的 VRF/SRv6 配置（管理面生成）与状态（display 读取）
        "zvpp_conf": f"/var/run/frr/{name}/zebra_vpp.conf",
        "zvpp_status": f"/var/run/frr/{name}/zebra_vpp.status.json",
    }


def _write_vpp_startup(root: Path, sock: str, prefix: str, name: str = "",
                       datapath: str = "legacy") -> Path:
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
    cpb = datapath == DATAPATH_CPBRIDGE
    if plugins_mode == "core":
        plugin_lines = [
            "plugins {",
            "  plugin default { disable }",
            "  plugin dpdk_plugin.so { disable }",
            "  plugin af_packet_plugin.so { enable }",
            "  plugin policer_plugin.so { enable }",
            "  plugin ping_plugin.so { enable }",
            *(["  plugin cpbridge_plugin.so { enable }"] if cpb else []),
            "}",
        ]
        stat_size = "8M"
    elif cpb:
        # 合一模式不要 linux-cp / linux-nl：它们是"内核镜像"思路，与 cpbridge 冲突。
        # osi 插件会抢占 LLC 0xFE，IS-IS 由 cpbridge 上送给 isisd。
        plugin_lines = [
            "plugins {",
            "  plugin dpdk_plugin.so { disable }",
            "  plugin linux_cp_plugin.so { disable }",
            "  plugin linux_nl_plugin.so { disable }",
            "  plugin osi_plugin.so { disable }",
            "  plugin cpbridge_plugin.so { enable }",
            "}",
        ]
        stat_size = "32M"
    else:
        plugin_lines = [
            "plugins {",
            "  plugin dpdk_plugin.so { disable }",
            "  plugin linux_cp_plugin.so { enable }",
            "  plugin linux_nl_plugin.so { enable }",
            "}",
        ]
        stat_size = "32M"
    extra_unix: list[str] = []
    extra: list[str] = []
    if cpb:
        paths = cp_paths(name or prefix)
        Path(paths["runtime"]).mkdir(parents=True, exist_ok=True)
        extra_unix = [f"  runtime-dir {paths['runtime']}"]
        extra = [
            "socksvr {",
            f"  socket-name {paths['api']}",
            "}",
            "session {",
            "  enable",
            "  use-app-socket-api",
            "}",
            "cpbridge {",
            f"  socket-name {paths['cpb']}",
            "}",
        ]
    conf.write_text(
        "\n".join(
            [
                "unix {",
                *extra_unix,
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
                *extra,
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


def _write_vcl_conf(log_dir: Path, name: str) -> Path:
    conf = log_dir / "vcl.conf"
    # 只用全局作用域：本地作用域会把对端地址的 179 端口匹配到本机自己的
    # 监听（cut-through），BGP 连到了自己。
    conf.write_text(
        "vcl {\n"
        "  rx-fifo-size 4000000\n"
        "  tx-fifo-size 4000000\n"
        f"  app-socket-api {cp_paths(name)['app_ns']}\n"
        "  app-scope-global\n"
        "}\n",
        encoding="utf-8",
    )
    return conf


def _start_frr_cpbridge(name: str, log_dir: Path) -> list[int]:
    """合一模式：FRR 全部进程放进控制面 netns，以前台方式由本进程托管。

    zebra 加载 VPP 数据面模块；ospfd/isisd/bfdd/ripd 预加载 cpbridge shim；
    bgpd 预加载 shim + VCL，TCP 会话建在 VPP host stack 上。
    """
    ns = cp_netns(name)
    subprocess.run(["ip", "netns", "add", ns], capture_output=True)
    subprocess.run(["ip", "netns", "exec", ns, "ip", "link", "set", "lo", "up"], check=False)
    run_dir = Path(f"/var/run/frr/{name}")
    run_dir.mkdir(parents=True, exist_ok=True)
    os.chown(run_dir, 0, 0)
    paths = cp_paths(name)
    vcl = _write_vcl_conf(log_dir, name)
    base_env = dict(os.environ)
    base_env.update({"CPB_SOCKET": paths["cpb"], "VPP_API_SOCKET": paths["api"],
                     "ZVPP_CONF": paths["zvpp_conf"], "ZVPP_STATUS": paths["zvpp_status"]})
    if not Path(paths["zvpp_conf"]).exists():
        Path(paths["zvpp_conf"]).write_text("# zebra_vpp: VRF / SRv6（由管理面生成）\n", encoding="utf-8")
    pids = []
    for daemon in _frr_daemons():
        if daemon == "vrrpd":
            # vrrpd 依赖内核 macvlan 承载虚地址，合一模式下由 VPP vrrp 插件承担，暂不启动
            continue
        env = dict(base_env)
        argv = [f"/usr/lib/frr/{daemon}", "-N", name, "-u", "root", "-g", "root",
                "--log", f"file:{log_dir / (daemon + '.log')}", "--log-level", "info"]
        if daemon == "zebra":
            argv += ["-M", "vpp"]
        elif daemon == "bgpd":
            # FRR 默认按 ulimit -n 估算可用 FD，VCL 下 bgpd 打开的 FD 会超出该估算并触发
            # lib/thread.c 断言（SIGABRT）。显式放宽到 32768，不依赖宿主机 ulimit。
            # -P 0：不开 bgpd 的 TCP vty 端口（管理走 vtysh unix socket）
            argv += ["-P", "0", "--limit-fds", "32768", "-l", "0.0.0.0"]
            env.update({
                "LD_PRELOAD": f"{SHIM_LIB} {VCL_LIB}",
                "VCL_CONFIG": str(vcl),
                "LDP_SID_BIT": "12",
                "CPB_SHIM_PPOLL_TO_POLL": "1",
                "CPB_SHIM_TCP_SOFTOPTS": "1",
            })
        elif daemon in SHIM_DAEMONS:
            env["LD_PRELOAD"] = SHIM_LIB
        out = open(log_dir / f"{daemon}.stdout", "w", encoding="utf-8")
        proc = subprocess.Popen(
            ["ip", "netns", "exec", ns, *argv],
            stdout=out,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=True,
        )
        pids.append(proc.pid)
        time.sleep(0.3 if daemon == "zebra" else 0.15)
    return pids


def _wait_zebra_ports(name: str, count: int, timeout: float = 20) -> None:
    """等 zebra 收到 VPP 上报的 GE 口，后面的配置才落得到接口上。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        proc = subprocess.run(["vtysh", "-N", name, "-c", "show interface brief"],
                              capture_output=True, text=True)
        seen = sum(1 for ln in (proc.stdout or "").splitlines() if ln.startswith("ge"))
        if seen >= count:
            return
        time.sleep(0.3)
    raise SystemExit(f"zebra 没有收到 VPP 上报的接口（期望 {count} 个 GE 口），检查 cpbridge 插件与 zebra -M vpp")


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


def _port_count() -> int:
    raw = (os.environ.get("NE_PORT_COUNT") or "18").strip()
    return int(raw)


def _create_ports(backend: LiveBackend) -> str:
    """把每个 GE 口接到外部网络。

    宿主机 netns：veth 一端留在 init 网络命名空间，另一端放进网元。
    容器：在容器出口网卡上做 ipvlan，报文从 eth0 出去。
    """
    mode = os.environ.get("NE_PORT_ATTACH") or (
        "ipvlan" if _same_netns_as_pid1() else "veth-host-peer"
    )
    uplink = _uplink()
    limit = _port_count()
    # 宿主机上同时跑多个网元时，各网元宿主机侧的 veth 名要错开：NE_PORT_PEER_TAG=a → ge000a
    tag = (os.environ.get("NE_PORT_PEER_TAG") or "p").strip()[:4] or "p"
    for spec in all_ge_ports()[:limit]:
        linux = spec["linux"]
        peer = linux + tag
        if mode == "veth-host-peer":
            try:
                backend.ip("link", "add", linux, "type", "veth", "peer", "name", peer)
            except Exception as exc:
                if "File exists" not in str(exc):
                    raise
            # 宿主机侧命名空间默认取 PID 1；start-ne.sh 会把自己的 PID 传进来（容器/沙箱里 PID 1 不一定可见）
            # 宿主机侧命名空间：start-ne.sh 用 ip netns attach 给宿主机命名空间起名 whitebox-host；
            # 没有时退回 PID 1（容器/沙箱里 PID 1 不一定可见）
            host_ns = os.environ.get("NE_HOST_NETNS") or ""
            target = host_ns or "1"
            move = subprocess.run(["ip", "link", "set", peer, "netns", target], capture_output=True, text=True)
            err = move.stderr or ""
            if move.returncode != 0 and "File exists" not in err and "same name exists" not in err:
                raise SystemExit(f"无法把 {peer} 移到宿主机网络命名空间: {err}")
            up = subprocess.run(
                (["ip", "netns", "exec", host_ns] if host_ns else ["nsenter", "-t", "1", "-n"])
                + ["ip", "link", "set", peer, "up"],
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
        if getattr(backend, "datapath", "") == DATAPATH_CPBRIDGE:
            # af_packet 默认上报 9000，与 veth 实际 MTU 不符会让 OSPF DBD 协商失败
            backend.vpp_ok(f"set interface mtu 1500 {spec['vpp']}")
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
    datapath = default_datapath()
    conf = _write_vpp_startup(log_dir, sock, prefix, name, datapath)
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
    backend = LiveBackend(None, name, sock, datapath)
    port_mode = _create_ports(backend)
    _prepare_frr(name)
    if datapath == DATAPATH_CPBRIDGE:
        frr_pids = _start_frr_cpbridge(name, log_dir)
        _wait_vtysh(name)
        _wait_zebra_ports(name, _port_count())
    else:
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
        "frr_pids": frr_pids,
        "datapath": datapath,
        "cp_netns": cp_netns(name) if datapath == DATAPATH_CPBRIDGE else None,
        "supervisor_pid": os.getpid(),
        "port_attach": port_mode,
    }
    (root / "runtime.json").write_text(json.dumps(runtime, indent=2), encoding="utf-8")
    (root / "supervisor.pid").write_text(str(os.getpid()), encoding="utf-8")

    node = Node(profile, backend, str(root))
    shell = Shell(node)
    startup_file = root / "startup-config.json"
    restored = False
    cmds = bootstrap_lines(profile.name, datapath)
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
    try:
        node.backend.frr_set(f"hostname {node.sysname}")
    except Exception:
        pass
    from .mgmtcli import bootstrap_admin

    # 没有任何本地用户时，用 mgmt.user / mgmt.password 建 15 级管理员（SSH/NETCONF/Web 共用）
    if bootstrap_admin(node, (root / "mgmt.user").read_text(encoding="utf-8").strip(),
                       (root / "mgmt.password").read_text(encoding="utf-8").strip()):
        node.note("bootstrap local-user from mgmt.password")
    start_background(name, root, profile.name, profile.is_security)
    pw = (root / "mgmt.password").read_text(encoding="utf-8").strip()
    user = (root / "mgmt.user").read_text(encoding="utf-8").strip()
    print(f"mgmt http://0.0.0.0:8080 user={user} password_file={root / 'mgmt.password'}")
    del pw
    print(f"started {name} profile={profile.name} vpp={sock} frr=-N {name}", flush=True)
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


def _ne_pids(name: str) -> list[int]:
    proc = subprocess.run(["ps", "-eo", "pid,cmd"], capture_output=True, text=True)
    out = []
    for line in (proc.stdout or "").splitlines():
        f = line.split()
        if len(f) < 2 or not f[0].isdigit() or int(f[0]) == os.getpid():
            continue
        prog = os.path.basename(f[1])
        args = " " + " ".join(f[1:]) + " "
        # 只认网元自己的进程：FRR 守护进程（-N 名称）与 VPP（本网元的配置/套接字）
        if f[1].startswith("/usr/lib/frr/") and f" -N {name} " in args:
            out.append(int(f[0]))
        elif prog == "vpp" and (f"/run/vpp/{name}.sock" in args
                                or f"/var/log/whitebox/{name}/startup.conf" in args):
            out.append(int(f[0]))
    return out


def stop(name: str) -> None:
    root = Path("/var/lib/whitebox") / name
    runtime_path = root / "runtime.json"
    if runtime_path.exists():
        runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
        pid = runtime.get("vpp_pid")
        if pid:
            subprocess.run(["kill", str(pid)], check=False)
        for fpid in runtime.get("frr_pids") or []:
            subprocess.run(["kill", str(fpid)], check=False)
        if runtime.get("cp_netns"):
            subprocess.run(["pkill", "-f", f"^/usr/lib/frr/[a-z0-9]+ -N {name} "], check=False)
            subprocess.run(["ip", "netns", "del", runtime["cp_netns"]], check=False)
        sup = runtime.get("supervisor_pid")
        if sup and sup != os.getpid():
            subprocess.run(["kill", str(sup)], check=False)
    subprocess.run(["pkill", "-f", f"^/usr/lib/frr/[a-z0-9]+ -N {name} "], check=False)
    # pkill -f 正则不一定按上面工作，再按命令行精确扫一次；
    # 等进程真正退出（否则紧接着重启会撞 pid 文件锁），超时后 SIGKILL。
    for attempt in range(20):
        pids = _ne_pids(name)
        if not pids:
            break
        sig = "-KILL" if attempt >= 16 else "-TERM"
        for pid in pids:
            subprocess.run(["kill", sig, str(pid)], check=False, capture_output=True)
        time.sleep(0.5)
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
