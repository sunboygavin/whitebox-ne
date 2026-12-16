"""Telemetry（模型驱动遥测）：华为静态订阅写法，gRPC dial-out 主动上报。

配置（与华为 VRP 一致）：

  telemetry
   sensor-group SG1
    sensor-path huawei-ifm:ifm/interfaces/interface/mib-statistics
    sensor-path huawei-devm:devm/cpuInfos/cpuInfo
   destination-group DG1
    ipv4-address 192.0.2.10 port 57000 protocol grpc no-tls
   subscription SUB1
    sensor-group SG1 sample-interval 1000
    destination-group DG1

上报：网元作为 gRPC 客户端连到采集器，调用华为 dial-out 服务
  /huawei_dialout.gRPCDataservice/dataPublish（双向流，消息 serviceArgs：ReqId=1、data_json=4、errors=3）。
编码只支持 JSON（data_json 里是华为 Telemetry 消息的 JSON 形式，data_str 为本次采样的行）；
GPB 需要华为各模块的私有 proto，本设备不提供，配置 encoding gpb 时直接报错。
连接走管理网（与 SSH、SNMP 相同的管理命名空间）。

数据都是现采的：接口计数取转发面（VPP）的接口统计，CPU/内存取系统，BGP 邻居取路由协议模块。
另在管理网 TCP 9095 提供 Prometheus 格式的 /metrics（同一份现采数据，按需采样，1 秒缓存）。
"""

from __future__ import annotations

import copy
import ipaddress
import json
import os
import queue
import re
import socket
import threading
import time
from pathlib import Path

from .profile import TELEMETRY_MIN_MS

KW_HELP = {
    "telemetry": "Telemetry 遥测（订阅、采样路径、上报目标）",
    "sensor-group": "采样组",
    "sensor-path": "采样路径",
    "destination-group": "上报目标组",
    "subscription": "订阅",
    "sample-interval": "采样周期（毫秒）",
    "protocol": "上报协议",
    "grpc": "gRPC",
    "no-tls": "不加密（缺省用 TLS）",
    "encoding": "编码格式",
    "gpb": "GPB 编码（本设备不支持）",
    "ipv4-address": "IPv4 地址",
    "ipv6-address": "IPv6 地址",
}

SYSTEM_PATTERNS = ["telemetry"]
TELEMETRY_PATTERNS = [
    "sensor-group <SENSOR-GROUP>",
    "undo sensor-group <SENSOR-GROUP>",
    "destination-group <DEST-GROUP>",
    "undo destination-group <DEST-GROUP>",
    "subscription <SUBSCRIPTION>",
    "undo subscription <SUBSCRIPTION>",
]
DEST_PATTERNS = [
    "ipv4-address <A.B.C.D> port <1-65535> [ vpn-instance <VPN> ] protocol grpc [ no-tls ]",
    "ipv6-address <X:X::X:X> port <1-65535> [ vpn-instance <VPN> ] protocol grpc [ no-tls ]",
    "undo ipv4-address <A.B.C.D> port <1-65535> [ vpn-instance <VPN> ] [ protocol grpc ] [ no-tls ]",
    "undo ipv6-address <X:X::X:X> port <1-65535> [ vpn-instance <VPN> ] [ protocol grpc ] [ no-tls ]",
]
SUB_PATTERNS = [
    "sensor-group <SENSOR-GROUP> [ sample-interval <1-86400000> ]",
    "undo sensor-group <SENSOR-GROUP>",
    "destination-group <DEST-GROUP>",
    "undo destination-group <DEST-GROUP>",
    "encoding { json | gpb }",
    "undo encoding",
]
DISPLAY_PATTERNS = [
    "display telemetry sensor-path",
    "display telemetry sensor [ <SENSOR-GROUP> ]",
    "display telemetry destination [ <DEST-GROUP> ]",
    "display telemetry subscription [ <SUBSCRIPTION> ]",
]

GRPC_METHOD = "/huawei_dialout.gRPCDataservice/dataPublish"

# 支持的采样路径：路径 -> (说明, 采集函数名)
PATHS = {
    "huawei-ifm:ifm/interfaces/interface/mib-statistics": ("接口收发报文、字节、错误、丢弃计数（转发面）", "if_stats"),
    "huawei-ifm:ifm/interfaces/interface/dynamic": ("接口运行状态、速率、MTU、MAC", "if_dynamic"),
    "openconfig-interfaces:interfaces/interface/state/counters": ("接口计数（OpenConfig 模型）", "oc_counters"),
    "huawei-devm:devm/cpuInfos/cpuInfo": ("CPU 占用率", "cpu"),
    "huawei-devm:devm/memoryInfos/memoryInfo": ("内存占用（系统与转发面主堆）", "memory"),
    "openconfig-bgp:bgp/neighbors/neighbor/state": ("BGP 邻居状态、收到前缀数（全部 VPN 实例）", "bgp"),
}

# 采样路径只能从本设备支持的路径里选（? 列出全部路径及说明，可缩写、Tab 补全），不能随手填
_PATH_ALT = "{ " + " | ".join(PATHS) + " }"
SENSOR_PATTERNS = [f"sensor-path {_PATH_ALT}", f"undo sensor-path {_PATH_ALT}"]
VIEW_PATTERNS = {"telemetry": TELEMETRY_PATTERNS, "tm-sensor": SENSOR_PATTERNS, "tm-dest": DEST_PATTERNS,
                 "tm-sub": SUB_PATTERNS}
