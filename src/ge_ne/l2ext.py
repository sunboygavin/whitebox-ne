"""LLDP 与 VRRP（VPP 数据面插件实现）。

LLDP（华为写法）：
    lldp enable                                  全局开（缺省关，与华为一致）
    lldp message-transmission interval 30        发送间隔
    lldp message-transmission hold-multiplier 4  TTL = 间隔 × 倍数
    interface GE0/0/1 / undo lldp enable         单个口不发
    display lldp neighbor [brief]                邻居（VPP lldp 插件收到的 LLDPDU）
    display lldp local                           本端通告内容
  通告：系统名 = sysname，端口描述 = 华为接口名（有 description 时用 description），管理地址 = LoopBack0 地址。

VRRP（VRRPv3，RFC 5798，IPv4）：
    interface GE0/0/1
     vrrp vrid 1 virtual-ip 10.1.0.254
     vrrp vrid 1 priority 120                    缺省 100
     vrrp vrid 1 timer advertise 1               秒，缺省 1
     vrrp vrid 1 preempt-mode disable            缺省抢占
     vrrp vrid 1 track interface GE0/0/0 reduced 30   上行口 down 时降优先级
    display vrrp [brief]
  虚地址在 Master 上可 ping（accept 模式）。协议报文收发、状态机都在 VPP vrrp 插件里。
"""

from __future__ import annotations

import re

SYSTEM_PATTERNS = [
    "lldp enable",
    "undo lldp enable",
    "lldp message-transmission interval <5-32768>",
    "lldp message-transmission hold-multiplier <2-10>",
    "undo lldp message-transmission { interval | hold-multiplier }",
]
INTERFACE_PATTERNS = [
    "lldp enable",
    "undo lldp enable",
    "vrrp vrid <1-255> virtual-ip <A.B.C.D>",
    "undo vrrp vrid <1-255> [ virtual-ip <A.B.C.D> ]",
    "vrrp vrid <1-255> priority <1-254>",
    "undo vrrp vrid <1-255> priority",
    "vrrp vrid <1-255> timer advertise <1-255>",
    "undo vrrp vrid <1-255> timer advertise",
    "vrrp vrid <1-255> preempt-mode disable",
    "undo vrrp vrid <1-255> preempt-mode",
    "vrrp vrid <1-255> track interface <IFNAME> reduced <1-255>",
    "undo vrrp vrid <1-255> track interface <IFNAME>",
    # IPv6 VRRP（VRRPv3）：先配链路本地虚地址，再配全局虚地址；通告间隔单位厘秒（缺省 100，即 1 秒）
    "vrrp6 vrid <1-255> virtual-ip <X:X::X:X> [ link-local ]",
    "undo vrrp6 vrid <1-255> [ virtual-ip <X:X::X:X> ]",
    "vrrp6 vrid <1-255> priority <1-254>",
    "undo vrrp6 vrid <1-255> priority",
    "vrrp6 vrid <1-255> timer advertise <10-4095>",
    "undo vrrp6 vrid <1-255> timer advertise",
    "vrrp6 vrid <1-255> preempt-mode disable",
    "undo vrrp6 vrid <1-255> preempt-mode",
    "vrrp6 vrid <1-255> track interface <IFNAME> reduced <1-255>",
    "undo vrrp6 vrid <1-255> track interface <IFNAME>",
]
DISPLAY_PATTERNS = [
    "display lldp neighbor [ brief ]",
    "display lldp neighbor interface <IFNAME>",
    "display lldp local",
    "display vrrp [ brief ]",
    "display vrrp interface <IFNAME> [ vrid <1-255> ]",
    "display vrrp6 [ brief ]",
    "display vrrp6 interface <IFNAME> [ vrid <1-255> ]",
]
KW_HELP = {
    "lldp": "链路层发现协议", "message-transmission": "LLDP 报文发送参数", "hold-multiplier": "TTL 倍数",
    "neighbor": "邻居", "local": "本端信息", "vrrp": "虚拟路由冗余协议", "vrid": "备份组号",
    "virtual-ip": "虚拟 IP", "preempt-mode": "抢占模式", "advertise": "通告间隔（秒）", "reduced": "降低的优先级",
    "track": "联动", "vrrp6": "IPv6 虚拟路由冗余协议（VRRPv3）", "link-local": "链路本地地址",
}


