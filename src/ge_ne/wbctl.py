"""wbctl：白盒网元的统筹管理工具（宿主机上用，root）。

网元由多个开源组件拼成（VPP 转发、FRR 各路由守护进程、Net-SNMP、Python 运行库、本项目的合一插件与管理面），
任何一个组件版本不配套、被系统包管理器单独升级、缺库、被别的服务抢端口，都会让网元出问题。
这个工具把它们当成一台设备统一看、统一查、统一收集：

  wbctl init <网元> --ports GE0/0/0=enp3s0,GE0/0/1=enp4s0 [--driver af_packet|af_xdp|dpdk] [--workers 2-3]
                                     生成 /etc/whitebox-ne/<网元>.env（检查网卡存在、没被占用、不是管理口），--enable 顺带开机自启
  wbctl list                         本机全部网元：运行阶段、主程序、运行时长、systemd、软件版本、License
  wbctl status <网元>                 组件表（模块、组件、PID、状态、重启次数、CPU、内存）、管理服务、告警、一致性
  wbctl versions [--json]            组件版本清单：安装包期望版本 vs 本机实际版本，不配套的标出来
  wbctl verify                       安装文件完整性：按安装包清单逐个校验 sha256
  wbctl doctor [网元]                 环境与安装体检（系统、内核、依赖库、插件、端口、服务冲突、磁盘、组件配套……）
  wbctl diag <网元> [-o 文件]         一键收集诊断包（配置里的口令、密钥、团体名脱敏）
  wbctl logs <网元> [组件] [-n 行数] [-f]   看组件日志（vpp、zebra、bgpd……、supervisor、bootstrap、audit）
  wbctl start|stop|restart <网元>      有 systemd 单元走 systemd，否则走脚本
  wbctl restart <网元> --component <组件> [--yes]   只重启一个组件，由主程序按守护规则拉起并恢复配置

退出码：doctor 有 FAIL 返回 2、只有 WARN 返回 1、全通过 0；其他命令出错返回非 0。
"""

from __future__ import annotations

import argparse
import datetime
import glob
import hashlib
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from pathlib import Path

STATE = Path(os.environ.get("NE_STATE_BASE", "/var/lib/whitebox"))
LOGS = Path("/var/log/whitebox")
INSTALL = Path(os.environ.get("NE_INSTALL_DIR", "/opt/whitebox-ne"))
UNIT = Path("/etc/systemd/system/whitebox-ne@.service")
ENV_DIR = Path("/etc/whitebox-ne")

# 组件 -> 网元模块名（与 display process 一致）
MODULE = {"vpp": "FWD", "zebra": "RM", "staticd": "STATIC", "bgpd": "BGP", "ospfd": "OSPF", "ospf6d": "OSPFv3",
          "isisd": "ISIS", "bfdd": "BFD", "ripd": "RIP", "ripngd": "RIPng"}
FRR_DAEMONS = ["zebra", "staticd", "bgpd", "ospfd", "ospf6d", "isisd", "bfdd", "ripd"]
# 合一模式用到的 VPP 插件（缺了对应功能就不能用）
VPP_PLUGINS = ["cpbridge", "af_packet", "af_xdp", "policer", "ping", "ipip", "gre", "ikev2", "dhcp", "acl", "nat",
               "nat64", "nat66", "lldp", "lacp", "vrrp", "urpf"]
# IPsec 加解密引擎（vpp-crypto-engines 包）
CRYPTO_ENGINES = ["native", "openssl"]
# 期望的组件版本（安装包清单没有时用这里；打包时 tools/gen_manifest.py 写出带 sha256 的完整清单）
EXPECT = {"vpp": "26.10", "frr": "8.4.4", "net-snmp": "5.9", "python": "3.12", "kernel": "5.4"}
# 网元默认要用的管理端口（宿主机方式下与宿主机共用网络，容易和系统服务冲突）
PORTS = {22: "SSH（ssh server port 缺省）", 830: "NETCONF", 8080: "Web/REST", 161: "SNMP（UDP）", 9095: "Prometheus /metrics"}

_C = sys.stdout.isatty()


def _color(s: str, code: str) -> str:
    return f"\033[{code}m{s}\033[0m" if _C else s


def run(argv: list[str], timeout: float = 10, ns: str = "") -> tuple[int, str]:
    if ns:
        argv = ["ip", "netns", "exec", ns, *argv]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()
    except FileNotFoundError:
        return 127, f"{argv[0]}: 未安装"
    except subprocess.TimeoutExpired:
        return 124, f"{' '.join(argv)}: 超时"


