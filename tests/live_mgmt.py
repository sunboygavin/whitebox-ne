#!/usr/bin/env python3
"""活网元上的管理面验收：AAA 用户、SSH 命令行（STelnet）、NETCONF（ncclient 标准客户端）。

用法（宿主机，网元已启动）:
  PYTHONPATH=src python3 tests/live_mgmt.py --name pe1 [--ssh-port 2201] [--nc-port 8301] [--host 127.0.0.1]
脚本先用 necli 配好用户与服务，再从外部以 SSH / NETCONF 连上去逐项检查，最后打印 PASS/FAIL。
需要 python3-paramiko 与 ncclient（pip install ncclient，仅测试机需要）。
"""

from __future__ import annotations

import os as _os
import sys as _sys
from pathlib import Path as _Path

# 不依赖 PYTHONPATH：sudo 会清掉它。从本文件位置找到 src/ 并传给子进程
_SRC = str(_Path(__file__).resolve().parent.parent / "src")
if _SRC not in _sys.path:
    _sys.path.insert(0, _SRC)
_os.environ["PYTHONPATH"] = _SRC + (_os.pathsep + _os.environ["PYTHONPATH"] if _os.environ.get("PYTHONPATH") else "")

import argparse
import re
import subprocess
import sys
import time

PASS, FAIL = [], []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASS if ok else FAIL).append(name)
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f"  -- {detail}" if detail and not ok else ""))


def necli(name: str, *cmds: str) -> str:
    argv = [sys.executable, "-m", "ge_ne.cli", "--name", name]
    for c in cmds:
        argv += ["-c", c]
    return subprocess.run(argv, capture_output=True, text=True).stdout


