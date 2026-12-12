#!/usr/bin/env python3
"""主程序守护验收：逐个 kill -9 网元进程，检查自动拉起、配置恢复与业务恢复。

前提：srv6-evpn-lab.sh --keep 起好的三网元组网（pe1/p1/pe2、ce1/ce2）。
用法：sudo python3 tests/live_supervisor.py --name pe1
"""

from __future__ import annotations

import os as _os
import sys as _sys
from pathlib import Path as _Path

_SRC = str(_Path(__file__).resolve().parent.parent / "src")
if _SRC not in _sys.path:
    _sys.path.insert(0, _SRC)
_os.environ["PYTHONPATH"] = _SRC + (_os.pathsep + _os.environ["PYTHONPATH"] if _os.environ.get("PYTHONPATH") else "")

import argparse
import json
import subprocess
import sys
import time

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f"  -- {str(detail)[:500]}" if detail and not ok else ""), flush=True)


def sh(*argv, timeout=60):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout).stdout
    except subprocess.TimeoutExpired:
        return ""


def necli(name, *cmds):
    argv = [sys.executable, "-m", "ge_ne.cli", "--name", name]
    for c in cmds:
        argv += ["-c", c]
    return sh(*argv, timeout=120)


def proc_table(name):
    try:
        data = json.loads(open(f"/var/lib/whitebox/{name}/process.json").read())
        return {c["name"]: c for c in data["children"]}, data
    except Exception:
        return {}, {}


def wait(desc, fn, timeout):
    end = time.time() + timeout
    t0 = time.time()
    while time.time() < end:
        try:
            if fn():
                return time.time() - t0
        except Exception:
            pass
        time.sleep(1)
    return None


def service_ok(name):
    r = subprocess.run(["ip", "netns", "exec", "ce1", "ping", "-c", "2", "-W", "1", "10.20.1.10"],
                       capture_output=True, text=True)
    return r.returncode == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="pe1")
    args = ap.parse_args()
    n = args.name
    tbl, data = proc_table(n)
    check("process.json 存在且主程序在运行", bool(tbl) and data.get("supervisor_pid"), data)
    sup_pid = data.get("supervisor_pid")
    check("全部进程 running", all(c["state"] == "running" for c in tbl.values()), tbl)
    out = necli(n, "display process")
    # 显示按网元模块名（FWD 转发、RM 路由管理、BGP……），内部组件名不露出；组件原名在 diagnose 视图
    check("display process（按模块显示，不露组件名）",
          "FWD" in out and "BGP" in out and "Restarts" in out and "vpp" not in out and "bgpd" not in out, out)
    check("初始业务正常", service_ok(n))

    for daemon in ("bgpd", "isisd", "staticd", "bfdd", "zebra"):
        tbl, _ = proc_table(n)
        if daemon not in tbl:
            continue
        old = tbl[daemon]["pid"]
        subprocess.run(["kill", "-9", str(old)])
        t = wait(f"{daemon} 拉起", lambda: (proc_table(n)[0].get(daemon, {}).get("pid") not in (None, old)
                                           and proc_table(n)[0][daemon]["state"] == "running"), 60)
        check(f"kill -9 {daemon} 后自动拉起", t is not None, proc_table(n)[0].get(daemon))
        t2 = wait("业务恢复", lambda: service_ok(n), 180)
        check(f"kill -9 {daemon} 后业务恢复（{int((t or 0) + (t2 or 0))} 秒）", t2 is not None,
              sh("vtysh", "-N", n, "-c", "show bgp l2vpn evpn summary"))
        tbl2, _ = proc_table(n)
        check(f"{daemon} 记录了退出原因", "SIGKILL" in (tbl2.get(daemon, {}).get("last_exit") or ""), tbl2.get(daemon))

    # 未保存的配置在 VPP 热重启后仍在（运行配置恢复，不是启动配置）
    necli(n, "system-view", "interface LoopBack77", "description unsaved-before-crash", "ip address 10.77.77.77 32")
    tbl, _ = proc_table(n)
    vpp_old = tbl["vpp"]["pid"]
    subprocess.run(["kill", "-9", str(vpp_old)])
    t = wait("VPP 热重启", lambda: (proc_table(n)[0].get("vpp", {}).get("pid") not in (None, vpp_old)
                                   and all(c["state"] == "running" for c in proc_table(n)[0].values())), 180)
    check("kill -9 VPP 后整套热重启", t is not None, proc_table(n)[0])
    _, data2 = proc_table(n)
    check("热重启后主程序 PID 不变（systemd 视角同一服务）", data2.get("supervisor_pid") == sup_pid, data2.get("supervisor_pid"))
    t2 = wait("业务恢复", lambda: service_ok(n), 240)
    check(f"VPP 热重启后业务恢复（{int((t or 0) + (t2 or 0))} 秒）", t2 is not None,
          sh("vtysh", "-N", n, "-c", "show bgp l2vpn evpn summary"))
    rc = necli(n, "display current-configuration interface LoopBack77")
    check("未保存的配置在热重启后仍在", "unsaved-before-crash" in rc and "10.77.77.77" in rc, rc)
    al = necli(n, "display alarm active")
    check("热重启产生告警", "ne-hot-restart" in al or "热重启" in al, al)
    necli(n, "system-view", "undo interface LoopBack77")
    print(f"===== 守护结果：PASS {len(PASS)} FAIL {len(FAIL)} =====")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