def ensure(node) -> dict:
    d = getattr(node, "l2ext", None)
    if not isinstance(d, dict):
        d = {}
    d.setdefault("lldp", {"enabled": False, "interval": 30, "hold": 4, "disabled_ifs": []})
    d.setdefault("vrrp", {})   # "GE0/0/1:1" -> {...}
    d.setdefault("applied", {"lldp": None, "vrrp": {}})
    node.l2ext = d
    return d


def handle_config(shell, parts: list[str]) -> str | None:
    node = shell.node
    v = shell.view
    undo = parts[0] == "undo"
    p = parts[1:] if undo else parts
    if not p:
        return None
    if v == "system" and p[0] == "lldp":
        d = ensure(node)
        ll = d["lldp"]
        if p == ["lldp", "enable"]:
            ll["enabled"] = not undo
        elif p[:2] == ["lldp", "message-transmission"]:
            if p[2] == "interval":
                ll["interval"] = 30 if undo else int(p[3])
            else:
                ll["hold"] = 4 if undo else int(p[3])
        else:
            return None
        return apply(node) or _save(node)
    if v != "interface":
        return None
    ifn = shell.ctx.get("if", "")
    if p == ["lldp", "enable"]:
        d = ensure(node)
        lst = d["lldp"]["disabled_ifs"]
        if undo and ifn not in lst:
            lst.append(ifn)
        elif not undo and ifn in lst:
            lst.remove(ifn)
        return apply(node) or _save(node)
    if p[:1] == ["vrrp6"] and len(p) >= 3 and p[1] == "vrid":
        return _vrrp6(node, ifn, p, undo)
    if p[:1] == ["vrrp"] and len(p) >= 3 and p[1] == "vrid":
        node.require("vrrp")
        d = ensure(node)
        vrid = int(p[2])
        key = f"{ifn}:{vrid}"
        rest = p[3:]
        cur = d["vrrp"].get(key)
        if undo and not rest:
            d["vrrp"].pop(key, None)
            return apply(node) or _save(node)
        if not rest:
            return None
        if rest[0] == "virtual-ip":
            if undo:
                d["vrrp"].pop(key, None)
                return apply(node) or _save(node)
            st = node.ifs.get(ifn) or {}
            if not st.get("ipv4"):
                return "Error: 先在接口上配置 IPv4 地址，VRRP 虚地址要与接口地址同网段"
            import ipaddress

            net = ipaddress.IPv4Interface(st["ipv4"]).network
            vip = ipaddress.IPv4Address(rest[1])
            if vip not in net:
                return f"Error: 虚地址 {vip} 不在接口网段 {net} 内"
            if str(vip) == st["ipv4"].split("/")[0]:
                return "Error: 虚地址不能与接口地址相同（本设备不做 IP 拥有者）"
            for k, o in d["vrrp"].items():
                if k != key and o.get("vip") == str(vip):
                    return f"Error: 虚地址 {vip} 已被备份组 {k} 使用"
            if cur is None:
                cur = d["vrrp"][key] = {"if": ifn, "vrid": vrid, "vip": "", "priority": 100, "interval": 1,
                                        "preempt": True, "track": {}}
            cur["vip"] = str(vip)
        else:
            if cur is None:
                return f"Error: 备份组 {vrid} 不存在，先配置 vrrp vrid {vrid} virtual-ip"
            if rest[0] == "priority":
                cur["priority"] = 100 if undo else int(rest[1])
            elif rest[:2] == ["timer", "advertise"]:
                cur["interval"] = 1 if undo else int(rest[2])
            elif rest[0] == "preempt-mode":
                cur["preempt"] = undo
            elif rest[:2] == ["track", "interface"]:
                from .ports import parse_interface

                tif = parse_interface(rest[2])["huawei"]
                if undo:
                    cur["track"].pop(tif, None)
                else:
                    if tif not in node.ifs:
                        if not tif.startswith("GE") or "." in tif:
                            return f"Error: 接口 {tif} 不存在"
                        node.ensure_if(tif)  # 物理口总是存在，只是还没配置过
                    cur["track"][tif] = int(rest[4])
            else:
                return None
        return apply(node) or _save(node)
    return None


