"""网元配置状态，并把华为命令落到 FRR / VPP / 扩展引擎。"""

from __future__ import annotations

import ipaddress
import json
import re
import os
from datetime import datetime, timezone
from pathlib import Path

from .backend import CommandError, DryBackend
from .engine import AclRule, ApnInstance, DataEngine, IfitInstance, SecurityPolicy
from .ports import TOTAL_PORTS, parse_interface
from .srv6evpn import Srv6EvpnMixin
from .profile import (
    BFD_MAX_DETECT_MS,
    BFD_MIN_TX_MS,
    IFIT_PERIODS,
    SID_CAPACITY,
    TELEMETRY_MIN_MS,
    FeatureDisabled,
    Profile,
)


def prefix_len(mask: str) -> int:
    if str(mask).isdigit():
        n = int(mask)
        if not 0 <= n <= 128:
            raise ValueError(f"非法前缀长度 {mask}")
        return n
    parts = [int(x) for x in mask.split(".")]
    if len(parts) != 4 or any(p < 0 or p > 255 for p in parts):
        raise ValueError(f"非法掩码 {mask}")
    return sum(bin(p).count("1") for p in parts)


def wildcard_to_cidr(network: str, wild: str) -> str:
    if wild.isdigit() or "." not in wild:
        return f"{network}/{prefix_len(wild)}"
    w = [int(x) for x in wild.split(".")]
    mask = ".".join(str(255 - x) for x in w)
    return f"{network}/{prefix_len(mask)}"