# ? 帮助里每条路径的说明：(前一个词, 关键字) -> 说明
SCOPED_HELP = {("sensor-path", k): v[0] for k, v in PATHS.items()}


def _tm(node) -> dict:
    t = getattr(node, "telemetry", None)
    if not isinstance(t, dict):
        t = {}
        node.telemetry = t
    t.setdefault("sensor_groups", {})
    t.setdefault("dest_groups", {})
    t.setdefault("subs", {})
    return t


# ---------------------------------------------------------------- 配置


def system(shell, parts: list[str]) -> str | None:
    if parts == ["telemetry"]:
        shell.node.require("telemetry")
        _tm(shell.node)
        shell.stack.append("telemetry")
        return ""
    if parts == ["undo", "telemetry"]:
        shell.node.require("telemetry")
        shell.node.telemetry = {}
        shell.node.save()
        return ""
    return None


def _users_of(t: dict, kind: str, name: str) -> list[str]:
    key = "sensor_groups" if kind == "sensor" else "dest_groups"
    return [s for s, sub in t["subs"].items() if name in (sub.get(key) or {})]


def view(shell, parts: list[str]) -> str | None:
    node = shell.node
    v = shell.view
    if v not in VIEW_PATTERNS:
        return None
    t = _tm(node)
    undo = parts[0] == "undo"
    w = parts[1:] if undo else parts
    if v == "telemetry":
        kind = {"sensor-group": "sensor", "destination-group": "dest", "subscription": "sub"}.get(w[0])
        if kind is None or len(w) != 2:
            return None
        name = w[1]
        table = {"sensor": "sensor_groups", "dest": "dest_groups", "sub": "subs"}[kind]
        if undo:
            if name not in t[table]:
                return f"Error: {w[0]} {name} 不存在"
            if kind != "sub" and _users_of(t, kind, name):
                return f"Error: {w[0]} {name} 正被订阅 {', '.join(_users_of(t, kind, name))} 引用，先在订阅里删除引用"
            del t[table][name]
            node.save()
            return ""
        if kind == "sensor":
            t[table].setdefault(name, {"paths": []})
        elif kind == "dest":
            t[table].setdefault(name, {"dests": []})
        else:
            t[table].setdefault(name, {"sensor_groups": {}, "dest_groups": [], "encoding": "json"})
        shell.ctx["tm_name"] = name
        shell.stack.append({"sensor": "tm-sensor", "dest": "tm-dest", "sub": "tm-sub"}[kind])
        node.save()
        return ""
    name = shell.ctx.get("tm_name")
    if v == "tm-sensor":
        g = t["sensor_groups"][name]
        if w[0] != "sensor-path" or len(w) != 2:
            return None
        path = w[1]
        if undo:
            if path not in g["paths"]:
                return f"Error: 采样组 {name} 里没有 {path}"
            g["paths"].remove(path)
        else:
            if path not in PATHS:
                return f"Error: 不支持的采样路径 {path}（display telemetry sensor-path 查看本设备支持的路径）"
            if path not in g["paths"]:
                g["paths"].append(path)
        node.save()
        return ""
    if v == "tm-dest":
        g = t["dest_groups"][name]
        if w[0] not in ("ipv4-address", "ipv6-address"):
            return None
        addr = w[1]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return f"Error: 地址 {addr} 不对"
        if (w[0] == "ipv4-address") != (ip.version == 4):
            return f"Error: {w[0]} 后面要跟 IPv{4 if w[0] == 'ipv4-address' else 6} 地址"
        port = int(w[3])
        if "vpn-instance" in w:
            return "Error: Telemetry 经管理网上报，不支持 vpn-instance（采集器放在管理网）"
        key = (str(ip), port)
        cur = [d for d in g["dests"] if (d["addr"], d["port"]) == key]
        if undo:
            if not cur:
                return f"Error: 目标组 {name} 里没有 {addr} 端口 {port}"
            g["dests"] = [d for d in g["dests"] if (d["addr"], d["port"]) != key]
        else:
            if len(g["dests"]) >= 5 and not cur:
                return "Error: 一个目标组最多 5 个上报目标"
            g["dests"] = [d for d in g["dests"] if (d["addr"], d["port"]) != key]
            g["dests"].append({"addr": str(ip), "port": port, "protocol": "grpc", "tls": "no-tls" not in w})
        node.save()
        return ""
    if v == "tm-sub":
        s = t["subs"][name]
        if w[0] == "sensor-group" and len(w) in (2, 4):
            g = w[1]
            if undo:
                if g not in s["sensor_groups"]:
                    return f"Error: 订阅 {name} 没有引用采样组 {g}"
                del s["sensor_groups"][g]
            else:
                if g not in t["sensor_groups"]:
                    return f"Error: 采样组 {g} 不存在，先在 telemetry 视图下 sensor-group {g} 配置采样路径"
                if len(w) != 4:
                    return "Error: 周期采样要指定 sample-interval（毫秒）"
                ms = int(w[3])
                if ms < TELEMETRY_MIN_MS:
                    return f"Error: 采样周期最小 {TELEMETRY_MIN_MS} 毫秒"
                s["sensor_groups"][g] = ms
            node.save()
            return ""
        if w[0] == "destination-group" and len(w) == 2:
            g = w[1]
            if undo:
                if g not in s["dest_groups"]:
                    return f"Error: 订阅 {name} 没有引用目标组 {g}"
                s["dest_groups"].remove(g)
            else:
                if g not in t["dest_groups"]:
                    return f"Error: 目标组 {g} 不存在，先在 telemetry 视图下 destination-group {g} 配置上报目标"
                if g not in s["dest_groups"]:
                    s["dest_groups"].append(g)
            node.save()
            return ""
        if w[0] == "encoding":
            if undo:
                s["encoding"] = "json"
            elif w[1] == "gpb":
                return ("Error: 本设备只支持 JSON 编码（GPB 需要华为各模块私有 proto，未提供）；"
                        "采集器按 JSON 解码 data_json 字段")
            else:
                s["encoding"] = "json"
            node.save()
            return ""
        return None
    return None


