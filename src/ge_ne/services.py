"""随网元进程常驻的管理服务：Telemetry、NETCONF、零信任 TCP 代理、SNMP。"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from pathlib import Path


def start_background(name: str, root: Path, profile: str, security: bool) -> list[threading.Thread]:
    from .mgmt import start_alarm_poller, start_web

    start_web(name, root)
    start_alarm_poller(name, root)
    threads = [
        threading.Thread(target=_telemetry, args=(root,), name="telemetry", daemon=True),
        threading.Thread(target=_netconf, args=(name, root), name="netconf", daemon=True),
    ]
    if security:
        threads.append(threading.Thread(target=_ztna, args=(name,), name="ztna", daemon=True))
    for th in threads:
        th.start()
    _start_snmp(root, profile)
    return threads


def _telemetry(root: Path) -> None:
    path = root / "telemetry.jsonl"
    while True:
        interval = 50
        state_path = root / "state.json"
        try:
            if state_path.exists():
                interval = int(json.loads(state_path.read_text(encoding="utf-8")).get("telemetry_ms") or 50)
        except Exception:
            interval = 50
        sample = {"ts": time.time(), "interval_ms": interval, "profile": "telemetry"}
        try:
            if state_path.exists():
                data = json.loads(state_path.read_text(encoding="utf-8"))
                sample["ifit"] = (data.get("engine") or {}).get("ifit") or []
                sample["sysname"] = data.get("sysname")
        except Exception as exc:
            sample["error"] = str(exc)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(sample, ensure_ascii=False) + "\n")
        _metrics(root, sample)
        time.sleep(max(interval, 50) / 1000.0)


def _metrics(root: Path, sample: dict) -> None:
    text = (
        "# HELP cpe_telemetry_interval_ms configured sample period\n"
        "# TYPE cpe_telemetry_interval_ms gauge\n"
        f"cpe_telemetry_interval_ms {sample.get('interval_ms', 50)}\n"
    )
    (root / "metrics.prom").write_text(text, encoding="utf-8")
    _serve_once(root)


_httpd_started = False


def _serve_once(root: Path) -> None:
    global _httpd_started
    if _httpd_started:
        return
    _httpd_started = True

    def serve():
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", 9095))
        sock.listen(8)
        while True:
            conn, _ = sock.accept()
            try:
                req = conn.recv(1024).decode("latin1", errors="ignore")
                path = "/metrics"
                if " " in req:
                    path = req.split(" ")[1]
                if path.startswith("/telemetry"):
                    body = (root / "telemetry.jsonl").read_text(encoding="utf-8")[-4000:] if (root / "telemetry.jsonl").exists() else ""
                    ctype = "application/json"
                else:
                    body = (root / "metrics.prom").read_text(encoding="utf-8") if (root / "metrics.prom").exists() else ""
                    ctype = "text/plain"
                raw = (
                    "HTTP/1.0 200 OK\r\n"
                    f"Content-Type: {ctype}\r\n"
                    f"Content-Length: {len(body.encode())}\r\n\r\n"
                ).encode() + body.encode()
                conn.sendall(raw)
            except Exception:
                pass
            finally:
                conn.close()

    threading.Thread(target=serve, name="metrics-http", daemon=True).start()


def _netconf(name: str, root: Path) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", 830))
    sock.listen(8)
    hello = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<hello xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">'
        "<capabilities><capability>urn:ietf:params:netconf:base:1.0</capability></capabilities>"
        "</hello>]]>]]>"
    ).encode()
    while True:
        conn, _ = sock.accept()
        try:
            conn.sendall(hello)
            data = b""
            conn.settimeout(3)
            try:
                while True:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                    if b"]]>]]>" in data:
                        break
            except socket.timeout:
                pass
            from .mgmt import netconf_reply

            conn.sendall(netconf_reply(name, data))
        except Exception:
            pass
        finally:
            conn.close()


def _ztna(name: str) -> None:
    # 延迟导入，避免服务线程和 CLI 循环依赖。判定函数直接读 state。
    from .engine import DataEngine

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", 18443))
    sock.listen(16)
    root = Path("/var/lib/whitebox") / name
    while True:
        conn, _ = sock.accept()
        try:
            line = conn.recv(512).decode().strip()
            parts = line.split()
            user = parts[0] if parts else ""
            score = int(parts[1]) if len(parts) > 1 else 0
            dest = parts[2] if len(parts) > 2 else "any"
            engine = DataEngine(True)
            state = json.loads((root / "state.json").read_text(encoding="utf-8"))
            engine.ztna = (state.get("engine") or {}).get("ztna") or []
            action = engine.ztna_eval(user, score, dest)
            conn.sendall((action + "\n").encode())
        except Exception as exc:
            try:
                conn.sendall(f"deny {exc}\n".encode())
            except Exception:
                pass
        finally:
            conn.close()


def _start_snmp(root: Path, profile: str) -> None:
    snmpd = "/usr/sbin/snmpd"
    if not os.path.exists(snmpd):
        return
    conf = root / "snmpd.conf"
    conf.write_text(
        "\n".join(
            [
                "agentAddress udp:161",
                "rocommunity public",
                f"sysDescr WhiteBox CPE profile {profile}",
                "sysName cpe",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    pid = root / "snmpd.pid"
    os.spawnv(
        os.P_NOWAIT,
        snmpd,
        [snmpd, "-c", str(conf), "-p", str(pid), "-Ln"],
    )