def _vrrp6(node, ifn: str, p: list[str], undo: bool) -> str | None:
    import ipaddress

    node.require("vrrp")
    d = ensure(node)
    vrid = int(p[2])
    key = f"{ifn}:{vrid}:v6"
    rest = p[3:]
    cur = d["vrrp"].get(key)
    if undo and not rest:
        d["vrrp"].pop(key, None)
        return apply(node) or _save(node)
    if not rest:
        return None
    if rest[0] == "virtual-ip":
        if undo:
            if cur is None:
                return f"Error: 备份组 {vrid} 不存在"
            if len(rest) > 1:
                a = str(ipaddress.IPv6Address(rest[1]))
                if a == cur.get("ll"):
                    if cur.get("vips"):
                        return "Error: 先删除全局虚地址，再删除链路本地虚地址"
                    d["vrrp"].pop(key, None)
                elif a in cur.get("vips", []):
                    cur["vips"].remove(a)
                else:
                    return f"Error: 备份组 {vrid} 没有虚地址 {a}"
            else:
                d["vrrp"].pop(key, None)
            return apply(node) or _save(node)
        st = node.ifs.get(ifn) or {}
        if not (st.get("ipv6") or st.get("ipv6_enable")):
            return "Error: 先在接口上执行 ipv6 enable 并配置 IPv6 地址"
        try:
            a = ipaddress.IPv6Address(rest[1])
        except ValueError:
            return f"Error: 虚地址 {rest[1]} 格式错误"
        ll = len(rest) > 2 and rest[2] == "link-local"
        if ll != a.is_link_local:
            return ("Error: 链路本地虚地址要带 link-local 关键字" if a.is_link_local
                    else "Error: link-local 只能用于 FE80::/10 的地址")
        if cur is None:
            if not ll:
                return "Error: 先配置链路本地虚地址（vrrp6 vrid N virtual-ip FE80::X link-local）"
            cur = d["vrrp"][key] = {"if": ifn, "vrid": vrid, "v6": True, "ll": "", "vips": [], "priority": 100,
                                    "interval": 100, "preempt": True, "track": {}}
        if ll:
            cur["ll"] = str(a)
        else:
            if st.get("ipv6"):
                net = ipaddress.IPv6Interface(st["ipv6"]).network
                if a not in net:
                    return f"Error: 虚地址 {a} 不在接口网段 {net} 内"
                if str(a) == st["ipv6"].split("/")[0]:
                    return "Error: 虚地址不能与接口地址相同（本设备不做 IP 拥有者）"
            for k, o in d["vrrp"].items():
                if k != key and str(a) in (o.get("vips") or []):
                    return f"Error: 虚地址 {a} 已被备份组 {k} 使用"
            if str(a) not in cur["vips"]:
                if len(cur["vips"]) >= 15:
                    return "Error: 每个备份组最多 16 个虚地址"
                cur["vips"].append(str(a))
        return apply(node) or _save(node)
    if cur is None:
        return f"Error: 备份组 {vrid} 不存在，先配置 vrrp6 vrid {vrid} virtual-ip FE80::X link-local"
    if rest[0] == "priority":
        cur["priority"] = 100 if undo else int(rest[1])
    elif rest[:2] == ["timer", "advertise"]:
        cur["interval"] = 100 if undo else int(rest[2])
    elif rest[0] == "preempt-mode":
        cur["preempt"] = undo
    elif rest[:2] == ["track", "interface"]:
        from .ports import parse_interface

        tif = parse_interface(rest[2])["huawei"]
        if undo:
            cur["track"].pop(tif, None)
        else:
            if tif not in node.ifs:
                if not tif.startswith("GE") or "." in tif:
                    return f"Error: 接口 {tif} 不存在"
                node.ensure_if(tif)
            cur["track"][tif] = int(rest[4])
    else:
        return None
    return apply(node) or _save(node)