def prompt(view: str, ctx: dict, sysname: str) -> str | None:
    n = ctx.get("tm_name", "")
    return {"telemetry": f"[{sysname}-telemetry]",
            "tm-sensor": f"[{sysname}-telemetry-sensor-group-{n}]",
            "tm-dest": f"[{sysname}-telemetry-destination-group-{n}]",
            "tm-sub": f"[{sysname}-telemetry-subscription-{n}]"}.get(view)


def config_lines(node) -> list[str]:
    t = getattr(node, "telemetry", None) or {}
    if not (t.get("sensor_groups") or t.get("dest_groups") or t.get("subs")):
        return []
    out = ["telemetry"]
    for name, g in t.get("sensor_groups", {}).items():
        out.append(f" sensor-group {name}")
        out += [f"  sensor-path {p}" for p in g.get("paths") or []]
    for name, g in t.get("dest_groups", {}).items():
        out.append(f" destination-group {name}")
        for d in g.get("dests") or []:
            kw = "ipv4-address" if ":" not in d["addr"] else "ipv6-address"
            out.append(f"  {kw} {d['addr']} port {d['port']} protocol grpc" + ("" if d.get("tls", True) else " no-tls"))
    for name, s in t.get("subs", {}).items():
        out.append(f" subscription {name}")
        for g, ms in (s.get("sensor_groups") or {}).items():
            out.append(f"  sensor-group {g} sample-interval {ms}")
        out += [f"  destination-group {g}" for g in s.get("dest_groups") or []]
    out.append("#")
    return out


def display(node, w: list[str]) -> str | None:
    if w[:1] != ["telemetry"] or len(w) < 2:
        return None
    t = getattr(node, "telemetry", None) or {}
    sg, dg, subs = t.get("sensor_groups", {}), t.get("dest_groups", {}), t.get("subs", {})
    st = status_snapshot(node)
    what, arg = w[1], (w[2] if len(w) > 2 else "")
    if what == "sensor-path":
        rows = ["  Sensor-path                                                 Sensor-group  Description",
                "  " + "-" * 100]
        for p, (desc, _) in PATHS.items():
            groups = ",".join(n for n, g in sg.items() if p in (g.get("paths") or [])) or "-"
            rows.append(f"  {p:<59} {groups:<13} {desc}")
        rows.append(f"  Total supported: {len(PATHS)}")
        return "\n".join(rows)
    if what == "sensor":
        names = [arg] if arg else list(sg)
        if arg and arg not in sg:
            return f"Error: 采样组 {arg} 不存在"
        if not names:
            return "Info: 没有配置采样组"
        rows = []
        for n in names:
            used = _users_of({"subs": subs}, "sensor", n)
            rows += [f"  Sensor group: {n}", f"  Subscriptions: {', '.join(used) or '-'}"]
            rows += [f"    Sensor path: {p}" for p in sg[n].get("paths") or []]
            rows.append("")
        return "\n".join(rows).rstrip()
    if what == "destination":
        names = [arg] if arg else list(dg)
        if arg and arg not in dg:
            return f"Error: 目标组 {arg} 不存在"
        if not names:
            return "Info: 没有配置上报目标组"
        rows = []
        for n in names:
            rows.append(f"  Destination group: {n}")
            for d in dg[n].get("dests") or []:
                rows.append(f"    Dest: {d['addr']}  Port: {d['port']}  Protocol: GRPC  "
                            f"Security: {'TLS' if d.get('tls', True) else 'NONE'}  VPN: _public_(管理网)")
            rows.append("")
        return "\n".join(rows).rstrip()
    if what == "subscription":
        names = [arg] if arg else list(subs)
        if arg and arg not in subs:
            return f"Error: 订阅 {arg} 不存在"
        if not names:
            return "Info: 没有配置订阅"
        rows = []
        for n in names:
            s = subs[n]
            rows += [f"  Sub-name              : {n}", f"  Encoding              : JSON",
                     f"  Transport             : gRPC dial-out ({GRPC_METHOD})"]
            for g, ms in (s.get("sensor_groups") or {}).items():
                rows.append(f"  Sensor group          : {g}  Sample-interval(ms): {ms}")
                for p in (sg.get(g) or {}).get("paths") or []:
                    rows.append(f"    Sensor path         : {p}")
            for g in s.get("dest_groups") or []:
                for d in (dg.get(g) or {}).get("dests") or []:
                    key = f"{n}|{d['addr']}|{d['port']}"
                    x = st.get(key) or {}
                    rows.append(f"  Destination           : {d['addr']}:{d['port']} (group {g})  "
                                f"State: {x.get('state', 'UNKNOWN')}")
                    rows.append(f"    Sent messages       : {x.get('sent', 0)}   Dropped: {x.get('dropped', 0)}   "
                                f"Last send: {x.get('last', '-')}")
                    if x.get("error"):
                        rows.append(f"    Last error          : {x['error']}")
            rows.append("")
        return "\n".join(rows).rstrip()
    return None