def wait_port(host: str, port: int, timeout: float = 15) -> bool:
    import socket

    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection((host, port), 1):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--ssh-port", type=int, default=2201)
    ap.add_argument("--nc-port", type=int, default=8301)
    ap.add_argument("--frr", default="", help="FRR/VPP 实例名（缺省同 --name）")
    args = ap.parse_args()
    import paramiko
    from ncclient import manager
    from ncclient.operations.rpc import RPCError
    from ncclient.xml_ import to_ele

    n, host = args.name, args.host
    fi = args.frr or n
    pw_admin, pw_ops, pw_ro = "Admin@2026", "Oper@2026y", "Read@2026x"

    # ---------------- 配置 ----------------
    out = necli(n, "system-view", "aaa", "local-user netadmin password irreversible-cipher abc")
    check("口令复杂度检查", "Error" in out, out)
    necli(n, "system-view", "aaa",
          f"local-user netadmin password irreversible-cipher {pw_admin}",
          "local-user netadmin service-type ssh terminal",
          "local-user netadmin privilege level 15",
          f"local-user ops password irreversible-cipher {pw_ops}",
          "local-user ops service-type ssh", "local-user ops privilege level 2",
          f"local-user ro password irreversible-cipher {pw_ro}",
          "local-user ro service-type ssh", "local-user ro privilege level 1",
          "quit",
          "stelnet server enable", f"ssh server port {args.ssh_port}",
          "ssh user ro", "ssh user ro service-type stelnet",
          "user-interface vty 0 4", "authentication-mode aaa", "protocol inbound ssh", "idle-timeout 10 0", "quit",
          "netconf", f"protocol inbound ssh port {args.nc_port}", "quit")
    rc = necli(n, "display current-configuration")
    check("running-config 有 aaa 段且口令为密文", "local-user netadmin password irreversible-cipher $1w$" in rc
          and pw_admin not in rc, rc[-800:])
    check("running-config 有 stelnet/netconf 段", "stelnet server enable" in rc and
          f"protocol inbound ssh port {args.nc_port}" in rc)
    audit = open(f"/var/lib/whitebox/{n}/audit.log", encoding="utf-8").read()
    check("审计日志不含明文口令", pw_admin not in audit and pw_ops not in audit)
    check("SSH 端口开始监听", wait_port(host, args.ssh_port))
    check("NETCONF 端口开始监听", wait_port(host, args.nc_port))
    st = necli(n, "display ssh server status")
    check("display ssh server status", "Stelnet server                      :Enable" in st and "listening" in st, st)
    lu = necli(n, "display local-user")
    check("display local-user", "netadmin" in lu and " ops " in lu and " ro " in lu, lu)
    out = necli(n, "system-view", "aaa", "local-user ops2 password irreversible-cipher Ops2@2026")
    check("口令不能含用户名", "用户名" in out, out)

    # ---------------- SSH 命令行 ----------------
    def ssh_exec(user: str, pw: str, cmd: str) -> tuple[int, str]:
        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        c.connect(host, args.ssh_port, user, pw, look_for_keys=False, allow_agent=False, timeout=10)
        _, so, _ = c.exec_command(cmd, timeout=60)
        text = so.read().decode()
        code = so.channel.recv_exit_status()
        c.close()
        return code, text

    code, text = ssh_exec("netadmin", pw_admin, "display version")
    check("SSH exec display version", code == 0 and "Software, Version" in text, text[:300])
    try:
        ssh_exec("netadmin", "wrong-Pass1", "display version")
        check("错误口令被拒", False)
    except paramiko.AuthenticationException:
        check("错误口令被拒", True)
    code, text = ssh_exec("ro", pw_ro, "display ip interface brief")
    check("1 级用户可 display", code == 0 and "Interface" in text, text[:200])
    code, text = ssh_exec("ro", pw_ro, "system-view")
    check("1 级用户不能 system-view", "Error" in text, text)
    code, text = ssh_exec("ops", pw_ops, "system-view;interface LoopBack9;description by-ops;return")
    check("2 级用户可配置接口", "Error" not in text, text)
    code, text = ssh_exec("ops", pw_ops, "system-view;aaa")
    check("2 级用户不能进 aaa", "Error" in text, text)

    # 交互式 shell（? 帮助、Tab、提示符）
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(host, args.ssh_port, "netadmin", pw_admin, look_for_keys=False, allow_agent=False, timeout=10)
    ch = c.invoke_shell()

    def read_until(pat: str, t: float = 10) -> str:
        buf = ""
        end = time.time() + t
        while time.time() < end:
            if ch.recv_ready():
                buf += ch.recv(65536).decode("utf-8", "replace")
                if re.search(pat, buf):
                    break
            else:
                time.sleep(0.1)
        return buf

    banner = read_until(r"<\S+>")
    check("交互登录出现用户视图提示符", re.search(r"<\S+>", banner) is not None, banner[-200:])
    ch.send("display ?")
    h = read_until(r"version")
    check("交互 ? 即时帮助", "version" in h, h[-300:])
    ch.send("\x15")
    ch.send("dis ver\r")
    v = read_until(r"Software, Version")
    check("交互缩写命令", "Software, Version" in v, v[-300:])
    ch.send("sys\r")
    p = read_until(r"\[\S+\]")
    check("交互进入系统视图", re.search(r"\[\S+\]", p) is not None, p[-200:])
    ch.send("quit\r")
    ch.send("quit\r")
    time.sleep(1)
    c.close()
    ss = necli(n, "display users")
    check("display users", "console" in ss, ss)

    # ---------------- NETCONF ----------------
    m = manager.connect(host=host, port=args.nc_port, username="netadmin", password=pw_admin,
                        hostkey_verify=False, look_for_keys=False, allow_agent=False, timeout=30)
    caps = list(m.server_capabilities)
    check("hello: base:1.1 与 candidate", "urn:ietf:params:netconf:base:1.1" in caps and
          "urn:ietf:params:netconf:capability:candidate:1.0" in caps, str(caps[:6]))
    check("hello: ietf-interfaces 模块", any("ietf-interfaces" in x for x in caps))
    r = m.get_config("running")
    x = r.data_xml
    check("get-config running 含 hostname / 接口 / CLI 文本",
          "<sys:hostname>" in x or "hostname>" in x and "GE0/0/0" in x and "cli-config" in x, x[:400])
    f = '<interfaces xmlns="urn:ietf:params:xml:ns:yang:ietf-interfaces"><interface><name>GE0/0/0</name></interface></interfaces>'
    r = m.get(("subtree", f))
    x = r.data_xml
    check("get + subtree 过滤只回 GE0/0/0 且带统计", "GE0/0/0" in x and "GE0/0/1" not in x and "in-octets" in x
          and "oper-status" in x, x[:600])
    r = m.get(("subtree", '<netconf-state xmlns="urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring"><sessions/></netconf-state>'))
    check("ietf-netconf-monitoring sessions", "session-id" in r.data_xml and "netadmin" in r.data_xml, r.data_xml[:300])
    sch = m.get_schema("ietf-interfaces")
    check("get-schema ietf-interfaces", "module ietf-interfaces" in sch.data, str(sch)[:200])

    # 写 running：LoopBack10 + IPv4 + 描述
    cfg = """<config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">
<interfaces xmlns="urn:ietf:params:xml:ns:yang:ietf-interfaces"><interface>
 <name>LoopBack10</name><description>from-netconf</description>
 <type xmlns:ianaift="urn:ietf:params:xml:ns:yang:iana-if-type">ianaift:softwareLoopback</type>
 <ipv4 xmlns="urn:ietf:params:xml:ns:yang:ietf-ip"><address><ip>10.255.255.10</ip><prefix-length>32</prefix-length></address></ipv4>
</interface></interfaces></config>"""
    m.edit_config(target="running", config=cfg)
    out = necli(n, "display ip interface brief")
    check("edit-config running 下发到设备", "10.255.255.10" in out, out)
    vr = subprocess.run(["vtysh", "-N", fi, "-c", "show interface brief"], capture_output=True, text=True).stdout
    check("FRR 里 LoopBack10 地址生效", "10.255.255.10" in vr, vr[-400:])

    # candidate：静态路由 + hostname，commit 前看不到，commit 后生效
    m.lock("candidate")
    cfg = """<config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">
<routing xmlns="urn:ietf:params:xml:ns:yang:ietf-routing"><control-plane-protocols><control-plane-protocol>
 <type>static</type><name>static</name><static-routes>
 <ipv4 xmlns="urn:ietf:params:xml:ns:yang:ietf-ipv4-unicast-routing"><route>
  <destination-prefix>192.0.2.0/24</destination-prefix><next-hop><next-hop-address>10.0.12.2</next-hop-address></next-hop>
 </route></ipv4></static-routes></control-plane-protocol></control-plane-protocols></routing></config>"""
    m.edit_config(target="candidate", config=cfg)
    cand = m.get_config("candidate").data_xml
    run = m.get_config("running").data_xml
    check("candidate 有、running 没有", "192.0.2.0/24" in cand and "192.0.2.0/24" not in run)
    m.commit()
    m.unlock("candidate")
    rt = subprocess.run(["vtysh", "-N", fi, "-c", "show ip route 192.0.2.0/24"], capture_output=True, text=True).stdout
    check("commit 后静态路由进 FRR", "10.0.12.2" in rt, rt)
    fib = subprocess.run(["vppctl", "-s", f"/run/vpp/{fi}.sock", "show ip fib 192.0.2.0/24"], capture_output=True, text=True).stdout
    check("commit 后静态路由进 VPP FIB", "10.0.12.2" in fib, fib[:300])

    # 删除
    cfg = """<config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0" xmlns:nc="urn:ietf:params:xml:ns:netconf:base:1.0">
<routing xmlns="urn:ietf:params:xml:ns:yang:ietf-routing"><control-plane-protocols><control-plane-protocol>
 <type>static</type><name>static</name><static-routes>
 <ipv4 xmlns="urn:ietf:params:xml:ns:yang:ietf-ipv4-unicast-routing"><route nc:operation="delete">
  <destination-prefix>192.0.2.0/24</destination-prefix></route></ipv4></static-routes>
 </control-plane-protocol></control-plane-protocols></routing></config>"""
    m.edit_config(target="running", config=cfg)
    rt = subprocess.run(["vtysh", "-N", fi, "-c", "show ip route 192.0.2.0/24"], capture_output=True, text=True).stdout
    check("operation=delete 删除静态路由", "10.0.12.2" not in rt, rt)

    # 错误处理
    try:
        m.edit_config(target="running", config='<config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"><interfaces xmlns="urn:ietf:params:xml:ns:yang:ietf-interfaces"><interface><name>GE0/0/0</name><ipv4 xmlns="urn:ietf:params:xml:ns:yang:ietf-ip"><address><ip>300.1.1.1</ip><prefix-length>24</prefix-length></address></ipv4></interface></interfaces></config>')
        check("非法地址返回 rpc-error", False)
    except RPCError as e:
        check("非法地址返回 rpc-error invalid-value", e.tag == "invalid-value", str(e))
    # 锁冲突
    m2 = manager.connect(host=host, port=args.nc_port, username="netadmin", password=pw_admin,
                         hostkey_verify=False, look_for_keys=False, allow_agent=False, timeout=30)
    m.lock("running")
    try:
        m2.lock("running")
        check("锁冲突返回 lock-denied", False)
    except RPCError as e:
        check("锁冲突返回 lock-denied", e.tag == "lock-denied", str(e))
    m.unlock("running")
    m2.close_session()

    # whitebox-cli：执行 CLI 与 CLI 配置
    r = m.dispatch(to_ele('<execute-cli xmlns="urn:whitebox:params:xml:ns:yang:whitebox-cli">'
                          '<command>display bgp evpn peer</command></execute-cli>'))
    check("execute-cli display", "3.3.3.3" in r.xml or "Established" in r.xml, r.xml[:400])
    r = m.dispatch(to_ele('<execute-cli xmlns="urn:whitebox:params:xml:ns:yang:whitebox-cli">'
                          '<command>ping -vpn-instance vpn1 -c 2 10.20.1.10</command></execute-cli>'))
    check("execute-cli VPN ping", "2 packet(s) received" in r.xml, r.xml[:500])
    cfg = """<config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"><cli-config xmlns="urn:whitebox:params:xml:ns:yang:whitebox-cli">
<command>interface LoopBack10</command><command>description via-cli-config</command><command>quit</command></cli-config></config>"""
    m.edit_config(target="running", config=cfg)
    out = necli(n, "display current-configuration interface LoopBack10")
    check("cli-config 下发", "via-cli-config" in out or "via-cli-config" in necli(n, "display current-configuration"))
    m.copy_config(source="running", target="startup")
    check("copy-config running->startup", "via-cli-config" in necli(n, "display saved-configuration"))
    ns = necli(n, "display netconf session")
    check("display netconf session", "netadmin" in ns, ns)
    m.close_session()

    # 事件通知（RFC 5277）：配置变更（RFC 6470）与告警产生/恢复
    mn = manager.connect(host=host, port=args.nc_port, username="netadmin", password=pw_admin,
                         hostkey_verify=False, look_for_keys=False, allow_agent=False, timeout=30)
    check("hello: notification / interleave 能力",
          "urn:ietf:params:netconf:capability:notification:1.0" in mn.server_capabilities and
          "urn:ietf:params:netconf:capability:interleave:1.0" in mn.server_capabilities)
    mn.create_subscription()
    necli(n, "system-view", "interface LoopBack9", "description notif-test", "return")
    got = []
    t_end = time.time() + 15
    while time.time() < t_end:
        nt = mn.take_notification(timeout=2)
        if nt is None:
            continue
        got.append(nt.notification_xml)
        if any("notif-test" in g for g in got):
            break
    x = "\n".join(got)
    check("配置变更通知 netconf-config-change（含 CLI 命令与来源）", "netconf-config-change" in x and
          "description notif-test" in x and "running" in x, x[:600])
    r = mn.get_config("running")  # interleave：订阅后照常收发 RPC
    check("订阅后会话照常执行 get-config（interleave）", "cli-config" in r.data_xml)
    from pathlib import Path as _P

    sys.path.insert(0, str(_P(__file__).resolve().parents[1] / "src"))
    from ge_ne import alarms as _al

    _al.raise_(_P("/var/lib/whitebox") / n, "nc-notif-test", "NETCONF 通知验收", "warning")
    got = []
    t_end = time.time() + 20
    while time.time() < t_end:
        nt = mn.take_notification(timeout=2)
        if nt is not None:
            got.append(nt.notification_xml)
            if any("nc-notif-test" in g for g in got):
                break
    _al.clear(_P("/var/lib/whitebox") / n, "nc-notif-test")
    x = "\n".join(got)
    check("告警产生通知 alarm-notification", "alarm-notification" in x and "nc-notif-test" in x and "raise" in x, x[:600])
    try:
        mn.create_subscription()
        check("重复订阅被拒", False)
    except RPCError:
        check("重复订阅被拒", True)
    mn.close_session()

    # 1 级用户 NETCONF 只读
    try:
        mr = manager.connect(host=host, port=args.nc_port, username="ro", password=pw_ro,
                             hostkey_verify=False, look_for_keys=False, allow_agent=False, timeout=15)
        check("ssh user ro 只开 stelnet，NETCONF 被拒", False)
        mr.close_session()
    except Exception:
        check("ssh user ro 只开 stelnet，NETCONF 被拒", True)
    mo = manager.connect(host=host, port=args.nc_port, username="ops", password=pw_ops,
                         hostkey_verify=False, look_for_keys=False, allow_agent=False, timeout=15)
    try:
        mo.edit_config(target="running", config='<config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"><system xmlns="urn:ietf:params:xml:ns:yang:ietf-system"><hostname>X</hostname></system></config>')
        check("2 级用户 NETCONF 不能写", False)
    except RPCError as e:
        check("2 级用户 NETCONF 不能写（access-denied）", e.tag == "access-denied", str(e))
    mo.close_session()

    # 收尾：删测试用 LoopBack
    necli(n, "system-view", "undo interface LoopBack10", "undo interface LoopBack9")
    print(f"===== 管理面结果：PASS {len(PASS)} FAIL {len(FAIL)} =====")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