def _json(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def nes() -> list[str]:
    out = []
    for d in sorted(STATE.glob("*")):
        if d.is_dir() and ((d / "state.json").exists() or (d / "lifecycle.json").exists()):
            out.append(d.name)
    return out


def _phase(name: str) -> dict:
    from . import lifecycle

    try:
        return lifecycle.state(STATE / name)
    except Exception:  # noqa: BLE001
        return {}


def _vpp_sock(name: str) -> str:
    return f"/run/vpp/{name}.sock"


def _systemd_state(name: str) -> str:
    if not UNIT.exists() or not shutil.which("systemctl"):
        return "-"
    rc, out = run(["systemctl", "is-active", f"whitebox-ne@{name}"], timeout=5)
    rc2, en = run(["systemctl", "is-enabled", f"whitebox-ne@{name}"], timeout=5)
    return f"{out or '-'}/{en or '-'}"


def _fmt_dur(sec: float) -> str:
    sec = int(sec)
    d, sec = divmod(sec, 86400)
    h, sec = divmod(sec, 3600)
    m, _ = divmod(sec, 60)
    return f"{d}d{h:02d}h{m:02d}m" if d else f"{h}h{m:02d}m"


# ---------------------------------------------------------------- list / status


def cmd_list(a) -> int:
    rows = [("NE", "Phase", "Supervisor", "Uptime", "systemd", "Version", "Edition")]
    for n in nes():
        st = _phase(n)
        root = STATE / n
        proc = _json(root / "process.json")
        pid = proc.get("supervisor_pid")
        up = "-"
        if st.get("started") and st.get("phase") not in ("stopped", "absent"):
            try:
                up = _fmt_dur(time.time() - float(st["started"]))
            except (TypeError, ValueError):
                pass
        lic = _edition(root)
        ver = (INSTALL / "VERSION").read_text().strip() if (INSTALL / "VERSION").exists() else _mgmt_version()
        rows.append((n, st.get("phase", "absent"), str(pid) if pid and _alive(pid) else "-", up, _systemd_state(n),
                     ver, lic))
    if len(rows) == 1:
        print("本机没有网元（/var/lib/whitebox 下为空）")
        return 0
    _table(rows)
    return 0


def _edition(root: Path) -> str:
    try:
        from .license import evaluate

        st = evaluate(root)
        if "security" in st.features:
            return "安全款" + ("（宽限期）" if st.status == "grace" else "")
        return "基础款" if st.status == "none" else f"基础款（License {st.status}）"
    except Exception:  # noqa: BLE001
        return "-"


def _table(rows: list[tuple]) -> None:
    w = [max(_w(str(r[i])) for r in rows) for i in range(len(rows[0]))]
    for k, r in enumerate(rows):
        print("  ".join(str(c) + " " * (w[i] - _w(str(c))) for i, c in enumerate(r)).rstrip())
        if k == 0:
            print("  ".join("-" * x for x in w))


def _w(s: str) -> int:
    return sum(2 if ord(ch) > 0x2E80 else 1 for ch in s)


def _proc_usage(pids: list[int], gap: float = 0.5) -> dict[int, tuple[float, int]]:
    """{pid: (CPU%, RSS KB)}，两次采样算 CPU"""
    def ticks(pid):
        try:
            f = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            return int(f[11]) + int(f[12])
        except (OSError, IndexError, ValueError):
            return None

    t0 = {p: ticks(p) for p in pids}
    time.sleep(gap)
    hz = os.sysconf("SC_CLK_TCK")
    out = {}
    for p in pids:
        t1 = ticks(p)
        rss = 0
        try:
            m = re.search(r"VmRSS:\s+(\d+)", Path(f"/proc/{p}/status").read_text())
            rss = int(m.group(1)) if m else 0
        except OSError:
            pass
        cpu = 100.0 * (t1 - t0[p]) / hz / gap if t1 is not None and t0.get(p) is not None else 0.0
        out[p] = (cpu, rss)
    return out


def cmd_status(a) -> int:
    n = a.ne
    root = STATE / n
    if not root.exists():
        print(f"网元 {n} 不存在")
        return 1
    st = _phase(n)
    proc = _json(root / "process.json")
    print(f"网元 {n}  阶段：{st.get('phase', 'absent')} {st.get('detail', '')}  systemd：{_systemd_state(n)}")
    print(f"主程序 PID {proc.get('supervisor_pid', '-')}  启动于 {proc.get('since', '-')}  更新 {proc.get('updated', '-')}")
    kids = proc.get("children") or []
    pids = [c["pid"] for c in kids if c.get("pid")]
    if not os.environ.get("WBCTL_NO_SAMPLE"):
        use = _proc_usage(pids)
    else:
        use = {}
    rows = [("Module", "Component", "PID", "State", "Uptime", "Restarts", "5min", "CPU%", "RSS(MB)", "LastExit")]
    for c in kids:
        cpu, rss = use.get(c.get("pid"), (0.0, 0))
        rows.append((MODULE.get(c["name"], c["name"]), c["name"], c.get("pid") or "-", c.get("state"),
                     _fmt_dur(c.get("uptime") or 0), c.get("restarts", 0), c.get("restarts_5min", 0),
                     f"{cpu:.0f}", f"{rss / 1024:.0f}", c.get("last_exit") or "-"))
    _table(rows)
    print()
    for t in proc.get("threads") or []:
        print(f"  {t['name']}{' ' * (18 - _w(t['name']))} {t['state']}")
    al = _json(root / "alarms.json")
    print(f"\n活动告警 {len(al)} 条" + ("：" + "；".join(f"{k}({v.get('severity')})" for k, v in al.items()) if al else ""))
    tm = _json(root / "telemetry-status.json")
    if tm:
        print("遥测上报：" + "；".join(f"{k.replace('|', ' -> ', 1)} {v.get('state')} 已发 {v.get('sent', 0)}"
                                    for k, v in tm.items()))
    ev = proc.get("events") or []
    if ev:
        print("\n最近事件：")
        for e in ev[-8:]:
            print(f"  {e}")
    return 0


# ---------------------------------------------------------------- versions / verify


def _manifest() -> dict:
    for p in (INSTALL / "COMPONENTS.json", Path(__file__).resolve().parents[2] / "packaging" / "components.json"):
        d = _json(p)
        if d:
            return d
    return {}


def _mgmt_version() -> str:
    from . import __version__

    return __version__


def _first(rc_out: tuple[int, str], pat: str = "") -> str:
    rc, out = rc_out
    if rc == 127 or not out:
        return ""
    line = out.splitlines()[0]
    if pat:
        m = re.search(pat, out)
        return m.group(1) if m else line
    return line


def _dpkg_ver(pkg: str) -> str:
    rc, out = run(["dpkg-query", "-W", "-f=${Version}", pkg], timeout=5)
    return out if rc == 0 else ""


def _pymod(mod: str) -> str:
    try:
        m = __import__(mod)
        return getattr(m, "__version__", "") or "已安装"
    except Exception:  # noqa: BLE001
        return ""


def actual_versions() -> dict:
    v = {}
    v["vpp"] = _first(run(["vpp", "--version"]), r"(\d+\.\d+(?:\.\d+)?(?:-release)?)") or _dpkg_ver("vpp")
    v["vpp-deb"] = _dpkg_ver("vpp")
    v["frr"] = _first(run(["/usr/lib/frr/zebra", "-v"]), r"version (\S+)")
    v["net-snmp"] = _first(run(["snmpd", "-v"]), r"version:\s*(\S+)")
    v["python"] = sys.version.split()[0]
    for mod, key in (("paramiko", "paramiko"), ("cryptography", "cryptography"), ("grpc", "grpcio"),
                     ("ncclient", "ncclient")):
        v[key] = _pymod(mod)
    v["kernel"] = os.uname().release
    v["iproute2"] = _first(run(["ip", "-V"]), r"iproute2-([\w.]+)")
    v["whitebox-ne"] = (INSTALL / "VERSION").read_text().strip() if (INSTALL / "VERSION").exists() else _mgmt_version()
    return v


def _ver_ok(want: str, have: str) -> bool:
    if not want:
        return True
    if not have:
        return False
    return have.startswith(want) or have.split("-")[0].startswith(want)


def version_report() -> list[tuple[str, str, str, str, str]]:
    man = _manifest()
    exp = dict(EXPECT)
    exp.update({k: v for k, v in (man.get("versions") or {}).items() if v})
    have = actual_versions()
    rows = []
    roles = {"vpp": "转发面（FWD）", "frr": "路由协议（RM/BGP/OSPF/IS-IS…）", "net-snmp": "SNMP 代理",
             "python": "管理面解释器", "paramiko": "SSH/NETCONF 传输", "cryptography": "加密库",
             "grpcio": "Telemetry gRPC 上报", "ncclient": "NETCONF 验收工具（可选）", "kernel": "内核",
             "iproute2": "网络命名空间/接口", "whitebox-ne": "管理面与合一插件", "vpp-deb": "VPP 软件包"}
    for k in ("whitebox-ne", "vpp", "vpp-deb", "frr", "net-snmp", "python", "paramiko", "cryptography", "grpcio",
              "ncclient", "kernel", "iproute2"):
        want, got = exp.get(k, ""), have.get(k, "")
        if k == "kernel":
            ok = _kernel_ge(got, want)
        elif k in ("paramiko", "cryptography", "grpcio", "ncclient", "iproute2", "whitebox-ne", "vpp-deb"):
            ok = bool(got) if not want else _ver_ok(want, got)
        else:
            ok = _ver_ok(want, got)
        state = "OK" if ok else ("缺失" if not got else "不配套")
        if k == "ncclient" and not got:
            state = "可选"
        rows.append((k, roles.get(k, ""), want or "-", got or "-", state))
    return rows


def _kernel_ge(have: str, want: str) -> bool:
    def t(x):
        return tuple(int(p) for p in re.findall(r"\d+", x)[:2]) or (0,)
    return bool(have) and t(have) >= t(want or "0")


def cmd_versions(a) -> int:
    rows = version_report()
    if a.json:
        print(json.dumps([dict(zip(("component", "role", "expected", "actual", "state"), r)) for r in rows],
                         ensure_ascii=False, indent=2))
    else:
        _table([("Component", "Role", "Expected", "Actual", "State")] + rows)
    return 0 if all(r[4] in ("OK", "可选") for r in rows) else 1


def cmd_verify(a) -> int:
    man = _manifest()
    files = man.get("files") or {}
    if not files:
        print("没有安装包清单（/opt/whitebox-ne/COMPONENTS.json），无法逐文件校验；用离线包安装后再执行")
        return 1
    bad = 0
    for path, want in sorted(files.items()):
        p = Path(path)
        if not p.exists():
            print(f"缺失  {path}")
            bad += 1
            continue
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        if h != want:
            print(f"被改动 {path}")
            bad += 1
    print(f"校验 {len(files)} 个文件：{'全部一致' if not bad else f'{bad} 个异常'}")
    return 0 if not bad else 2


# ---------------------------------------------------------------- doctor


class Report:
    def __init__(self):
        self.items: list[tuple[str, str, str, str]] = []

    def add(self, level: str, item: str, detail: str = "", hint: str = "") -> None:
        self.items.append((level, item, detail, hint))

    def ok(self, item, detail="", hint=""):
        self.add("PASS", item, detail)

    def warn(self, item, detail="", hint=""):
        self.add("WARN", item, detail, hint)

    def fail(self, item, detail="", hint=""):
        self.add("FAIL", item, detail, hint)

    def show(self) -> int:
        col = {"PASS": "32", "WARN": "33", "FAIL": "31"}
        for lv, item, detail, hint in self.items:
            print(f"{_color(lv, col[lv])}  {item}" + (f"：{detail}" if detail else ""))
            if hint and lv != "PASS":
                print(f"      处理：{hint}")
        nf = sum(1 for i in self.items if i[0] == "FAIL")
        nw = sum(1 for i in self.items if i[0] == "WARN")
        print(f"\n体检 {len(self.items)} 项：通过 {len(self.items) - nf - nw}，警告 {nw}，失败 {nf}")
        return 2 if nf else (1 if nw else 0)


def _port_owner(port: int, udp: bool = False) -> str:
    rc, out = run(["ss", "-H", "-lnp" + ("u" if udp else "t"), f"sport = :{port}"], timeout=5)
    if rc != 0 or not out:
        return ""
    m = re.search(r'users:\(\("([^"]+)",pid=(\d+)', out)
    return f"{m.group(1)}(pid {m.group(2)})" if m else "占用"


def doctor(ne: str | None = None) -> Report:
    r = Report()
    # 1. 系统
    osr = Path("/etc/os-release").read_text() if Path("/etc/os-release").exists() else ""
    if 'VERSION_ID="24.04"' in osr:
        r.ok("操作系统", "Ubuntu 24.04")
    else:
        r.warn("操作系统", (re.search(r'PRETTY_NAME="([^"]+)"', osr) or [None, "未知"])[1],
               "安装包按 Ubuntu 24.04 构建，其他发行版未验证")
    arch_pkg = (INSTALL / "ARCH").read_text().strip() if (INSTALL / "ARCH").exists() else ""
    rc, arch = run(["dpkg", "--print-architecture"], timeout=5)
    if arch_pkg and arch_pkg != arch:
        r.fail("CPU 架构", f"安装的是 {arch_pkg}，本机是 {arch}", f"换用 whitebox-ne-offline-*-{arch}.tar.gz")
    else:
        r.ok("CPU 架构", arch)
    ncpu = os.cpu_count() or 1
    (r.ok if ncpu >= 2 else r.warn)("CPU 核数", str(ncpu), "VPP 主线程轮询会占满 1 个核，至少 2 核")
    mi = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, v = line.split(":", 1)
        mi[k] = int(v.split()[0])
    tot = mi.get("MemTotal", 0) // 1024
    n_ne = max(1, len([x for x in nes() if _phase(x).get("phase") in ("ready", "starting", "restoring")]))
    need = 1024 * n_ne
    (r.ok if tot >= need else r.warn)("内存", f"{tot} MB（运行中网元 {n_ne} 台，每台建议 ≥1 GB）",
                                      "内存不够时 VPP 主堆分配失败、网元起不来")
    kv = os.uname().release
    (r.ok if _kernel_ge(kv, "5.4") else r.warn)("内核", kv, "af_xdp 需要 5.4 以上")
    if Path("/proc/net/packet").exists():
        r.ok("af_packet", "内核支持（业务口 af_packet 方式）")
    else:
        r.fail("af_packet", "内核没有 AF_PACKET", "modprobe af_packet")
    # 2. 组件版本配套
    for k, role, want, got, state in version_report():
        if state == "OK":
            r.ok(f"组件 {k}", f"{got}（{role}）")
        elif state == "可选":
            r.ok(f"组件 {k}", "未安装（可选）")
        elif k == "grpcio":
            r.warn(f"组件 {k}", f"{state}：{got or '-'}", "Telemetry 上报需要 python3-grpcio（离线包已带，"
                   "按系统自带 python3 安装；当前解释器不是系统自带的时用 NE_PYTHON 指定）")
        elif k == "python":
            r.warn(f"组件 {k}", f"期望 {want}，实际 {got}（{sys.executable}）",
                   "网元与离线包里的 Python 运行库按 Ubuntu 24.04 自带的 python3.12 配套；"
                   "python3 被换成别的版本时在 /etc/whitebox-ne/<网元>.env 里设 NE_PYTHON=/usr/bin/python3.12")
        else:
            r.fail(f"组件 {k}", f"期望 {want}，实际 {got or '未安装'}",
                   "用离线包重新安装（sudo ./install.sh host）；不要单独用 apt 升级 VPP/FRR")
    # 3. 二进制、模块、依赖库
    for b in ["/usr/bin/vpp", "/usr/bin/vppctl", "/usr/bin/vtysh"] + [f"/usr/lib/frr/{d}" for d in FRR_DAEMONS]:
        if not os.access(b, os.X_OK):
            r.fail("程序文件", f"{b} 不存在或不可执行", "sudo ./install.sh host")
            break
    else:
        r.ok("程序文件", "vpp、vppctl、vtysh、FRR 守护进程齐全")
    libs = ["/usr/lib/frr/modules/zebra_vpp.so", "/usr/lib/frr/libcpb_shim.so"]
    pdir = (glob.glob("/usr/lib/*-linux-gnu/vpp_plugins") or [""])[0]
    if pdir:
        libs.append(f"{pdir}/cpbridge_plugin.so")
    miss = []
    for so in libs:
        if not Path(so).exists():
            r.fail("合一组件", f"缺 {so}", "sudo ./install.sh host")
            continue
        rc, out = run(["ldd", so], timeout=10)
        miss += [f"{Path(so).name}: {ln.split()[0]}" for ln in out.splitlines() if "not found" in ln]
    if miss:
        r.fail("依赖库", "；".join(miss[:5]), "离线包 host/debs 里的运行库没装全，重新执行 install.sh host")
    else:
        r.ok("依赖库", "zebra_vpp、shim、cpbridge 插件的依赖库齐全")
    if pdir:
        lack = [p for p in VPP_PLUGINS if not Path(f"{pdir}/{p}_plugin.so").exists()]
        edir = pdir.replace("vpp_plugins", "vpp_crypto_engines")
        lack += [f"{e}_crypto_engine" for e in CRYPTO_ENGINES if not Path(f"{edir}/{e}_crypto_engine.so").exists()]
        if lack:
            r.fail("VPP 插件", "缺 " + ", ".join(lack), "安装 vpp-plugin-core / vpp-crypto-engines（离线包已带）")
        else:
            r.ok("VPP 插件", f"{len(VPP_PLUGINS)} 个转发插件与 IPsec 加解密引擎齐全")
    else:
        r.fail("VPP 插件", "没有 vpp_plugins 目录", "sudo ./install.sh host")
    # 4. 防止系统包管理器单独升级（版本不配套的头号原因）
    rc, held = run(["apt-mark", "showhold"], timeout=10)
    want_hold = [p for p in ("vpp", "vpp-plugin-core", "libvppinfra") if _dpkg_ver(p)]
    nohold = [p for p in want_hold if p not in held.split()]
    if nohold:
        r.warn("软件包锁定", "未锁定：" + ", ".join(nohold),
               "apt-mark hold " + " ".join(nohold) + "（install.sh host 会自动锁定；升级只用新离线包）")
    elif want_hold:
        r.ok("软件包锁定", "VPP 软件包已锁定，系统升级不会单独动它")
    if _dpkg_ver("frr"):
        r.fail("发行版 FRR", "装了发行版 frr 包，会覆盖本产品带补丁的 FRR", "dpkg -r frr-pythontools frr，然后重装离线包")
    # 5. 服务冲突
    for svc, why in (("frr", "会与网元的 FRR 抢 /usr/lib/frr、/etc/frr"), ("vpp", "网元自己拉起 VPP"),
                     ("snmpd", "会抢 UDP 161")):
        rc, out = run(["systemctl", "is-active", svc], timeout=5)
        if out.strip() == "active":
            r.fail("服务冲突", f"系统服务 {svc} 在运行（{why}）", f"systemctl disable --now {svc}")
    rc, grp = run(["id", "-nG", "root"], timeout=5)
    if "frrvty" not in grp.split():
        r.fail("用户组", "root 不在 frrvty 组，FRR 守护进程起不来", "usermod -a -G frrvty root")
    else:
        r.ok("用户组", "frr / frrvty 正常")
    # 6. 端口
    mine = set()
    for x in nes():
        p = _json(STATE / x / "process.json").get("supervisor_pid")
        if p:
            mine.add(str(p))
    for port, what in PORTS.items():
        owner = _port_owner(port, udp=(port == 161))
        if owner and not any(f"pid {p})" in owner for p in mine) and "python" not in owner:
            r.warn("端口", f"{port}（{what}）被 {owner} 占用",
                   "宿主机方式下网元与宿主机共用管理网：换网元端口（如 ssh server port 2222）或停掉占用的服务")
    # 7. systemd
    if UNIT.exists():
        r.ok("systemd 单元", str(UNIT))
    else:
        r.warn("systemd 单元", "没装 whitebox-ne@.service", "sudo ./install.sh host（生产环境用 systemd 守护与开机自启）")
    # 8. 磁盘与日志
    from .housekeeping import disk_usage

    for d in (STATE, LOGS):
        if d.exists():
            pct, free = disk_usage(d)
            lv = r.ok if pct < 85 else (r.warn if pct < 95 else r.fail)
            lv("磁盘", f"{d} 所在分区已用 {pct}%，剩 {free // (1024 * 1024)} MB", "清理磁盘；日志由主程序按大小自动轮转")
    big = []
    for f in glob.glob(str(LOGS / "*" / "*")) + glob.glob(str(STATE / "*" / "*.log")):
        try:
            if os.path.getsize(f) > 100 * 1024 * 1024:
                big.append(f"{f}({os.path.getsize(f) // (1024 * 1024)}MB)")
        except OSError:
            pass
    if big:
        r.warn("日志大小", "；".join(big[:4]), "升级到带日志轮转的版本，或手工截断")
    # 9. 时间
    rc, out = run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], timeout=5)
    if out.strip() == "no":
        r.warn("时间同步", "宿主机时间未同步", "日志、告警、证书校验依赖准确时间：配置 NTP")
    # 10. 网元
    targets = [ne] if ne else [x for x in nes() if _phase(x).get("phase") not in ("stopped", "absent", None)]
    for x in targets:
        _doctor_ne(r, x)
    return r