# ---------------------------------------------------------------- 现采数据


def _vpp_ifs(node, ifs: dict) -> dict:
    """一次 show interface + show hardware 取全部接口的运行状态与计数：{华为名: {...}}"""
    b = node.backend
    text = b.vpp("show interface")
    v2h = {st.get("vpp"): n for n, st in ifs.items() if st.get("vpp")}
    out: dict[str, dict] = {}
    cur = None
    for line in text.splitlines():
        m = re.match(r"^(\S+)\s+(\d+)\s+(up|down)\s+(\S+)\s*(.*)$", line)
        if m and m.group(1) != "Name":
            cur = v2h.get(m.group(1))
            if cur:
                out[cur] = {"oper": m.group(3), "mtu": m.group(4).split("/")[0], "rx_packets": 0, "rx_bytes": 0,
                            "tx_packets": 0, "tx_bytes": 0, "drops": 0, "rx_error": 0, "tx_error": 0,
                            "rx_unicast": 0, "rx_multicast": 0, "rx_broadcast": 0, "tx_unicast": 0,
                            "tx_multicast": 0, "tx_broadcast": 0}
            rest = m.group(5)
        else:
            rest = line.strip()
        if not cur or not rest:
            continue
        mm = re.match(r"^([a-z0-9-]+(?: [a-z]+)?)\s+(\d+)", rest)
        if not mm:
            continue
        key, n1 = mm.group(1), int(mm.group(2))
        o = out[cur]
        if key == "rx packets":
            o["rx_packets"] = n1
        elif key == "rx bytes":
            o["rx_bytes"] = n1
        elif key == "tx packets":
            o["tx_packets"] = n1
        elif key == "tx bytes":
            o["tx_bytes"] = n1
        elif key == "drops":
            o["drops"] = n1
        elif key == "rx-error":
            o["rx_error"] = n1
        elif key == "tx-error":
            o["tx_error"] = n1
        elif key in ("rx-unicast", "rx-multicast", "rx-broadcast", "tx-unicast", "tx-multicast", "tx-broadcast"):
            o[key.replace("-", "_")] = n1
    if out:
        hw = b.vpp("show hardware-interfaces")
        hcur = None
        for line in hw.splitlines():
            m = re.match(r"^(\S+)\s+\d+\s+(up|down)\s", line)
            if m:
                hcur = v2h.get(m.group(1))
                continue
            m = re.search(r"Ethernet address ([0-9a-f:]{17})", line)
            if m and hcur in out:
                out[hcur]["mac"] = m.group(1)
            m = re.search(r"Link speed: (\S+)", line)
            if m and hcur in out:
                out[hcur]["speed"] = m.group(1)
    return out


def _cpu_stat() -> tuple[int, int]:
    with open("/proc/stat") as fh:
        v = [int(x) for x in fh.readline().split()[1:]]
    return sum(v), v[3] + (v[4] if len(v) > 4 else 0)


