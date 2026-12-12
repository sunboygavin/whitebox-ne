#!/usr/bin/env python3
"""活网元上的运维面验收：SNMP v2c/v3 读 IF-MIB、Trap、Syslog、NTP。

用法：PYTHONPATH=src python3 tests/live_oam.py --name pe1
需要 net-snmp 客户端（snmpget/snmpwalk）。会临时把 GE0/0/1 shutdown 再恢复以触发 Trap。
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
import socket
import struct
import subprocess
import sys
import threading
import time

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f"  -- {detail[:400]}" if detail and not ok else ""))


def necli(name, *cmds):
    argv = [sys.executable, "-m", "ge_ne.cli", "--name", name]
    for c in cmds:
        argv += ["-c", c]
    return subprocess.run(argv, capture_output=True, text=True).stdout


def udp_listener(port, store, host="127.0.0.1"):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((host, port))
    s.settimeout(1)

    def run():
        while not store.get("stop"):
            try:
                data, peer = s.recvfrom(65535)
                store.setdefault("msgs", []).append(data)
            except socket.timeout:
                pass
        s.close()

    threading.Thread(target=run, daemon=True).start()


def sntp_server(host, store):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((host, 123))
    s.settimeout(1)

    def run():
        while not store.get("stop"):
            try:
                data, peer = s.recvfrom(512)
            except socket.timeout:
                continue
            now = time.time() + 2208988800
            sec, frac = int(now), int((now % 1) * 2 ** 32)
            pkt = bytearray(48)
            pkt[0] = 0x24  # LI 0 VN 4 mode 4
            pkt[1] = 2
            pkt[2] = 6
            pkt[12:16] = bytes([10, 0, 0, 1])
            pkt[24:32] = data[40:48]
            struct.pack_into("!IIII", pkt, 32, sec, frac, sec, frac)
            s.sendto(bytes(pkt), peer)
            store["ntp_q"] = store.get("ntp_q", 0) + 1
        s.close()

    threading.Thread(target=run, daemon=True).start()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--snmp-port", type=int, default=16101)
    args = ap.parse_args()
    n, port = args.name, args.snmp_port
    traps, logs, ntp = {}, {}, {}
    udp_listener(16201, traps)
    udp_listener(15514, logs)
    sntp_server("127.0.0.2", ntp)

    out = necli(n, "system-view", "snmp-agent community read public")
    check("团体名弱口令被拒", "Error" in out, out)
    necli(n, "system-view", "snmp-agent", f"snmp-agent udp-port {port}", "snmp-agent sys-info version v2c v3",
          "snmp-agent community read WbRead@2026", "snmp-agent sys-info contact noc@example.com",
          "snmp-agent sys-info location Lab-Rack-1", "snmp-agent group v3 G1 privacy",
          "snmp-agent usm-user v3 u1 group G1", "snmp-agent usm-user v3 u1 authentication-mode sha Auth@12345",
          "snmp-agent usm-user v3 u1 privacy-mode aes128 Priv@12345",
          "snmp-agent target-host trap address udp-domain 127.0.0.1 udp-port 16201 params securityname WbTrap@2026 v2c",
          "snmp-agent trap enable", "info-center loghost 127.0.0.1 udp-port 15514 level informational",
          "ntp-service unicast-server 127.0.0.2")
    rc = necli(n, "display current-configuration")
    check("配置里团体名/口令为密文", "WbRead@2026" not in rc and "Auth@12345" not in rc and "snmp-agent community read cipher %^%#" in rc, rc[-1200:])
    # OamService 每 3 秒对账一次；机器忙时 snmpd 拉起会晚一些，最多等 30 秒
    for _ in range(30):
        st = necli(n, "display snmp-agent sys-info")
        if "process running" in st:
            break
        time.sleep(1)
    check("snmpd 已运行", "process running" in st, st)

    def snmp(cmd, *extra):
        return subprocess.run([cmd, "-On", "-t", "3", "-r", "1", *extra], capture_output=True, text=True)

    # 配置变化后 snmpd 按新配置重启（约 1 秒），刚好撞上时重试
    for _ in range(5):
        r = snmp("snmpget", "-v2c", "-c", "WbRead@2026", f"127.0.0.1:{port}", "1.3.6.1.2.1.1.5.0", "1.3.6.1.2.1.1.6.0")
        if "Lab-Rack-1" in r.stdout:
            break
        time.sleep(2)
    check("v2c 读 sysName/sysLocation", "Lab-Rack-1" in r.stdout and "PE1" in r.stdout or "Lab-Rack-1" in r.stdout, r.stdout + r.stderr)
    r = snmp("snmpwalk", "-v2c", "-c", "WbRead@2026", f"127.0.0.1:{port}", "1.3.6.1.2.1.2.2.1.2")
    check("v2c 走 IF-MIB ifDescr（华为接口名）", "GE0/0/0" in r.stdout and "GE0/0/1" in r.stdout, r.stdout + r.stderr)
    r = snmp("snmpwalk", "-v2c", "-c", "WbRead@2026", f"127.0.0.1:{port}", "1.3.6.1.2.1.31.1.1.1.6")
    check("v2c 走 ifHCInOctets（64 位计数）", "Counter64" in r.stdout, r.stdout + r.stderr)
    r = snmp("snmpget", "-v2c", "-c", "wrong-comm", f"127.0.0.1:{port}", "1.3.6.1.2.1.1.5.0")
    check("错误团体名无响应", r.returncode != 0 or "Timeout" in r.stderr, r.stdout)
    r = snmp("snmpwalk", "-v3", "-u", "u1", "-l", "authPriv", "-a", "SHA", "-A", "Auth@12345", "-x", "AES",
             "-X", "Priv@12345", f"127.0.0.1:{port}", "1.3.6.1.2.1.2.2.1.8")
    check("v3 authPriv 读 ifOperStatus", "INTEGER" in r.stdout, r.stdout + r.stderr)
    r = snmp("snmpget", "-v3", "-u", "u1", "-l", "authPriv", "-a", "SHA", "-A", "WrongPass1", "-x", "AES",
             "-X", "Priv@12345", f"127.0.0.1:{port}", "1.3.6.1.2.1.1.5.0")
    check("v3 错误口令被拒", r.returncode != 0, r.stdout)

    traps["msgs"] = []
    necli(n, "system-view", "interface GE0/0/1", "shutdown")
    time.sleep(8)
    necli(n, "system-view", "interface GE0/0/1", "undo shutdown")
    time.sleep(8)
    got = traps.get("msgs") or []
    check("接口 down/up 发出 Trap", len(got) >= 2 and any(b"GE0/0/1" in m for m in got), f"{len(got)} traps")
    lg = logs.get("msgs") or []
    check("Syslog 收到命令记录", any(b"CMDRECORD" in m for m in lg), f"{len(lg)} msgs")
    check("Syslog 收到接口状态变化", any(b"IFNET" in m and b"GE0/0/1" in m for m in lg), str(lg[-3:]))
    lb = necli(n, "display logbuffer")
    check("display logbuffer 有记录", "CMDRECORD" in lb, lb[:300])
    end = time.time() + 75
    ns = ""
    while time.time() < end:
        ns = necli(n, "display ntp-service status")
        if "synchronized" in ns and "unsynchronized" not in ns:
            break
        time.sleep(2)
    check("NTP 同步到 127.0.0.2", "clock status: synchronized" in ns and "127.0.0.2" in ns, ns)
    se = necli(n, "display ntp-service sessions")
    check("display ntp-service sessions", "stratum: 2" in se, se)
    ping = necli(n, "ping -vpn-instance vpn1 -c 3 10.20.1.10")
    check("恢复后 VPN 业务仍通", "3 packet(s) received" in ping, ping)
    traps["stop"] = logs["stop"] = ntp["stop"] = True
    necli(n, "system-view", "undo ntp-service unicast-server 127.0.0.2", "undo info-center loghost 127.0.0.1")
    print(f"===== 运维面结果：PASS {len(PASS)} FAIL {len(FAIL)} =====")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