def _doctor_ne(r: Report, n: str) -> None:
    root = STATE / n
    st = _phase(n)
    ph = st.get("phase", "absent")
    if ph != "ready":
        (r.warn if ph in ("starting", "restoring", "restarting", "rebooting") else r.fail)(
            f"[{n}] 运行阶段", f"{ph} {st.get('detail', '')}", f"wbctl logs {n} supervisor；wbctl logs {n} bootstrap")
        if ph in ("stopped", "absent"):
            return
    else:
        r.ok(f"[{n}] 运行阶段", "ready")
    proc = _json(root / "process.json")
    down = [c["name"] for c in proc.get("children") or [] if c.get("state") != "running"]
    flap = [c["name"] for c in proc.get("children") or [] if c.get("restarts_5min", 0) >= 3]
    if down:
        r.fail(f"[{n}] 组件", "未运行：" + ", ".join(down), f"wbctl logs {n} <组件>")
    else:
        r.ok(f"[{n}] 组件", f"{len(proc.get('children') or [])} 个组件都在运行")
    if flap:
        r.warn(f"[{n}] 组件频繁重启", ", ".join(flap), f"wbctl logs {n} <组件>")
    rc, out = run(["vppctl", "-s", _vpp_sock(n), "show version"], timeout=5)
    (r.ok if rc == 0 and "vpp" in out else r.fail)(f"[{n}] 转发面响应", out.splitlines()[0] if out else "无响应",
                                                    "转发面卡死时主程序会热重启；持续失败看 vpp.log")
    rc, out = run(["vtysh", "-N", n, "-c", "show zebra client summary"], timeout=8)
    (r.ok if rc == 0 else r.fail)(f"[{n}] 路由管理响应", "zebra 正常" if rc == 0 else out[:120])
    rc, out = run(["vppctl", "-s", _vpp_sock(n), "show cpbridge"], timeout=5)
    if rc == 0 and out:
        (r.ok if "connected" in out.lower() or "zebra" in out.lower() else r.warn)(
            f"[{n}] 合一通道", out.splitlines()[0][:100])
    al = _json(root / "alarms.json")
    if al:
        r.warn(f"[{n}] 活动告警", "；".join(f"{k}: {v.get('text', '')[:60]}" for k, v in list(al.items())[:3]),
               f"necli --name {n} -c 'display alarm active'")
    else:
        r.ok(f"[{n}] 活动告警", "无")
    r.ok(f"[{n}] 版本能力", _edition(root))