class Sampler:
    """按 tick 采样：同一 tick 里多个订阅、多条路径共用一次采集（接口统计只调一次转发面）"""

    def __init__(self, node, lock=None):
        self.node = node
        self.lock = lock
        self._cpu_prev = _cpu_stat()
        self._cache: dict = {}

    def _ifs(self) -> dict:
        if self.lock is not None:
            with self.lock:
                return {n: {"vpp": st.get("vpp"), "admin_up": st.get("admin_up", True),
                            "description": st.get("description", "")} for n, st in self.node.ifs.items()}
        return {n: dict(st) for n, st in self.node.ifs.items()}

    def _get(self, key: str, fn, max_age: float):
        hit = self._cache.get(key)
        now = time.monotonic()
        if hit and now - hit[0] < max_age:
            return hit[1]
        val = fn()
        self._cache[key] = (now, val)
        return val

    def iface(self, max_age: float = 0.02) -> tuple[dict, dict]:
        ifs = self._get("ifs_cfg", self._ifs, 5.0)
        return ifs, self._get("ifs", lambda: _vpp_ifs(self.node, ifs), max_age)

    def rows(self, path: str, max_age: float = 0.02) -> list[dict]:
        fn = getattr(self, "_" + PATHS[path][1])
        return fn(max_age)

    def _if_stats(self, age):
        cfg, st = self.iface(age)
        rows = []
        for n, x in st.items():
            rows.append({"ifm": {"interfaces": {"interface": [{"name": n, "mib-statistics": {
                "receive-byte": x["rx_bytes"], "send-byte": x["tx_bytes"],
                "receive-packet": x["rx_packets"], "send-packet": x["tx_packets"],
                "receive-unicast-packet": x["rx_unicast"], "receive-multicast-packet": x["rx_multicast"],
                "receive-broad-packet": x["rx_broadcast"], "send-unicast-packet": x["tx_unicast"],
                "send-multicast-packet": x["tx_multicast"], "send-broad-packet": x["tx_broadcast"],
                "receive-error-packet": x["rx_error"], "receive-drop-packet": x["drops"],
                "send-error-packet": x["tx_error"], "send-drop-packet": 0}}]}}})
        return rows

    def _if_dynamic(self, age):
        cfg, st = self.iface(age)
        rows = []
        for n, x in st.items():
            c = cfg.get(n) or {}
            rows.append({"ifm": {"interfaces": {"interface": [{"name": n, "dynamic": {
                "oper-status": "up" if x["oper"] == "up" else "down",
                "admin-status": "up" if c.get("admin_up", True) else "down",
                "link-speed": x.get("speed", ""), "mtu": int(x["mtu"]) if str(x["mtu"]).isdigit() else 0,
                "mac-address": x.get("mac", ""), "description": c.get("description", "")}}]}}})
        return rows

    def _oc_counters(self, age):
        cfg, st = self.iface(age)
        return [{"interfaces": {"interface": [{"name": n, "state": {"counters": {
            "in-octets": x["rx_bytes"], "in-pkts": x["rx_packets"], "in-unicast-pkts": x["rx_unicast"],
            "in-multicast-pkts": x["rx_multicast"], "in-broadcast-pkts": x["rx_broadcast"],
            "in-errors": x["rx_error"], "in-discards": x["drops"],
            "out-octets": x["tx_bytes"], "out-pkts": x["tx_packets"], "out-unicast-pkts": x["tx_unicast"],
            "out-multicast-pkts": x["tx_multicast"], "out-broadcast-pkts": x["tx_broadcast"],
            "out-errors": x["tx_error"]}}}]}} for n, x in st.items()]

    def cpu_pct(self, age=0.5) -> float:
        def calc():
            t1, i1 = self._cpu_prev
            t2, i2 = _cpu_stat()
            self._cpu_prev = (t2, i2)
            return round(100.0 * (1 - (i2 - i1) / max(1, t2 - t1)), 1)

        return self._get("cpu", calc, max(age, 0.5))

    def _cpu(self, age):
        return [{"devm": {"cpuInfos": {"cpuInfo": [{"position": "0", "entIndex": 0,
                                                       "systemCpuUsage": int(round(self.cpu_pct(age))),
                                                       "cpuNum": os.cpu_count() or 1}]}}}]

    def mem(self, age=1.0) -> dict:
        def calc():
            mi = {}
            with open("/proc/meminfo") as fh:
                for line in fh:
                    k, v = line.split(":", 1)
                    mi[k] = int(v.split()[0])
            total = mi.get("MemTotal", 0)
            free = mi.get("MemAvailable", mi.get("MemFree", 0))
            heap_total = heap_used = 0
            m = re.search(r"total: ([\d.]+)(\w), used: ([\d.]+)(\w)", self.node.backend.vpp("show memory main-heap"))
            if m:
                unit = {"K": 1, "M": 1024, "G": 1024 * 1024}
                heap_total = int(float(m.group(1)) * unit.get(m.group(2), 1))
                heap_used = int(float(m.group(3)) * unit.get(m.group(4), 1))
            return {"total": total, "free": free, "heap_total": heap_total, "heap_used": heap_used}

        return self._get("mem", calc, max(age, 1.0))

    def _memory(self, age):
        m = self.mem(age)
        used = m["total"] - m["free"]
        return [{"devm": {"memoryInfos": {"memoryInfo": [{
            "position": "0", "osMemoryTotal": m["total"], "osMemoryUse": used, "osMemoryFree": m["free"],
            "osMemoryUsage": int(100 * used / max(1, m["total"])),
            "doMemoryTotal": m["heap_total"], "doMemoryUse": m["heap_used"],
            "doMemoryUsage": int(100 * m["heap_used"] / max(1, m["heap_total"]))}]}}}]

    def bgp_peers(self, age=1.0) -> list[dict]:
        def calc():
            try:
                data = json.loads(self.node.backend.vtysh("show bgp vrf all summary json") or "{}")
            except ValueError:
                return []
            peers = []
            for vrf, afs in (data or {}).items():
                if not isinstance(afs, dict):
                    continue
                for af, body in afs.items():
                    if not isinstance(body, dict):
                        continue
                    for addr, p in (body.get("peers") or {}).items():
                        peers.append({"vrf": "_public_" if vrf == "default" else vrf, "afi": af, "addr": addr,
                                      "as": p.get("remoteAs"), "state": p.get("state", ""),
                                      "pfx": p.get("pfxRcd", p.get("acceptedPrefixCount", 0)) or 0,
                                      "uptime_ms": p.get("peerUptimeMsec", 0)})
            return peers

        return self._get("bgp", calc, max(age, 1.0))

    def _bgp(self, age):
        st = {"Established": "ESTABLISHED", "Idle": "IDLE", "Connect": "CONNECT", "Active": "ACTIVE",
              "OpenSent": "OPENSENT", "OpenConfirm": "OPENCONFIRM"}
        return [{"bgp": {"neighbors": {"neighbor": [{"neighbor-address": p["addr"], "state": {
            "neighbor-address": p["addr"], "peer-as": p["as"], "network-instance": p["vrf"], "afi-safi": p["afi"],
            "session-state": st.get(p["state"].split(" ")[0], p["state"].upper() or "IDLE"),
            "prefixes-received": p["pfx"], "established-uptime-ms": p["uptime_ms"]}}]}}} for p in self.bgp_peers(age)]