def _save(node) -> str:
    node.save()
    return ""


def _mgmt_ip(node) -> str:
    st = node.ifs.get("LoopBack0") or {}
    return (st.get("ipv4") or "").split("/")[0]


def apply(node) -> str:
    """幂等对账：内容不变不下发"""
    d = ensure(node)
    b = node.backend
    msgs = []
    ll = d["lldp"]
    want_l = None
    if ll["enabled"]:
        ports = {}
        for name, st in sorted(node.ifs.items()):
            if st.get("kind") != "ge" or st.get("vlan") or not st.get("vpp"):
                continue
            ports[st["vpp"]] = {"desc": (st.get("description") or name)[:64].replace(" ", "_"),
                                "on": name not in ll["disabled_ifs"]}
        want_l = {"sys": node.sysname, "int": ll["interval"], "hold": ll["hold"], "mgmt": _mgmt_ip(node),
                  "ports": ports}
    have_l = d["applied"].get("lldp")
    if want_l != have_l:
        if want_l:
            b.vpp(f"set lldp system-name {want_l['sys']} tx-interval {want_l['int']} tx-hold {want_l['hold']}")
            for vif, pp in want_l["ports"].items():
                if pp["on"]:
                    mg = f" mgmt-ip4 {want_l['mgmt']}" if want_l["mgmt"] else ""
                    b.vpp(f"set interface lldp {vif} port-desc {pp['desc']}{mg}")
                else:
                    b.vpp(f"set interface lldp {vif} disable")
        elif have_l:
            for vif in have_l.get("ports", {}):
                b.vpp(f"set interface lldp {vif} disable")
        d["applied"]["lldp"] = want_l
    # VRRP
    have_v = d["applied"].get("vrrp") or {}
    want_v = {}
    for key, o in d["vrrp"].items():
        st = node.ifs.get(o["if"]) or {}
        vif = st.get("vpp")
        v6 = bool(o.get("v6"))
        addrs = ([o["ll"]] + list(o.get("vips") or [])) if v6 else [o.get("vip")]
        if not vif or not all(addrs) or (v6 and not o.get("ll")):
            continue
        tracks = {}
        for tif, red in o.get("track", {}).items():
            tvif = (node.ifs.get(tif) or {}).get("vpp")
            if tvif:
                tracks[tvif] = red
        want_v[key] = {"vif": vif, "vrid": o["vrid"], "vip": " ".join(addrs), "prio": o["priority"],
                       "int": o["interval"] if v6 else o["interval"] * 100, "preempt": o["preempt"],
                       "track": tracks, "v6": v6}
    for key, h in have_v.items():
        if want_v.get(key) != h:
            six = " ipv6" if h.get("v6") else ""
            b.vpp(f"vrrp proto stop {h['vif']} vr_id {h['vrid']}{six}")
            b.vpp(f"vrrp vr del {h['vif']} vr_id {h['vrid']}{six}")
    for key, w in want_v.items():
        if have_v.get(key) == w:
            continue
        six = " ipv6" if w.get("v6") else ""
        cmd = (f"vrrp vr add {w['vif']} vr_id {w['vrid']}{six} priority {w['prio']} interval {w['int']} accept_mode"
               + ("" if w["preempt"] else " no_preempt") + f" {w['vip']}")
        out = b.vpp(cmd)
        if out.strip() and ("error" in out.lower() or "unknown" in out.lower() or "failed" in out.lower()):
            msgs.append(f"Error: VPP 拒绝 VRRP 配置：{out.strip()}")
            continue
        if w["track"]:
            sw = []
            for i, (tvif, red) in enumerate(sorted(w["track"].items())):
                idx = _sw_if_index(b, tvif)
                if idx is not None:
                    sw.append(f"track-index {idx} priority {red}")
            if sw:
                b.vpp(f"vrrp vr track-if add {w['vif']} vr_id {w['vrid']}{six} " + " ".join(sw))
        b.vpp(f"vrrp proto start {w['vif']} vr_id {w['vrid']}{six}")
    d["applied"]["vrrp"] = want_v
    return "\n".join(msgs)


