"""运行配置与控制面（控制面）、转发面（转发面）实际状态的一致性巡检。

真实路由器只有一份运行配置，转发表由它生成；这里的控制面和转发面是独立进程，有人直接用 vtysh / vppctl
改过、组件重启后回放不全、下发中途失败，都会让“配置里有、实际没有”或反过来。排障时看配置以为没问题，
实际流量不通，最难查。所以主程序周期比对两边（缺省 5 分钟一次），连续两次发现同一处不一致就报告警
config-inconsistent，恢复一致后告警自动清除。随时可以用命令看：

    display configuration consistency [ verbose ]   立即比对一次；缺省只列不一致和读不到的项

比对的是最基本、最影响业务的几项：接口地址（主、从、IPv6，FRR 与 VPP 两边）、接口管理状态（转发面）、
静态路由（控制面）、路由协议进程（控制面）。读不到实际状态（组件没起来、命令超时）记为“无法读取”，不算不一致，
也不报告警（组件故障另有告警）。
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import threading
import time
from pathlib import Path

ALARM_KEY = "config-inconsistent"
INTERVAL = int(os.environ.get("NE_CONSISTENCY_INTERVAL", "300"))
FIRST_DELAY = int(os.environ.get("NE_CONSISTENCY_FIRST", "120"))

DISPLAY_PATTERNS = ["display configuration consistency [ verbose ]"]
KW_HELP = {"consistency": "配置与控制面/转发面实际状态是否一致（立即比对）"}

OK, BAD, UNKNOWN = "一致", "不一致", "无法读取"


# ---------------------------------------------------------------- 期望（配置库）


def expected(node) -> dict:
    """从运行配置取要比对的事实（调用方持总线锁，保证取到的是一个完整的配置版本）"""
    ifs = []
    for name, st in node.ifs.items():
        ifs.append({"huawei": name, "linux": st.get("linux"), "vpp": st.get("vpp"), "vrf": st.get("vrf") or "",
                    "ipv4": st.get("ipv4"), "ipv4_sub": list(st.get("ipv4_sub") or []), "ipv6": st.get("ipv6"),
                    "admin_up": st.get("admin_up")})
    routes = []
    for r in node.routes:
        tg = []
        if r.get("blackhole"):
            tg += ["blackhole", "null0", "reject"]
        if r.get("nh"):
            tg.append(r["nh"])
        ifn = r.get("ifname")
        if ifn:
            tg.append((node.ifs.get(ifn) or {}).get("linux") or ifn)
        if r.get("dev"):
            tg.append(r["dev"])
        label = r.get("nh") or r.get("ifname") or ("NULL0" if r.get("blackhole") else "")
        routes.append({"family": r.get("family", "ipv4"), "cidr": r["cidr"], "nh": label, "targets": tg,
                       "vrf": r.get("vrf") or ""})
    protos = []
    if node.ospf:
        protos.append(("OSPF " + str(node.ospf.get("id", "")), "router ospf"))
    if node.bgp:
        protos.append((f"BGP {node.bgp.get('asn')}", f"router bgp {node.bgp.get('asn')}"))
    if node.isis:
        protos.append((f"IS-IS {node.isis.get('id')}", f"router isis {node.isis.get('id')}"))
    # BGP 邻居：公网与各 VPN 实例的邻居、AS 号、IPv4 单播地址族去使能（FRR 缺省使能，去使能显示为 no ... activate）
    peers = []
    if node.bgp:
        off4 = set((node.bgp.get("af_peers_off") or {}).get("ipv4") or [])
        for p in node.bgp.get("peers") or []:
            peers.append({"vrf": "", "ip": p["ip"], "asn": str(p["asn"]),
                          "off": p["ip"] in off4 if ":" not in p["ip"] else None})
        for key, fam in (("vpn", "ipv4"), ("vpn6", "ipv6")):
            for vrf, af in (node.bgp.get(key) or {}).items():
                for p in af.get("peers") or []:
                    peers.append({"vrf": vrf, "ip": p["ip"], "asn": str(p["asn"]),
                                  "off": (not p.get("enable", True)) if fam == "ipv4" else None})
    return {"ifs": ifs, "routes": routes, "protos": protos, "peers": peers,
            "bgp_asn": str(node.bgp.get("asn")) if node.bgp else "",
            "cpbridge": bool(getattr(node, "cpbridge", False))}


# ---------------------------------------------------------------- 实际（FRR / VPP）


def _norm(cidr: str) -> str:
    try:
        return str(ipaddress.ip_interface(cidr))
    except ValueError:
        return cidr


def parse_frr(text: str) -> dict | None:
    """vtysh show running-config → {"ifs": {linux: {"addrs": set, "shutdown": bool}}, "routes": [...], "routers": [...]}"""
    if not text or "hostname" not in text and "interface" not in text and "router" not in text and "!" not in text:
        return None
    ifs: dict[str, dict] = {}
    routes: list[list[str]] = []
    vroutes: dict[str, list[list[str]]] = {}
    routers: list[str] = []
    bgp: dict[str, dict] = {}  # vrf（公网为 ""）-> {"asn": {ip: as}, "off": set(ipv4 单播去使能的邻居)}
    cur = None
    vrf_blk = None
    bgp_blk = None
    af = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.startswith(" "):
            cur = None
            vrf_blk = None
            bgp_blk = None
            af = ""
            m = re.match(r"^interface (\S+)", line)
            if m:
                cur = ifs.setdefault(m.group(1), {"addrs": set(), "shutdown": False})
                continue
            if line.startswith("router "):
                routers.append(line)
                m = re.match(r"^router bgp (\d+)(?: vrf (\S+))?", line)
                if m:
                    bgp_blk = bgp.setdefault(m.group(2) or "", {"asn": {}, "off": set()})
            elif line.startswith("ip route ") or line.startswith("ipv6 route "):
                routes.append(line.split())
            elif line.startswith("vrf "):
                vrf_blk = vroutes.setdefault(line.split()[1], [])
            continue
        if vrf_blk is not None:
            w = line.split()
            if w[:2] in (["ip", "route"], ["ipv6", "route"]):
                vrf_blk.append(w)
            continue
        if bgp_blk is not None:
            w = line.split()
            if w[:1] == ["address-family"]:
                af = " ".join(w[1:3])
            elif w == ["exit-address-family"]:
                af = ""
            elif not af and w[:1] == ["neighbor"] and w[2:3] == ["remote-as"] and len(w) >= 4:
                bgp_blk["asn"][w[1]] = w[3]
            elif af == "ipv4 unicast" and w[:1] == ["no"] and w[3:4] == ["activate"]:
                bgp_blk["off"].add(w[2])
            continue
        if cur is None:
            continue
        w = line.split()
        if w[:2] in (["ip", "address"], ["ipv6", "address"]) and len(w) >= 3:
            cur["addrs"].add(_norm(w[2]))
        elif w == ["shutdown"]:
            cur["shutdown"] = True
    return {"ifs": ifs, "routes": routes, "routers": routers, "vroutes": vroutes, "bgp": bgp}


def parse_vpp_addrs(text: str) -> dict | None:
    """vppctl show interface address → {vpp 接口名: set(地址)}"""
    if not text or "(" not in text:
        return None
    out: dict[str, set] = {}
    cur = None
    for line in text.splitlines():
        m = re.match(r"^(\S+) \((up|dn|down)\):", line)
        if m:
            cur = out.setdefault(m.group(1), set())
            continue
        m = re.match(r"^\s+L3 (\S+)", line)
        if m and cur is not None:
            cur.add(_norm(m.group(1)))
    return out


def parse_vpp_state(text: str) -> dict | None:
    """vppctl show interface → {vpp 接口名: up/down}（管理状态）"""
    if not text or "Name" not in text:
        return None
    out = {}
    for line in text.splitlines():
        m = re.match(r"^(\S+)\s+(\d+)\s+(up|down)\s", line)
        if m:
            out[m.group(1)] = m.group(3)
    return out


def actual(backend) -> dict:
    def safe(fn, *a):
        try:
            return fn(*a)
        except Exception:  # noqa: BLE001
            return ""

    return {"frr": parse_frr(safe(backend.vtysh, "show running-config")),
            "vpp_addr": parse_vpp_addrs(safe(backend.vpp, "show interface address")),
            "vpp_state": parse_vpp_state(safe(backend.vpp, "show interface"))}


# ---------------------------------------------------------------- 比对


def compare(exp: dict, act: dict) -> list[dict]:
    items: list[dict] = []

    def add(item, want, have, result):
        items.append({"item": item, "expected": want, "actual": have, "result": result})

    frr, vaddr, vstate = act.get("frr"), act.get("vpp_addr"), act.get("vpp_state")
    for i in exp["ifs"]:
        want = [a for a in [i["ipv4"], *i["ipv4_sub"], i["ipv6"]] if a]
        want_n = {_norm(a) for a in want}
        # FRR：接口地址
        if want:
            if frr is None:
                add(f"{i['huawei']} 地址（控制面）", " ".join(want), "-", UNKNOWN)
            else:
                have = (frr["ifs"].get(i["linux"]) or {}).get("addrs", set())
                missing = want_n - have
                extra = {a for a in have - want_n if not a.startswith("fe80")}
                add(f"{i['huawei']} 地址（控制面）", " ".join(want), " ".join(sorted(have)) or "-",
                    BAD if missing or extra else OK)
        # VPP：接口地址（接口在 VPP 里有才比；VRF 接口地址在 VPP 里表号不同，同样按地址比）
        if want and i["vpp"]:
            if vaddr is None:
                add(f"{i['huawei']} 地址（转发面）", " ".join(want), "-", UNKNOWN)
            elif i["vpp"] not in vaddr:
                add(f"{i['huawei']} 地址（转发面）", " ".join(want), "转发面没有该接口", BAD)
            else:
                have = {a for a in vaddr[i["vpp"]] if not a.startswith("fe80")}
                add(f"{i['huawei']} 地址（转发面）", " ".join(want), " ".join(sorted(have)) or "-",
                    BAD if want_n - have or have - want_n else OK)
        # VPP：管理状态（配置里明确 shutdown / undo shutdown 过才比）
        if i["admin_up"] is not None and i["vpp"]:
            want_s = "up" if i["admin_up"] else "down"
            if vstate is None:
                add(f"{i['huawei']} 管理状态（转发面）", want_s, "-", UNKNOWN)
            else:
                have_s = vstate.get(i["vpp"], "转发面没有该接口")
                add(f"{i['huawei']} 管理状态（转发面）", want_s, have_s, OK if have_s == want_s else BAD)
    for r in exp["routes"]:
        label = (f"VPN {r['vrf']} " if r.get("vrf") else "") + f"静态路由 {r['cidr']} 下一跳 {r['nh']}（控制面）"
        if frr is None:
            add(label, "存在", "-", UNKNOWN)
            continue
        kw = "ipv6" if r["family"] == "ipv6" else "ip"
        tg = {t.lower() for t in r["targets"]}
        pool = (frr.get("vroutes") or {}).get(r["vrf"], []) if r.get("vrf") else frr["routes"]
        # FRR 把 VPN 静态路由写成 “ip route P NH vrf V” 或放在 “vrf V” 段里，两处都找
        if r.get("vrf"):
            pool = pool + [w for w in frr["routes"] if "vrf" in w and w[w.index("vrf") + 1:w.index("vrf") + 2] == [r["vrf"]]]
        hit = any(w[0] == kw and len(w) > 3 and _norm(w[2]) == _norm(r["cidr"])
                  and tg & {x.lower() for x in w[3:]} for w in pool)
        add(label, "存在", "存在" if hit else "没有", OK if hit else BAD)
    if frr is not None and exp.get("bgp_asn"):
        bgp = frr.get("bgp") or {}
        want_by_vrf: dict[str, dict] = {}
        for p in exp.get("peers") or []:
            want_by_vrf.setdefault(p["vrf"], {})[p["ip"]] = p
            label = f"BGP{' VPN ' + p['vrf'] if p['vrf'] else ''} 邻居 {p['ip']}（控制面）"
            have = (bgp.get(p["vrf"]) or {}).get("asn", {}).get(p["ip"])
            add(label, f"AS {p['asn']}", f"AS {have}" if have else "没有", OK if have == p["asn"] else BAD)
            if p.get("off") is not None and have:
                off = p["ip"] in (bgp.get(p["vrf"]) or {}).get("off", set())
                add(f"{label[:-5]} IPv4 单播使能（控制面）", "去使能" if p["off"] else "使能",
                    "去使能" if off else "使能", OK if off == p["off"] else BAD)
        # 控制面里有、配置里没有的邻居（例如配置删了但下发失败）
        for vrf, blk in bgp.items():
            for ip, asn in blk.get("asn", {}).items():
                if ip not in want_by_vrf.get(vrf, {}):
                    add(f"BGP{' VPN ' + vrf if vrf else ''} 邻居 {ip}（控制面）", "没有", f"AS {asn}", BAD)
    for name, head in exp["protos"]:
        label = f"{name} 进程（控制面）"
        if frr is None:
            add(label, "存在", "-", UNKNOWN)
            continue
        hit = any(x == head or x.startswith(head + " ") for x in frr["routers"])
        add(label, "存在", "存在" if hit else "没有", OK if hit else BAD)
    return items


def run_once(node, lock=None) -> dict:
    """比对一次。lock 为总线锁：取期望时持锁；读实际状态不持锁（不挡配置）；读完配置又变了则作废重来一次。"""
    import contextlib

    lock = lock or contextlib.nullcontext()
    for _ in range(3):
        with lock:
            ver = len(node.applied_cli)
            exp = expected(node)
        act = actual(node.backend)
        with lock:
            if len(node.applied_cli) == ver:
                break
    items = compare(exp, act)
    res = {"ts": time.strftime("%F %T"), "items": items,
           "bad": sum(1 for x in items if x["result"] == BAD),
           "unknown": sum(1 for x in items if x["result"] == UNKNOWN), "total": len(items)}
    try:
        (Path(node.root) / "consistency.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                                          encoding="utf-8")
    except OSError:
        pass
    return res


def render(res: dict, verbose: bool = False) -> str:
    rows = [f" Check time : {res['ts']}",
            f" Items      : {res['total']}（一致 {res['total'] - res['bad'] - res['unknown']}，"
            f"不一致 {res['bad']}，无法读取 {res['unknown']}）"]
    if res["bad"]:
        rows.append(" Result     : 不一致。确认是否有人在 diagnose 视图或系统底层改过组件状态；按配置恢复可重新下发对应命令，"
                    "或 reboot 按启动配置恢复（先 save）。")
    elif res["unknown"]:
        rows.append(" Result     : 部分状态读不到（控制面或转发面组件未运行），display process 查看组件状态。")
    else:
        rows.append(" Result     : 一致")
    show = [x for x in res["items"] if verbose or x["result"] != OK]
    if show:
        rows += [" ------------------------------------------------------------------------------",
                 f" {'Item':<34} {'Expected':<20} {'Actual':<20} Result",
                 " ------------------------------------------------------------------------------"]
        for x in show:
            rows.append(f" {x['item']:<34} {x['expected']:<20} {x['actual']:<20} {x['result']}")
    return "\n".join(rows)


def handle_display(shell, what: str) -> str | None:
    w = what.split()
    if w[:2] != ["configuration", "consistency"]:
        return None
    hb = getattr(shell, "hub", None)
    res = run_once(shell.node, hb.lock if hb is not None else None)
    return render(res, verbose="verbose" in w[2:])


# ---------------------------------------------------------------- 主程序周期巡检


class Watch:
    """连续两次看到同一处不一致才告警（组件重启、配置回放过程中的瞬时差异不报）"""

    def __init__(self, node):
        self.node = node
        self.last: set = set()
        self.alarmed = False

    def feed(self, res: dict) -> None:
        bad = {(x["item"], x["expected"]) for x in res["items"] if x["result"] == BAD}
        stable = bad & self.last
        self.last = bad
        if stable:
            names = "；".join(sorted(i for i, _ in stable)[:3]) + (" 等" if len(stable) > 3 else "")
            self.node.raise_alarm(ALARM_KEY, f"配置与控制面/转发面实际状态有 {len(stable)} 处不一致：{names}。"
                                             "display configuration consistency 查看")
            if not self.alarmed:
                self.node.audit("system", f"consistency check: {len(stable)} mismatch(es)", names)
            self.alarmed = True
        elif not bad and self.alarmed:
            self.node.clear_alarm(ALARM_KEY)
            self.node.audit("system", "consistency check: back to consistent", "")
            self.alarmed = False


def start(name: str, root: Path) -> threading.Thread:
    th = threading.Thread(target=_loop, args=(name, root), name="consistency", daemon=True)
    th.start()
    return th


def _loop(name: str, root: Path) -> None:
    from . import hub, lifecycle

    time.sleep(FIRST_DELAY)
    watch = None
    while True:
        try:
            h = hub.get(name)
            if h is not None and lifecycle.state(root).get("phase") == "ready":
                if watch is None or watch.node is not h.node:
                    watch = Watch(h.node)
                watch.feed(run_once(h.node, h.lock))
        except Exception:  # noqa: BLE001
            pass
        time.sleep(INTERVAL)
