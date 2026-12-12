"""运维类命令：配置文件管理、计数清零、历史命令、诊断信息、设备硬件信息。

用户视图：save / compare configuration / reset saved-configuration / startup saved-configuration /
          reset counters interface / reset arp / reset ip statistics
display：startup / saved-configuration / history-command / diagnostic-information / esn / elabel /
         license / patch-information / health / temperature / fan / power / ip statistics /
         icmp statistics / segment-routing ipv6 local-sid <behavior> / fib / lldp / mpls / qos
"""

from __future__ import annotations

import difflib
import glob
import json
import os
import re
import time
from pathlib import Path

USER_PATTERNS = [
    "compare configuration",
    "reset saved-configuration",
    "startup saved-configuration <STRING>",
    "reset counters interface [ <IFNAME> ]",
    "reset arp [ { dynamic | interface <IFNAME> } ]",
    "reset ip statistics",
    "reset logbuffer",
    "reset alarm active",
]
DISPLAY_PATTERNS = [
    "display startup",
    "display history-command",
    "display diagnostic-information [ <STRING> ]",
    "display esn",
    "display elabel",
    "display license",
    "display patch-information",
    "display health",
    "display temperature [ all ]",
    "display fan",
    "display power",
    "display ip statistics",
    "display icmp statistics",
    "display tcp statistics",
    "display segment-routing ipv6 local-sid { end | end-dt4 | end-dt6 | end-x } [ forwarding ]",
    "display fib [ vpn-instance <STRING> ]",
    "display ipv6 fib [ vpn-instance <STRING> ]",
    "display mpls ldp session",
    "display traffic policy",
    "display bgp vpnv4 all routing-table",
    "display bgp vpnv4 all peer",
    "display ip ip-prefix [ <STRING> ]",
    "display route-policy [ <STRING> ]",
    "display ospf interface",
    "display ospf lsdb",
    "display dhcp server statistics",
    "display process",
]


def render_state(node, data: dict) -> str:
    """把一份 state（如 startup-config.json）渲染成配置文本，不触碰运行中的网元"""
    from .backend import DryBackend
    from .node import Node

    tmp = Node(node.profile, DryBackend(), str(node.root))
    for k, v in data.items():
        if k in ("profile", "engine"):
            continue
        setattr(tmp, k, v)
    tmp._engine_load(data.get("engine") or {})
    return tmp.running_config()


def saved_config(node) -> str | None:
    p = node.root / "startup-config.json"
    if not p.exists():
        return None
    try:
        return render_state(node, json.loads(p.read_text(encoding="utf-8")))
    except ValueError:
        return None  # 启动配置损坏：按没有启动配置处理（下次启动退回备份，见 startup.load_startup）


def handle_user(shell, line: str) -> str | None:
    node = shell.node
    w = line.split()
    if w == ["compare", "configuration"]:
        saved = saved_config(node)
        if saved is None:
            return "Info: 没有启动配置，当前配置全部未保存"
        diff = list(difflib.unified_diff(saved.splitlines(), node.running_config().splitlines(),
                                         "saved-configuration", "current-configuration", lineterm="", n=1))
        if not diff:
            return "Info: The current configuration is the same as the next startup configuration file."
        return "Warning: The current configuration is not the same as the next startup configuration file.\n" + \
               "\n".join(diff)
    if w == ["reset", "saved-configuration"]:
        def _reset() -> str:
            for name in ("startup-config.json", "startup-config.json.bak"):
                p = node.root / name
                if p.exists():
                    p.unlink()
            return "Info: 启动配置已清除，下次启动按出厂配置（当前运行配置不受影响）"

        if getattr(shell, "interactive", False):
            return shell.ask("Warning: The action will delete the saved configuration in the device. "
                             "The configuration will be erased to reconfigure. Continue? [Y/N]:", _reset)
        return _reset()
    if w[:2] == ["startup", "saved-configuration"]:
        return "Info: 本设备只有一份启动配置（save 写入），无需指定文件"
    if w[:3] == ["reset", "counters", "interface"]:
        node.backend.vpp("clear interfaces")
        node.backend.vpp("clear hardware")
        return "Info: 接口统计已清零" + ("（数据面只支持全部接口一起清零）" if len(w) > 3 else "")
    if w[:2] == ["reset", "arp"]:
        from .hwdisplay import _neighbors

        only = ""
        if len(w) > 3 and w[2] == "interface":
            from .ports import parse_interface

            only = parse_interface(w[3])["huawei"]
        n = 0
        for nb in _neighbors(node, False):
            if "S" in nb["flags"] or (only and nb["if"] != only):
                continue
            vpp_if = node.ifs.get(nb["if"], {}).get("vpp")
            if vpp_if:
                node.backend.vpp(f"ip neighbor del {vpp_if} {nb['ip']} {nb['mac']}")
                n += 1
        return f"Info: 已清除 {n} 条动态 ARP 表项"
    if w == ["reset", "ip", "statistics"]:
        node.backend.vpp("clear errors")
        return "Info: IP 统计已清零"
    if w == ["reset", "logbuffer"]:
        (node.root / "logbuffer.log").write_text("", encoding="utf-8")
        return ""
    if w == ["reset", "alarm", "active"]:
        (node.root / "alarms.json").write_text("{}", encoding="utf-8")
        return "Info: 活动告警已清除"
    return None