def _sw_if_index(b, vif: str) -> int | None:
    for line in b.vpp(f"show interface {vif}").splitlines():
        cols = line.split()
        if len(cols) >= 2 and cols[0] == vif and cols[1].isdigit():
            return int(cols[1])
    return None


def reapply_all(node) -> str:
    d = ensure(node)
    d["applied"] = {"lldp": None, "vrrp": {}}
    return apply(node)


def running_config(node) -> list[str]:
    d = getattr(node, "l2ext", None)
    if not isinstance(d, dict):
        return []
    ll = d.get("lldp") or {}
    out = []
    if ll.get("enabled"):
        out.append("lldp enable")
        if ll.get("interval", 30) != 30:
            out.append(f"lldp message-transmission interval {ll['interval']}")
        if ll.get("hold", 4) != 4:
            out.append(f"lldp message-transmission hold-multiplier {ll['hold']}")
        out.append("#")
    return out


def interface_lines(node, ifn: str) -> list[str]:
    d = getattr(node, "l2ext", None)
    if not isinstance(d, dict):
        return []
    out = []
    if ifn in (d.get("lldp") or {}).get("disabled_ifs", []):
        out.append(" undo lldp enable")
    for key, o in sorted(d.get("vrrp", {}).items()):
        if o["if"] != ifn:
            continue
        if o.get("v6"):
            out.append(f" vrrp6 vrid {o['vrid']} virtual-ip {o['ll'].upper()} link-local")
            for a in o.get("vips") or []:
                out.append(f" vrrp6 vrid {o['vrid']} virtual-ip {a.upper()}")
            if o["priority"] != 100:
                out.append(f" vrrp6 vrid {o['vrid']} priority {o['priority']}")
            if o["interval"] != 100:
                out.append(f" vrrp6 vrid {o['vrid']} timer advertise {o['interval']}")
            if not o["preempt"]:
                out.append(f" vrrp6 vrid {o['vrid']} preempt-mode disable")
            for tif, red in o.get("track", {}).items():
                out.append(f" vrrp6 vrid {o['vrid']} track interface {tif} reduced {red}")
            continue
        out.append(f" vrrp vrid {o['vrid']} virtual-ip {o['vip']}")
        if o["priority"] != 100:
            out.append(f" vrrp vrid {o['vrid']} priority {o['priority']}")
        if o["interval"] != 1:
            out.append(f" vrrp vrid {o['vrid']} timer advertise {o['interval']}")
        if not o["preempt"]:
            out.append(f" vrrp vrid {o['vrid']} preempt-mode disable")
        for tif, red in o.get("track", {}).items():
            out.append(f" vrrp vrid {o['vrid']} track interface {tif} reduced {red}")
    return out