def cmd_doctor(a) -> int:
    return doctor(a.ne).show()


# ---------------------------------------------------------------- diag


_SECRET_KEYS = re.compile(r"(pass(word)?|psk|secret|cipher|community|key|private|token|auth)", re.I)


def _mask(obj):
    if isinstance(obj, dict):
        return {k: ("******" if _SECRET_KEYS.search(str(k)) and isinstance(v, (str, int)) and v != "" else _mask(v))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_mask(x) for x in obj]
    if isinstance(obj, str):
        return _mask_text(obj)
    return obj


def _mask_text(text: str) -> str:
    text = re.sub(r"\b(password|shared-key|pre-shared-key|community|authentication-mode \S+|privacy-mode \S+)"
                  r"( (?:irreversible-)?cipher| simple| read| write)* \S+",
                  lambda m: m.group(0).rsplit(" ", 1)[0] + " ******", text)
    text = re.sub(r"\$1[a-z]\$\S+", "******", text)  # 本地用户口令的不可逆密文
    text = re.sub(r"%\^%#\S+?%\^%#", "%^%#******%^%#", text)  # 可逆密文
    return re.sub(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", "<私钥已删除>", text,
                  flags=re.S)


def _tail(path: Path, max_bytes: int = 2 * 1024 * 1024) -> bytes:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - max_bytes))
            return fh.read()
    except OSError:
        return b""