# ---------------------------------------------------------------- 编码（手写 protobuf，免生成代码）


def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def encode_service_args(req_id: int, data_json: str = "", errors: str = "") -> bytes:
    """huawei-grpc-dialout.proto: message serviceArgs { int64 ReqId = 1; oneof { bytes data = 2;
    string data_json = 4; } string errors = 3; }"""
    out = b"\x08" + _varint(req_id)
    if errors:
        e = errors.encode()
        out += b"\x1a" + _varint(len(e)) + e
    if data_json:
        d = data_json.encode()
        out += b"\x22" + _varint(len(d)) + d
    return out


def decode_service_args(buf: bytes) -> dict:
    """采集器侧解码（测试与 tools/telemetry_collector.py 用）"""
    out: dict = {}
    i = 0
    while i < len(buf):
        key = 0
        shift = 0
        while True:
            b = buf[i]
            i += 1
            key |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        field, wt = key >> 3, key & 7
        if wt == 0:
            v = 0
            shift = 0
            while True:
                b = buf[i]
                i += 1
                v |= (b & 0x7F) << shift
                shift += 7
                if not b & 0x80:
                    break
            out[{1: "ReqId"}.get(field, f"f{field}")] = v
        elif wt == 2:
            ln = 0
            shift = 0
            while True:
                b = buf[i]
                i += 1
                ln |= (b & 0x7F) << shift
                shift += 7
                if not b & 0x80:
                    break
            val = buf[i:i + ln]
            i += ln
            name = {2: "data", 3: "errors", 4: "data_json"}.get(field, f"f{field}")
            out[name] = val if field == 2 else val.decode("utf-8", "replace")
        else:
            break
    return out


def build_message(node_id: str, sub: str, path: str, coll_id: int, start_ms: int, interval: int,
                  rows: list[dict], err: str = "") -> str:
    now = int(time.time() * 1000)
    from . import __version__

    return json.dumps({
        "node_id_str": node_id, "subscription_id_str": sub, "sensor_path": path,
        "collection_id": coll_id, "collection_start_time": start_ms, "msg_timestamp": now,
        "collection_end_time": now, "current_period": interval, "except_desc": err or "OK",
        "product_name": "WhiteBox-NE", "software_version": __version__, "encoding": "Encoding_JSON",
        "data_str": json.dumps({"row": [{"timestamp": now, "content": r} for r in rows]}, ensure_ascii=False),
    }, ensure_ascii=False)


# ---------------------------------------------------------------- 上报


_STATUS: dict[str, dict] = {}
_STATUS_LOCK = threading.Lock()


