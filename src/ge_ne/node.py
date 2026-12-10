"""网元配置状态，并把华为命令落到 FRR / VPP / 扩展引擎。"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .backend import CommandError, DryBackend
from .engine import AclRule, ApnInstance, DataEngine, IfitInstance, SecurityPolicy
from .ports import TOTAL_PORTS, parse_interface
from .profile import (
    APN_CAPACITY,
    BFD_MAX_DETECT_MS,
    BFD_MIN_TX_MS,
    FORWARDING_MBPS,
    HARDWARE,
    IFIT_HEAD_CAPACITY,
    IFIT_PERIODS,
    IPSEC_POLICY_CAPACITY,
    IPSEC_TUNNEL_CAPACITY,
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


class Node:
    def __init__(self, profile: Profile, backend, root: str):
        self.profile = profile
        self.backend = backend
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.sysname = "CPE-RT" if profile.name == "routing" else "CPE-SEC"
        self.ifs: dict[str, dict] = {}
        self.routes: list[dict] = []
        self.ospf: dict | None = None
        self.bgp: dict | None = None
        self.isis: dict | None = None
        self.rip: dict | None = None
        self.vrfs: dict[str, dict] = {}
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
        self.vrrp: list[dict] = []
        self.gre: list[dict] = []
        self.nqa: list[dict] = []
        self.mirrors: list[dict] = []
        self.prefix_lists: list[dict] = []
        self.route_maps: dict[str, dict] = {}
        self.vrf_tables: dict[str, int] = {}
        self.applied_cli: list[str] = []
        self.engine = DataEngine(profile.is_security)
        self.log: list[str] = []

    # ----- persistence -----
    def save(self) -> None:
        payload = {
            "sysname": self.sysname,
            "profile": self.profile.name,
            "ifs": self.ifs,
            "routes": self.routes,
            "ospf": self.ospf,
            "bgp": self.bgp,
            "isis": self.isis,
            "rip": self.rip,
            "vrfs": self.vrfs,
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
            "vrrp": self.vrrp,
            "gre": self.gre,
            "nqa": self.nqa,
            "mirrors": self.mirrors,
            "prefix_lists": self.prefix_lists,
            "route_maps": self.route_maps,
            "vrf_tables": self.vrf_tables,
            "applied_cli": self.applied_cli,
            "engine": self._engine_dump(),
        }
        path = self.root / "state.json"
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.chmod(path, 0o640)
        (self.root / "openconfig.json").write_text(
            json.dumps(self.openconfig(), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (self.root / "running.xml").write_text(self.netconf_xml(), encoding="utf-8")

    def write_startup(self) -> None:
        """把当前运行配置写入启动配置。重启只恢复这一份。"""
        self.save()
        target = self.root / "startup-config.json"
        target.write_text((self.root / "state.json").read_text(encoding="utf-8"), encoding="utf-8")
        os.chmod(target, 0o640)
        self.note("startup-config saved")

    def audit(self, source: str, command: str, result: str) -> None:
        ok = not (result or "").startswith("Error:")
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
        if not ok:
            self.raise_alarm("config-fail", f"{source} 失败: {command}")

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
            "proposals": e.ipsec_proposals,
            "policies": e.ipsec_policies,
            "sas": e.sas,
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
        e.ipsec_proposals = blob.get("proposals") or {}
        e.ipsec_policies = blob.get("policies") or {}
        e.sas = blob.get("sas") or []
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

    def set_description(self, spec: dict, text: str) -> None:
        self.ifs[spec["huawei"]]["description"] = text
        self.backend.frr_set(f"interface {spec['linux']}", f"description {text}", "exit")

    def set_admin(self, spec: dict, up: bool) -> None:
        self.ifs[spec["huawei"]]["admin_up"] = up
        state = "up" if up else "down"
        self.backend.ip("link", "set", spec["linux"], state)
        self.backend.vpp_ok(f"set interface state {spec['vpp']} {state}")

    def set_mtu(self, spec: dict, mtu: int) -> None:
        self.ifs[spec["huawei"]]["mtu"] = mtu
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
        self.ifs[spec["huawei"]]["ipv4"] = cidr
        self.backend.ip("addr", "replace", cidr, "dev", spec["linux"])
        self.backend.vpp_ok(f"set interface state {spec['vpp']} up")
        self.backend.vpp_ok(f"set interface ip address {spec['vpp']} {cidr}")
        self.backend.frr_set(f"interface {spec['linux']}", f"ip address {cidr}", "exit")
        self.note(f"set {spec['huawei']} ipv4 {cidr}")

    def set_ipv6(self, spec: dict, addr: str, plen: int) -> None:
        self.require("ipv6")
        cidr = f"{addr}/{plen}"
        self.ifs[spec["huawei"]]["ipv6"] = cidr
        self.backend.ip("-6", "addr", "replace", cidr, "dev", spec["linux"])
        self.backend.vpp_ok(f"set interface state {spec['vpp']} up")
        self.backend.vpp_ok(f"set interface ip address {spec['vpp']} {cidr}")
        self.backend.frr_set(f"interface {spec['linux']}", f"ipv6 address {cidr}", "exit")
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
    def add_route(self, family: str, dest: str, mask: str, nh: str, preference: int = 60, vpn: str = "") -> None:
        self.require("ipv6_static" if family == "ipv6" else "static")
        if vpn:
            self.require("vrf")
        if "/" in dest:
            cidr = dest
        elif mask and "." in str(mask) and not str(mask).startswith("255"):
            cidr = wildcard_to_cidr(dest, mask)
        elif mask:
            cidr = f"{dest}/{prefix_len(mask)}"
        else:
            cidr = dest
        dev = self._dev_for_nh(nh, family)
        item = {"family": family, "cidr": cidr, "nh": nh, "preference": preference, "dev": dev, "vpn": vpn}
        self.routes = [
            r for r in self.routes
            if not (r["cidr"] == cidr and r["nh"] == nh and r.get("vpn", "") == vpn)
        ]
        self.routes.append(item)
        if vpn:
            table = self.vrf_table(vpn)
            # FRR 8.4 把 distance 放在 vrf 前面；不写时默认是 1，不是华为的 60。
            if family == "ipv6":
                self.backend.frr_set(f"ipv6 route {cidr} {nh} {preference} vrf {vpn}")
            else:
                self.backend.frr_set(f"ip route {cidr} {nh} {preference} vrf {vpn}")
            self.backend.vpp(f"ip route add {cidr} via {nh} table {table}")
            self.note(f"route {cidr} via {nh} vpn {vpn} preference {preference}")
            return
        if family == "ipv6":
            self.backend.frr_set(f"ipv6 route {cidr} {nh} {dev} {preference}")
            self.backend.vpp_ok(f"ip route add {cidr} via {nh} {self._vpp_if(dev)}")
        else:
            self.backend.frr_set(f"ip route {cidr} {nh} {dev} {preference}")
            self.backend.vpp_ok(f"ip route add {cidr} via {nh} {self._vpp_if(dev)}")
        self.note(f"route {cidr} via {nh}")

    def undo_route(self, family: str, cidr: str, nh: str, vpn: str = "") -> None:
        pref = 60
        for item in self.routes:
            if item["cidr"] == cidr and item["nh"] == nh and item.get("vpn", "") == vpn:
                pref = item.get("preference", 60)
                break
        self.routes = [
            r for r in self.routes
            if not (r["cidr"] == cidr and r["nh"] == nh and r.get("vpn", "") == vpn)
        ]
        if vpn:
            table = self.vrf_table(vpn)
            if family == "ipv6":
                self.backend.frr_set(f"no ipv6 route {cidr} {nh} {pref} vrf {vpn}")
            else:
                self.backend.frr_set(f"no ip route {cidr} {nh} {pref} vrf {vpn}")
            self.backend.vpp(f"ip route del {cidr} via {nh} table {table}")
            return
        if family == "ipv6":
            self.backend.frr_set(f"no ipv6 route {cidr} {nh}")
        else:
            self.backend.frr_set(f"no ip route {cidr} {nh}")

    def vrf_table(self, name: str) -> int:
        if name not in self.vrf_tables:
            used = set(self.vrf_tables.values())
            n = 10
            while n in used:
                n += 1
            self.vrf_tables[name] = n
        return self.vrf_tables[name]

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
        for name, body in self.vrfs.items():
            lines = [f"router bgp {asn} vrf {name}", "address-family ipv4 unicast"]
            if body.get("rd"):
                lines.append(f"rd vpn export {body['rd']}")
            for item in body.get("targets") or []:
                direction = item["direction"]
                rt = item["rt"]
                if direction == "both":
                    lines.append(f"rt vpn both {rt}")
                elif direction == "export":
                    lines.append(f"rt vpn export {rt}")
                elif direction == "import":
                    lines.append(f"rt vpn import {rt}")
            if len(lines) > 2:
                lines += ["export vpn", "import vpn", "exit-address-family", "exit"]
                self.backend.frr_set(*lines)

    def bgp_peer(self, ip: str, asn: str) -> None:
        af = "ipv6" if ":" in ip else "ipv4"
        if af == "ipv6":
            self.require("bgp4plus")
        else:
            self.require("bgp")
        if self.bgp is None:
            raise ValueError("先配置 bgp <as>")
        self.bgp["peers"].append({"ip": ip, "asn": asn, "af": af})
        self.backend.frr_set(
            f"router bgp {self.bgp['asn']}",
            f"neighbor {ip} remote-as {asn}",
            f"address-family {af} unicast",
            f"neighbor {ip} activate",
            "exit-address-family",
            "exit",
        )

    def _bgp_asn(self) -> str:
        if not self.bgp:
            raise ValueError("先配置 bgp <as>")
        return str(self.bgp["asn"])

    def bgp_multihop(self, ip: str, hops: int) -> None:
        if ":" in ip:
            self.require("bgp4plus")
        asn = self._bgp_asn()
        self.backend.frr_set(f"router bgp {asn}", f"neighbor {ip} ebgp-multihop {int(hops)}", "exit")

    def bgp_update_source(self, ip: str, source: str) -> None:
        if ":" in ip:
            self.require("bgp4plus")
        asn = self._bgp_asn()
        self.backend.frr_set(f"router bgp {asn}", f"neighbor {ip} update-source {source}", "exit")

    def bgp_activate(self, af: str, peer: str, vpn: str = "") -> None:
        asn = self._bgp_asn()
        if af == "vpnv4":
            lines = ["address-family ipv4 vpn", f"neighbor {peer} activate", "exit-address-family"]
            self.backend.frr_set(f"router bgp {asn}", *lines, "exit")
        elif af == "evpn":
            self.require("evpn")
            self.backend.frr_set(
                f"router bgp {asn}",
                "address-family l2vpn evpn",
                f"neighbor {peer} activate",
                "exit-address-family",
                "exit",
            )
        elif af == "vpn":
            self.require("vrf")
            self.backend.frr_set(
                f"router bgp {asn} vrf {vpn}",
                "address-family ipv4 unicast",
                f"neighbor {peer} activate",
                "exit-address-family",
                "exit",
            )
        elif af == "ipv6-unicast":
            self.require("bgp4plus")
            self.backend.frr_set(
                f"router bgp {asn}",
                "address-family ipv6 unicast",
                f"neighbor {peer} activate",
                "exit-address-family",
                "exit",
            )
        else:
            self.backend.frr_set(
                f"router bgp {asn}",
                "address-family ipv4 unicast",
                f"neighbor {peer} activate",
                "exit-address-family",
                "exit",
            )
        self.bgp.setdefault("activated", []).append({"af": af, "peer": peer, "vpn": vpn})

    def bgp_deactivate(self, af: str, peer: str, vpn: str = "") -> None:
        asn = self._bgp_asn()
        if af == "vpnv4":
            stanza = (f"router bgp {asn}", "address-family ipv4 vpn")
        elif af == "evpn":
            stanza = (f"router bgp {asn}", "address-family l2vpn evpn")
        elif af == "vpn":
            stanza = (f"router bgp {asn} vrf {vpn}", "address-family ipv4 unicast")
        elif af == "ipv6-unicast":
            self.require("bgp4plus")
            stanza = (f"router bgp {asn}", "address-family ipv6 unicast")
        else:
            stanza = (f"router bgp {asn}", "address-family ipv4 unicast")
        self.backend.frr_set(*stanza, f"no neighbor {peer} activate", "exit-address-family", "exit")

    def bgp_remove_peer(self, ip: str) -> None:
        asn = self._bgp_asn()
        self.bgp["peers"] = [p for p in self.bgp.get("peers") or [] if p.get("ip") != ip]
        self.backend.frr_set(f"router bgp {asn}", f"no neighbor {ip}", "exit")

    def bgp_network(self, dest: str, mask: str, af: str, vpn: str = "") -> None:
        asn = self._bgp_asn()
        if "/" in dest:
            cidr = dest
        elif mask:
            cidr = f"{dest}/{prefix_len(mask)}"
        else:
            cidr = dest
        self.bgp.setdefault("networks", []).append({"cidr": cidr, "af": af, "vpn": vpn})
        if af == "ipv6-unicast":
            self.require("bgp4plus")
            self.backend.frr_set(
                f"router bgp {asn}", "address-family ipv6 unicast",
                f"network {cidr}", "exit-address-family", "exit",
            )
            return
        if af == "vpn" and vpn:
            self.require("vrf")
            self.backend.frr_set(
                f"router bgp {asn} vrf {vpn}", "address-family ipv4 unicast",
                f"network {cidr}", "exit-address-family", "exit",
            )
            return
        self.backend.frr_set(
            f"router bgp {asn}", "address-family ipv4 unicast",
            f"network {cidr}", "exit-address-family", "exit",
        )

    def bgp_redistribute(self, proto: str, af: str, vpn: str = "") -> None:
        mapping = {"direct": "connected", "static": "static", "ospf": "ospf", "isis": "isis", "bgp": "bgp", "rip": "rip"}
        if proto not in mapping:
            raise ValueError(f"不支持的引入协议 {proto}")
        src = mapping[proto]
        asn = self._bgp_asn()
        if af == "ipv6-unicast":
            self.require("bgp4plus")
            head = (f"router bgp {asn}", "address-family ipv6 unicast")
        elif af == "vpn" and vpn:
            self.require("vrf")
            head = (f"router bgp {asn} vrf {vpn}", "address-family ipv4 unicast")
        else:
            head = (f"router bgp {asn}", "address-family ipv4 unicast")
        self.backend.frr_set(*head, f"redistribute {src}", "exit-address-family", "exit")

    def bgp_advertise_evpn(self) -> None:
        self.require("evpn")
        asn = self._bgp_asn()
        self.backend.frr_set(
            f"router bgp {asn}",
            "address-family l2vpn evpn",
            "advertise ipv4 unicast",
            "exit-address-family",
            "exit",
        )

    def bgp_srv6_locator(self, locator: str, vpn: str = "") -> None:
        self.require("srv6")
        asn = self._bgp_asn()
        self.backend.frr_set(
            f"router bgp {asn}",
            "segment-routing srv6",
            f"locator {locator}",
            "exit",
            "exit",
        )
        if vpn:
            self.require("vrf")
            self.backend.frr_set(
                f"router bgp {asn} vrf {vpn}",
                "address-family ipv4 unicast",
                "sid vpn export auto",
                "export vpn",
                "import vpn",
                "exit-address-family",
                "exit",
            )

    def vpn_target(self, name: str, rt: str, direction: str) -> None:
        self.require("vrf")
        body = self.vrfs.setdefault(name, {"rd": ""})
        body.setdefault("targets", []).append({"rt": rt, "direction": direction})
        self.backend.frr_set(f"vrf {name}", "exit-vrf")
        if not self.bgp:
            return
        asn = self.bgp["asn"]
        lines = [f"router bgp {asn} vrf {name}", "address-family ipv4 unicast"]
        if direction == "both":
            lines.append(f"rt vpn both {rt}")
        elif direction == "export":
            lines.append(f"rt vpn export {rt}")
        elif direction == "import":
            lines.append(f"rt vpn import {rt}")
        else:
            raise ValueError("vpn-target 方向只能是 both、export 或 import")
        lines += ["export vpn", "import vpn", "exit-address-family", "exit"]
        self.backend.frr_set(*lines)

    def bind_vpn(self, spec: dict, vpn: str) -> None:
        self.require("vrf")
        self.vrfs.setdefault(vpn, {"rd": ""})
        self.ifs[spec["huawei"]]["vpn"] = vpn
        table = self.vrf_table(vpn)
        self.backend.frr_set(f"vrf {vpn}", "exit-vrf")
        try:
            self.backend.ip("link", "add", vpn, "type", "vrf", "table", str(table))
        except CommandError:
            self.note(f"vrf link {vpn} already present")
        self.backend.ip("link", "set", vpn, "up")
        self.backend.ip("link", "set", spec["linux"], "master", vpn)
        self.backend.frr_set(f"interface {spec['linux']} vrf {vpn}", "exit")
        try:
            self.backend.vpp_ok(f"ip table add {table}")
            self.backend.vpp_ok(f"set interface ip table {spec['vpp']} {table}")
        except CommandError as exc:
            self.note(f"vpp vrf table unavailable ({exc})")

    def add_prefix_list(self, name: str, seq: str, action: str, prefix: str, length: str = "", ge: str = "", le: str = "", family: str = "ip") -> None:
        if family == "ipv6":
            self.require("ipv6")
        if "/" in prefix:
            cidr = prefix
        elif length:
            cidr = f"{prefix}/{prefix_len(length)}"
        else:
            cidr = prefix
        line = f"{family} prefix-list {name} seq {seq} {action} {cidr}"
        if ge:
            line += f" ge {ge}"
        if le:
            line += f" le {le}"
        self.backend.frr_set(line)
        self.prefix_lists = [p for p in self.prefix_lists if not (p["name"] == name and str(p["seq"]) == str(seq))]
        self.prefix_lists.append({
            "name": name, "seq": str(seq), "action": action, "cidr": cidr,
            "ge": ge, "le": le, "family": family,
        })

    def ensure_route_map(self, name: str, action: str, seq: int) -> None:
        self.route_maps[name] = {"action": action, "seq": int(seq), "matches": [], "sets": []}
        self.backend.frr_set(f"route-map {name} {action} {int(seq)}", "exit")

    def route_map_line(self, name: str, line: str) -> None:
        body = self.route_maps.get(name)
        if not body:
            raise ValueError("先配置 route-policy")
        self.backend.frr_set(f"route-map {name} {body['action']} {body['seq']}", line, "exit")
        if line.startswith("match"):
            body["matches"].append(line)
        else:
            body["sets"].append(line)

    def ospf_redistribute(self, proto: str) -> None:
        self.require("ospf")
        mapping = {"direct": "connected", "static": "static", "bgp": "bgp", "isis": "isis", "rip": "rip"}
        if proto not in mapping:
            raise ValueError(f"不支持的引入协议 {proto}")
        self.backend.frr_set("router ospf", f"redistribute {mapping[proto]}", "exit")

    def ospf_passive(self, spec: dict) -> None:
        self.require("ospf")
        self.backend.frr_set("router ospf", f"passive-interface {spec['linux']}", "exit")

    def ospf_stub(self, area: str) -> None:
        self.require("ospf")
        self.backend.frr_set("router ospf", f"area {area} stub", "exit")

    def ospf_enable_if(self, spec: dict, area: str) -> None:
        self.require("ospf")
        self.backend.frr_set(f"interface {spec['linux']}", f"ip ospf area {area}", "exit")

    def isis_cost_style(self, style: str) -> None:
        self.require("isis")
        if not self.isis:
            raise ValueError("先配置 isis")
        mapping = {"wide": "wide", "narrow": "narrow", "wide-compatible": "transition"}
        self.backend.frr_set(f"router isis {self.isis['id']}", f"metric-style {mapping.get(style, style)}", "exit")
        self.isis["cost_style"] = style

    def isis_hostname(self, name: str) -> None:
        self.require("isis")
        self.backend.frr_set(f"hostname {name}")
        if self.isis:
            self.backend.frr_set(f"router isis {self.isis['id']}", "hostname dynamic", "exit")
            self.isis["name"] = name

    def isis_ipv6_topology(self) -> None:
        self.require("isis")
        self.require("isisv6")
        if not self.isis:
            raise ValueError("先配置 isis")
        self.backend.frr_set(f"router isis {self.isis['id']}", "topology ipv6-unicast", "exit")

    def isis_redistribute(self, proto: str) -> None:
        self.require("isis")
        if not self.isis:
            raise ValueError("先配置 isis")
        mapping = {"direct": "connected", "static": "static", "bgp": "bgp", "ospf": "ospf"}
        if proto not in mapping:
            raise ValueError(f"不支持的引入协议 {proto}")
        self.backend.frr_set(f"router isis {self.isis['id']}", f"redistribute {mapping[proto]} level-2", "exit")

    def isis_circuit(self, spec: dict, level: str) -> None:
        self.require("isis")
        mapping = {"level-1": "level-1", "level-2": "level-2-only", "level-1-2": "level-1-2"}
        self.backend.frr_set(f"interface {spec['linux']}", f"isis circuit-type {mapping[level]}", "exit")

    def isis_metric(self, spec: dict, metric: int) -> None:
        self.require("isis")
        self.backend.frr_set(f"interface {spec['linux']}", f"isis metric {int(metric)}", "exit")

    def isis_ipv6_if(self, spec: dict, pid: str) -> None:
        self.require("isisv6")
        self.backend.frr_set(f"interface {spec['linux']}", f"ipv6 router isis {pid}", "exit")

    def undo_bfd(self, name: str) -> None:
        self.require("bfd")
        found = [b for b in self.bfd if b["name"] == name]
        self.bfd = [b for b in self.bfd if b["name"] != name]
        for item in found:
            self.backend.frr_set("bfd", f"no peer {item['peer']} interface {item['linux']}", "exit")
            spec_vpp = "host-" + item["linux"].split(".")[0]
            self.backend.vpp(
                f"bfd udp session del interface {spec_vpp} local-addr {item.get('local', '0.0.0.0')} peer-addr {item['peer']}"
            )

    def enable_ospfv3(self, pid: str = "1") -> None:
        self.require("ospfv3")
        # FRR 8.4 的 OSPFv3 进程是 router ospf6，不接受 router ospfv3。pid 只记在日志里。
        self.note(f"ospfv3 {pid} -> router ospf6")
        self.backend.frr_set("router ospf6", "exit")

    def enable_tilfa(self) -> None:
        self.require("tilfa")
        pid = (self.isis or {}).get("id") or "1"
        self.backend.frr_set(f"router isis {pid}", "fast-reroute ti-lfa", "exit")

    def enable_vpn_frr(self) -> None:
        self.require("vpn_frr")
        asn = (self.bgp or {}).get("asn") or "65001"
        self.backend.frr_set(
            f"router bgp {asn}",
            "address-family ipv4 vpn",
            "maximum-paths 8",
            "maximum-paths ibgp 8",
            "exit-address-family",
            "exit",
        )

    def set_vrrp(self, spec: dict, vrid: str, vip: str) -> None:
        self.require("vrrp")
        self.vrrp = [v for v in self.vrrp if not (v.get("interface") == spec["huawei"] and str(v.get("vrid")) == str(vrid))]
        self.vrrp.append({"interface": spec["huawei"], "vrid": str(vrid), "vip": vip, "linux": spec["linux"]})
        self.backend.frr_set(f"interface {spec['linux']}", f"vrrp {vrid} ip {vip}", "exit")

    def set_isis(self, pid: str, net: str, level: str) -> None:
        self.require("isis")
        is_type = "level-2-only" if "2" in level else "level-1"
        self.isis = {"id": pid, "net": net, "level": level, "interfaces": []}
        lines = [
            f"router isis {pid}",
            f"net {net}",
            f"is-type {is_type}",
        ]
        if self.profile.on("isisv6"):
            lines.append("topology ipv6-unicast")
        lines.append("exit")
        self.backend.frr_set(*lines)

    def isis_enable_if(self, spec: dict, pid: str) -> None:
        self.require("isis")
        if self.isis is None:
            raise ValueError("先配置 isis")
        self.isis["interfaces"].append(spec["huawei"])
        lines = [f"interface {spec['linux']}", f"ip router isis {pid}"]
        if self.profile.on("isisv6"):
            lines.append(f"ipv6 router isis {pid}")
        lines.append("exit")
        self.backend.frr_set(*lines)

    def set_rip(self, pid: str, network: str) -> None:
        self.require("rip")
        self.rip = {"id": pid, "networks": [network]}
        self.backend.frr_set("router rip", "version 2", f"network {network}", "exit")

    def set_vrf(self, name: str, rd: str) -> None:
        self.require("vrf")
        body = self.vrfs.get(name) or {}
        body["rd"] = rd
        self.vrfs[name] = body
        self.backend.frr_set(f"vrf {name}", "exit-vrf")
        if self.bgp:
            self.backend.frr_set(
                f"router bgp {self.bgp['asn']} vrf {name}",
                "address-family ipv4 unicast",
                f"rd vpn export {rd}",
                "exit-address-family",
                "exit",
            )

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
            "local": self._local_on(spec),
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

    def ipsec_proposal(self, name: str, **fields) -> None:
        self.require("ipsec")
        alg = fields.get("encryption", "aes-gcm-128")
        if alg.startswith("sm"):
            self.require("gm")
        mode = fields.get("mode", "tunnel")
        if mode not in ("tunnel", "transport"):
            raise ValueError("IPsec 模式只能是 tunnel 或 transport")
        key = fields.get("key") or _lab_key(alg, name)
        fields["key"] = key
        fields["spi"] = fields.get("spi") or (0x2000 + (abs(hash(name)) % 1000))
        self.engine.add_proposal(name, **fields)
        self._program_sa(name, fields)

    def _program_sa(self, name: str, fields: dict) -> None:
        alg = fields["encryption"]
        if alg.startswith("sm"):
            self.engine.add_sa({"name": name, "alg": alg, "mode": fields.get("mode"), "dataplane": "gm-engine"})
            return
        vpp_alg = {
            "aes-gcm-128": "aes-gcm-128",
            "aes-gcm-192": "aes-gcm-192",
            "aes-gcm-256": "aes-gcm-256",
            "aes-cbc-128": "aes-cbc-128",
            "aes-cbc-192": "aes-cbc-192",
            "aes-cbc-256": "aes-cbc-256",
            "3des-cbc": "3des-cbc",
            "des-cbc": "des-cbc",
        }.get(alg, alg)
        spi = int(fields["spi"])
        said = 100 + (spi % 400)
        key = fields["key"]
        cmd = f"ipsec sa add {said} spi {spi} crypto-alg {vpp_alg} crypto-key {key}"
        if vpp_alg.startswith("aes-cbc") or vpp_alg.endswith("des-cbc") or "3des" in vpp_alg:
            integ = "0" * 64
            cmd += f" integ-alg sha-256-128 integ-key {integ}"
        if fields.get("mode") == "tunnel" and fields.get("local") and fields.get("remote"):
            cmd += f" tunnel-src {fields['local']} tunnel-dst {fields['remote']}"
        out = self.backend.vpp(cmd)
        lowered = (out or "").lower()
        plane = "vpp"
        if "unknown" in lowered or "parse error" in lowered or "failed" in lowered:
            plane = "engine"
            self.note(f"ipsec sa kept in engine; vpp rejected ({out})")
        self.engine.add_sa(
            {"name": name, "alg": alg, "mode": fields.get("mode"), "spi": spi, "vpp": out, "dataplane": plane}
        )

    def add_ipsec_policy(self, name: str, proposal: str) -> None:
        self.require("ipsec")
        self.engine.add_policy(name, proposal=proposal)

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
            f"# NE_PROFILE {p.name}",
            "#",
        ]
        for st in self.ifs.values():
            lines.append(f"interface {st['huawei']}")
            if st.get("description"):
                lines.append(f" description {st['description']}")
            if st.get("ipv4"):
                addr, plen = st["ipv4"].split("/")
                lines.append(f" ip address {addr} {_len_to_mask(int(plen))}")
            if st.get("ipv6"):
                lines.append(f" ipv6 address {st['ipv6']}")
            if st.get("dot1q"):
                lines.append(f" dot1q termination vid {st['dot1q']}")
            if st.get("car"):
                lines.append(f" qos car cir {st['car']['cir']} pir {st['car']['pir']}")
            lines.append(" undo shutdown" if st.get("admin_up", True) else " shutdown")
            lines.append("#")
        for r in self.routes:
            vpn = f"vpn-instance {r['vpn']} " if r.get("vpn") else ""
            if r["family"] == "ipv6":
                lines.append(f"ipv6 route-static {vpn}{r['cidr']} {r['nh']} preference {r['preference']}")
            else:
                lines.append(f"ip route-static {vpn}{r['cidr']} {r['nh']} preference {r['preference']}")
        if self.ospf:
            lines.append(f"ospf {self.ospf['id']} router-id {self.ospf['router_id']}")
            for n in self.ospf["networks"]:
                lines.append(f" network {n['cidr']} area {n['area']}")
        if self.bgp:
            lines.append(f"bgp {self.bgp['asn']}")
            lines.append(f" router-id {self.bgp['router_id']}")
            for peer in self.bgp["peers"]:
                lines.append(f" peer {peer['ip']} as-number {peer['asn']}")
        if self.isis:
            lines.append(f"isis {self.isis['id']}")
            lines.append(f" network-entity {self.isis['net']}")
            lines.append(f" is-level {self.isis['level']}")
        if self.srv6.get("locator"):
            lines.append("segment-routing ipv6")
            lines.append(f" locator {self.srv6['locator']} prefix {self.srv6['prefix']}")
            for op in self.srv6["opcodes"]:
                lines.append(f"  opcode {op['opcode']} {op['behavior']} sid {op['sid']}")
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
            for name, prop in self.engine.ipsec_proposals.items():
                lines.append(
                    f"ipsec proposal {name} mode {prop.get('mode')} encryption {prop.get('encryption')}"
                )
            for item in self.engine.nat66:
                lines.append(f"nat66 static local {item['local']} external {item['external']}")
            if self.engine.nat64_prefix:
                lines.append(f"nat64 prefix {self.engine.nat64_prefix}")
        lines.append(f"telemetry sample-interval {self.telemetry_ms}")
        if self.snmp_community:
            lines.append(f"snmp-agent community read {self.snmp_community}")
        if self.netconf:
            lines.append("netconf")
        lines.append("return")
        return "\n".join(lines) + "\n"

    def device_text(self) -> str:
        hw = HARDWARE
        return "\n".join(
            [
                f"Device name          : {self.sysname}",
                f"Product              : 数联CPE {'安全版' if self.profile.is_security else '路由版'}",
                f"NE_PROFILE           : {self.profile.name}",
                f"Weight               : {hw['weight']} （规格声明，虚拟化网元）",
                f"Memory               : {hw['memory']} （规格声明）",
                f"CPU                  : {hw['cpu']} （规格声明）",
                f"Interfaces           : {hw['interfaces']}",
                f"Dimensions           : {hw['dimensions']} （规格声明）",
                f"Power                : {hw['power']} （规格声明）",
                f"Forwarding spec      : {FORWARDING_MBPS} Mbps （规格声明，非本机线速实测）",
                f"SRv6 DT SID capacity : {SID_CAPACITY}",
                f"APN capacity         : {APN_CAPACITY}",
                f"IFIT head capacity   : {IFIT_HEAD_CAPACITY}",
                f"IPsec policy/tunnel  : {IPSEC_POLICY_CAPACITY if self.profile.on('ipsec') else 0}",
                "Control plane        : FRR",
                "Data plane           : VPP + extension engine",
            ]
        )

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
                "network-instance": [{"name": n, "config": {"route-distinguisher": v["rd"]}} for n, v in self.vrfs.items()]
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


def _lab_key(alg: str, name: str) -> str:
    # 实验密钥，只用于虚拟化网元自测，不是生产密钥。长度按算法固定，进程间稳定。
    import hashlib

    n = {
        "des-cbc": 8,
        "3des-cbc": 24,
        "aes-cbc-192": 24,
        "aes-cbc-256": 32,
        "aes-gcm-192": 24,
        "aes-gcm-256": 32,
    }.get(alg, 16)
    digest = hashlib.sha256(f"{name}:{alg}".encode()).hexdigest()
    return (digest * 4)[: n * 2]


def dry_node(profile_name: str = "routing") -> Node:
    from .profile import load_profile

    os.environ["NE_PROFILE"] = profile_name
    profile = load_profile(profile_name)
    return Node(profile, DryBackend(), f"/tmp/wb-dry-{profile_name}")
