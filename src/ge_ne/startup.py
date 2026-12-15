"""启动 / 停止一个虚拟化网元（一个版本，安全能力按 License 打开）。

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
from .profile import profile_for
from .services import start_background

FRR_DAEMONS = ["zebra", "staticd", "bgpd", "ospfd", "isisd", "bfdd", "ripd", "vrrpd"]
FRR_DAEMONS_MINIMAL = ["zebra", "staticd", "bgpd"]


def _frr_daemons() -> list[str]:
    if os.environ.get("NE_FRR_MINIMAL") == "1":
        return list(FRR_DAEMONS_MINIMAL)
    out = list(FRR_DAEMONS)
    try:
        from .profile import load_profile

        if load_profile(os.environ.get("NE_PROFILE", "routing")).on("ospfv3"):
            out.insert(out.index("ospfd") + 1, "ospf6d")  # OSPFv3 打开时才拉起 ospf6d
    except Exception:  # noqa: BLE001
        pass
    return out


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
            "  plugin af_xdp_plugin.so { enable }",
            "  plugin policer_plugin.so { enable }",
            "  plugin ping_plugin.so { enable }",
            # 运营商网关必备：IPsec（IKEv2）、ACL/有状态防火墙、NAT44、LLDP、LACP（Eth-Trunk）、VRRP
            "  plugin ipip_plugin.so { enable }",
            "  plugin gre_plugin.so { enable }",
            "  plugin ikev2_plugin.so { enable }",
            "  plugin dhcp_plugin.so { enable }",
            "  plugin acl_plugin.so { enable }",
            "  plugin nat_plugin.so { enable }",
            "  plugin nat64_plugin.so { enable }",
            "  plugin nat66_plugin.so { enable }",
            "  plugin lldp_plugin.so { enable }",
            "  plugin lacp_plugin.so { enable }",
            "  plugin vrrp_plugin.so { enable }",
            "  plugin urpf_plugin.so { enable }",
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
    # 转发核：NE_VPP_MAIN_CORE=1 NE_VPP_WORKERS=2-3（核号列表）。不设时单线程（主线程兼转发）
    workers = (os.environ.get("NE_VPP_WORKERS") or "").strip()
    if workers:
        extra += ["cpu {", f"  main-core {os.environ.get('NE_VPP_MAIN_CORE', '1')}",
                  f"  corelist-workers {workers}", "}"]
    # 物理口 dpdk 驱动：按 PCI 地址接管，命名成 host-geXXX
    if os.environ.get("NE_PORT_ATTACH") == "phys" and (os.environ.get("NE_PORT_DRIVER") or "") == "dpdk":
        from .ports import parse_interface

        devs = []
        for hw, pci in port_map():
            devs.append(f"  dev {pci} {{ name {parse_interface(hw)['vpp']} }}")
        extra += ["dpdk {", *devs, "}"]
        plugin_lines = [ln for ln in plugin_lines if "dpdk_plugin" not in ln]
        plugin_lines.insert(1, "  plugin dpdk_plugin.so { enable }")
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


def _start_frr(name: str, log_dir: Path) -> list:
    """legacy 模式：FRR 守护进程前台运行，由主程序托管（不再 -d 后台化，挂了能被发现）"""
    from .supervisor import Child

    children = []
    for daemon in _frr_daemons():
        log = log_dir / f"{daemon}.log"
        argv = [f"/usr/lib/frr/{daemon}", "-N", name, "--log", f"file:{log}", "--log-level", "info"]
        c = Child(daemon, argv, dict(os.environ), log_dir / f"{daemon}.stdout")
        c.spawn()
        children.append(c)
        time.sleep(0.15)
    return children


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


def _start_frr_cpbridge(name: str, log_dir: Path) -> list:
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
                     "ZVPP_CONF": paths["zvpp_conf"], "ZVPP_STATUS": paths["zvpp_status"],
                     # 有守护进程托管：zebra 与转发面断开后自行退出，由守护进程整组重启并全量重放
                     "NE_SUPERVISED": "1"})
    if not Path(paths["zvpp_conf"]).exists():
        Path(paths["zvpp_conf"]).write_text("# zebra_vpp: VRF / SRv6（由管理面生成）\n", encoding="utf-8")
    from .supervisor import Child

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
            # -l：监听地址，IPv4 与 IPv6 各一个（只给 0.0.0.0 时 IPv6 对等体连不进来，BGP4+ 建不起来）
            argv += ["-P", "0", "--limit-fds", "32768", "-l", "0.0.0.0", "-l", "::"]
            env.update({
                "LD_PRELOAD": f"{SHIM_LIB} {VCL_LIB}",
                "VCL_CONFIG": str(vcl),
                "LDP_SID_BIT": "12",
                "CPB_SHIM_PPOLL_TO_POLL": "1",
                "CPB_SHIM_TCP_SOFTOPTS": "1",
            })
        elif daemon in SHIM_DAEMONS:
            env["LD_PRELOAD"] = SHIM_LIB
        c = Child(daemon, ["ip", "netns", "exec", ns, *argv], env, log_dir / f"{daemon}.stdout")
        c.spawn()
        pids.append(c)
        time.sleep(0.3 if daemon == "zebra" else 0.15)
    return pids


def _wait_zebra_ports(name: str, count: int, timeout: float = 60) -> None:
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


ARP_AGE = 1200  # 动态 ARP / ND 老化时间（秒），与 VRP 缺省 20 分钟一致


def _neighbor_aging(backend) -> None:
    """转发面邻居表缺省不老化；设成与 VRP 一致的 20 分钟，display arp 的剩余时间才有意义"""
    for fam in ("ip4", "ip6"):
        try:
            backend.vpp(f"set ip neighbor-config {fam} age {ARP_AGE}")
        except Exception:  # noqa: BLE001
            pass


def _default_unreach(backend, table: int) -> None:
    """没有路由的报文回 ICMP / ICMPv6 目的不可达（与华为一致；转发面缺省是静默丢弃）。
    挂在缺省路由上，优先级低于路由协议下发的缺省路由；差错报文由转发面限速。"""
    tbl = f" table {table}" if table else ""
    for pfx in ("0.0.0.0/0", "::/0"):
        try:
            backend.vpp(f"ip route add {pfx}{tbl} via null-send-unreach")
        except Exception:  # noqa: BLE001  老版本转发面不支持时保持静默丢弃
            pass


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


def port_mac(linux: str, phys: bool = False) -> str:
    """VPP 接口的 MAC 必须稳定：热重启后 MAC 变了，邻居设备的 ARP 表要等老化才能恢复（运营商网络里可达数分钟）。
    物理口用网卡自己的 MAC；veth 口用网元名+接口名算出的固定本地管理地址。"""
    if phys:
        try:
            mac = Path(f"/sys/class/net/{linux}/address").read_text().strip()
            if mac and mac != "00:00:00:00:00:00":
                return mac
        except OSError:
            pass
    import hashlib

    h = hashlib.sha1(f"{os.environ.get('NE_NAME', '')}/{linux}".encode()).digest()
    return "02:fe:" + ":".join(f"{b:02x}" for b in h[:4])


def _same_netns_as_pid1() -> bool:
    try:
        return os.readlink("/proc/self/ns/net") == os.readlink("/proc/1/ns/net")
    except OSError:
        # 读不了 PID 1（受限内核/沙箱）：start-ne.sh 宿主机方式会传 NE_HOST_NETNS，据此判断不是容器
        return not os.environ.get("NE_HOST_NETNS")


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
    if mode == "phys":
        return _attach_phys(backend)
    for spec in all_ge_ports()[:limit]:
        linux = spec["linux"]
        peer = linux + tag
        if mode == "veth-host-peer":
            try:
                backend.ip("link", "add", linux, "type", "veth", "peer", "name", peer)
            except Exception as exc:
                if "File exists" not in str(exc):
                    raise
            # 热重启/主程序重启：veth 还在，宿主机侧那一端早已移出去（可能已接在网桥上），不能再动它
            here = subprocess.run(["ip", "link", "show", peer], capture_output=True, text=True)
            if here.returncode != 0:
                backend.ip("link", "set", linux, "up")
                created = backend.vpp(f"create host-interface name {linux} hw-addr {port_mac(linux)}").strip()
                if created and "unknown" in created.lower():
                    raise SystemExit(f"VPP 无法挂接 {linux}: {created}")
                if getattr(backend, "datapath", "") == DATAPATH_CPBRIDGE:
                    backend.vpp_ok(f"set interface mtu 1500 {spec['vpp']}")
                backend.vpp_ok(f"set interface state {spec['vpp']} up")
                continue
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
                # 热重启时对端可能已被移到别的命名空间/网桥，不在本地就不动它
                if subprocess.run(["ip", "link", "show", peer], capture_output=True).returncode == 0:
                    backend.ip("link", "set", peer, "up")
                mode = "veth-internal"
        backend.ip("link", "set", linux, "up")
        created = backend.vpp(f"create host-interface name {linux} hw-addr {port_mac(linux)}").strip()
        if created and "unknown" in created.lower():
            raise SystemExit(f"VPP 无法挂接 {linux}: {created}")
        if getattr(backend, "datapath", "") == DATAPATH_CPBRIDGE:
            # af_packet 默认上报 9000，与 veth 实际 MTU 不符会让 OSPF DBD 协商失败
            backend.vpp_ok(f"set interface mtu 1500 {spec['vpp']}")
        backend.vpp_ok(f"set interface state {spec['vpp']} up")
    return mode


def port_map() -> list[tuple[str, str]]:
    """NE_PORT_MAP="GE0/0/0=enp3s0,GE0/0/1=enp4s0"（dpdk 驱动时写 PCI 地址：GE0/0/0=0000:03:00.0）"""
    out = []
    for item in (os.environ.get("NE_PORT_MAP") or "").replace(";", ",").split(","):
        if "=" in item:
            hw, dev = item.split("=", 1)
            out.append((hw.strip(), dev.strip()))
    return out


def port_driver() -> str:
    d = (os.environ.get("NE_PORT_DRIVER") or "af_packet").strip().lower().replace("-", "_")
    if d not in ("af_packet", "af_xdp", "dpdk"):
        raise SystemExit(f"NE_PORT_DRIVER={d} 不支持，可选 af_packet / af_xdp / dpdk")
    return d


def _attach_phys(backend: LiveBackend) -> str:
    """生产部署：把物理网卡交给网元。

    af_packet：网卡移进网元 netns 并改名 geXXX，VPP 以 af_packet 收发（通用，任何网卡可用，单核约 1 Mpps 级）；
    af_xdp   ：同上，但用 AF_XDP（内核 5.4+，网卡驱动支持 XDP 时零拷贝，单核数 Mpps）；
    dpdk     ：网卡已绑定 vfio-pci，startup.conf 的 dpdk 段按 PCI 地址接管并命名为 host-geXXX
               （需要 vpp-plugin-dpdk 包，单核 10 Mpps 级）。
    三种方式 VPP 里的接口名都是 host-geXXX，上层配置、显示、cpbridge 完全一样。"""
    from .ports import parse_interface

    drv = port_driver()
    mapping = port_map()
    if not mapping:
        raise SystemExit("NE_PORT_ATTACH=phys 需要 NE_PORT_MAP，例如 GE0/0/0=enp3s0,GE0/0/1=enp4s0")
    for hw, dev in mapping:
        spec = parse_interface(hw)
        linux, vif = spec["linux"], spec["vpp"]
        if drv != "dpdk":
            host_ns = os.environ.get("NE_HOST_NETNS") or ""
            # 网卡在宿主机命名空间：移进网元 netns 并改名（已经在里面时这两步会失败，忽略）
            subprocess.run((["ip", "netns", "exec", host_ns] if host_ns else ["nsenter", "-t", "1", "-n"])
                           + ["ip", "link", "set", dev, "netns", str(os.getpid())], capture_output=True)
            subprocess.run(["ip", "link", "set", dev, "down"], capture_output=True)
            subprocess.run(["ip", "link", "set", dev, "name", linux], capture_output=True)
            backend.ip("link", "set", linux, "up")
            if drv == "af_packet":
                out = backend.vpp(f"create host-interface name {linux} hw-addr {port_mac(linux, phys=True)}")
            else:
                out = backend.vpp(f"create interface af_xdp host-if {linux} num-rx-queues all name {vif}")
            if not out.strip() or "error" in out.lower() or "unknown" in out.lower():
                raise SystemExit(f"VPP 无法接管 {dev}（{hw}，{drv}）：{out}")
        if getattr(backend, "datapath", "") == DATAPATH_CPBRIDGE and drv != "dpdk":
            backend.vpp_ok(f"set interface mtu 1500 {vif}")
        backend.vpp_ok(f"set interface state {vif} up")
    return f"phys-{drv}"


def _install_reboot_handler() -> None:
    """reboot 命令给主程序发 SIGUSR1：主循环看到后按启动配置整套重启（不是热重启，未保存的配置丢弃）。
    启动阶段就装好，免得信号在 Supervisor 接管前到达时按缺省动作把主程序杀掉。"""
    # 标志放在 lifecycle 模块里：本模块以 python -m 运行时是 __main__，Supervisor 再 import 会是另一份
    from .lifecycle import REBOOT_REQUEST

    def _on_usr1(signum, frame):  # noqa: ARG001
        REBOOT_REQUEST["pending"] = True
        REBOOT_REQUEST["why"] = "reboot command"

    def _on_usr2(signum, frame):  # noqa: ARG001
        # 软件升级 / 回退（install.sh upgrade|rollback 发）：原地热重启，换成新装的程序，按运行配置恢复；
        # 网络命名空间与业务口保留，未保存的配置不丢
        REBOOT_REQUEST["hot"] = True

    signal.signal(signal.SIGUSR1, _on_usr1)
    signal.signal(signal.SIGUSR2, _on_usr2)


CLI_FORMAT = 3  # 配置记录（applied_cli）的格式版本，随 state.json / 启动配置一起保存


def migrate_cli(cmds: list[str], fmt: int) -> list[str]:
    """把旧版本保存的配置记录转成当前语义，升级后业务不变。

    格式 1 → 2：旧版本接口上 isis enable 会同时使能 IPv4 和 IPv6 IS-IS（进程固定多拓扑），
    现在与华为一致分开配。转换：isis 进程下补 ipv6 enable topology ipv6，
    每条 isis enable N 后补 isis ipv6 enable N（之后若有 undo isis ipv6 enable 照常生效），
    undo isis enable 后补 undo isis ipv6 enable。
    格式 2 → 3：去掉旧的 telemetry sample-interval（只是写本地文件的占位，没有上报）；
    遥测改成华为 telemetry 视图下的订阅（sensor-group / destination-group / subscription）。
    同时去掉只在管理面模拟、报文不经过的功能（APN6、iFIT、ZTNA、IPS、ALG、DNS/DHCP 记录、TI-LFA 占位）及其视图里的命令；
    qos car 改成华为带方向的写法（旧的 qos car cir … 等价于 inbound）；NAT64/NAT66 改成新写法。"""
    out: list[str] = []
    skip_view = False
    for c in cmds:
        w = c.split()
        if fmt < 3:
            if skip_view:
                if w == ["quit"]:
                    skip_view = False
                    continue
                if w in (["return"],) or (w and w[0] in ("interface", "bgp", "isis", "ospf", "aaa")):
                    skip_view = False  # 没 quit 就离开了：这一行照常处理
                else:
                    continue
            if w[:2] == ["telemetry", "sample-interval"]:
                continue
            if w[:2] in (["apn", "instance"], ["ifit", "instance"], ["ztna", "policy"], ["ip", "pool"]):
                skip_view = True
                continue
            if w in (["ips", "enable"], ["alg", "enable"], ["dns", "resolve"], ["dhcp", "enable"], ["tilfa"],
                     ["srv6", "ti-lfa", "enable"], ["ip", "address", "dhcp-alloc"]) or w[:2] in (
                    ["dns", "server"], ["dhcp", "select"]):
                continue
            if w[:2] == ["qos", "car"] and len(w) > 2 and w[2] == "cir":
                c = "qos car inbound " + " ".join(w[2:])
            elif w[:2] == ["nat64", "pool"] and len(w) >= 3:
                c = "nat64 address-group 1 " + " ".join(w[2:])
            elif w[:2] == ["nat64", "prefix"] and len(w) == 3:
                c = c + " 96"
            elif w[:2] == ["nat66", "static"] and "external" in w:
                c = c.replace(" external ", " global ")
        out.append(c)
        if fmt >= 2:
            continue
        if len(w) == 2 and w[0] == "isis" and w[1].isdigit():
            out.append("ipv6 enable topology ipv6")
        elif w[:2] == ["isis", "enable"]:
            out.append("isis ipv6 enable" + (f" {w[2]}" if len(w) > 2 else ""))
        elif w[:3] == ["undo", "isis", "enable"]:
            out.append("undo isis ipv6 enable")  # 旧版本 undo isis enable 把 IPv4、IPv6 一起停
    return out


def load_startup(root: Path, node=None) -> dict:
    """读启动配置。文件损坏（保存时掉电等）时退回上一份 startup-config.json.bak 并告警，都坏了按出厂配置起，
    不能让网元因为一个坏文件反复启动失败。"""
    for name in ("startup-config.json", "startup-config.json.bak"):
        p = root / name
        if not p.exists():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if node is not None:
                node.raise_alarm("startup-config-corrupt", f"启动配置 {p.name} 损坏，已尝试上一份备份")
            continue
        if name.endswith(".bak") and node is not None:
            node.raise_alarm("startup-config-corrupt", "启动配置损坏，已按上一次保存的备份恢复，请检查后重新 save")
        return data
    return {}


def request_reboot(name: str) -> str:
    """兼容旧调用：按网元名通知重启。见 lifecycle.request_reboot。"""
    from . import lifecycle

    return lifecycle.request_reboot(lifecycle.root_of(name))


def start(profile_name: str, name: str, foreground: bool) -> None:
    if os.geteuid() != 0:
        raise SystemExit("启动网元需要 root（容器内默认 root，宿主机请用 sudo）")
    root = Path("/var/lib/whitebox") / name
    root.mkdir(parents=True, exist_ok=True)
    # 一个版本：安全能力按 License 打开，NE_PROFILE/--profile 不再决定版本
    profile, lic_note = profile_for(root, profile_name)
    if lic_note:
        print(f"License: {lic_note}", flush=True)
    log_dir = Path("/var/log/whitebox") / name
    log_dir.mkdir(parents=True, exist_ok=True)
    Path("/run/vpp").mkdir(parents=True, exist_ok=True)
    Path("/var/run/frr").mkdir(parents=True, exist_ok=True)
    from . import lifecycle

    # 从这一刻起 necli / SSH / Web 看到的是“正在启动”，配置恢复完成前不放人登录（与真实设备一致）
    lifecycle.mark(root, "starting", "拉起转发面与路由协议进程")
    if foreground:
        _install_reboot_handler()
    subprocess.run(["sysctl", "-w", "net.ipv4.ip_forward=1"], capture_output=True)
    subprocess.run(["sysctl", "-w", "net.ipv6.conf.all.forwarding=1"], capture_output=True)
    subprocess.run(["ip", "link", "set", "lo", "up"], check=False)

    sock = f"/run/vpp/{name}.sock"
    prefix = "".join(ch for ch in name if ch.isalnum())[:16] or "cpe"
    datapath = default_datapath()
    from .supervisor import Child, boot_id

    # 上一轮留下的进程（热重启 exec 后、主程序异常退出后）先清掉
    _kill_leftovers(name)
    conf = _write_vpp_startup(log_dir, sock, prefix, name, datapath)
    vpp = Child("vpp", ["vpp", "-c", str(conf)], dict(os.environ), log_dir / "vpp.stdout", critical=True)
    vpp.spawn()
    try:
        _wait_vpp(sock)
    except SystemExit:
        vpp.proc.kill()
        tail = (log_dir / "vpp.stdout").read_text(encoding="utf-8", errors="replace")[-2000:]
        if foreground and os.environ.get("NE_RECOVER") == "1":
            # 热重启路径上 VPP 起不来：不退出（退出就没人管了），记告警后隔一段时间整套再试。
            # systemd 托管时 Restart=always 也会兜底，这里保证容器/手工启动时同样自愈。
            n = int(os.environ.get("NE_RECOVER_TRY", "0")) + 1
            delay = min(60, 5 * n)
            _raise_alarm_file(root, "ne-start-fail", f"VPP 启动失败，第 {n} 次，{delay} 秒后重试：{tail[-300:]}")
            print(f"VPP 启动失败，{delay} 秒后重试（第 {n} 次）\n{tail}", flush=True)
            time.sleep(delay)
            env = dict(os.environ, NE_RECOVER="1", NE_RECOVER_TRY=str(n))
            import sys as _sys

            os.execvpe(_sys.executable, [_sys.executable, "-m", "ge_ne.startup", "start", "--profile", profile.name,
                                         "--name", name, "--foreground"], env)
        raise SystemExit(f"VPP 启动失败\n{tail}")

    # 进程已经在目标 netns 内，backend 不再套一层 ip netns。
    backend = LiveBackend(None, name, sock, datapath)
    port_mode = _create_ports(backend)
    if datapath == DATAPATH_CPBRIDGE:
        _default_unreach(backend, 0)
    _neighbor_aging(backend)
    _prepare_frr(name)
    if datapath == DATAPATH_CPBRIDGE:
        frr_pids = _start_frr_cpbridge(name, log_dir)
        _wait_vtysh(name)
        _wait_zebra_ports(name, _port_count())
    else:
        frr_pids = _start_frr(name, log_dir)
        _wait_vtysh(name)

    # 宿主机上的 necli 需要知道 netns 名字才能改接口（下面 runtime["netns"]）。容器内为空。
    runtime = {
        "version": __version__,
        "name": name,
        "profile": profile.name,
        "license": profile.license.serial if profile.license and profile.license.features else None,
        "netns": None if os.environ.get("NE_IN_CONTAINER") == "1" else name,
        "vpp_sock": sock,
        "frr": name,
        "vpp_pid": vpp.proc.pid,
        "frr_pids": [c.proc.pid for c in frr_pids],
        "boot_id": boot_id(),
        "clean_stop": False,
        "datapath": datapath,
        "cp_netns": cp_netns(name) if datapath == DATAPATH_CPBRIDGE else None,
        "supervisor_pid": os.getpid(),
        "port_attach": port_mode,
    }
    prev_rt = {}
    try:
        prev_rt = json.loads((root / "runtime.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    (root / "runtime.json").write_text(json.dumps(runtime, indent=2), encoding="utf-8")
    (root / "supervisor.pid").write_text(str(os.getpid()), encoding="utf-8")

    node = Node(profile, backend, str(root))
    if lic_note:
        node.raise_alarm("license-abnormal", lic_note)
        node.note(f"License: {lic_note}")
    else:
        node.clear_alarm("license-abnormal")
    # 物理口开机就在（与华为一致：display interface brief 能看到全部端口，没配置的也列出来）
    from .ports import parse_interface as _pi

    if os.environ.get("NE_PORT_ATTACH") == "phys":
        node.phys_ports = [_pi(_hw)["huawei"] for _hw, _dev in port_map()]
    else:
        node.phys_ports = [_spec["huawei"] for _spec in all_ge_ports()[:_port_count()]]
    for _p in node.phys_ports:
        node.ensure_if(_p)
    shell = Shell(node)
    startup_file = root / "startup-config.json"
    restored = False
    cmds = bootstrap_lines(profile.name, datapath)
    recover_file = root / "recover-config.json"
    source = "startup"
    cli_fmt = CLI_FORMAT
    run_fmt = CLI_FORMAT
    snap_aaa = None  # 恢复来源里的本地用户快照：回放后对一遍，旧版本没进配置记录的用户补回来
    saved = {}
    if os.environ.get("NE_FACTORY_RESET") != "1" and startup_file.exists():
        saved = load_startup(root, node)
        # 版本跟着 License 走：License 增减后配置照样恢复，没有 License 的安全配置恢复时报失败（有告警），不整份丢弃
        if saved.get("applied_cli"):
            cmds = list(saved["applied_cli"])
            cli_fmt = int(saved.get("cli_format") or 1)
            snap_aaa = saved.get("aaa")
            restored = True
    # 进程级恢复（不是开机）：用运行配置而不是启动配置，未保存的配置不丢
    # 恢厂只对"首次启动"有效：热重启/异常退出后的恢复一律按运行配置（否则带着 NE_FACTORY_RESET=1 的环境
    # 热重启会把配置全丢）
    if os.environ.get("NE_FACTORY_RESET") != "1" or os.environ.get("NE_RECOVER") == "1":
        run_cli, run_aaa = None, None
        if os.environ.get("NE_RECOVER") == "1" and recover_file.exists():
            _rec = json.loads(recover_file.read_text(encoding="utf-8"))
            run_cli = _rec.get("applied_cli")
            run_aaa = _rec.get("aaa")
            run_fmt = int(_rec.get("cli_format") or 1)
            source = "recover(hot-restart)"
        elif prev_rt.get("boot_id") == boot_id() and prev_rt.get("clean_stop") is False \
                and (root / "state.json").exists():
            try:
                st = json.loads((root / "state.json").read_text(encoding="utf-8"))
                run_cli = st.get("applied_cli")
                run_aaa = st.get("aaa")
                run_fmt = int(st.get("cli_format") or 1)
                source = "recover(unclean-exit)"
            except ValueError:
                pass
        if run_cli:
            cmds = list(run_cli)
            cli_fmt = run_fmt
            snap_aaa = run_aaa or snap_aaa
            restored = True
    if restored and cli_fmt < CLI_FORMAT:
        cmds = migrate_cli(cmds, cli_fmt)
        node.note(f"migrated saved config from cli_format {cli_fmt} to {CLI_FORMAT}")
    total = len([c for c in cmds if c.strip() and not c.strip().startswith(("#", "!"))])
    lifecycle.mark(root, "restoring", f"0/{total}（{source if restored else 'factory'}）")

    def _progress(done: int) -> None:
        lifecycle.mark(root, "restoring", f"{done}/{total}（{source if restored else 'factory'}）")

    text = shell.run_lines(cmds, source="startup", progress=_progress)
    (log_dir / "bootstrap.log").write_text(text or "", encoding="utf-8")
    errors = [ln for ln in (text or "").splitlines() if ln.startswith("Error:")]
    if errors:
        # 与华为一致：启动配置里个别命令失败不影响其余配置生效；记告警，详情在 bootstrap.log
        node.raise_alarm("config-restore-partial",
                         f"{'恢复' if restored else '初始'}配置有 {len(errors)} 条命令执行失败，见 {log_dir}/bootstrap.log")
    else:
        node.clear_alarm("config-restore-partial")
    if not restored:
        node.write_startup()
    else:
        node.note(f"restored config from {source}")
    node.clear_alarm("ne-start-fail")
    os.environ.pop("NE_RECOVER_TRY", None)
    if recover_file.exists():
        recover_file.unlink()
    from .mgmt import ensure_credentials

    ensure_credentials(root)
    try:
        node.backend.frr_set(f"hostname {node.sysname}")
    except Exception:
        pass
    from .mgmtcli import bootstrap_admin, restore_missing_users

    if restored:
        back = restore_missing_users(node, snap_aaa)
        if back:
            node.note(f"restored local-user not in applied_cli: {', '.join(back)}")

    # 没有任何本地用户时，用 mgmt.user / mgmt.password 建 15 级管理员（SSH/NETCONF/Web 共用）
    if bootstrap_admin(node, (root / "mgmt.user").read_text(encoding="utf-8").strip(),
                       (root / "mgmt.password").read_text(encoding="utf-8").strip()):
        node.note("bootstrap local-user from mgmt.password")
    # 融合：从这里起本网元只有这一份运行配置。SSH/NETCONF/Web/SNMP 在本进程里共享它，necli 经管理通道接进来
    from . import hub

    _hub = hub.register(name, node)
    try:
        hub.serve(_hub)
    except OSError as exc:
        node.raise_alarm("mgmt-bus-fail", f"管理通道建立失败：{exc}；necli 将退回直接读写配置")
    start_background(name, root, profile.name, profile.is_security)
    pw = (root / "mgmt.password").read_text(encoding="utf-8").strip()
    user = (root / "mgmt.user").read_text(encoding="utf-8").strip()
    from .mgmt import web_port

    print(f"mgmt https://0.0.0.0:{web_port()} user={user} password_file={root / 'mgmt.password'}")
    del pw
    print(f"started {name} profile={profile.name} vpp={sock} frr=-N {name}", flush=True)
    restored_note = f"{len(cmds)} 条配置，{len(errors)} 条失败" if errors else f"{len(cmds)} 条配置"
    lifecycle.mark(root, "ready", f"配置已恢复（{source if restored else 'factory'}，{restored_note}）")
    node.note(f"NE ready: config recovered from {source if restored else 'factory'}")
    try:
        from .oam import syslog

        syslog(root, "notification", "SYSTEM",
               f"The system is ready. (ConfigSource={source if restored else 'factory'}, Commands={len(cmds)}, "
               f"Failed={len(errors)})")
    except Exception:  # noqa: BLE001
        pass
    if not foreground:
        return
    from .supervisor import Supervisor

    import sys as _sys

    recover_argv = [_sys.executable, "-m", "ge_ne.startup", "start", "--profile", profile.name, "--name", name,
                    "--foreground"]
    sup = Supervisor(name, root, log_dir, profile.name, vpp, frr_pids, sock, recover_argv)
    try:
        sup.run()
    except SystemExit:
        pass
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
        elif prog == "snmpd" and f"/var/lib/whitebox/{name}/snmpd.conf" in args:
            # 主程序管理的 snmpd 在管理命名空间里；主程序异常退出时它会成为孤儿并占住端口
            out.append(int(f[0]))
    return out


def _raise_alarm_file(root: Path, key: str, text: str) -> None:
    """主程序还没建好 Node 时也要能记告警（直接写 alarms.json）"""
    try:
        from . import alarms

        alarms.raise_(root, key, text, "critical")
    except (OSError, ValueError):
        pass


def _kill_leftovers(name: str) -> None:
    """杀掉本网元残留的 VPP/FRR 进程（不删命名空间、不动接口）"""
    for attempt in range(12):
        pids = _ne_pids(name)
        if not pids:
            return
        sig = "-KILL" if attempt >= 6 else "-TERM"
        for pid in pids:
            subprocess.run(["kill", sig, str(pid)], check=False, capture_output=True)
        time.sleep(0.5)


def stop(name: str) -> None:
    from . import lifecycle

    root = Path("/var/lib/whitebox") / name
    if root.exists():
        lifecycle.mark(root, "stopping")
    runtime_path = root / "runtime.json"
    if runtime_path.exists():
        runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
        # 正常停止：下次启动按启动配置（与设备重启一致）
        runtime["clean_stop"] = True
        runtime_path.write_text(json.dumps(runtime, indent=2), encoding="utf-8")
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
    if root.exists():
        lifecycle.mark(root, "stopped", "正常停止", pid=0)
        try:
            (root / "mgmt.sock").unlink()  # 管理通道随主程序消失
        except FileNotFoundError:
            pass
    print(f"stopped {name}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="启动数联 CPE 虚拟化网元")
    parser.add_argument("action", choices=["start", "stop"])
    parser.add_argument("--profile", default=os.environ.get("NE_PROFILE", "routing"),
                        help="已不决定版本（安全能力看 License），只用于缺省网元名 cpe-<profile>")
    parser.add_argument("--name", default=os.environ.get("NE_NAME", ""))
    parser.add_argument("--foreground", action="store_true")
    args = parser.parse_args(argv)
    name = args.name or f"cpe-{args.profile}"
    if args.action == "start":
        if not args.foreground or os.environ.get("NE_NO_RETRY") == "1":
            start(args.profile, name, args.foreground)
            return 0
        try:
            start(args.profile, name, args.foreground)
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            if isinstance(exc, SystemExit) and exc.code in (0, None):
                raise
            # 启动/热重启过程中失败：主程序不退出了事（退出就没人管），记告警，退避后整套重来。
            # 用运行配置恢复（NE_RECOVER=1），未保存的配置不丢。systemd 托管时 Restart=always 是第二道保险。
            n = int(os.environ.get("NE_RECOVER_TRY", "0")) + 1
            delay = min(60, 5 * n)
            root = Path("/var/lib/whitebox") / name
            _raise_alarm_file(root, "ne-start-fail", f"网元启动失败（第 {n} 次），{delay} 秒后重试：{exc}"[:500])
            from . import lifecycle

            lifecycle.mark(root, "starting", f"启动失败（第 {n} 次），{delay} 秒后重试")
            print(f"启动失败（第 {n} 次），{delay} 秒后重试：{exc}", flush=True)
            _kill_leftovers(name)
            time.sleep(delay)
            env = dict(os.environ, NE_RECOVER="1", NE_RECOVER_TRY=str(n))
            env.pop("NE_FACTORY_RESET", None)
            import sys as _sys

            os.execvpe(_sys.executable, [_sys.executable, "-m", "ge_ne.startup", "start", "--profile", args.profile,
                                         "--name", name, "--foreground"], env)
    else:
        stop(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