class Node(Srv6EvpnMixin):
    def __init__(self, profile: Profile, backend, root: str):
        self.profile = profile
        self.backend = backend
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.sysname = "CPE-RT" if profile.name == "routing" else "CPE-SEC"
        self.ifs: dict[str, dict] = {}
        self.routes: list[dict] = []
        self.ospf: dict | None = None
        self.ospfv3: dict | None = None
        self.bgp: dict | None = None
        self.isis: dict | None = None
        self.rip: dict | None = None
        self.vrfs: dict[str, dict] = {}
        self.route_policies: dict[str, dict] = {}
        self.gen_lines: list[dict] = []
        self.vlans: dict[str, dict] = {}
        self.l2evpn: list[dict] = []
        self.bfd: list[dict] = []
        self.srv6: dict = {"locator": None, "prefix": None, "opcodes": [], "policies": []}
        self.sids_used = 0
        self.telemetry_ms = TELEMETRY_MIN_MS
        self.syslog: list[str] = []
        self.snmp_community = ""
        self.ntp_server = ""
        self.netconf = False
        self.dns = {"enabled": False, "servers": []}
        self.dhcp = {"enabled": False, "pools": {}}
        self.aaa: dict[str, dict] = {}
        self.mgmt: dict = {}
        self.oam: dict = {}
        self.ipsec: dict = {}
        self.firewall: dict = {}
        self.acl: dict = {}
        self.l2ext: dict = {}
        self.phys_ports: list[str] = []
        self.cfg_extra: dict[str, list[str]] = {}
        self.vrrp: list[dict] = []
        self.gre: list[dict] = []
        self.nqa: list[dict] = []
        self.mirrors: list[dict] = []
        self.applied_cli: list[str] = []
        self.engine = DataEngine(profile.is_security)
        self.log: list[str] = []

    @property
    def cpbridge(self) -> bool:
        """FRR+VPP 合一模式：地址、路由、接口状态只配 FRR，由 zebra 经 VPP API 下发。"""
        return getattr(self.backend, "datapath", "legacy") == "cpbridge"

    # ----- persistence -----
    def save(self) -> None:
        payload = {
            "sysname": self.sysname,
            "profile": self.profile.name,
            "ifs": self.ifs,
            "routes": self.routes,
            "ospf": self.ospf,
            "ospfv3": self.ospfv3,
            "bgp": self.bgp,
            "isis": self.isis,
            "rip": self.rip,
            "vrfs": self.vrfs,
            "route_policies": self.route_policies,
            "gen_lines": self.gen_lines,
            "vlans": self.vlans,
            "l2evpn": self.l2evpn,
            "bfd": self.bfd,
            "srv6": self.srv6,
            "sids_used": self.sids_used,
            "telemetry_ms": self.telemetry_ms,
            "syslog": self.syslog,
            "snmp_community": self.snmp_community,
            "ntp_server": self.ntp_server,
            "netconf": self.netconf,
            "dns": self.dns,
            "dhcp": self.dhcp,
            "aaa": self.aaa,
            "mgmt": self.mgmt,
            "oam": self.oam,
            "ipsec": self.ipsec,
            "firewall": self.firewall,
            "acl": self.acl,
            "l2ext": self.l2ext,
            "phys_ports": self.phys_ports,
            "cfg_extra": self.cfg_extra,
            "vrrp": self.vrrp,
            "gre": self.gre,
            "nqa": self.nqa,
            "mirrors": self.mirrors,
            "applied_cli": self.applied_cli,
            "cli_format": 2,  # 见 startup.CLI_FORMAT
            "engine": self._engine_dump(),
        }
        path = self.root / "state.json"
        # 原子写：常驻服务（IPsec/OAM 对账）随时在读，不能读到写了一半的文件
        tmp = path.with_name(f".state.json.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o640)
        os.replace(tmp, path)
        (self.root / "openconfig.json").write_text(
            json.dumps(self.openconfig(), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (self.root / "running.xml").write_text(self.netconf_xml(), encoding="utf-8")

    def write_startup(self) -> None:
        """把当前运行配置写入启动配置。重启只恢复这一份。"""
        self.save()
        target = self.root / "startup-config.json"
        # 与真实设备一致：保存过程中掉电不能把启动配置写坏。先写临时文件再原子替换，上一份留作 .bak
        tmp = target.with_name(f".startup-config.json.{os.getpid()}.tmp")
        tmp.write_text((self.root / "state.json").read_text(encoding="utf-8"), encoding="utf-8")
        os.chmod(tmp, 0o640)
        with open(tmp, "rb") as fh:
            os.fsync(fh.fileno())
        if target.exists():
            try:
                os.replace(target, target.with_name("startup-config.json.bak"))
            except OSError:
                pass
        os.replace(tmp, target)
        self.note("startup-config saved")

    def audit(self, source: str, command: str, result: str) -> None:
        ok = not is_error(result)
        rec = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": source,
            "command": command,
            "ok": ok,
            "result": (result or "")[:800],
        }
        path = self.root / "audit.log"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        is_query = command.split()[:1] in (["display"], ["ping"], ["tracert"], ["stelnet"]) or command.endswith("?")
        # console:<用户> 是 Console 登录后的命令（与 cli、ssh 一样是人在敲），敲错不该触发配置失败告警
        if not ok and not is_query and not source.startswith(("cli", "ssh", "console")):
            # 自动化下发（NETCONF、启动恢复）失败才告警；人在命令行敲错不算告警
            self.raise_alarm("config-fail", f"{source} 失败: {command}")
        if not is_query:
            try:
                from .oam import syslog

                syslog(self.root, "notification" if ok else "warning", "SHELL",
                       f"CMDRECORD: Recorded command information. (Task={source}, Command=\"{command}\", "
                       f"Result={'Success' if ok else 'Failed'})")
            except Exception:
                pass

    def raise_alarm(self, key: str, text: str) -> None:
        active_path = self.root / "alarms.json"
        active = {}
        if active_path.exists():
            try:
                active = json.loads(active_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                active = {}
        active[key] = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "text": text,
            "severity": "major" if key != "config-fail" else "warning",
        }
        active_path.write_text(json.dumps(active, ensure_ascii=False, indent=2), encoding="utf-8")

    def clear_alarm(self, key: str) -> None:
        active_path = self.root / "alarms.json"
        if not active_path.exists():
            return
        try:
            active = json.loads(active_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return
        if key in active:
            active.pop(key)
            active_path.write_text(json.dumps(active, ensure_ascii=False, indent=2), encoding="utf-8")

    def load(self) -> None:
        path = self.root / "state.json"
        if not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        for key, value in data.items():
            if key in ("profile", "engine"):
                continue
            setattr(self, key, value)
        self._engine_load(data.get("engine") or {})

    def _engine_dump(self) -> dict:
        e = self.engine
        return {
            "apn": [vars(v) for v in e.apn.values()],
            "ifit": [vars(v) for v in e.ifit.values()],
            "acls": {
                k: [vars(r) for r in rules] for k, rules in e.acls.items()
            },
            "nat66": e.nat66,
            "nat64_prefix": e.nat64_prefix,
            "nat64_pool": e.nat64_pool,
            "ztna": e.ztna,
            "qos": e.qos,
            "ips_loaded": e.ips_loaded,
            "zones": e.zones,
            "time_ranges": e.time_ranges,
            "sec_policies": [vars(p) if hasattr(p, "__dict__") else p for p in e.policies],
        }

    def _engine_load(self, blob: dict) -> None:
        e = self.engine
        for item in blob.get("apn") or []:
            e.apn[item["name"]] = ApnInstance(**item)
        for item in blob.get("ifit") or []:
            e.ifit[item["name"]] = IfitInstance(**item)
        for acl, rules in (blob.get("acls") or {}).items():
            e.acls[acl] = [AclRule(**r) for r in rules]
        e.nat66 = blob.get("nat66") or []
        e.nat64_prefix = blob.get("nat64_prefix") or ""
        e.nat64_pool = blob.get("nat64_pool") or []
        e.ztna = blob.get("ztna") or []
        e.qos = blob.get("qos") or {}
        e.ips_loaded = bool(blob.get("ips_loaded"))
        e.zones = blob.get("zones") or {}
        e.time_ranges = blob.get("time_ranges") or {}
        e.policies = [SecurityPolicy(**item) for item in (blob.get("sec_policies") or [])]

    def note(self, text: str) -> None:
        self.log.append(text)
        path = self.root / "ne.log"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(text + "\n")

    def require(self, module: str) -> None:
        self.profile.require(module)

    # ----- interfaces -----
    def ensure_if(self, name: str) -> dict:
        spec = parse_interface(name)
        key = spec["huawei"]
        if key not in self.ifs:
            self.ifs[key] = {
                "huawei": key,
                "linux": spec["linux"],
                "vpp": spec["vpp"],
                "kind": spec["kind"],
                "media": spec.get("media"),
                "vlan": spec.get("vlan"),
                "admin_up": True,
                "ipv4": "",
                "ipv6": "",
                "description": "",
                "mtu": 1500,
                "speed": "1000",
                "duplex": "full",
            }
            self._materialize(spec)
        spec["state"] = self.ifs[key]
        return spec

    def _materialize(self, spec: dict) -> None:
        kind = spec["kind"]
        linux = spec["linux"]
        if kind == "ge" and not spec.get("vlan"):
            return
        if self.cpbridge:
            self._materialize_vpp(spec)
            return
        if spec.get("vlan") and kind == "ge":
            parent = spec["linux_parent"]
            peer = linux.replace(".", "v") + "p"
            try:
                self.backend.ip(
                    "link", "add", "link", parent, "name", linux, "type", "vlan", "id", str(spec["vlan"])
                )
            except CommandError:
                self.backend.ip("link", "add", linux, "type", "veth", "peer", "name", peer)
                self.backend.ip("link", "set", peer, "up")
            self.backend.vpp_ok(f"create sub-interfaces {spec['vpp_parent']} {spec['vlan']}")
            self.backend.vpp_ok(f"set interface state {spec['vpp']} up")
        elif kind in ("loopback", "vlanif"):
            peer = linux + "p"
            self.backend.ip("link", "add", linux, "type", "veth", "peer", "name", peer)
            self.backend.ip("link", "set", peer, "up")
            created = self.backend.vpp(f"create host-interface name {linux}").strip().split()
            vpp = created[-1] if created else f"host-{linux}"
            self.ifs[spec["huawei"]]["vpp"] = vpp
            spec["vpp"] = vpp
            self.backend.vpp_ok(f"set interface state {vpp} up")
        elif kind == "tunnel":
            peer = linux + "p"
            self.backend.ip("link", "add", linux, "type", "veth", "peer", "name", peer)
            self.backend.ip("link", "set", peer, "up")
        self.backend.ip("link", "set", linux, "up")

    def _materialize_vpp(self, spec: dict) -> None:
        """合一模式：只在 VPP 里建接口。cpbridge 插件发现后上报 zebra，
        zebra 以 VPP tag（= spec['linux']）为接口名生成 FRR 接口。"""
        kind = spec["kind"]
        linux = spec["linux"]
        if kind == "ge" and spec.get("vlan"):
            self.backend.vpp_ok(f"create sub-interfaces {spec['vpp_parent']} {spec['vlan']}")
            # 子接口 VPP 名 host-geXXX.V，去掉 host- 就是控制面名，不需要 tag
            self.backend.vpp_ok(f"set interface state {spec['vpp']} up")
            return
        if kind == "tunnel":
            # 隧道接口在 tunnel-protocol/source/destination 配齐后由 ipsec.apply_tunnel 建（ipip/gre）
            return
        if kind in ("loopback", "vlanif"):
            created = self.backend.vpp("create loopback interface").strip().split()
            vpp = created[-1] if created else ""
            if not vpp or "unknown" in vpp.lower():
                raise CommandError(f"VPP 无法创建 {spec['huawei']}")
            self.backend.vpp_ok(f"set interface tag {vpp} {linux}")
            self.backend.vpp_ok(f"set interface state {vpp} up")
            self.ifs[spec["huawei"]]["vpp"] = vpp
            spec["vpp"] = vpp

    def set_description(self, spec: dict, text: str) -> None:
        self.ifs[spec["huawei"]]["description"] = text
        self.backend.frr_set(self.if_frr_ctx(spec), f"description {text}" if text else "no description", "exit")

    def set_admin(self, spec: dict, up: bool) -> None:
        self.ifs[spec["huawei"]]["admin_up"] = up
        state = "up" if up else "down"
        if self.cpbridge:
            # zebra 的 shutdown 经 zebra_if_admin_flags 钩子改 VPP 接口状态
            self.backend.frr_set(self.if_frr_ctx(spec), "no shutdown" if up else "shutdown", "exit")
            return
        self.backend.ip("link", "set", spec["linux"], state)
        self.backend.vpp_ok(f"set interface state {spec['vpp']} {state}")

    def set_mtu(self, spec: dict, mtu: int) -> None:
        self.ifs[spec["huawei"]]["mtu"] = mtu
        if self.cpbridge:
            # MTU 以 VPP 为准，cpbridge 上报后 zebra 同步
            self.backend.vpp_ok(f"set interface mtu {mtu} {spec['vpp']}")
            return
        self.backend.ip("link", "set", spec["linux"], "mtu", str(mtu))
        self.backend.vpp(f"set interface mtu {mtu} {spec['vpp']}")

    def set_speed_duplex(self, spec: dict, speed: str | None, duplex: str | None) -> None:
        st = self.ifs[spec["huawei"]]
        if speed:
            st["speed"] = speed
        if duplex:
            st["duplex"] = duplex

    def set_ipv4(self, spec: dict, addr: str, mask: str) -> None:
        plen = prefix_len(mask)
        cidr = f"{addr}/{plen}"
        st = self.ifs[spec["huawei"]]
        if cidr in (st.get("ipv4_sub") or []):
            raise CommandError(f"{cidr} 已是本接口从地址，先 undo ip address {addr} {mask} sub")
        old = st.get("ipv4")
        if old and old != cidr:
            # 华为：主地址只有一个，新地址覆盖旧地址（FRR 里旧地址要显式删掉，否则成了两个地址）
            self.backend.frr_set(self.if_frr_ctx(spec), f"no ip address {old}", "exit")
            if not self.cpbridge:
                self.backend.ip("addr", "del", old, "dev", spec["linux"])
        st["ipv4"] = cidr
        if self.cpbridge:
            self.backend.frr_set(self.if_frr_ctx(spec), f"ip address {cidr}", "exit")
            self.note(f"set {spec['huawei']} ipv4 {cidr}")
            return
        self.backend.ip("addr", "replace", cidr, "dev", spec["linux"])
        self.backend.vpp_ok(f"set interface state {spec['vpp']} up")
        self.backend.vpp_ok(f"set interface ip address {spec['vpp']} {cidr}")
        self.backend.frr_set(self.if_frr_ctx(spec), f"ip address {cidr}", "exit")
        self.note(f"set {spec['huawei']} ipv4 {cidr}")

    def set_ipv6(self, spec: dict, addr: str, plen: int) -> None:
        self.require("ipv6")
        cidr = f"{addr}/{plen}"
        old = self.ifs[spec["huawei"]].get("ipv6")
        if old and old != cidr:
            # 接口只保留一个 IPv6 全局地址：换地址时先删旧的，免得 FRR/VPP 里残留
            self.undo_ipv6(spec)
        self.ifs[spec["huawei"]]["ipv6"] = cidr
        if self.cpbridge:
            from . import ipv6nd

            # 先在转发面打开接口 IPv6 并按配置设 RA（缺省不发），再由 zebra 加地址；否则转发面缺省会周期发不带前缀的 RA
            ipv6nd.apply(self, spec)
            self.backend.frr_set(self.if_frr_ctx(spec), f"ipv6 address {cidr}", "exit")
            ipv6nd.apply(self, spec)
            self.note(f"set {spec['huawei']} ipv6 {cidr}")
            return
        self.backend.ip("-6", "addr", "replace", cidr, "dev", spec["linux"])
        self.backend.vpp_ok(f"set interface state {spec['vpp']} up")
        self.backend.vpp_ok(f"set interface ip address {spec['vpp']} {cidr}")
        self.backend.frr_set(self.if_frr_ctx(spec), f"ipv6 address {cidr}", "exit")
        self.note(f"set {spec['huawei']} ipv6 {cidr}")

    def set_dot1q(self, spec: dict, vid: int) -> None:
        self.require("vlan")
        if spec.get("vlan") not in (None, vid):
            raise ValueError("子接口 VLAN 与终止 vid 不一致")
        self.ifs[spec["huawei"]]["dot1q"] = vid
        self.vlans.setdefault(str(vid), {"id": vid, "description": ""})
        self.vlans[str(vid)]["interface"] = spec["huawei"]
        # 子接口在 ensure_if 里 create sub-interfaces。出厂不把子接口放进桥域：
        # full 插件 + 256M 堆时 set interface l2 bridge 会在 l2fib_table_init 里把 VPP 打成 OOM。
        self.backend.vpp(f"set interface state {spec['vpp']} up")
        self.note(f"dot1q {spec['huawei']} vid {vid}")

    def qos_car(self, spec: dict, cir: int, pir: int) -> None:
        self.require("qos")
        name = spec["linux"]
        self.engine.set_car(name, cir, pir)
        self.ifs[spec["huawei"]]["car"] = {"cir": cir, "pir": pir}
        # cir 单位 kbps，与已在本机验证过的 VPP policer CLI 一致。
        # core 模式若没加载 policer，CLI 不存在。限速仍记在引擎里，不能让出厂配置整段失败。
        try:
            self.backend.vpp_ok(
                f"policer add name {name} cir {cir} cb 10000 rate kbps type 1r2c "
                "conform-action transmit exceed-action drop"
            )
        except CommandError as exc:
            text = str(exc).lower()
            if any(tok in text for tok in ("unknown", "parse error", "not found", "no such", "unavailable")):
                self.note(f"policer unavailable ({exc}); qos car recorded in engine only")
            else:
                raise

    # ----- routes -----
    def add_route(self, family: str, dest: str, mask: str, nh: str, preference: int = 60) -> None:
        self.require("ipv6_static" if family == "ipv6" else "static")
        if "/" in dest:
            cidr = dest
        elif "." in str(mask) and not str(mask).startswith("255"):
            cidr = wildcard_to_cidr(dest, mask)
        else:
            cidr = f"{dest}/{prefix_len(mask)}"
        dev = self._dev_for_nh(nh, family)
        item = {"family": family, "cidr": cidr, "nh": nh, "preference": preference, "dev": dev}
        self.routes = [r for r in self.routes if not (r["cidr"] == cidr and r["nh"] == nh)]
        self.routes.append(item)
        if self.cpbridge:
            # 只进 FRR：zebra 选路后经 VPP API 下发，动态路由同一条路径
            kw = "ipv6 route" if family == "ipv6" else "ip route"
            self.backend.frr_set(f"{kw} {cidr} {nh} {preference}")
        elif family == "ipv6":
            self.backend.frr_set(f"ipv6 route {cidr} {nh} {dev} {preference}")
            self.backend.vpp_ok(f"ip route add {cidr} via {nh} {self._vpp_if(dev)}")
        else:
            self.backend.frr_set(f"ip route {cidr} {nh} {dev} {preference}")
            self.backend.vpp_ok(f"ip route add {cidr} via {nh} {self._vpp_if(dev)}")
        self.note(f"route {cidr} via {nh}")

    def add_route_if(self, family: str, dest: str, mask: str, spec: dict, gw: str, preference: int = 60) -> None:
        """ip route-static 网段 掩码 出接口 [下一跳]"""
        self.require("ipv6_static" if family == "ipv6" else "static")
        cidr = dest if "/" in dest else f"{dest}/{prefix_len(mask)}"
        item = {"family": family, "cidr": cidr, "nh": gw or spec["huawei"], "preference": preference,
                "dev": spec["linux"]}
        self.routes = [r for r in self.routes if not (r["cidr"] == cidr and r["nh"] == item["nh"])]
        self.routes.append(item)
        kw = "ipv6 route" if family == "ipv6" else "ip route"
        target = f"{gw} {spec['linux']}" if gw else spec["linux"]
        self.backend.frr_set(f"{kw} {cidr} {target} {preference}")
        if not self.cpbridge:
            via = f"via {gw} {spec['vpp']}" if gw else f"via {spec['vpp']}"
            self.backend.vpp_ok(f"ip route add {cidr} {via}")
        self.note(f"route {cidr} via {item['nh']}")

    def undo_route(self, family: str, cidr: str, nh: str) -> None:
        self.routes = [r for r in self.routes if not (r["cidr"] == cidr and r["nh"] == nh)]
        if family == "ipv6":
            self.backend.frr_set(f"no ipv6 route {cidr} {nh}")
        else:
            self.backend.frr_set(f"no ip route {cidr} {nh}")

    def _dev_for_nh(self, nh: str, family: str) -> str:
        # 选择已经配置、且与下一跳同网段的接口；找不到就用 GE0/0/0。
        for st in self.ifs.values():
            cidr = st["ipv6"] if family == "ipv6" else st["ipv4"]
            if cidr and _same_subnet(nh, cidr):
                return st["linux"]
        if "GE0/0/0" in self.ifs:
            return self.ifs["GE0/0/0"]["linux"]
        return "ge000"

    def _vpp_if(self, linux: str) -> str:
        for st in self.ifs.values():
            if st["linux"] == linux:
                return st["vpp"]
        return "host-" + linux

    # ----- protocols -----
    def set_ospf(self, pid: str, router_id: str) -> None:
        self.require("ospf")
        self.ospf = self.ospf or {"id": pid, "router_id": router_id, "networks": []}
        self.ospf["router_id"] = router_id
        self.backend.frr_set("router ospf", f"ospf router-id {router_id}", "exit")

    def ospf_network(self, network: str, wild: str, area: str) -> None:
        self.require("ospf")
        if self.ospf is None:
            self.set_ospf("1", "10.0.0.1")
        cidr = wildcard_to_cidr(network, wild)
        area_id = area if "." in area else f"{int(area)}.0.0.0" if area.isdigit() and int(area) > 255 else area
        if area.isdigit():
            area_id = f"0.0.0.{area}" if int(area) < 256 else area
        # 华为同一 network 重复下发是幂等的；网段换区域则以新区域为准
        for n in self.ospf["networks"]:
            if n["cidr"] == cidr and n["area"] != area_id:
                self.backend.frr_set("router ospf", f"no network {cidr} area {n['area']}", "exit")
        self.ospf["networks"] = [n for n in self.ospf["networks"] if n["cidr"] != cidr]
        self.ospf["networks"].append({"cidr": cidr, "area": area_id})
        self.backend.frr_set("router ospf", f"network {cidr} area {area_id}", "exit")

    def set_bgp(self, asn: str, router_id: str) -> None:
        self.require("bgp")
        self.bgp = self.bgp or {"asn": asn, "router_id": router_id, "peers": [], "networks": []}
        self.bgp["router_id"] = router_id
        self.backend.frr_set(
            f"router bgp {asn}",
            f"bgp router-id {router_id}",
            "no bgp ebgp-requires-policy",
            "exit",
        )

    def bgp_peer(self, ip: str, asn: str) -> None:
        af = "ipv6" if ":" in ip else "ipv4"
        if af == "ipv6":
            self.require("bgp4plus")
        else:
            self.require("bgp")
        if self.bgp is None:
            raise ValueError("先配置 bgp <as>")
        old = next((p for p in self.bgp["peers"] if p["ip"] == ip), None)
        if old is not None:
            old.update(asn=asn, af=af)  # 重复 peer as-number：更新，不重复记录（属性保留）
        else:
            self.bgp["peers"].append({"ip": ip, "asn": asn, "af": af})
        self.backend.frr_set(
            f"router bgp {self.bgp['asn']}",
            f"neighbor {ip} remote-as {asn}",
            f"address-family {af} unicast",
            f"neighbor {ip} activate",
            "exit-address-family",
            "exit",
        )

    def bgp_network(self, cidr: str) -> None:
        self.require("bgp")
        if self.bgp is None:
            raise ValueError("先配置 bgp <as>")
        af = "ipv6" if ":" in cidr else "ipv4"
        nets = self.bgp.setdefault("networks", [])
        if cidr not in nets:
            nets.append(cidr)
        self.backend.frr_set(
            f"router bgp {self.bgp['asn']}",
            f"address-family {af} unicast",
            f"network {cidr}",
            "exit-address-family",
            "exit",
        )

    def bgp_import(self, proto: str, pid: str = "", af: str = "ipv4", undo: bool = False) -> None:
        """import-route direct|static|ospf <id>|isis <id>|rip <id>"""
        self.require("bgp")
        if self.bgp is None:
            raise ValueError("先配置 bgp <as>")
        frr = {"direct": "connected", "static": "static", "ospf": "ospf",
               "isis": "isis", "rip": "rip"}.get(proto)
        if not frr:
            raise ValueError(f"不支持引入 {proto}")
        imports = self.bgp.setdefault("imports", [])
        key = f"{af}:{proto}"
        if undo:
            if key in imports:
                imports.remove(key)
        elif key not in imports:
            imports.append(key)
        self.backend.frr_set(
            f"router bgp {self.bgp['asn']}",
            f"address-family {af} unicast",
            ("no " if undo else "") + f"redistribute {frr}",
            "exit-address-family",
            "exit",
        )

    def undo_bgp_peer(self, ip: str) -> None:
        if self.bgp is None:
            return
        self.bgp["peers"] = [p for p in self.bgp["peers"] if p["ip"] != ip]
        self.backend.frr_set(f"router bgp {self.bgp['asn']}", f"no neighbor {ip}", "exit")

    def bgp_peer_attr(self, ip: str, line: str, store: str | None = None) -> None:
        """peer 的附属属性，直接映射到 FRR neighbor 子命令。store：存进配置的写法（口令存密文）"""
        if self.bgp is None:
            raise ValueError("先配置 bgp <as>")
        keep = store or line
        head = keep.split()[0]
        for p in self.bgp["peers"]:
            if p["ip"] == ip:
                # 同一属性再次下发是改值：description、口令、计时器等只留一份
                p["attrs"] = [a for a in p.get("attrs") or [] if a.split()[0] != head] + [keep]
        self.backend.frr_set(f"router bgp {self.bgp['asn']}", f"neighbor {ip} {line}", "exit")

    def ospf_import(self, proto: str, undo: bool = False) -> None:
        self.require("ospf")
        if self.ospf is None:
            raise ValueError("先配置 ospf")
        frr = {"direct": "connected", "static": "static", "bgp": "bgp",
               "isis": "isis", "rip": "rip"}.get(proto)
        if not frr:
            raise ValueError(f"不支持引入 {proto}")
        self.backend.frr_set("router ospf", ("no " if undo else "") + f"redistribute {frr}", "exit")

    def ospf_if(self, spec: dict, line: str) -> None:
        """接口下 ospf cost / network-type / timer 等，映射到 FRR ip ospf ..."""
        self.require("ospf")
        self.backend.frr_set(self.if_frr_ctx(spec), f"ip ospf {line}", "exit")

    def isis_if(self, spec: dict, line: str) -> None:
        self.require("isis")
        self.backend.frr_set(self.if_frr_ctx(spec), f"isis {line}", "exit")

    def isis_import(self, proto: str, undo: bool = False) -> None:
        self.require("isis")
        if self.isis is None:
            raise ValueError("先配置 isis")
        frr = {"direct": "connected", "static": "static", "bgp": "bgp",
               "ospf": "ospf", "rip": "rip"}.get(proto)
        if not frr:
            raise ValueError(f"不支持引入 {proto}")
        level = "level-2" if "2" in str(self.isis.get("level", "2")) else "level-1"
        self.backend.frr_set(f"router isis {self.isis['id']}",
                             ("no " if undo else "") + f"redistribute ipv4 {frr} {level}", "exit")

    def undo_ipv6(self, spec: dict, cidr: str = "") -> None:
        cur = self.ifs[spec["huawei"]].get("ipv6")
        if not cur:
            return
        if cidr and cidr.split("/")[0] != cur.split("/")[0]:
            raise ValueError(f"{spec['huawei']} 上没有 IPv6 地址 {cidr}")
        self.ifs[spec["huawei"]]["ipv6"] = ""
        self.backend.frr_set(self.if_frr_ctx(spec), f"no ipv6 address {cur}", "exit")
        if not self.cpbridge:
            self.backend.ip("-6", "addr", "del", cur, "dev", spec["linux"])

    def undo_mtu(self, spec: dict) -> None:
        st = self.ifs[spec["huawei"]]
        st.pop("mtu", None)
        self.backend.vpp_ok(f"set interface mtu 1500 {spec['vpp']}") if self.cpbridge else None
        if not self.cpbridge:
            self.backend.ip("link", "set", spec["linux"], "mtu", "1500")

    def delete_interface(self, name: str) -> None:
        """undo interface：只能删逻辑接口（LoopBack、子接口）。先清地址再删 VPP 接口。"""
        spec = parse_interface(name)
        key = spec["huawei"]
        st = self.ifs.get(key)
        if st is None:
            raise ValueError(f"接口 {key} 不存在")
        if spec["kind"] == "ge" and not spec.get("vlan"):
            raise ValueError(f"物理接口 {key} 不能删除")
        for r in self.routes:
            if r.get("nh") == key:
                raise ValueError(f"静态路由 {r['cidr']} 以 {key} 为出接口，先删除路由")
        if st.get("ipv4"):
            self.undo_ipv4({**spec, "vpp": st.get("vpp", spec["vpp"])})
        if st.get("ipv6"):
            self.undo_ipv6({**spec, "vpp": st.get("vpp", spec["vpp"])})
        vpp = st.get("vpp") or spec["vpp"]
        if spec["kind"] == "tunnel":
            from .ipsec import _teardown

            if st.get("vpp_applied"):
                _teardown(self, st["vpp_applied"])
            if self.cpbridge:
                self.backend.frr_set(f"no interface {spec['linux']}")
            self.ifs.pop(key)
            self.note(f"interface {key} deleted")
            return
        if self.cpbridge:
            if spec["kind"] == "ge":
                self.backend.vpp_ok(f"delete sub-interface {vpp}")
            else:
                self.backend.vpp_ok(f"delete loopback interface intfc {vpp}")
            # zebra 收到 cpbridge 的删除事件后删接口；FRR 里残留的接口配置一起清掉
            self.backend.frr_set(f"no interface {spec['linux']}")
        else:
            self.backend.ip("link", "del", spec["linux"])
        self.ifs.pop(key)
        self.note(f"interface {key} deleted")

    def undo_ipv4(self, spec: dict, addr: str = "", mask: str = "") -> None:
        st = self.ifs[spec["huawei"]]
        cidr = st.get("ipv4")
        if addr:
            want = f"{addr}/{prefix_len(mask)}"
            if want != cidr:
                raise CommandError(f"接口上没有主地址 {addr} {mask}")
            if st.get("ipv4_sub"):
                raise CommandError("请先删除从地址（undo ip address <地址> <掩码> sub）")
        else:
            # 不带参数：主、从地址一起删（与华为一致）
            for s_ in list(st.get("ipv4_sub") or []):
                a, l_ = s_.split("/")
                self.undo_ipv4_sub(spec, a, _len_to_mask(int(l_)))
        if not cidr:
            return
        st["ipv4"] = ""
        self.backend.frr_set(self.if_frr_ctx(spec), f"no ip address {cidr}", "exit")
        if not self.cpbridge:
            self.backend.ip("addr", "del", cidr, "dev", spec["linux"])

    def add_ipv4_sub(self, spec: dict, addr: str, mask: str) -> None:
        """从地址（ip address X M sub）：主地址之外的附加地址，华为每接口最多 255 个"""
        st = self.ifs[spec["huawei"]]
        if not st.get("ipv4"):
            raise CommandError("请先配置主地址")
        cidr = f"{addr}/{prefix_len(mask)}"
        if cidr == st["ipv4"]:
            raise CommandError(f"{cidr} 已是本接口主地址")
        subs = st.setdefault("ipv4_sub", [])
        if cidr in subs:
            return
        if len(subs) >= 255:
            raise CommandError("从地址已达上限 255")
        subs.append(cidr)
        self.backend.frr_set(self.if_frr_ctx(spec), f"ip address {cidr}", "exit")
        if not self.cpbridge:
            self.backend.ip("addr", "add", cidr, "dev", spec["linux"])
        self.note(f"set {spec['huawei']} ipv4 sub {cidr}")

    def undo_ipv4_sub(self, spec: dict, addr: str, mask: str) -> None:
        st = self.ifs[spec["huawei"]]
        cidr = f"{addr}/{prefix_len(mask)}"
        if cidr not in (st.get("ipv4_sub") or []):
            raise CommandError(f"接口上没有从地址 {addr} {mask}")
        st["ipv4_sub"].remove(cidr)
        self.backend.frr_set(self.if_frr_ctx(spec), f"no ip address {cidr}", "exit")
        if not self.cpbridge:
            self.backend.ip("addr", "del", cidr, "dev", spec["linux"])

    def set_isis(self, pid: str, net: str | None = None, level: str | None = None) -> None:
        """创建/修改 IS-IS 进程。缺省级别与华为一致为 level-1-2；已有接口等状态保留。"""
        self.require("isis")
        cur = self.isis if self.isis and self.isis.get("id") == pid else None
        if cur is None:
            cur = {"id": pid, "net": "", "level": "level-1-2", "interfaces": []}
        if net:
            cur["net"] = net
        if level:
            cur["level"] = level
        self.isis = cur
        is_type = {"level-1": "level-1", "level-2": "level-2-only"}.get(cur["level"], "level-1-2")
        lines = [f"router isis {pid}"]
        if cur["net"]:
            lines.append(f"net {cur['net']}")
        lines.append(f"is-type {is_type}")
        lines.append("exit")
        self.backend.frr_set(*lines)

    def isis_ipv6(self, topology: str | None) -> None:
        """IS-IS 进程 ipv6 enable [ topology { standard | ipv6 } ] / undo ipv6 enable（与华为一致，IPv4、IPv6
        分开使能：进程下先使能 IPv6，接口上再 isis ipv6 enable）。
        standard 单拓扑（IPv4/IPv6 共用一个 SPF），ipv6 多拓扑（MT-ID 2，IPv6 单独算）。"""
        self.require("isis")
        if self.isis is None:
            raise ValueError("先配置 isis")
        pid = self.isis["id"]
        if topology is None:
            if self.isis.get("srv6_locator"):
                raise ValueError("IS-IS 还在发布 SRv6 locator，先 undo segment-routing ipv6 locator")
            for ifn in list(self.isis.get("ipv6_interfaces") or []):
                try:
                    spec = self.spec_of(ifn)
                    self.backend.frr_set(self.if_frr_ctx(spec), f"no ipv6 router isis {pid}", "exit")
                except Exception:  # noqa: BLE001
                    pass
            self.isis["ipv6_interfaces"] = []
            self.isis.pop("ipv6", None)
            self.drop_extra(lambda key, x: key.startswith("interface ") and x.startswith("isis ipv6 "))
            self.backend.frr_set(f"router isis {pid}", "no topology ipv6-unicast", "exit")
            return
        self.require("isisv6")
        self.isis["ipv6"] = topology
        self.backend.frr_set(f"router isis {pid}",
                             "topology ipv6-unicast" if topology == "ipv6" else "no topology ipv6-unicast", "exit")

    def isis_enable_if(self, spec: dict, pid: str) -> None:
        self.require("isis")
        if self.isis is None:
            raise ValueError("先配置 isis")
        if spec["huawei"] not in self.isis["interfaces"]:
            self.isis["interfaces"].append(spec["huawei"])
        # 只使能 IPv4；IPv6 要接口上单独 isis ipv6 enable（与华为一致）
        self.backend.frr_set(self.if_frr_ctx(spec), f"ip router isis {pid}", "exit")

    def spec_of(self, name: str) -> dict:
        spec = parse_interface(name)
        st = self.ifs.get(spec["huawei"]) or {}
        return {**spec, "vpp": st.get("vpp", spec["vpp"])}

    def isis_disable_if(self, spec: dict) -> None:
        """undo isis enable：接口只停 IPv4 IS-IS（IPv6 由 undo isis ipv6 enable 单独停，与华为一致）"""
        self.require("isis")
        if self.isis is None:
            return
        pid = self.isis["id"]
        if spec["huawei"] in (self.isis.get("interfaces") or []):
            self.isis["interfaces"].remove(spec["huawei"])
        self.backend.frr_set(self.if_frr_ctx(spec), f"no ip router isis {pid}", "exit")

    def drop_extra(self, pred) -> None:
        """协议整体撤销时，把视图里记下的相关原样配置行一起清掉（pred(块键, 行) 为真的删除）"""
        for key in list(self.cfg_extra):
            self.cfg_extra[key] = [x for x in self.cfg_extra[key] if not pred(key, x)]
            if not self.cfg_extra[key]:
                del self.cfg_extra[key]

    def set_rip(self, pid: str, network: str) -> None:
        self.require("rip")
        self.rip = {"id": pid, "networks": [network]}
        self.backend.frr_set("router rip", "version 2", f"network {network}", "exit")

    def set_vrf(self, name: str, rd: str) -> None:
        self.vpn_instance(name)
        self.vpn_rd(name, rd)

    def set_vlan(self, vid: str, description: str = "") -> None:
        self.require("vlan")
        self.vlans[vid] = {"id": int(vid), "description": description}

    def add_bfd(self, name: str, peer: str, spec: dict, tx: int, rx: int, mult: int) -> None:
        self.require("bfd")
        if tx < BFD_MIN_TX_MS or rx < BFD_MIN_TX_MS:
            raise ValueError(f"BFD 最小发送/接收间隔为 {BFD_MIN_TX_MS} ms（数联CPE）")
        if tx * mult > BFD_MAX_DETECT_MS:
            raise ValueError(
                f"检测时间 {tx * mult} ms 超过数联CPE 要求的 {BFD_MAX_DETECT_MS} ms"
            )
        item = {
            "name": name,
            "peer": peer,
            "interface": spec["huawei"],
            "linux": spec["linux"],
            "tx": tx,
            "rx": rx,
            "mult": mult,
        }
        self.bfd = [b for b in self.bfd if b["name"] != name]
        self.bfd.append(item)
        self.backend.frr_set(
            "bfd",
            f"peer {peer} interface {spec['linux']}",
            f"transmit-interval {tx}",
            f"receive-interval {rx}",
            f"detect-multiplier {mult}",
            "exit",
            "exit",
        )
        if self.cpbridge:
            # bfdd 报文经 VPP punt 收发，会话状态在 FRR
            return
        # VPP BFD 间隔单位是微秒。
        self.backend.vpp(
            f"bfd udp session add interface {spec['vpp']} local-addr {self._local_on(spec)} "
            f"peer-addr {peer} desired-min-tx {tx * 1000} required-min-rx {rx * 1000} detect-mult {mult}"
        )

    def _local_on(self, spec: dict) -> str:
        cidr = self.ifs[spec["huawei"]].get("ipv4") or "10.1.1.1/24"
        return cidr.split("/")[0]

    def set_locator(self, name: str, prefix: str, plen: int) -> None:
        self.require("srv6")
        cidr = f"{prefix}/{plen}" if "/" not in prefix else prefix
        old = self.srv6.get("prefix")
        self.srv6["locator"] = name
        self.srv6["prefix"] = cidr
        self.backend.frr_set(
            "segment-routing",
            "srv6",
            "locators",
            f"locator {name}",
            f"prefix {cidr}",
            "exit",
            "exit",
            "exit",
            "exit",
        )
        if old and old != cidr:
            self._rehome_sids(old, cidr)

    def add_opcode(self, opcode: str, behavior: str, vpn: str = "") -> None:
        self.require("srv6")
        behavior = behavior.lower()
        if behavior in ("end-dt4", "end.dt4", "end-dt6", "end.dt6"):
            if self.sids_used >= SID_CAPACITY and opcode not in [o["opcode"] for o in self.srv6["opcodes"]]:
                raise ValueError(f"End.DT4/DT6 SID 已达数联CPE 上限 {SID_CAPACITY}")
        prefix = (self.srv6.get("prefix") or "2001:db8:a::/64").split("/")[0]
        if prefix.endswith("::"):
            sid = prefix + opcode.lstrip(":")
        else:
            sid = prefix + opcode
        table = 0
        if "dt4" in behavior:
            cmd = f"sr localsid address {sid} behavior end.dt4 {table}"
            behavior = "end-dt4"
        elif "dt6" in behavior:
            cmd = f"sr localsid address {sid} behavior end.dt6 {table}"
            behavior = "end-dt6"
        else:
            cmd = f"sr localsid address {sid} behavior end"
            behavior = "end"
        self.backend.vpp_ok(cmd)
        self.srv6["opcodes"] = [o for o in self.srv6["opcodes"] if o["opcode"] != opcode]
        self.srv6["opcodes"].append(
            {"opcode": opcode, "behavior": behavior, "sid": sid, "vpn": vpn}
        )
        self.sids_used = len([o for o in self.srv6["opcodes"] if o["behavior"].startswith("end-dt")])
        self.note(f"srv6 sid {sid} {behavior}")

    def reconcile_srv6_from_vpp(self) -> None:
        """VPP localsid 已经迁走时，把 CLI 里的 locator 和 opcode SID 改成同一前缀。"""
        import re

        text = self.backend.vpp("show sr localsids") or ""
        lowered = text.lower()
        if not text or "unknown" in lowered or "connect" in lowered or "refused" in lowered:
            return
        dt4 = next(
            (addr for addr in re.findall(r"[0-9A-Fa-f:]+:[0-9A-Fa-f:]*", text) if addr.endswith("d4")),
            "",
        )
        if not dt4.endswith("d4"):
            return
        base = dt4[: -len("d4")]
        current = (self.srv6.get("prefix") or "").split("/")[0]
        if current == base:
            return
        self.srv6["locator"] = self.srv6.get("locator") or "MAIN"
        self.srv6["prefix"] = f"{base}/64"
        opcodes = list(self.srv6.get("opcodes") or [])
        if not opcodes:
            opcodes = [
                {"opcode": "::d4", "behavior": "end-dt4", "sid": base + "d4", "vpn": ""},
                {"opcode": "::d6", "behavior": "end-dt6", "sid": base + "d6", "vpn": ""},
            ]
        for op in opcodes:
            opcode = op.get("opcode") or ""
            op["sid"] = base + opcode.lstrip(":") if base.endswith("::") else base + opcode
        self.srv6["opcodes"] = opcodes
        rewritten = []
        for line in self.applied_cli:
            parts = line.split()
            if len(parts) >= 3 and parts[0] == "prefix" and ":" in parts[1]:
                rewritten.append(f"prefix {base} 64")
            else:
                rewritten.append(line)
        self.applied_cli = rewritten
        self.save()
        if (self.root / "startup-config.json").exists():
            self.write_startup()
        self.note(f"srv6 locator synced from vpp to {base}/64")

    def _rehome_sids(self, old_cidr: str, new_cidr: str) -> None:
        """Locator 前缀改了之后，把 VPP localsid 从旧前缀迁到新前缀。"""
        new_base = new_cidr.split("/")[0]
        for op in list(self.srv6.get("opcodes") or []):
            old_sid = op.get("sid") or ""
            opcode = op.get("opcode") or ""
            new_sid = new_base + opcode.lstrip(":") if new_base.endswith("::") else new_base + opcode
            if old_sid and old_sid != new_sid:
                self.backend.vpp(f"sr localsid del address {old_sid}")
            behavior = op.get("behavior") or "end"
            if behavior == "end-dt4":
                cmd = f"sr localsid address {new_sid} behavior end.dt4 0"
            elif behavior == "end-dt6":
                cmd = f"sr localsid address {new_sid} behavior end.dt6 0"
            else:
                cmd = f"sr localsid address {new_sid} behavior end"
            self.backend.vpp(cmd)
            op["sid"] = new_sid
            self.note(f"srv6 rehome {old_sid} -> {new_sid}")

    def add_l2_evpn(self, vni: int, rd: str, rt: str, mac: str, spec: dict) -> None:
        """二层 EVPN：FRR 宣告 Type-2 MAC，VPP 把子接口放进同一桥域。"""
        self.require("evpn")
        self.require("vlan")
        asn = (self.bgp or {}).get("asn") or "65001"
        router_id = (self.bgp or {}).get("router_id") or "10.0.0.1"
        self.backend.frr_set(
            f"router bgp {asn}",
            f"bgp router-id {router_id}",
            "address-family l2vpn evpn",
            "advertise-all-vni",
            f"vni {int(vni)}",
            f"rd {rd}",
            f"route-target both {rt}",
            "exit-vni",
            "exit-address-family",
            "exit",
        )
        self.note(
            "FRR 不把 MAC 写入 Type-2：bgp local-mac 需要内核 VXLAN 活 VNI，"
            f"本机没有该设备。MAC {mac} 装在 VPP l2fib"
        )
        if spec.get("vlan"):
            self.set_dot1q(spec, int(spec["vlan"]))
        self.note(
            f"MAC {mac} 记在 EVPN 实例上。本构建的 VPP 执行 set interface l2 bridge 会退出，"
            "不把 MAC 写进 l2fib"
        )
        self.l2evpn = [item for item in self.l2evpn if item.get("vni") != int(vni)]
        self.l2evpn.append(
            {
                "vni": int(vni),
                "rd": rd,
                "rt": rt,
                "mac": mac,
                "interface": spec["huawei"],
                "vpp": spec["vpp"],
            }
        )
        self.note(f"l2evpn vni {vni} mac {mac} {spec['huawei']}")

    def add_srv6_policy(self, name: str, endpoint: str, color: int, bsid: str, nxt: str) -> None:
        """EVPN/L3VPN over SRv6 Policy：BSID 与下一跳 SID 装进 VPP sr policy。"""
        self.require("srv6")
        self.backend.vpp_ok(f"sr policy add bsid {bsid} next {nxt}")
        policies = [p for p in self.srv6.setdefault("policies", []) if p.get("name") != name]
        policies.append(
            {
                "name": name,
                "endpoint": endpoint,
                "color": int(color),
                "bsid": bsid,
                "next": nxt,
            }
        )
        self.srv6["policies"] = policies
        self.note(f"srv6 policy {name} endpoint {endpoint} color {color} bsid {bsid}")

    def steer_srv6(self, prefix: str, policy: str) -> None:
        self.require("srv6")
        found = next((p for p in self.srv6.get("policies") or [] if p.get("name") == policy), None)
        if not found:
            raise ValueError(f"没有 SRv6 policy {policy}")
        self.backend.vpp_ok(f"sr steer l3 {prefix} via bsid {found['bsid']}")
        found["steer"] = prefix
        self.note(f"srv6 steer {prefix} policy {policy}")

    def telemetry_interval(self, ms: int) -> None:
        self.require("telemetry")
        if ms < TELEMETRY_MIN_MS:
            raise ValueError(f"Telemetry 最小采样周期为 {TELEMETRY_MIN_MS} ms")
        self.telemetry_ms = ms

    # ----- security -----
    def acl_rule(self, acl: str, rule_id: int, action: str, **kwargs) -> None:
        self.require("acl")
        if kwargs.get("zone") or kwargs.get("app") or kwargs.get("time_range"):
            self.require("secpolicy")
        rule = AclRule(acl=acl, rule_id=rule_id, action=action, **kwargs)
        self.engine.add_acl(rule)
        src = kwargs.get("src") or "0.0.0.0/0"
        if "/" not in src and src not in ("any", ""):
            src = f"{src}/32"
        if src == "any":
            src = "0.0.0.0/0"
        self.backend.vpp(
            f"set acl-plugin acl {action} src {src} proto 0"
        )

    def _vpp_optional(self, line: str) -> str:
        try:
            return self.backend.vpp_ok(line)
        except CommandError as exc:
            text = str(exc).lower()
            if any(tok in text for tok in ("unknown", "parse error", "not found", "no such", "unavailable")):
                self.note(f"vpp optional skipped ({exc})")
                return ""
            raise

    def add_nat66(self, local: str, external: str) -> None:
        self.require("nat66")
        self._vpp_optional("nat66 plugin enable")
        self._vpp_optional(f"nat66 add static mapping local {local} external {external}")
        self.engine.add_nat66(local, external)

    def add_nat64(self, prefix: str, plen: int, pool_start: str, pool_end: str) -> None:
        self.require("nat64")
        self._vpp_optional("nat64 plugin enable")
        self._vpp_optional(f"nat64 add prefix {prefix}/{plen}")
        self._vpp_optional(f"nat64 add pool address {pool_start} - {pool_end}")
        self.engine.set_nat64(f"{prefix}/{plen}", [pool_start, pool_end])

    def add_ztna(self, policy: dict) -> None:
        self.require("ztna")
        self.engine.add_ztna(policy)

    def enable_ips(self) -> int:
        self.require("ips")
        return self.engine.load_builtin_signatures()

    # ----- render -----
    def running_config(self) -> str:
        p = self.profile
        lines = [
            f"sysname {self.sysname}",
            f"# EDITION {p.name}",
            "#",
        ]
        def _vpn_af_lines(a: dict) -> list[str]:
            out = []
            if a.get("rd"):
                out.append(f"  route-distinguisher {a['rd']}")
            for suffix, imp, exp in (("", "rt_import", "rt_export"), (" evpn", "evpn_rt_import", "evpn_rt_export")):
                for rt in a.get(imp) or []:
                    d = "both" if rt in (a.get(exp) or []) else "import-extcommunity"
                    out.append(f"  vpn-target {rt} {d}{suffix}")
                for rt in a.get(exp) or []:
                    if rt not in (a.get(imp) or []):
                        out.append(f"  vpn-target {rt} export-extcommunity{suffix}")
            if a.get("import_policy"):
                out.append(f"  import route-policy {a['import_policy']} evpn")
            return out

        for name, v in self.vrfs.items():
            lines.append(f"ip vpn-instance {name}")
            lines += [x[1:] for x in _vpn_af_lines(v.get("all") or {})]   # 实例视图：两个地址族共用
            lines.append(" ipv4-family")
            lines += _vpn_af_lines(v)
            if v.get("af6") is not None:
                lines.append(" ipv6-family")
                lines += _vpn_af_lines(v["af6"])
            lines.append("#")
        sx = self.srv6
        if sx.get("locators") or sx.get("encap_source"):
            lines.append("segment-routing ipv6")
            if sx.get("encap_source"):
                lines.append(f" encapsulation source-address {sx['encap_source']}")
            for lname, loc in sx.get("locators", {}).items():
                addr, plen = loc["prefix"].split("/")
                st = f" static {loc['static']}" if loc.get("static") else ""
                lines.append(f" locator {lname} ipv6-prefix {addr} {plen}{st}")
                for op in loc.get("opcodes", []):
                    vpn = f" vpn-instance {op['vpn']}" if op.get("vpn") else ""
                    lines.append(f"  opcode {op['opcode']} {op['behavior']}{vpn}")
            for slname, items in sx.get("segment_lists", {}).items():
                lines.append(f" segment-list {slname}")
                for idx, sid in items:
                    lines.append(f"  index {idx} sid ipv6 {sid}")
            for pname, tp in sx.get("te_policies", {}).items():
                lines.append(f" srv6-te policy {pname} endpoint {tp['endpoint']} color {tp['color']}")
                if tp.get("bsid"):
                    lines.append(f"  binding-sid {tp['bsid']}")
                for pref, sls in tp.get("candidates", {}).items():
                    lines.append(f"  candidate-path preference {pref}")
                    for it in sls:
                        lines.append(f"   segment-list {it['list']} weight {it.get('weight', 1)}")
            lines.append("#")
        elif self.srv6.get("locator"):
            lines.append("segment-routing ipv6")
            lines.append(f" locator {self.srv6['locator']} prefix {self.srv6['prefix']}")
            for op in self.srv6["opcodes"]:
                lines.append(f"  opcode {op['opcode']} {op['behavior']} sid {op['sid']}")
        if self.isis:
            lines.append(f"isis {self.isis['id']}")
            if self.isis.get("net"):
                lines.append(f" network-entity {self.isis['net']}")
            lines.append(f" is-level {self.isis['level']}")
            for x in [y for y in self.isis.get("extra") or [] if y.startswith("cost-style")]:
                lines.append(f" {x}")
            if self.isis.get("ipv6"):
                lines.append(" ipv6 enable topology " + self.isis["ipv6"])
        if self.isis and self.isis.get("srv6_locator"):
            lines.append(f" segment-routing ipv6 locator {self.isis['srv6_locator']}")
        if self.isis:
            for x in self.isis.get("extra") or []:
                if not x.startswith("cost-style"):
                    lines.append(f" {x}")
            lines.append("#")
        from .firewall import running_config as _fw_rc
        from .ipsec import running_config as _ipsec_rc

        from .l2ext import running_config as _l2_rc

        from .acl import config_lines as _acl_rc

        lines.extend(_acl_rc(self))
        lines.extend(_l2_rc(self))
        lines.extend(_ipsec_rc(self))
        lines.extend(_fw_rc(self))
        isis_ifs = set((self.isis or {}).get("interfaces") or [])
        isis_v6 = set((self.isis or {}).get("ipv6_interfaces") or [])
        for st in sorted(self.ifs.values(), key=lambda x: _if_sort_key(x["huawei"])):
            lines.append(f"interface {st['huawei']}")
            if st.get("description"):
                lines.append(f" description {st['description']}")
            if st.get("mtu") and int(st["mtu"]) != 1500:
                lines.append(f" mtu {st['mtu']}")
            if st.get("speed") and st.get("kind") == "ge" and str(st["speed"]) not in ("1000", "auto"):
                lines.append(f" speed {st['speed']}")
            if st.get("dot1q"):
                lines.append(f" dot1q termination vid {st['dot1q']}")
            if st.get("vrf"):
                lines.append(f" ip binding vpn-instance {st['vrf']}")
            if st.get("ipv6") or st.get("ipv6_enable"):
                lines.append(" ipv6 enable")
            if st.get("ipv4"):
                addr, plen = st["ipv4"].split("/")
                lines.append(f" ip address {addr} {_len_to_mask(int(plen))}")
                for s_ in st.get("ipv4_sub") or []:
                    a_, l_ = s_.split("/")
                    lines.append(f" ip address {a_} {_len_to_mask(int(l_))} sub")
            if st.get("ipv6"):
                a6, l6 = st["ipv6"].split("/")
                lines.append(f" ipv6 address {a6} {l6}")
            from .ipv6nd import config_lines as _nd_lines
            from .ospfv3 import interface_lines as _o3_if

            lines.extend(_nd_lines(st))
            lines.extend(_o3_if(self, st))
            if st.get("kind") == "tunnel":
                from .ipsec import interface_lines

                lines.extend(interface_lines(st))
            from .acl import interface_lines as _acl_if
            from .firewall import interface_lines as _fw_if
            from .l2ext import interface_lines as _l2_if

            lines.extend(_acl_if(self, st["huawei"]))
            lines.extend(_fw_if(self, st["huawei"]))
            lines.extend(_l2_if(self, st["huawei"]))
            if st["huawei"] in isis_ifs and self.isis:
                lines.append(f" isis enable {self.isis['id']}")
            if st["huawei"] in isis_v6 and self.isis:
                lines.append(f" isis ipv6 enable {self.isis['id']}")
            for x in st.get("extra") or []:
                lines.append(f" {x}")
            if st.get("car"):
                lines.append(f" qos car cir {st['car']['cir']} pir {st['car']['pir']}")
            if not st.get("admin_up", True):
                lines.append(" shutdown")
            lines.append("#")
        if self.bgp:
            lines.append(f"bgp {self.bgp['asn']}")
            lines.append(f" router-id {self.bgp['router_id']}")
            for peer in self.bgp["peers"]:
                lines.append(f" peer {peer['ip']} as-number {peer['asn']}")
            for peer in self.bgp["peers"]:
                if peer.get("connect_interface"):
                    lines.append(f" peer {peer['ip']} connect-interface {peer['connect_interface']}")
                for a in peer.get("attrs") or []:
                    hw = _bgp_attr_hw(self, a)
                    if hw:
                        lines.append(f" peer {peer['ip']} {hw}")
            af_peers = self.bgp.get("af_peers") or {}
            for fam in ("ipv4", "ipv6"):
                nets = [c for c in self.bgp.get("networks") or [] if (":" in c) == (fam == "ipv6")]
                imps = [i.split(":", 1)[1] for i in self.bgp.get("imports") or [] if i.split(":", 1)[0] == fam]
                peers_on = af_peers.get(fam) or []
                if not (nets or imps or peers_on):
                    continue
                lines.append(f" {fam}-family unicast")
                for imp in imps:
                    lines.append(f"  import-route {imp}")
                for cidr in nets:
                    net = ipaddress.ip_network(cidr, strict=False)
                    if fam == "ipv6":
                        lines.append(f"  network {net.network_address} {net.prefixlen}")
                    else:
                        lines.append(f"  network {net.network_address} {net.netmask}")
                for pe in peers_on:
                    lines.append(f"  peer {pe} enable")
            if self.bgp.get("evpn_peers"):
                lines.append(" l2vpn-family evpn")
                for peer in self.bgp["evpn_peers"]:
                    lines.append(f"  peer {peer} enable")
            for vrf, af, famkw in [(x, y, "ipv4") for x, y in (self.bgp.get("vpn") or {}).items()] + \
                    [(x, y, "ipv6") for x, y in (self.bgp.get("vpn6") or {}).items()]:
                lines.append(f" {famkw}-family vpn-instance {vrf}")
                for imp in af.get("imports", []):
                    lines.append(f"  import-route {imp}")
                if af.get("advertise_evpn"):
                    lines.append("  advertise l2vpn evpn")
                if af.get("locator"):
                    lines.append(f"  segment-routing ipv6 locator {af['locator']} evpn")
                if af.get("te"):
                    lines.append("  segment-routing ipv6 traffic-engineer evpn")
                if af.get("be"):
                    lines.append("  segment-routing ipv6 best-effort evpn")
        if self.bgp:
            lines.append("#")
        if self.ospf:
            lines.append(f"ospf {self.ospf['id']} router-id {self.ospf['router_id']}")
            for x in self.ospf.get("extra") or []:
                lines.append(f" {x}")
            areas: dict[str, list] = {}
            for n_ in self.ospf["networks"]:
                areas.setdefault(n_["area"], []).append(n_["cidr"])
            for area, nets in areas.items():
                lines.append(f" area {area}")
                for c in nets:
                    net = ipaddress.ip_network(c, strict=False)
                    lines.append(f"  network {net.network_address} {net.hostmask}")
            lines.append("#")
        from .ospfv3 import config_lines as _o3_lines

        lines.extend(_o3_lines(self))
        from .static import config_line as _route_line

        for r in self.routes:
            lines.append(_route_line(r))
        if self.routes:
            lines.append("#")
        for name, rp in self.route_policies.items():
            for node_id, nd in rp.get("nodes", {}).items():
                lines.append(f"route-policy {name} {nd.get('action', 'permit')} node {node_id}")
                for a in nd.get("apply", []):
                    if a.startswith("color "):
                        lines.append(f" apply extcommunity color 0:{a.split()[1]}")
            lines.append("#")
        if self.gen_lines:
            lines.append("# 以下经华为形式的 FRR 命令下发（视图 -> 命令）")
            for g in self.gen_lines:
                where = " / ".join(g.get("ctx") or []) or "system"
                lines.append(f"#  [{where}] {g['hw']}")
        for b in self.bfd:
            lines.append(
                f"bfd {b['name']} peer {b['peer']} interface {b['interface']} "
                f"min-tx {b['tx']} min-rx {b['rx']} multiplier {b['mult']}"
            )
        for name, inst in self.engine.apn.items():
            lines.append(f"apn instance {name} id {inst.apn_id}")
        for name, inst in self.engine.ifit.items():
            lines.append(f"ifit instance {name} period {inst.period} vpn {inst.vpn}")
        if p.is_security:
            for item in self.engine.nat66:
                lines.append(f"nat66 static local {item['local']} external {item['external']}")
            if self.engine.nat64_prefix:
                lines.append(f"nat64 prefix {self.engine.nat64_prefix}")
        lines.append(f"telemetry sample-interval {self.telemetry_ms}")
        lines.append("#")
        from .mgmtcli import running_config as _mgmt_rc
        from .oam import running_config as _oam_rc

        lines.extend(_oam_rc(self))
        lines.extend(_mgmt_rc(self))
        lines.append("return")
        return "\n".join(self._merge_extras(lines)) + "\n"

    def _merge_extras(self, lines: list[str]) -> list[str]:
        """把视图里执行过、但渲染器没有输出的命令补进对应配置块"""
        extra = {k: list(v) for k, v in (self.cfg_extra or {}).items()}
        if not extra:
            return lines
        out: list[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            out.append(line)
            key = None
            if line.startswith("interface "):
                key = line
            elif line.startswith("isis "):
                key = "isis"
            elif line.startswith("ospf "):
                key = "ospf"
            if key and key in extra:
                j = i + 1
                body = []
                while j < len(lines) and lines[j].startswith(" "):
                    body.append(lines[j])
                    j += 1
                have = {b.strip() for b in body}
                keys = {cfg_head(b) for b in have}
                extra[key] = [x for x in extra[key] if cfg_head(x) not in keys or x in have]
                tail = [b for b in body if b.strip() in ("shutdown", "undo shutdown")]
                out.extend(b for b in body if b not in tail)
                out.extend(f" {x}" for x in extra.pop(key) if x not in have and x not in ("shutdown", "undo shutdown"))
                out.extend(tail)
                i = j
                continue
            i += 1
        return out

    def device_text(self) -> str:
        """设备信息：只列本机真实的东西（不写重量、尺寸、电源这类虚拟化网元没有的硬件规格）"""
        from . import __version__
        from .license import device_esn

        try:
            model = next((ln.split(":", 1)[1].strip() for ln in open("/proc/cpuinfo", encoding="utf-8")
                          if ln.lower().startswith(("model name", "hardware", "cpu model"))), os.uname().machine)
        except OSError:
            model = os.uname().machine
        try:
            mem_kb = int(next(ln.split()[1] for ln in open("/proc/meminfo", encoding="utf-8") if ln.startswith("MemTotal")))
        except (OSError, StopIteration, ValueError):
            mem_kb = 0
        ports = [st["huawei"] for st in self.ifs.values() if st["huawei"].startswith("GE") and "." not in st["huawei"]]
        return "\n".join([
            f"Device name          : {self.sysname}",
            f"Software             : WhiteBox-NE {__version__}",
            f"Edition              : {'安全款' if self.profile.is_security else '基础款'}",
            f"ESN                  : {device_esn(self.root) or '-'}",
            f"CPU                  : {model} x {os.cpu_count()}（{os.uname().machine}）",
            f"Memory               : {mem_kb // 1024} MB",
            f"Service ports        : {len(ports)}（{', '.join(ports) or '-'}）",
            f"Forwarding workers   : {os.environ.get('NE_VPP_WORKERS') or '无（主线程转发）'}",
        ])

    def openconfig(self) -> dict:
        ifs = []
        for st in self.ifs.values():
            ifs.append(
                {
                    "name": st["huawei"],
                    "config": {"name": st["huawei"], "enabled": st.get("admin_up", True), "mtu": st.get("mtu", 1500)},
                    "subinterfaces": {
                        "subinterface": [
                            {
                                "ipv4": {"addresses": {"address": [{"ip": st["ipv4"].split("/")[0], "config": {"prefix-length": int(st["ipv4"].split("/")[1])}}]}} if st.get("ipv4") else {},
                                "ipv6": {"addresses": {"address": [{"ip": st["ipv6"].split("/")[0]}]}} if st.get("ipv6") else {},
                            }
                        ]
                    },
                }
            )
        return {
            "openconfig-interfaces:interfaces": {"interface": ifs},
            "openconfig-network-instance:network-instances": {
                "network-instance": [{"name": n, "config": {"route-distinguisher": self.vpn_af_eff(n, "ipv4")["rd"]
                                                             or self.vpn_af_eff(n, "ipv6")["rd"]}}
                                     for n in self.vrfs]
            },
            "profile": self.profile.name,
        }

    def netconf_xml(self) -> str:
        body = self.running_config().replace("&", "&amp;").replace("<", "&lt;")
        return (
            '<data xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">\n'
            f"<sysname>{self.sysname}</sysname>\n"
            f"<profile>{self.profile.name}</profile>\n"
            f"<cli-config>{body}</cli-config>\n"
            "</data>\n"
        )


def _len_to_mask(plen: int) -> str:
    bits = "1" * plen + "0" * (32 - plen)
    return ".".join(str(int(bits[i : i + 8], 2)) for i in range(0, 32, 8))


def _if_sort_key(name: str):
    m = re.match(r"([A-Za-z-]+)(\d+)?/?(\d+)?/?(\d+)?\.?(\d+)?", name)
    if not m:
        return (name, 0, 0, 0, 0)
    order = {"GE": 0, "LoopBack": 1, "Vlanif": 2, "Tunnel": 3}
    return (order.get(m.group(1), 9), m.group(1), *(int(x or 0) for x in m.groups()[1:]))


def _same_subnet(nh: str, cidr: str) -> bool:
    if ":" in nh:
        return nh.split("::")[0] == cidr.split("::")[0]
    try:
        addr, plen = cidr.split("/")
        plen = int(plen)
        ip_i = _ipv4_int(nh)
        net = _ipv4_int(addr) & (0xFFFFFFFF << (32 - plen) & 0xFFFFFFFF)
        return (ip_i & (0xFFFFFFFF << (32 - plen) & 0xFFFFFFFF)) == net
    except Exception:
        return False


def _ipv4_int(ip: str) -> int:
    p = [int(x) for x in ip.split(".")]
    return (p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3]


def dry_node(profile_name: str = "routing") -> Node:
    from .profile import load_profile

    os.environ["NE_PROFILE"] = profile_name
    profile = load_profile(profile_name)
    return Node(profile, DryBackend(), f"/tmp/wb-dry-{profile_name}")


# 单值配置：同一视图里只能有一条，后下发的覆盖前面的（华为行为）。值为“命令头”的词数。
_SINGLE_HEADS = {
    "description": 1, "mtu": 1, "bandwidth": 1, "speed": 1, "duplex": 1, "negotiation": 1,
    "ipv6 mtu": 2, "ip binding": 2, "isis cost": 2, "isis circuit-type": 2, "isis circuit-level": 2,
    "isis timer": 3, "ospf cost": 2, "ospf network-type": 2, "ospf timer": 3, "ospf dr-priority": 2,
    "qos car": 2, "arp expire-time": 2, "trust": 1, "is-level": 1, "cost-style": 1, "network-entity": 1,
    "router-id": 1, "bandwidth-reference": 1, "preference": 1, "maximum": 2, "default-route-advertise": 1,
    "frr": 1, "timer": 2, "spf-schedule-interval": 1, "lsp-gen-interval": 1, "silent-interface": 0,
}


def cfg_head(line: str) -> str:
    """配置行的“键”：单值命令取命令头（description/mtu/isis cost …），其余取前两个词。"""
    toks = line.split()
    for n in (3, 2, 1):
        head = " ".join(toks[:n])
        if _SINGLE_HEADS.get(head) == n:
            return head
    return " ".join(toks[:2]) if len(toks) > 1 and not _SINGLE_HEADS.get(toks[0]) == 0 else line


def is_error(text: str | None) -> bool:
    """命令回显是否为错误。华为式报错先打一行 ^ 定位再打 Error:，所以不能只看开头。"""
    t = (text or "").lstrip(" \t\r\n^")
    return t.startswith("Error") or "\nError:" in (text or "")


def _bgp_attr_hw(node, a: str) -> str:
    """BGP peer 属性（存的是 FRR 写法）→ 华为写法；口令只显示密文"""
    w = a.split()
    if w[0] == "description":
        return "description " + " ".join(w[1:])
    if w[0] == "ebgp-multihop":
        return "ebgp-max-hop" + (f" {w[1]}" if len(w) > 1 else "")
    if w[0] == "timers" and len(w) >= 3:
        return f"timer keepalive {w[1]} hold {w[2]}"
    if w[0] == "password" and len(w) >= 2:
        from .oam import encrypt, is_cipher

        return f"password cipher {w[1] if is_cipher(w[1]) else encrypt(node.root, w[1])}"
    if w[0] == "update-source":
        return ""  # 由 connect-interface 显示
    return ""