# ----------------------------------------------------------------------
def handle_display(shell, what: str) -> str | None:
    node = shell.node
    w = what.split()
    if w[:1] == ["lldp"]:
        d = ensure(node)
        b = node.backend
        if w[1:2] == ["local"]:
            ll = d["lldp"]
            return "\n".join([
                f"System information",
                f"Chassis type          : macAddress",
                f"System name           : {node.sysname}",
                f"LLDP status           : {'enabled' if ll['enabled'] else 'disabled'}",
                f"Message interval      : {ll['interval']}",
                f"Hold multiplier       : {ll['hold']}",
                f"Management address    : {_mgmt_ip(node) or '-'}",
            ])
        if not d["lldp"]["enabled"]:
            return "Info: Global LLDP is not enabled."
        nbrs = parse_lldp(b.vpp("show lldp detail"), node)
        if "interface" in w:
            from .ports import parse_interface

            want = parse_interface(w[w.index("interface") + 1])["huawei"]
            nbrs = [n for n in nbrs if n["local"] == want]
        if "brief" in w:
            out = ["Local Intf       Neighbor Chassis ID      Neighbor Intf             Last heard", "-" * 78]
            for n in nbrs:
                out.append(f"{n['local']:<16} {n['chassis'][:24]:<24} {n['port'][:25]:<25} {n['heard']}")
            return "\n".join(out)
        out = []
        for n in nbrs:
            out += [f"{n['local']} has 1 neighbor(s):", "",
                    "Neighbor index :1",
                    f"Chassis type   :macAddress",
                    f"Chassis ID     :{n['chassis']}",
                    f"Port ID type   :interfaceName",
                    f"Port ID        :{n['portid']}",
                    f"Port description :{n['port']}",
                    f"Last heard     :{n['heard']}",
                    "（数据面 LLDP 只保存对端机箱 ID 与端口 ID，系统名等 TLV 不保存）", ""]
        return "\n".join(out) or "Info: 没有 LLDP 邻居"
    if w[:1] in (["vrrp"], ["vrrp6"]):
        node.require("vrrp")
        d = ensure(node)
        v6 = w[0] == "vrrp6"
        st = parse_vrrp(node.backend.vpp("show vrrp vr"), node)
        rows = []
        for key, o in sorted(d["vrrp"].items()):
            if bool(o.get("v6")) != v6:
                continue
            vif = (node.ifs.get(o["if"]) or {}).get("vpp")
            s = st.get((vif, o["vrid"], v6)) or {}
            if v6:
                o = dict(o, vip=" ".join([o.get("ll", "").upper()] + [a.upper() for a in o.get("vips") or []]))
            rows.append((o, s))
        if "interface" in w:
            from .ports import parse_interface

            want = parse_interface(w[w.index("interface") + 1])["huawei"]
            rows = [r for r in rows if r[0]["if"] == want]
            if "vrid" in w:
                rows = [r for r in rows if r[0]["vrid"] == int(w[w.index("vrid") + 1])]
        if "brief" in w:
            out = ["Total:%d     Master:%d     Backup:%d     Non-active:%d" % (
                len(rows), sum(1 for _, s in rows if s.get("state") == "Master"),
                sum(1 for _, s in rows if s.get("state") == "Backup"),
                sum(1 for _, s in rows if s.get("state") not in ("Master", "Backup"))),
                "VRID  State        Interface                Type     Virtual IP", "-" * 66]
            for o, s in rows:
                out.append(f"{o['vrid']:<5} {s.get('state', 'Initialize'):<12} {o['if']:<24} {'Normal':<8} {o['vip']}")
            return "\n".join(out)
        out = []
        for o, s in rows:
            out += [f"  {o['if']} | Virtual Router {o['vrid']}",
                    f"    State           : {s.get('state', 'Initialize')}",
                    f"    Virtual IP      : {o['vip']}",
                    f"    PriorityRun     : {s.get('prio_run', o['priority'])}",
                    f"    PriorityConfig  : {o['priority']}",
                    f"    Preempt         : {'YES' if o['preempt'] else 'NO'}   Delay Time : 0 s",
                    *([f"    TimerRun        : {o['interval']} cs", f"    TimerConfig     : {o['interval']} cs"]
                      if v6 else
                      [f"    TimerRun        : {o['interval']} s", f"    TimerConfig     : {o['interval']} s"]),
                    f"    Auth type       : NONE",
                    f"    Virtual MAC     : 0000-5e00-0{'2' if v6 else '1'}{o['vrid']:02x}",
                    f"    Check TTL       : YES",
                    f"    Config type     : normal-vrrp",
                    f"    Backup-forward  : disabled",
                    *[f"    Track IF        : {t}   Priority reduced : {r}   IF state : {_ifstate(node, t)}"
                      for t, r in o.get("track", {}).items()],
                    ""]
        return "\n".join(out) or f"Info: 没有配置 {'VRRP6' if v6 else 'VRRP'} 备份组"
    return None