def cmd_diag(a) -> int:
    n = a.ne
    root = STATE / n
    if not root.exists():
        print(f"网元 {n} 不存在")
        return 1
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(a.output or f"/var/tmp/wb-diag-{n}-{ts}.tar.gz")
    items: dict[str, bytes] = {}

    def put(name: str, data):
        items[name] = data if isinstance(data, bytes) else str(data).encode()

    buf = io.StringIO()
    stdout, sys.stdout = sys.stdout, buf
    try:
        cmd_versions(argparse.Namespace(json=False))
        print()
        doctor(n).show()
        print()
        os.environ["WBCTL_NO_SAMPLE"] = "1"
        cmd_status(argparse.Namespace(ne=n))
    finally:
        sys.stdout = stdout
    put("summary.txt", buf.getvalue())
    for f in ("state.json", "startup-config.json", "recover-config.json"):
        d = _json(root / f)
        if d:
            put(f"config/{f}", json.dumps(_mask(d), ensure_ascii=False, indent=1))
    for f in ("process.json", "lifecycle.json", "runtime.json", "alarms.json", "telemetry-status.json",
              "ntp-status.json"):
        if (root / f).exists():
            put(f"state/{f}", (root / f).read_bytes())
    for f in ("alarm-history.jsonl", "audit.log", "logbuffer.log", "ne.log", "component-errors.log", "ssh.log",
              "ipsec-service.log", "aaa-remote.log"):
        if (root / f).exists():
            put(f"state/{f}", _mask_text(_tail(root / f).decode("utf-8", "replace")).encode())
    for f in sorted(glob.glob(str(LOGS / n / "*"))):
        put(f"logs/{os.path.basename(f)}", _tail(Path(f)))
    py = sys.executable
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    try:
        p = subprocess.run([py, "-m", "ge_ne.cli", "--name", n, "--no-wait", "-c", "display current-configuration",
                            "-c", "display alarm active", "-c", "display interface brief", "-c",
                            "display ip routing-table statistics", "-c", "display configuration consistency"],
                           capture_output=True, text=True, timeout=60, env=env)
        put("ne/display.txt", _mask_text(p.stdout + p.stderr))
    except (subprocess.TimeoutExpired, OSError) as exc:
        put("ne/display.txt", f"necli 失败：{exc}")
    vs = _vpp_sock(n)
    for c in ("show version verbose", "show plugins", "show interface", "show hardware-interfaces", "show errors",
              "show runtime", "show ip fib summary", "show ip6 fib summary", "show memory main-heap",
              "show cpbridge", "show sr localsids", "show threads", "show buffers"):
        put(f"fwd/{c.replace(' ', '_')}.txt", run(["vppctl", "-s", vs, c], timeout=10)[1])
    for c in ("show running-config", "show ip route summary", "show ipv6 route summary", "show bgp vrf all summary",
              "show isis neighbor", "show ip ospf neighbor", "show bfd peers", "show zebra client summary",
              "show memory", "show thread cpu"):
        put(f"rm/{c.replace(' ', '_')}.txt", _mask_text(run(["vtysh", "-N", n, "-c", c], timeout=15)[1]))
    for name, argv in (("uname", ["uname", "-a"]), ("df", ["df", "-h"]), ("free", ["free", "-m"]),
                       ("netns", ["ip", "netns", "list"]), ("links", ["ip", "-n", n, "-d", "link"]),
                       ("dmesg", ["sh", "-c", "dmesg 2>/dev/null | tail -300"]),
                       ("ps", ["ps", "-eo", "pid,ppid,stat,etime,pcpu,rss,args", "--sort=-pcpu"])):
        put(f"host/{name}.txt", run(argv, timeout=10)[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w:gz") as tf:
        for name, data in items.items():
            ti = tarfile.TarInfo(f"wb-diag-{n}-{ts}/{name}")
            ti.size = len(data)
            ti.mtime = int(time.time())
            ti.mode = 0o600
            tf.addfile(ti, io.BytesIO(data))
    os.chmod(out, 0o600)
    print(f"诊断包：{out}（{out.stat().st_size // 1024} KB，{len(items)} 个文件；口令、密钥、团体名已脱敏）")
    return 0


# ---------------------------------------------------------------- logs


def cmd_logs(a) -> int:
    n = a.ne
    comp = a.component or "supervisor"
    cands = [LOGS / n / f"{comp}.log", LOGS / n / f"{comp}.stdout", STATE / n / f"{comp}.log",
             STATE / n / f"{comp}.jsonl"]
    path = next((p for p in cands if p.exists()), None)
    if path is None:
        have = sorted({Path(p).stem for p in glob.glob(str(LOGS / n / "*"))} |
                      {Path(p).stem for p in glob.glob(str(STATE / n / "*.log"))})
        print(f"没有 {comp} 的日志。可选：{', '.join(have)}")
        return 1
    argv = ["tail", "-n", str(a.lines)] + (["-F"] if a.follow else []) + [str(path)]
    os.execvp("tail", argv)
    return 0


# ---------------------------------------------------------------- start / stop / restart


def _use_systemd(n: str) -> bool:
    if not UNIT.exists() or not shutil.which("systemctl"):
        return False
    rc, act = run(["systemctl", "is-active", f"whitebox-ne@{n}"], timeout=5)
    rc2, en = run(["systemctl", "is-enabled", f"whitebox-ne@{n}"], timeout=5)
    return act.strip() in ("active", "activating") or en.strip() == "enabled" or (ENV_DIR / f"{n}.env").exists()


def cmd_lifecycle(a) -> int:
    n, act = a.ne, a.action
    if act == "restart" and a.component:
        return _restart_component(n, a.component, a.yes)
    if _use_systemd(n):
        rc, out = run(["systemctl", act, f"whitebox-ne@{n}"], timeout=360)
        print(out or f"systemctl {act} whitebox-ne@{n}：{'成功' if rc == 0 else '失败'}")
        return rc
    scripts = INSTALL / "scripts"
    if not scripts.exists():
        scripts = Path(__file__).resolve().parents[2] / "scripts"
    if act in ("stop", "restart"):
        run([str(scripts / "stop-ne.sh"), n], timeout=120)
        print(f"已停止 {n}")
    if act in ("start", "restart"):
        log = LOGS / n / "start.out"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "ab") as fh:
            subprocess.Popen([str(scripts / "start-ne.sh"), "routing", n], stdout=fh, stderr=fh,
                             start_new_session=True)
        for _ in range(180):
            if _phase(n).get("phase") == "ready":
                print(f"{n} 已就绪")
                return 0
            time.sleep(1)
        print(f"{n} 180 秒内没有就绪，看 wbctl logs {n} supervisor")
        return 1
    return 0


def _restart_component(n: str, comp: str, yes: bool) -> int:
    proc = _json(STATE / n / "process.json")
    want = {v.lower(): k for k, v in MODULE.items()}.get(comp.lower(), comp)
    c = next((x for x in proc.get("children") or [] if x["name"] == want), None)
    if not c or not c.get("pid"):
        print(f"{n} 没有正在运行的组件 {comp}（可选：{', '.join(x['name'] for x in proc.get('children') or [])}）")
        return 1
    if want in ("vpp", "zebra") and not yes:
        print(f"重启 {want} 会{'让整台网元热重启（转发中断数秒）' if want == 'vpp' else '让全部路由协议进程整组重启（路由重新收敛）'}；"
              "确认请加 --yes")
        return 1
    os.kill(int(c["pid"]), signal.SIGTERM)
    print(f"已让 {want}（pid {c['pid']}）退出，主程序按守护规则拉起并恢复配置；wbctl status {n} 查看")
    return 0


# ---------------------------------------------------------------- init


def _default_route_dev() -> str:
    rc, out = run(["ip", "-o", "route", "show", "default"], timeout=5)
    m = re.search(r"\bdev (\S+)", out)
    return m.group(1) if m else ""


def cmd_init(a) -> int:
    n = a.ne
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,14}", n):
        print("网元名只能用字母、数字、- 和 _，最长 15 个字符（要用作网络命名空间名）")
        return 1
    pairs = []
    for item in (a.ports or "").split(","):
        if not item.strip():
            continue
        if "=" not in item:
            print(f"--ports 写法：GE0/0/0=enp3s0,GE0/0/1=enp4s0（{item} 不对）")
            return 1
        ge, nic = (x.strip() for x in item.split("=", 1))
        if not re.fullmatch(r"GE0/0/\d+", ge):
            print(f"{ge} 不是业务口名（GE0/0/<n>）")
            return 1
        pairs.append((ge, nic))
    if not pairs:
        print("至少给一个业务口：--ports GE0/0/0=enp3s0")
        return 1
    errs = []
    mgmt = _default_route_dev()
    used = {}
    for f in ENV_DIR.glob("*.env"):
        if f.stem == n:
            continue
        m = re.search(r"NE_PORT_MAP=(\S+)", f.read_text(encoding="utf-8", errors="ignore"))
        for kv in (m.group(1).split(",") if m else []):
            if "=" in kv:
                used[kv.split("=", 1)[1]] = f.stem
    for ge, nic in pairs:
        if a.driver == "dpdk":
            if not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", nic):
                errs.append(f"{ge}：dpdk 方式要写 PCI 地址（如 0000:03:00.0），不是 {nic}")
            continue
        if not Path(f"/sys/class/net/{nic}").exists():
            errs.append(f"{ge}：网卡 {nic} 不存在（ip -br link 查看）")
            continue
        if nic == mgmt:
            errs.append(f"{ge}：{nic} 是宿主机默认路由出口（管理口），交给网元会断管理")
        if nic in used:
            errs.append(f"{ge}：{nic} 已分给网元 {used[nic]}")
        rc, out = run(["ip", "-o", "addr", "show", "dev", nic], timeout=5)
        if " inet " in out:
            errs.append(f"{ge}：{nic} 上还有宿主机 IP 地址，先删掉（网元接管后宿主机不再用这个口）")
    if len({nic for _, nic in pairs}) != len(pairs):
        errs.append("同一块网卡不能给两个业务口")
    if errs:
        print("不能生成：\n  " + "\n  ".join(errs))
        return 1
    lines = [f"# 网元 {n} 的启动参数（wbctl init 生成于 {datetime.datetime.now():%F %T}）",
             "NE_PORT_ATTACH=phys", "NE_PORT_MAP=" + ",".join(f"{g}={c}" for g, c in pairs)]
    if a.driver and a.driver != "af_packet":
        lines.append(f"NE_PORT_DRIVER={a.driver}")
    if a.workers:
        lines += [f"NE_VPP_MAIN_CORE={a.main_core}", f"NE_VPP_WORKERS={a.workers}"]
    if sys.version_info[:2] != (3, 12) and Path("/usr/bin/python3.12").exists():
        lines.append("NE_PYTHON=/usr/bin/python3.12")
    ENV_DIR.mkdir(parents=True, exist_ok=True)
    f = ENV_DIR / f"{n}.env"
    if f.exists() and not a.force:
        print(f"{f} 已存在（覆盖加 --force）")
        return 1
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"已写 {f}：\n" + "\n".join("  " + x for x in lines[1:]))
    if a.enable:
        if not UNIT.exists():
            print("没有 systemd 单元（先 install.sh host），未启用")
            return 1
        rc, out = run(["systemctl", "enable", "--now", f"whitebox-ne@{n}"], timeout=360)
        print(out or f"systemctl enable --now whitebox-ne@{n}：{'成功' if rc == 0 else '失败'}")
        return rc
    print(f"启动：systemctl enable --now whitebox-ne@{n}")
    return 0


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="wbctl", description="白盒网元统筹管理工具",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n\n")[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="生成网元启动参数（业务口映射等）")
    p.add_argument("ne")
    p.add_argument("--ports", required=True)
    p.add_argument("--driver", choices=["af_packet", "af_xdp", "dpdk"], default="af_packet")
    p.add_argument("--workers", help="转发 worker 核号，如 2-3")
    p.add_argument("--main-core", default="1")
    p.add_argument("--enable", action="store_true")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_init)
    sub.add_parser("list", help="本机全部网元").set_defaults(fn=cmd_list)
    p = sub.add_parser("status", help="网元组件状态")
    p.add_argument("ne")
    p.set_defaults(fn=cmd_status)
    p = sub.add_parser("versions", help="组件版本清单与配套检查")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_versions)
    sub.add_parser("verify", help="按安装包清单校验文件").set_defaults(fn=cmd_verify)
    p = sub.add_parser("doctor", help="环境与安装体检")
    p.add_argument("ne", nargs="?")
    p.set_defaults(fn=cmd_doctor)
    p = sub.add_parser("diag", help="收集诊断包")
    p.add_argument("ne")
    p.add_argument("-o", "--output")
    p.set_defaults(fn=cmd_diag)
    p = sub.add_parser("logs", help="看组件日志")
    p.add_argument("ne")
    p.add_argument("component", nargs="?")
    p.add_argument("-n", "--lines", type=int, default=100)
    p.add_argument("-f", "--follow", action="store_true")
    p.set_defaults(fn=cmd_logs)
    for act in ("start", "stop", "restart"):
        p = sub.add_parser(act, help=f"{act} 网元")
        p.add_argument("ne")
        if act == "restart":
            p.add_argument("--component")
            p.add_argument("--yes", action="store_true")
        p.set_defaults(fn=cmd_lifecycle, action=act, component=None, yes=False)
    a = ap.parse_args(argv)
    if os.geteuid() != 0 and a.cmd not in ("versions",):
        print("需要 root：sudo wbctl ...", file=sys.stderr)
        return 1
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