def status_snapshot(node=None) -> dict:
    with _STATUS_LOCK:
        if _STATUS:
            return copy.deepcopy(_STATUS)
    if node is not None:
        try:
            return json.loads((Path(node.root) / "telemetry-status.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {}


def _set_status(key: str, **kw) -> None:
    with _STATUS_LOCK:
        _STATUS.setdefault(key, {"state": "CONNECTING", "sent": 0, "dropped": 0})
        _STATUS[key].update(kw)


def _bump(key: str, field: str) -> None:
    with _STATUS_LOCK:
        x = _STATUS.setdefault(key, {"state": "CONNECTING", "sent": 0, "dropped": 0})
        x[field] = x.get(field, 0) + 1
        if field == "sent":
            x["last"] = time.strftime("%Y-%m-%d %H:%M:%S")


class _Relay:
    """gRPC 运行库不能指定套接字所在的网络命名空间：在本进程开一个 unix 套接字，
    每个连接在管理命名空间里建 TCP 连到采集器，两边对拷。容器方式（同一命名空间）不用中转。"""

    def __init__(self, path: str, addr: str, port: int):
        self.path, self.addr, self.port = path, addr, port
        try:
            os.unlink(path)
        except OSError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(path)
        os.chmod(path, 0o600)
        self.sock.listen(4)
        self.closed = False
        threading.Thread(target=self._accept, name="tm-relay", daemon=True).start()

    def _accept(self):
        from .sshd import mgmt_socket

        while not self.closed:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            try:
                fam = socket.AF_INET6 if ":" in self.addr else socket.AF_INET
                s = mgmt_socket(fam, socket.SOCK_STREAM)
                s.settimeout(5)
                s.connect((self.addr, self.port))
                s.settimeout(None)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                c.close()
                continue
            for a, b in ((c, s), (s, c)):
                threading.Thread(target=self._pipe, args=(a, b), name="tm-pipe", daemon=True).start()

    @staticmethod
    def _pipe(a, b):
        try:
            while True:
                d = a.recv(65536)
                if not d:
                    break
                b.sendall(d)
        except OSError:
            pass
        finally:
            for x in (a, b):
                try:
                    x.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def close(self):
        self.closed = True
        try:
            self.sock.close()
            os.unlink(self.path)
        except OSError:
            pass


class Sender:
    """一个（订阅, 目标）一条 gRPC 双向流；断了按 5、10、20…60 秒退避重连"""

    def __init__(self, key: str, dest: dict, run_dir: Path):
        self.key, self.dest = key, dest
        self.q: queue.Queue = queue.Queue(maxsize=256)
        self.stop = threading.Event()
        self.run_dir = run_dir
        self.req = 0
        _set_status(key, state="CONNECTING", error="")
        threading.Thread(target=self._run, name=f"tm-{key}", daemon=True).start()

    def put(self, data_json: str) -> None:
        try:
            self.q.put_nowait(data_json)
        except queue.Full:
            _bump(self.key, "dropped")

    def _requests(self, call_dead: threading.Event):
        while not self.stop.is_set() and not call_dead.is_set():
            try:
                item = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            self.req += 1
            yield encode_service_args(self.req, data_json=item)
            _bump(self.key, "sent")

    def _run(self):
        try:
            import grpc
        except ImportError:
            _set_status(self.key, state="ERROR", error="gRPC 运行库未安装（python3-grpcio），无法上报")
            return
        from .sshd import mgmt_netns

        backoff = 5
        relay = None
        while not self.stop.is_set():
            d = self.dest
            host = f"[{d['addr']}]" if ":" in d["addr"] else d["addr"]
            opts = [("grpc.keepalive_time_ms", 30000), ("grpc.enable_retries", 0)]
            if mgmt_netns():
                if relay is None:
                    path = str(self.run_dir / f"tm-{abs(hash(self.key)) % 10**8}.sock")
                    relay = _Relay(path, d["addr"], d["port"])
                target = f"unix:{relay.path}"
                opts += [("grpc.default_authority", f"{host}:{d['port']}")]
            else:
                target = f"{host}:{d['port']}"
            if d.get("tls", True):
                opts.append(("grpc.ssl_target_name_override", d["addr"]))
                ch = grpc.secure_channel(target, grpc.ssl_channel_credentials(), options=opts)
            else:
                ch = grpc.insecure_channel(target, options=opts)
            dead = threading.Event()
            try:
                grpc.channel_ready_future(ch).result(timeout=10)
                _set_status(self.key, state="CONNECTED", error="")
                backoff = 5
                call = ch.stream_stream(GRPC_METHOD, request_serializer=lambda b: b,
                                        response_deserializer=lambda b: b)(self._requests(dead))
                for _ in call:  # 采集器的回应（一般没有）
                    if self.stop.is_set():
                        break
            except grpc.FutureTimeoutError:
                _set_status(self.key, state="CONNECTING", error="连不上采集器（10 秒超时）")
            except grpc.RpcError as exc:
                code = exc.code().name if hasattr(exc, "code") and exc.code() else "UNKNOWN"
                _set_status(self.key, state="ERROR", error=f"{code}: {getattr(exc, 'details', lambda: '')() or ''}")
            except Exception as exc:  # noqa: BLE001
                _set_status(self.key, state="ERROR", error=str(exc)[:200])
            finally:
                dead.set()
                ch.close()
            if self.stop.wait(backoff):
                break
            backoff = min(60, backoff * 2)
        if relay is not None:
            relay.close()

    def close(self):
        self.stop.set()


def _plan(t: dict) -> tuple[dict, dict]:
    """配置 -> （发送端 {key: dest}，采样任务 {(订阅, 采样组, 周期): [路径...]}）"""
    senders: dict = {}
    jobs: dict = {}
    for sname, s in (t.get("subs") or {}).items():
        dests = []
        for g in s.get("dest_groups") or []:
            dests += (t.get("dest_groups", {}).get(g) or {}).get("dests") or []
        for d in dests:
            senders[f"{sname}|{d['addr']}|{d['port']}"] = dict(d)
        if not dests:
            continue
        for g, ms in (s.get("sensor_groups") or {}).items():
            paths = (t.get("sensor_groups", {}).get(g) or {}).get("paths") or []
            if paths:
                jobs[(sname, g, int(ms))] = list(paths)
    return senders, jobs


def _loop(name: str, root: Path) -> None:
    from . import hub, lifecycle

    run_dir = Path("/run/whitebox")
    try:
        run_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        run_dir = root
    senders: dict[str, Sender] = {}
    plan_cfg = None
    sampler = None
    due: dict = {}
    plan_jobs: dict = {}
    coll = 0
    last_dump = 0.0
    while True:
        try:
            h = hub.get(name)
            if h is None or lifecycle.state(root).get("phase") not in ("ready",):
                time.sleep(1)
                continue
            if sampler is None or sampler.node is not h.node:
                sampler = Sampler(h.node, h.lock)
            with h.lock:
                cfg = copy.deepcopy(getattr(h.node, "telemetry", None) or {})
                sysname = h.node.sysname
            if cfg != plan_cfg:
                want, jobs = _plan(cfg)
                for k in list(senders):
                    if k not in want or senders[k].dest != want[k]:
                        senders.pop(k).close()
                        with _STATUS_LOCK:
                            _STATUS.pop(k, None)
                for k, d in want.items():
                    if k not in senders:
                        senders[k] = Sender(k, d, run_dir)
                due = {j: due.get(j, 0.0) for j in jobs}
                plan_jobs = jobs
                plan_cfg = cfg
            now = time.monotonic()
            nxt = now + 1.0
            for job, at in list(due.items()):
                sname, g, ms = job
                if now >= at:
                    start = int(time.time() * 1000)
                    for path in plan_jobs[job]:
                        try:
                            rows = sampler.rows(path, max_age=min(ms / 2000.0, 0.5))
                        except Exception as exc:  # noqa: BLE001
                            rows = []
                            err = str(exc)
                        else:
                            err = ""
                        coll += 1
                        msg = build_message(sysname, sname, path, coll, start, ms, rows, err)
                        for k, snd in senders.items():
                            if k.startswith(sname + "|"):
                                snd.put(msg)
                    due[job] = (at if at else now) + ms / 1000.0
                    if due[job] < now:  # 采集太慢跟不上周期：从现在重新排，不补发
                        due[job] = now + ms / 1000.0
                nxt = min(nxt, due[job])
            if time.time() - last_dump > 5:
                last_dump = time.time()
                try:
                    tmp = root / ".telemetry-status.json.tmp"
                    tmp.write_text(json.dumps(status_snapshot(), ensure_ascii=False), encoding="utf-8")
                    os.replace(tmp, root / "telemetry-status.json")
                except OSError:
                    pass
            time.sleep(max(0.005, min(1.0, nxt - time.monotonic())))
        except Exception:  # noqa: BLE001
            time.sleep(1)


# ---------------------------------------------------------------- Prometheus /metrics


def prometheus(sampler: "Sampler") -> str:
    cfg, st = sampler.iface(1.0)
    out = []

    def metric(name, help_, typ, samples):
        out.append(f"# HELP {name} {help_}")
        out.append(f"# TYPE {name} {typ}")
        out.extend(samples)

    def lbl(n):
        return 'interface="' + n.replace('"', "") + '"'

    for key, name, help_ in (("rx_bytes", "ne_interface_receive_bytes_total", "接口收到字节"),
                             ("tx_bytes", "ne_interface_send_bytes_total", "接口发送字节"),
                             ("rx_packets", "ne_interface_receive_packets_total", "接口收到报文"),
                             ("tx_packets", "ne_interface_send_packets_total", "接口发送报文"),
                             ("rx_error", "ne_interface_receive_errors_total", "接口接收错误"),
                             ("tx_error", "ne_interface_send_errors_total", "接口发送错误"),
                             ("drops", "ne_interface_drops_total", "接口丢弃")):
        metric(name, help_, "counter", [f"{name}{{{lbl(n)}}} {x[key]}" for n, x in sorted(st.items())])
    metric("ne_interface_oper_up", "接口运行状态（1 up）", "gauge",
           [f"ne_interface_oper_up{{{lbl(n)}}} {1 if x['oper'] == 'up' else 0}" for n, x in sorted(st.items())])
    metric("ne_cpu_usage_percent", "CPU 占用率", "gauge", [f"ne_cpu_usage_percent {sampler.cpu_pct(1.0)}"])
    m = sampler.mem(1.0)
    metric("ne_memory_used_kbytes", "系统内存已用（KB）", "gauge", [f"ne_memory_used_kbytes {m['total'] - m['free']}"])
    metric("ne_memory_total_kbytes", "系统内存总量（KB）", "gauge", [f"ne_memory_total_kbytes {m['total']}"])
    metric("ne_dataplane_heap_used_kbytes", "转发面主堆已用（KB）", "gauge",
           [f"ne_dataplane_heap_used_kbytes {m['heap_used']}"])
    peers = sampler.bgp_peers(1.0)
    metric("ne_bgp_peer_established", "BGP 邻居是否建立（1 是）", "gauge",
           [f'ne_bgp_peer_established{{peer="{p["addr"]}",vpn="{p["vrf"]}",afi="{p["afi"]}"}} '
            f'{1 if p["state"].startswith("Established") else 0}' for p in peers])
    metric("ne_bgp_peer_prefixes_received", "BGP 邻居收到的前缀数", "gauge",
           [f'ne_bgp_peer_prefixes_received{{peer="{p["addr"]}",vpn="{p["vrf"]}",afi="{p["afi"]}"}} {p["pfx"]}'
            for p in peers])
    return "\n".join(out) + "\n"


def start(name: str, root: Path) -> threading.Thread:
    th = threading.Thread(target=_loop, args=(name, Path(root)), name="telemetry", daemon=True)
    th.start()
    threading.Thread(target=_serve_metrics, args=(name, Path(root)), name="metrics-http", daemon=True).start()
    return th


def _serve_metrics(name: str, root: Path) -> None:
    from . import hub
    from .sshd import _listen

    while True:
        try:
            sock = _listen(int(os.environ.get("NE_TELEMETRY_PORT", "9095")))
            break
        except (OSError, ValueError):
            time.sleep(10)
    sampler = None
    while True:
        conn, _ = sock.accept()
        try:
            conn.settimeout(5)
            req = conn.recv(2048).decode("latin1", errors="ignore")
            path = req.split(" ")[1] if req.count(" ") >= 2 else "/"
            h = hub.get(name)
            if path.split("?")[0] != "/metrics":
                code, body = "404 Not Found", "only /metrics\n"
            elif h is None:
                code, body = "503 Service Unavailable", "NE not ready\n"
            else:
                if sampler is None or sampler.node is not h.node:
                    sampler = Sampler(h.node, h.lock)
                code, body = "200 OK", prometheus(sampler)
            data = body.encode()
            conn.sendall((f"HTTP/1.0 {code}\r\nContent-Type: text/plain; version=0.0.4; charset=utf-8\r\n"
                          f"Content-Length: {len(data)}\r\n\r\n").encode() + data)
        except Exception:  # noqa: BLE001
            pass
        finally:
            conn.close()