def process_text(node, internal: bool) -> str:
    """网元进程表。默认按网元模块显示；internal=True（diagnose 视图）显示组件进程名"""
    from . import facade

    try:
        data = json.loads((node.root / "process.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "Info: 主程序状态不可读（网元未以 --foreground 方式由主程序托管？）"
    head = "Component" if internal else "Module"
    rows = [f"Supervisor PID {data.get('supervisor_pid')}  since {data.get('since')}  updated {data.get('updated')}", "",
            f"{head:<12} {'Description':<14} PID      State       Uptime(s)  Restarts  Restarts(5min)  LastExit",
            "-" * 100]
    import unicodedata

    def _pad(text: str, width: int) -> str:  # 中文占两列，按显示宽度补齐
        w = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)
        return text + " " * max(1, width - w)

    for c in data.get("children") or []:
        name = c["name"] if internal else facade.module(c["name"])
        rows.append(f"{name:<12} {_pad(facade.MODULES.get(c['name'], ('', '-'))[1] or '-', 15)}{str(c.get('pid') or '-'):<8} "
                    f"{c['state']:<11} {c['uptime']:<10} {c['restarts']:<9} {c['restarts_5min']:<15} "
                    f"{c.get('last_exit') or '-'}")
    rows.append("")
    rows += [f"{_pad(t['name'], 17)}{t['state']}" for t in data.get("threads") or []]
    if data.get("events"):
        ev = data["events"][-10:]
        rows += ["", "Recent events:"] + [f"  {e if internal else facade.plane_words(e)}" for e in ev]
    return "\n".join(rows)


def _errors(node, pat: str) -> list[tuple[int, str, str]]:
    out = []
    for line in node.backend.vpp("show errors").splitlines():
        m = re.match(r"^\s*(\d+)\s+(\S+)\s+(.+?)\s{2,}(\w+)\s*$", line)
        if m and re.search(pat, m.group(2)):
            out.append((int(m.group(1)), m.group(2), m.group(3).strip()))
    return out


def _cpu() -> float:
    from .hwdisplay import _cpu_pct

    return _cpu_pct()


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def handle_display(shell, what: str) -> str | None:
    node = shell.node
    b = node.backend
    w = what.split()
    if not w:
        return None
    if w == ["process"]:
        return process_text(node, internal=False)
    if w == ["startup"]:
        p = node.root / "startup-config.json"
        st = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(p.stat().st_mtime)) if p.exists() else "-"
        return "\n".join([
            "MainBoard:",
            f"  Configured startup system software:        whitebox-ne {__import__('ge_ne').__version__}",
            f"  Startup system software:                   whitebox-ne {__import__('ge_ne').__version__}",
            f"  Next startup system software:              whitebox-ne {__import__('ge_ne').__version__}",
            f"  Startup saved-configuration file:          {p if p.exists() else 'NULL'}",
            f"  Next startup saved-configuration file:     {p if p.exists() else 'NULL（出厂配置）'}",
            f"  Saved at:                                  {st}",
        ])
    if w == ["saved-configuration"]:
        text = saved_config(node)
        return text if text is not None else "Info: 没有启动配置。在用户视图执行 save"
    if w == ["history-command"]:
        from .aaa import mask_secret

        return "\n".join(f"  {mask_secret(x)}" for x in shell.history[-10:])
    if w[0] == "diagnostic-information":
        parts = []
        for cmd in ("display version", "display clock", "display cpu-usage", "display memory-usage",
                    "display interface brief", "display ip interface brief", "display ip routing-table statistics",
                    "display bgp peer", "display bgp evpn peer", "display isis peer", "display ospf peer brief",
                    "display segment-routing ipv6 local-sid", "display srv6-te policy", "display alarm active",
                    "display ssh server status", "display netconf session", "display snmp-agent sys-info",
                    "display ntp-service status", "display logbuffer size 50", "display current-configuration"):
            parts.append(f"===============display {cmd[8:]}===============\n{shell.execute(cmd, source='diag')}")
        fwd = [f"  {'Count':>12}  {'Node':<28} Reason"] + [f"  {c:>12}  {n_:<28} {r}" for c, n_, r in _errors(node, r".")]
        parts.append("===============forwarding statistics===============\n" + "\n".join(fwd))
        text = "\n\n".join(parts)
        if len(w) > 1:
            fname = os.path.basename(w[1])
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", fname) or fname.startswith("."):
                return "Error: 文件名 1-64 个字符，只能包含字母、数字和 . _ -，且不能以 . 开头"
            path = node.root / fname
            path.write_text(text, encoding="utf-8")
            return f"Info: 诊断信息已保存到 {path}"
        return text
    if w == ["esn"]:
        esn = _read("/sys/class/dmi/id/product_serial") or _read("/etc/machine-id")
        return f"ESN of master: {esn.upper() or '-'}"
    if w == ["elabel"]:
        rows = ["[Board Properties]", f"BoardType={_read('/sys/class/dmi/id/board_name') or os.uname().machine}",
                f"BarCode={(_read('/sys/class/dmi/id/product_serial') or _read('/etc/machine-id')).upper()}",
                f"Item={_read('/sys/class/dmi/id/product_name') or 'WhiteBox NE'}",
                f"Description=WhiteBox NE, {os.uname().machine}, {os.cpu_count()} CPU",
                f"Manufactured={_read('/sys/class/dmi/id/bios_date') or '-'}",
                f"VendorName={_read('/sys/class/dmi/id/sys_vendor') or '-'}"]
        return "\n".join(rows)
    if w == ["license"]:
        return "Info: 白盒网元不需要 License，全部功能按版本（路由版/安全版）开放。"
    if w == ["patch-information"]:
        return f"Patch Package Name    :-\nPatch Package Version :-\nThe state of the patch state file is: Idle\n" \
               f"Software version      : whitebox-ne {__import__('ge_ne').__version__}"
    if w[0] in ("temperature", "health", "fan", "power"):
        temps = []
        for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
            t = _read(f"{z}/temp")
            if t.isdigit():
                temps.append((_read(f"{z}/type") or os.path.basename(z), int(t) / 1000))
        for h in sorted(glob.glob("/sys/class/hwmon/hwmon*/temp*_input")):
            t = _read(h)
            if t.isdigit():
                temps.append((os.path.basename(os.path.dirname(h)) + "/" + os.path.basename(h), int(t) / 1000))
        if w[0] == "temperature":
            if not temps:
                return "Info: 本主机没有可读的温度传感器（虚拟机或容器环境）"
            return "\n".join(["Sensor                          Temperature(C)  Status"] +
                             [f"{n:<31} {t:<15.1f} {'Normal' if t < 85 else 'Major'}" for n, t in temps])
        if w[0] == "fan":
            fans = [(os.path.basename(f), _read(f)) for f in sorted(glob.glob("/sys/class/hwmon/hwmon*/fan*_input"))]
            return "\n".join(["FanID   Speed(RPM)  Status"] + [f"{n:<7} {v:<11} Normal" for n, v in fans]) if fans \
                else "Info: 本主机没有可读的风扇传感器（虚拟机、容器或无风扇设备）"
        if w[0] == "power":
            ps = sorted(glob.glob("/sys/class/power_supply/*"))
            return "\n".join(["PowerID  Online  Type"] + [f"{os.path.basename(p):<8} {_read(p + '/online') or '-':<7} {_read(p + '/type')}" for p in ps]) \
                if ps else "Info: 本主机没有可读的电源信息（虚拟机或容器环境）"
        mem = {}
        for line in open("/proc/meminfo"):
            k, v = line.split(":", 1)
            mem[k] = int(v.split()[0])
        used = 100 - 100 * mem.get("MemAvailable", 0) // max(1, mem.get("MemTotal", 1))
        disk = os.statvfs(str(node.root))
        dused = 100 - 100 * disk.f_bavail // max(1, disk.f_blocks)
        return "\n".join([
            "-------------------------------------------------------------",
            "Slot  Card  Sub-Card  CPU Usage  Memory Usage  Disk Usage  Temperature",
            f"0     -     -         {_cpu():.0f}%        {used}%           "
            f"{dused}%         {(str(round(max(t for _, t in temps))) + 'C') if temps else '-'}",
            "-------------------------------------------------------------",
        ])
    if w in (["ip", "statistics"], ["icmp", "statistics"], ["tcp", "statistics"]):
        pat = {"ip": r"^ip[46]-", "icmp": r"icmp", "tcp": r"^tcp"}[w[0]]
        rows = _errors(node, pat)
        return "\n".join([f"  {'Count':>12}  {'Node':<28} Reason"] + [f"  {c:>12}  {n:<28} {r}" for c, n, r in rows]) \
            or "Info: 计数为 0"
    if w[:3] == ["segment-routing", "ipv6", "local-sid"] and len(w) > 3:
        beh = {"end": "End", "end-dt4": "End.DT4", "end-dt6": "End.DT6", "end-x": "End.X"}[w[3]]
        full = shell.execute("display segment-routing ipv6 local-sid", source="internal")
        table = full.splitlines()
        rows = [l for l in table[3:] if re.search(rf"\s{re.escape(beh)}\s", l + " ")]
        if not rows:
            return f"Info: 没有 {beh} 类型的 Local SID"
        if "forwarding" in w:  # 转发模块里是否已下发，按网元自己的列显示
            fwd = b.vpp("show sr localsids")
            rows = [f"{r}  {'Installed' if r.split() and r.split()[0].split('/')[0] in fwd else 'Not-installed'}"
                    for r in rows]
            table = table[:2] + [table[2] + "  Forwarding"] + table[3:]
        out = table[:3] + rows + [f"Total SID(s): {len(rows)}"]
        return "\n".join(out)
    if w[0] == "fib" or w[:2] == ["ipv6", "fib"]:
        v6 = w[0] == "ipv6"
        vrf = ""
        if "vpn-instance" in w:
            vrf = w[w.index("vpn-instance") + 1]
            if vrf not in node.vrfs:
                return f"Error: The VPN instance {vrf} does not exist."
        table = node.vrfs[vrf]["table"] if vrf else 0
        out = b.vpp(f"show {'ip6' if v6 else 'ip'} fib table {table}")
        from .hwdisplay import ifname

        blocks: list[tuple[str, str]] = []
        for line in out.splitlines():
            m = re.match(r"^(\S+/\d+)", line)
            if m:
                blocks.append((m.group(1), ""))
            elif blocks:
                blocks[-1] = (blocks[-1][0], blocks[-1][1] + line + "\n")
        rows = ["FIB Table:", f" Total number of Routes : {len(blocks)}", "",
                "Destination/Mask   Nexthop                  Flag  Interface      TunnelID"]
        for pfx, body in blocks:
            m = re.search(r"(?:via|ipv[46] via) (\S+) (\S+):", body)
            if m:
                nh, itf, fl = m.group(1), ifname(node, m.group(2)), "DGU"
            elif "sr-" in body or "srv6" in body.lower():
                nh, itf, fl = "-", "SRv6", "DGU"
            elif "receive" in body or "dpo-receive" in body:
                nh, itf, fl = "127.0.0.1" if not v6 else "::1", "InLoopBack0", "HU"
            elif "drop" in body:
                nh, itf, fl = "-", "NULL0", "B"
            else:
                nh, itf, fl = "-", "-", "D"
            rows.append(f"{pfx:<18} {nh:<24} {fl:<5} {itf:<14} 0x0")
        return "\n".join(rows)
    if w[:2] == ["mpls", "ldp"]:
        return "Info: 本设备不运行 MPLS LDP（承载网采用 SRv6）"
    if w[:2] == ["traffic", "policy"]:
        return "Info: 没有配置流策略（MQC 流策略暂不支持，接口限速请用 qos car）"
    if w[:2] == ["bgp", "vpnv4"]:
        return "Info: 本设备 L3VPN 采用 EVPN 承载（display bgp evpn all routing-table），不使用 VPNv4 地址族"
    if w[:2] == ["ip", "ip-prefix"]:
        text = b.vtysh("show ip prefix-list" + (f" {w[2]}" if len(w) > 2 else ""))
        rows = []
        for line in text.splitlines():
            m = re.match(r"^(?:ZEBRA: |BGP: |OSPF: |ISIS: )?ip prefix-list (\S+): (\d+) entries", line)
            if m:
                rows.append(f"Prefix-list {m.group(1)}\nPermitted 0\nDenied 0\n        index: count  ")
                continue
            m = re.match(r"^\s+seq (\d+) (permit|deny) (\S+)(.*)$", line)
            if m:
                rows.append(f"        index: {m.group(1):<6} {m.group(2):<6} {m.group(3)}{m.group(4)}")
        uniq = []
        for r in rows:
            if r not in uniq:
                uniq.append(r)
        return "\n".join(uniq) or "Info: 没有配置地址前缀列表"
    if w[0] == "route-policy":
        text = b.vtysh("show route-map" + (f" {w[1]}" if len(w) > 1 else ""))
        rows = []
        sect = ""
        for line in text.splitlines():
            m = re.match(r"^route-map: (\S+) Invoked: \d+ .*", line)
            if m:
                rows.append(f"Route-policy : {m.group(1)}")
                continue
            m = re.match(r"^\s+(permit|deny), sequence (\d+) Invoked (\d+)", line)
            if m:
                rows.append(f"  {m.group(1)} : {m.group(2)} (matched counts: {m.group(3)})")
                continue
            if re.match(r"^\s+Match clauses:", line):
                sect = "if-match"
                continue
            if re.match(r"^\s+Set clauses:", line):
                sect = "apply"
                continue
            if re.match(r"^\s+(Call clauses|Action):", line):
                sect = ""
                continue
            if sect and line.startswith("    ") and line.strip():
                rows.append(f"    {sect} {line.strip()}")
        # vtysh 按每个守护进程各打印一遍，同名策略保留内容最全的一份
        best: dict[str, list[str]] = {}
        cur: list[str] = []
        for r in rows + ["Route-policy : <end>"]:
            if r.startswith("Route-policy : "):
                if cur and len(cur) > len(best.get(cur[0], [])):
                    best[cur[0]] = cur
                cur = [r]
            else:
                cur.append(r)
        return "\n".join(l for k in sorted(best) for l in best[k]) or "Info: 没有配置路由策略"
    if w[0] == "ospf" and w[1:2] in (["interface"], ["lsdb"]) and not node.ospf:
        return "Info: OSPF 未配置"
    if w[:3] == ["dhcp", "server", "statistics"]:
        if not node.dhcp.get("enabled"):
            return "Info: DHCP 未使能"
        return "\n".join(["DHCP Server Statistics:", f"  Pools configured : {len(node.dhcp.get('pools') or {})}",
                          "  （地址分配统计需数据面 DHCP 插件，见功能对比表）"])
    return None