def _ifstate(node, ifn: str) -> str:
    vif = (node.ifs.get(ifn) or {}).get("vpp")
    if not vif:
        return "DOWN"
    out = node.backend.vpp(f"show interface {vif}")
    return "UP" if " up " in out else "DOWN"


def parse_lldp(text: str, node) -> list[dict]:
    """show lldp detail。VPP lldp 插件只保存对端的机箱 ID（MAC）与端口 ID，不保存系统名/端口描述。"""
    by_vpp = {st.get("vpp"): name for name, st in node.ifs.items() if st.get("vpp")}
    out: list[dict] = []
    cur: dict | None = None
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"Local Interface name:\s*(\S+)", line)
        if m:
            cur = {"local": by_vpp.get(m.group(1), m.group(1)), "chassis": "", "portid": "", "port": "-",
                   "sysname": "-", "mgmt": "", "ttl": "", "heard": ""}
            out.append(cur)
            continue
        if cur is None:
            continue
        if line.startswith("Peer chassis ID:"):
            cur["chassis"] = line.split(":", 1)[1].strip().split("(")[0]
        elif line.startswith("Remote port ID:"):
            cur["portid"] = line.split(":", 1)[1].strip().split("(")[0]
            # 对端也是本系列网元时，端口 ID 是 VPP 接口名 host-geXYZ：换成华为接口名显示
            m2 = re.fullmatch(r"host-ge(\d{3})(\.\d+)?", cur["portid"])
            cur["port"] = f"GE0/0/{int(m2.group(1))}{m2.group(2) or ''}" if m2 else cur["portid"]
        elif line.startswith("Last packet received:"):
            cur["heard"] = line.split(":", 1)[1].strip()
    return [n for n in out if n["chassis"]]


def parse_vrrp(text: str, node) -> dict:
    """show vrrp vr → {(vpp 接口名, vrid): {state, prio_run, master_down}}"""
    sw2vif = {}
    for st in node.ifs.values():
        vif = st.get("vpp")
        if vif:
            idx = _sw_if_index(node.backend, vif)
            if idx is not None:
                sw2vif[idx] = vif
    out: dict = {}
    cur: dict | None = None
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"\[\d+\] sw_if_index (\d+) VR ID (\d+) (IPv4|IPv6)", line)
        if m:
            cur = {"state": "Initialize"}
            vif = sw2vif.get(int(m.group(1)), "")
            out[(vif, int(m.group(2)), m.group(3) == "IPv6")] = cur
            if m.group(3) == "IPv4":
                out[(vif, int(m.group(2)))] = cur  # 老调用方按 (接口, vrid) 取 IPv4
            continue
        if cur is None:
            continue
        m = re.match(r"state (\S+)", line)
        if m:
            cur["state"] = m.group(1).capitalize()
        m = re.match(r"priority: configured (\d+) adjusted (\d+)", line)
        if m:
            cur["prio_run"] = int(m.group(2))
        m = re.search(r"master adv (\d+)", line)
        if m:
            cur["master_adv"] = int(m.group(1))
    return out
