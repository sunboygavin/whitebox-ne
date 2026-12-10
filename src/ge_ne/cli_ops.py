"""命令表动作。每个动作都会改 FRR、VPP 或扩展引擎，不在这里停在打印。"""

from __future__ import annotations

import datetime
import json

from .grammar import canonical
from .node import prefix_len


def dispatch(shell, cmd, args: dict) -> str:
    fn = globals()["op_" + cmd.action]
    return fn(shell, args, cmd) or ""


def _frr(shell, *lines: str) -> str:
    return shell.node.backend.vtysh(*lines)


def op_quit(shell, args, cmd):
    if len(shell.stack) > 1:
        shell.stack.pop()
        return ""
    return "__EXIT__"


def op_goback(shell, args, cmd):
    shell.stack = ["user"]
    return ""


def op_save(shell, args, cmd):
    shell.node.write_startup()
    return "Info: 当前配置已写入启动配置，重启后按此恢复"


def op_noop(shell, args, cmd):
    return ""


def op_sys(shell, args, cmd):
    if shell.view != "user":
        return "Error: 已经在系统视图或更深视图，先 quit/return"
    return ""


def op_sysname(shell, args, cmd):
    shell.node.sysname = args["name"]
    shell.node.save()
    return ""


def op_iface(shell, args, cmd):
    spec = shell.node.ensure_if(args["ifname"])
    shell.ctx["if"] = spec["huawei"]
    shell.ctx["spec"] = spec
    shell.node.save()
    return ""


def op_route4(shell, args, cmd):
    shell.node.add_route("ipv4", args["dest"], args["mask"], args["nh"], 60)
    shell.node.save()
    return ""


def op_route4pref(shell, args, cmd):
    shell.node.add_route("ipv4", args["dest"], args["mask"], args["nh"], int(args["pref"]))
    shell.node.save()
    return ""


def op_route4vpn(shell, args, cmd):
    shell.node.add_route("ipv4", args["dest"], args["mask"], args["nh"], 60, args["vpn"])
    shell.node.save()
    return ""


def op_route4vpnpref(shell, args, cmd):
    shell.node.add_route("ipv4", args["dest"], args["mask"], args["nh"], int(args["pref"]), args["vpn"])
    shell.node.save()
    return ""


def op_route6(shell, args, cmd):
    shell.node.add_route("ipv6", args["dest"], args["mask"], args["nh"], 60)
    shell.node.save()
    return ""


def op_route6vpn(shell, args, cmd):
    shell.node.add_route("ipv6", args["dest"], args["mask"], args["nh"], 60, args["vpn"])
    shell.node.save()
    return ""


def _cidr(dest: str, mask: str) -> str:
    if "/" in dest:
        return dest
    return f"{dest}/{prefix_len(mask)}"


def op_undo_route4(shell, args, cmd):
    shell.node.undo_route("ipv4", _cidr(args["dest"], args["mask"]), args["nh"])
    shell.node.save()
    return ""


def op_undo_route4vpn(shell, args, cmd):
    shell.node.undo_route("ipv4", _cidr(args["dest"], args["mask"]), args["nh"], args["vpn"])
    shell.node.save()
    return ""


def op_undo_route6(shell, args, cmd):
    shell.node.undo_route("ipv6", _cidr(args["dest"], args["mask"]), args["nh"])
    shell.node.save()
    return ""


def op_ospf(shell, args, cmd):
    shell.node.set_ospf(args["pid"], args["rid"])
    shell.ctx["ospf"] = args["pid"]
    shell.node.save()
    return ""


def op_ospfv3(shell, args, cmd):
    shell.node.enable_ospfv3(args.get("pid") or "1")
    shell.node.save()
    return "OSPFv3 已启用"


def op_area(shell, args, cmd):
    shell.ctx["area"] = args["area"]
    return ""


def op_ospf_import(shell, args, cmd):
    shell.node.ospf_redistribute(args["proto"])
    shell.node.save()
    return ""


def op_ospf_passive(shell, args, cmd):
    shell.node.ospf_passive(shell.node.ensure_if(args["ifname"]))
    shell.node.save()
    return ""


def op_ospf_net(shell, args, cmd):
    shell.node.ospf_network(args["net"], args["wild"], shell.ctx.get("area", "0.0.0.0"))
    shell.node.save()
    return ""


def op_ospf_stub(shell, args, cmd):
    shell.node.ospf_stub(shell.ctx.get("area", "0.0.0.0"))
    shell.node.save()
    return ""


def op_bgp(shell, args, cmd):
    shell.node.set_bgp(args["asn"], "10.0.0.1")
    shell.ctx["bgp"] = args["asn"]
    shell.node.save()
    return ""


def op_bgp_rid(shell, args, cmd):
    shell.node.set_bgp(shell.node.bgp["asn"], args["rid"])
    shell.node.save()
    return ""


def op_bgp_peer(shell, args, cmd):
    shell.node.bgp_peer(args["ip"], args["asn"])
    shell.node.save()
    return ""


def op_bgp_hop(shell, args, cmd):
    shell.node.bgp_multihop(args["ip"], int(args["hops"]))
    shell.node.save()
    return ""


def op_bgp_src(shell, args, cmd):
    spec = shell.node.ensure_if(args["ifname"])
    shell.node.bgp_update_source(args["ip"], spec["linux"])
    shell.node.save()
    return ""


def op_bgp_no_peer(shell, args, cmd):
    shell.node.bgp_remove_peer(args["ip"])
    shell.node.save()
    return ""


def _af(shell, name: str, vpn: str = ""):
    shell.ctx["bgp_af"] = name
    shell.ctx["bgp_vrf"] = vpn
    return ""


def op_bgp_af4(shell, args, cmd):
    return _af(shell, "ipv4-unicast")


def op_bgp_afv4(shell, args, cmd):
    return _af(shell, "vpnv4")


def op_bgp_afvpn(shell, args, cmd):
    vpn = args["vpn"]
    if vpn not in shell.node.vrfs:
        shell.node.vrfs[vpn] = {"rd": ""}
        shell.node.backend.frr_set(f"vrf {vpn}", "exit-vrf")
    return _af(shell, "vpn", vpn)


def op_bgp_af6(shell, args, cmd):
    return _af(shell, "ipv6-unicast")


def op_bgp_afevpn(shell, args, cmd):
    return _af(shell, "evpn")


def op_bgp_af_peer(shell, args, cmd):
    shell.node.bgp_activate(shell.ctx.get("bgp_af", "ipv4-unicast"), args["ip"], shell.ctx.get("bgp_vrf", ""))
    shell.node.save()
    return ""


def op_bgp_af_no_peer(shell, args, cmd):
    shell.node.bgp_deactivate(shell.ctx.get("bgp_af", "ipv4-unicast"), args["ip"], shell.ctx.get("bgp_vrf", ""))
    shell.node.save()
    return ""


def op_bgp_net1(shell, args, cmd):
    shell.node.bgp_network(args["prefix"], "", shell.ctx.get("bgp_af", "ipv4-unicast"), shell.ctx.get("bgp_vrf", ""))
    shell.node.save()
    return ""


def op_bgp_net2(shell, args, cmd):
    shell.node.bgp_network(args["dest"], args["mask"], shell.ctx.get("bgp_af", "ipv4-unicast"), shell.ctx.get("bgp_vrf", ""))
    shell.node.save()
    return ""


def op_bgp_redist(shell, args, cmd):
    shell.node.bgp_redistribute(args["proto"], shell.ctx.get("bgp_af", "ipv4-unicast"), shell.ctx.get("bgp_vrf", ""))
    shell.node.save()
    return ""


def op_bgp_adv_evpn(shell, args, cmd):
    shell.node.bgp_advertise_evpn()
    shell.node.save()
    return ""


def op_bgp_loc(shell, args, cmd):
    shell.node.bgp_srv6_locator(args["name"], shell.ctx.get("bgp_vrf", ""))
    shell.node.save()
    return ""


def op_isis(shell, args, cmd):
    shell.ctx["isis"] = args["pid"]
    return ""


def op_isis_net(shell, args, cmd):
    shell.ctx["net"] = args["net"]
    return ""


def op_isis_level(shell, args, cmd):
    shell.node.set_isis(shell.ctx["isis"], shell.ctx.get("net", "49.0001.0000.0000.0001.00"), args["level"])
    shell.node.save()
    return ""


def op_isis_style(shell, args, cmd):
    shell.node.isis_cost_style(args["style"])
    shell.node.save()
    return ""


def op_isis_name(shell, args, cmd):
    shell.node.isis_hostname(args["name"])
    shell.node.save()
    return ""


def op_isis_v6(shell, args, cmd):
    shell.node.isis_ipv6_topology()
    shell.node.save()
    return ""


def op_isis_import(shell, args, cmd):
    shell.node.isis_redistribute(args["proto"])
    shell.node.save()
    return ""


def op_rip(shell, args, cmd):
    shell.node.set_rip(args.get("pid") or "1", "10.0.0.0/8")
    shell.node.save()
    return ""


def op_vlan(shell, args, cmd):
    shell.node.set_vlan(args["id"])
    shell.ctx["vlan"] = args["id"]
    shell.node.save()
    return ""


def op_vlan_desc(shell, args, cmd):
    shell.node.set_vlan(shell.ctx["vlan"], args["rest"].strip('"'))
    shell.node.save()
    return ""


def op_vpn(shell, args, cmd):
    shell.ctx["vrf"] = args["name"]
    return ""


def op_vpn_rd(shell, args, cmd):
    shell.node.set_vrf(shell.ctx["vrf"], args["rd"])
    shell.node.save()
    return ""


def op_vpn_af4(shell, args, cmd):
    shell.ctx["vpn_af"] = "ipv4"
    return ""


def op_vpn_af6(shell, args, cmd):
    shell.ctx["vpn_af"] = "ipv6"
    return ""


def op_vpn_rt(shell, args, cmd):
    shell.node.vpn_target(shell.ctx["vrf"], args["rt"], args["dir"])
    shell.node.save()
    return ""


def op_acl(shell, args, cmd):
    shell.ctx["acl"] = args["id"]
    return ""


def op_acl_rule(shell, args, cmd):
    parts = ["rule", args["id"], args["action"], *args.get("rest", "").split()]
    return shell._acl_rule(parts)


def op_evpn(shell, args, cmd):
    spec = shell.node.ensure_if(args["ifname"])
    shell.node.add_l2_evpn(int(args["vni"]), args["rd"], args["rt"], args["mac"], spec)
    shell.node.save()
    return ""


def op_srv6(shell, args, cmd):
    return ""


def op_locator(shell, args, cmd):
    shell.ctx["locator"] = args["name"]
    return ""


def op_policy(shell, args, cmd):
    shell.node.add_srv6_policy(args["name"], args["endpoint"], int(args["color"]), args["bsid"], args["nxt"])
    shell.node.save()
    return ""


def op_steer(shell, args, cmd):
    shell.node.steer_srv6(args["prefix"], args["name"])
    shell.node.save()
    return ""


def op_loc_prefix(shell, args, cmd):
    shell.node.set_locator(shell.ctx["locator"], args["prefix"], 64)
    shell.node.save()
    return ""


def op_loc_prefix2(shell, args, cmd):
    shell.node.set_locator(shell.ctx["locator"], args["prefix"], int(args["plen"]))
    shell.node.save()
    return ""


def op_opcode(shell, args, cmd):
    shell.node.add_opcode(args["opcode"], args["behavior"], "")
    shell.node.save()
    return ""


def op_opcode_vpn(shell, args, cmd):
    shell.node.add_opcode(args["opcode"], args["behavior"], args["vpn"])
    shell.node.save()
    return ""


def op_bfd(shell, args, cmd):
    return ""


def op_bfd_sess(shell, args, cmd):
    shell.ctx["bfd"] = args["name"]
    shell.ctx["bfd_peer"] = args["ip"]
    shell.ctx["bfd_if"] = args["ifname"]
    shell.ctx["bfd_tx"] = 100
    shell.ctx["bfd_rx"] = 100
    shell.ctx["bfd_mult"] = 3
    return ""


def _bfd_apply(shell):
    spec = shell.node.ensure_if(shell.ctx["bfd_if"])
    shell.node.add_bfd(
        shell.ctx["bfd"], shell.ctx["bfd_peer"], spec,
        shell.ctx["bfd_tx"], shell.ctx["bfd_rx"], shell.ctx["bfd_mult"],
    )
    shell.node.save()
    return ""


def op_bfd_tx(shell, args, cmd):
    shell.ctx["bfd_tx"] = int(args["tx"])
    return _bfd_apply(shell)


def op_bfd_rx(shell, args, cmd):
    shell.ctx["bfd_rx"] = int(args["rx"])
    return _bfd_apply(shell)


def op_bfd_mult(shell, args, cmd):
    shell.ctx["bfd_mult"] = int(args["mult"])
    return _bfd_apply(shell)


def op_bfd_undo(shell, args, cmd):
    shell.node.undo_bfd(args["name"])
    shell.node.save()
    return ""


def _spec(shell):
    return shell.ctx["spec"]


def op_if_desc(shell, args, cmd):
    shell.node.set_description(_spec(shell), args["rest"].strip('"'))
    shell.node.save()
    return ""


def op_if_ip(shell, args, cmd):
    shell.node.set_ipv4(_spec(shell), args["addr"], args["mask"])
    shell.node.save()
    return ""


def op_if_dhcp(shell, args, cmd):
    shell.node.ifs[_spec(shell)["huawei"]]["dhcp"] = "client"
    shell.node.save()
    return ""


def op_if_ip6(shell, args, cmd):
    token = args["addr"]
    if "/" not in token:
        return "Error: 命令不完整。输入 ? 查看下一级关键字"
    addr, plen = token.split("/")
    shell.node.set_ipv6(_spec(shell), addr, int(plen))
    shell.node.save()
    return ""


def op_if_ip6b(shell, args, cmd):
    shell.node.set_ipv6(_spec(shell), args["addr"], int(args["plen"]))
    shell.node.save()
    return ""


def op_if_down(shell, args, cmd):
    shell.node.set_admin(_spec(shell), False)
    shell.node.save()
    return ""


def op_if_up(shell, args, cmd):
    shell.node.set_admin(_spec(shell), True)
    shell.node.save()
    return ""


def op_if_mtu(shell, args, cmd):
    shell.node.set_mtu(_spec(shell), int(args["mtu"]))
    shell.node.save()
    return ""


def op_if_speed(shell, args, cmd):
    shell.node.set_speed_duplex(_spec(shell), args["speed"], None)
    shell.node.save()
    return ""


def op_if_duplex(shell, args, cmd):
    shell.node.set_speed_duplex(_spec(shell), None, args["duplex"])
    shell.node.save()
    return ""


def op_if_dot1q(shell, args, cmd):
    shell.node.set_dot1q(_spec(shell), int(args["vid"]))
    shell.node.save()
    return ""


def op_if_car(shell, args, cmd):
    cir = int(args["cir"])
    shell.node.qos_car(_spec(shell), cir, cir)
    shell.node.save()
    return ""


def op_if_car2(shell, args, cmd):
    shell.node.qos_car(_spec(shell), int(args["cir"]), int(args["pir"]))
    shell.node.save()
    return ""


def op_if_bw(shell, args, cmd):
    kbps = int(args["kbps"])
    shell.node.qos_car(_spec(shell), kbps, kbps)
    shell.node.ifs[_spec(shell)["huawei"]]["bandwidth"] = kbps
    shell.node.save()
    return ""


def op_if_isis(shell, args, cmd):
    shell.node.isis_enable_if(_spec(shell), args["pid"])
    shell.node.save()
    return ""


def op_if_isis6(shell, args, cmd):
    shell.node.isis_ipv6_if(_spec(shell), args["pid"])
    shell.node.save()
    return ""


def op_if_isis_circ(shell, args, cmd):
    shell.node.isis_circuit(_spec(shell), args["level"])
    shell.node.save()
    return ""


def op_if_isis_cost(shell, args, cmd):
    shell.node.isis_metric(_spec(shell), int(args["cost"]))
    shell.node.save()
    return ""


def op_if_ospf(shell, args, cmd):
    shell.node.ospf_enable_if(_spec(shell), args["area"])
    shell.node.save()
    return ""


def op_if_vpn(shell, args, cmd):
    shell.node.bind_vpn(_spec(shell), args["vpn"])
    shell.node.save()
    return ""


def op_if_ipsec(shell, args, cmd):
    shell.node.ifs[_spec(shell)["huawei"]]["ipsec_policy"] = args["name"]
    shell.node.save()
    return ""


def op_if_dhcp_srv(shell, args, cmd):
    shell.node.ifs[_spec(shell)["huawei"]]["dhcp"] = "server"
    shell.node.save()
    return ""


def op_if_vrrp(shell, args, cmd):
    shell.node.set_vrrp(_spec(shell), args["vrid"], args["vip"])
    shell.node.save()
    return ""


def op_apn(shell, args, cmd):
    return _apn(shell, args["name"], 1)


def op_apn_id(shell, args, cmd):
    return _apn(shell, args["name"], int(args["id"]))


def _apn(shell, name: str, apn_id: int):
    from .engine import ApnInstance

    shell.ctx["apn"] = name
    shell.ctx["apn_id"] = apn_id
    shell.node.engine.add_apn(ApnInstance(name, apn_id))
    shell.node.save()
    return ""


def op_apn_match(shell, args, cmd):
    parts = args.get("rest", "").split()
    inst = shell.node.engine.apn[shell.ctx["apn"]]
    if "destination" in parts:
        inst.dst = parts[parts.index("destination") + 1]
    if "source" in parts:
        inst.src = parts[parts.index("source") + 1]
    if "protocol" in parts:
        inst.proto = parts[parts.index("protocol") + 1]
    if "dest-port" in parts:
        inst.dport = int(parts[parts.index("dest-port") + 1])
    shell.node.save()
    return ""


def op_ifit(shell, args, cmd):
    shell.ctx["ifit"] = args["name"]
    return ""


def op_ifit_period(shell, args, cmd):
    shell.ctx["ifit_period"] = int(args["ms"])
    return ""


def op_ifit_flow(shell, args, cmd):
    from .engine import IfitInstance

    parts = args.get("rest", "").split()

    def grab(flag, default=""):
        return parts[parts.index(flag) + 1] if flag in parts else default

    inst = IfitInstance(
        name=shell.ctx["ifit"],
        vpn=grab("vpn", "vpn1"),
        interface=grab("interface", "GE0/0/0"),
        src=grab("source"),
        dst=grab("destination"),
        proto=int(grab("protocol", "17")),
        sport=int(grab("source-port", "0")),
        dport=int(grab("dest-port", "0")),
        period=int(shell.ctx.get("ifit_period", 10)),
        e2e=True,
        hop=True,
    )
    shell.node.engine.add_ifit(inst)
    shell.node.save()
    return ""


def op_telemetry(shell, args, cmd):
    shell.node.telemetry_interval(int(args["ms"]))
    shell.node.save()
    return ""


def op_snmp(shell, args, cmd):
    shell.node.snmp_community = args["rest"].split()[-1]
    shell.node.save()
    return ""


def op_syslog(shell, args, cmd):
    shell.node.syslog.append(args["host"])
    shell.node.note(f"syslog host {args['host']}")
    shell.node.save()
    return ""


def op_ntp(shell, args, cmd):
    shell.node.ntp_server = args["host"]
    shell.node.save()
    return ""


def op_netconf(shell, args, cmd):
    shell.node.netconf = True
    shell.node.save()
    return ""


def op_dns_on(shell, args, cmd):
    shell.node.dns["enabled"] = True
    shell.node.save()
    return ""


def op_dns_srv(shell, args, cmd):
    shell.node.dns["servers"].append(args["ip"])
    shell.node.save()
    return ""


def op_dhcp_on(shell, args, cmd):
    shell.node.dhcp["enabled"] = True
    shell.node.save()
    return ""


def op_pool(shell, args, cmd):
    shell.ctx["pool"] = args["name"]
    shell.node.dhcp["pools"].setdefault(args["name"], {})
    shell.node.save()
    return ""


def op_pool_net(shell, args, cmd):
    pool = shell.node.dhcp["pools"][shell.ctx["pool"]]
    pool["network"] = args["net"]
    pool["mask"] = args["mask"]
    shell.node.save()
    return ""


def op_pool_gw(shell, args, cmd):
    shell.node.dhcp["pools"][shell.ctx["pool"]]["gateway"] = args["ip"]
    shell.node.save()
    return ""


def op_ipsec_prop(shell, args, cmd):
    shell.ctx["proposal"] = args["name"]
    shell.ctx["prop"] = {"encryption": "aes-gcm-128", "mode": "tunnel"}
    return ""


def _prop(shell):
    return shell.ctx.setdefault("prop", {"encryption": "aes-gcm-128", "mode": "tunnel"})


def _save_prop(shell):
    shell.node.ipsec_proposal(shell.ctx["proposal"], **_prop(shell))
    shell.node.save()
    return ""


def op_ipsec_mode(shell, args, cmd):
    _prop(shell)["mode"] = args["mode"]
    return _save_prop(shell)


def op_ipsec_alg(shell, args, cmd):
    _prop(shell)["encryption"] = args["alg"]
    return _save_prop(shell)


def op_ipsec_xfrm(shell, args, cmd):
    _prop(shell)["transform"] = args["name"]
    return _save_prop(shell)


def op_ipsec_local(shell, args, cmd):
    _prop(shell)["local"] = args["ip"]
    return _save_prop(shell)


def op_ipsec_remote(shell, args, cmd):
    _prop(shell)["remote"] = args["ip"]
    return _save_prop(shell)


def op_ike(shell, args, cmd):
    shell.ctx["ike"] = args["name"]
    return ""


def op_ike_note(shell, args, cmd):
    shell.node.note("ike " + canonical(cmd, args))
    shell.node.save()
    return ""


def op_ipsec_pol(shell, args, cmd):
    shell.ctx["ipsec_policy"] = args["name"]
    shell.node.add_ipsec_policy(args["name"], shell.ctx.get("proposal", "1"))
    shell.node.save()
    return ""


def op_ipsec_pol_prop(shell, args, cmd):
    shell.node.add_ipsec_policy(shell.ctx["ipsec_policy"], args["name"])
    shell.node.save()
    return ""


def op_nat66(shell, args, cmd):
    shell.node.add_nat66(args["local"], args["external"])
    shell.node.save()
    return ""


def op_nat64_prefix(shell, args, cmd):
    shell.ctx["nat64_prefix"] = args["prefix"]
    shell.ctx["nat64_plen"] = 96
    return ""


def op_nat64_prefix2(shell, args, cmd):
    shell.ctx["nat64_prefix"] = args["prefix"]
    shell.ctx["nat64_plen"] = int(args["plen"])
    return ""


def op_nat64_pool(shell, args, cmd):
    shell.node.add_nat64(
        shell.ctx.get("nat64_prefix", "64:ff9b::"),
        int(shell.ctx.get("nat64_plen", 96)),
        args["start"],
        args["end"],
    )
    shell.node.save()
    return ""


def op_zone(shell, args, cmd):
    shell.ctx["zone"] = args["name"]
    shell.node.engine.zones.setdefault(args["name"], [])
    shell.node.save()
    return ""


def op_zone_if(shell, args, cmd):
    shell.node.engine.zones.setdefault(shell.ctx["zone"], []).append(args["ifname"])
    shell.node.save()
    return ""


def op_trange(shell, args, cmd):
    shell.node.engine.time_ranges[args["name"]] = {"from": args["start"], "to": args["end"]}
    shell.node.save()
    return ""


def op_secpol(shell, args, cmd):
    return ""


def op_secrule(shell, args, cmd):
    shell.ctx["rule"] = args["name"]
    shell.ctx["secrule"] = {"name": args["name"]}
    return ""


def _touch_sec(shell):
    from .engine import SecurityPolicy

    rule = shell.ctx.setdefault("secrule", {"name": shell.ctx.get("rule", "rule")})
    shell.node.engine.policies = [
        p for p in shell.node.engine.policies if getattr(p, "name", None) != rule["name"]
    ]
    shell.node.engine.policies.append(SecurityPolicy(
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
    shell.node.save()
    return ""


def _sec(shell, key, value):
    rule = shell.ctx.setdefault("secrule", {"name": shell.ctx.get("rule", "rule")})
    rule[key] = value
    return _touch_sec(shell)


def op_sec_srcz(shell, args, cmd):
    return _sec(shell, "src_zone", args["name"])


def op_sec_dstz(shell, args, cmd):
    return _sec(shell, "dst_zone", args["name"])


def op_sec_src(shell, args, cmd):
    return _sec(shell, "src_addr", args["prefix"])


def op_sec_dst(shell, args, cmd):
    return _sec(shell, "dst_addr", args["prefix"])


def op_sec_src6(shell, args, cmd):
    return _sec(shell, "src6", args["prefix"])


def op_sec_dst6(shell, args, cmd):
    return _sec(shell, "dst6", args["prefix"])


def op_sec_svc(shell, args, cmd):
    return _sec(shell, "service", args["name"])


def op_sec_app(shell, args, cmd):
    return _sec(shell, "application", args["name"])


def op_sec_time(shell, args, cmd):
    return _sec(shell, "time_range", args["name"])


def op_sec_mac(shell, args, cmd):
    return _sec(shell, "mac", args["mac"])


def op_sec_action(shell, args, cmd):
    return _sec(shell, "action", args["action"])


def op_ztna(shell, args, cmd):
    shell.ctx["ztna"] = args["name"]
    shell.ctx["ztna_body"] = {"name": args["name"], "users": [], "min_score": 0, "action": "permit", "dest": "any"}
    return ""


def _ztna_save(shell):
    shell.node.add_ztna(shell.ctx["ztna_body"])
    shell.node.save()
    return ""


def op_ztna_user(shell, args, cmd):
    shell.ctx["ztna_body"]["users"].append(args["user"])
    return _ztna_save(shell)


def op_ztna_score(shell, args, cmd):
    shell.ctx["ztna_body"]["min_score"] = int(args["score"])
    return _ztna_save(shell)


def op_ztna_action(shell, args, cmd):
    shell.ctx["ztna_body"]["action"] = args["action"]
    return _ztna_save(shell)


def op_ips(shell, args, cmd):
    n = shell.node.enable_ips()
    shell.node.save()
    return f"Info: IPS 引擎已加载示例签名 {n} 条（目标库 {shell.node.engine.capability()['ips_target']}，feed 未挂载）"


def op_alg(shell, args, cmd):
    shell.node.note("alg enabled")
    shell.node.save()
    return ""


def op_tilfa(shell, args, cmd):
    shell.node.enable_tilfa()
    return ""


def op_vpnfrr(shell, args, cmd):
    shell.node.enable_vpn_frr()
    return ""


def op_rpol(shell, args, cmd):
    shell.node.ensure_route_map(args["name"], args["action"], int(args["seq"]))
    shell.ctx["rpol"] = args["name"]
    shell.node.save()
    return ""


def op_rpol_plist(shell, args, cmd):
    shell.node.route_map_line(shell.ctx["rpol"], f"match ip address prefix-list {args['name']}")
    shell.node.save()
    return ""


def op_rpol_nh(shell, args, cmd):
    shell.node.route_map_line(shell.ctx["rpol"], f"match ip next-hop address {args['ip']}")
    shell.node.save()
    return ""


def op_rpol_lp(shell, args, cmd):
    shell.node.route_map_line(shell.ctx["rpol"], f"set local-preference {args['pref']}")
    shell.node.save()
    return ""


def op_rpol_setnh(shell, args, cmd):
    shell.node.route_map_line(shell.ctx["rpol"], f"set ip next-hop {args['ip']}")
    shell.node.save()
    return ""


def op_plist(shell, args, cmd):
    shell.node.add_prefix_list(args["name"], args["seq"], args["action"], args["prefix"], args["mask"])
    shell.node.save()
    return ""


def op_plist_range(shell, args, cmd):
    shell.node.add_prefix_list(
        args["name"], args["seq"], args["action"], args["prefix"], args["mask"], args["ge"], args["le"],
    )
    shell.node.save()
    return ""


def op_plist6(shell, args, cmd):
    shell.node.add_prefix_list(args["name"], args["seq"], args["action"], args["prefix"], args["mask"], family="ipv6")
    shell.node.save()
    return ""


def op_diagnose(shell, args, cmd):
    return shell._diagnose(canonical(cmd, args))


def op_disp_version(shell, args, cmd):
    n = shell.node
    b = n.backend
    frr = b.vtysh("show version")
    vpp = b.vpp("show version")
    import ge_ne
    return "\n".join([
        "WhiteBox CPE, VRP-style CLI compatibility layer",
        f"Software Version : {ge_ne.__version__}",
        f"Profile          : {n.profile.name} ({'安全版' if n.profile.is_security else '路由版'})",
        "Control plane    : FRR",
        "Data plane       : VPP",
        "---- FRR ----",
        frr or "(dry)",
        "---- VPP ----",
        vpp or "(dry)",
    ])


def op_disp_current(shell, args, cmd):
    return shell.node.running_config()


def op_disp_saved(shell, args, cmd):
    path = shell.node.root / "startup-config.json"
    if not path.exists():
        return "Info: 没有启动配置。在用户视图执行 save"
    data = json.loads(path.read_text(encoding="utf-8"))
    return "\n".join(data.get("applied_cli") or []) + "\n"


def op_disp_device(shell, args, cmd):
    return shell.node.device_text()


def op_disp_clock(shell, args, cmd):
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def op_disp_ip_route(shell, args, cmd):
    return _frr(shell, "show ip route") or shell.node.running_config()


def op_disp_ip_route_vpn(shell, args, cmd):
    return _frr(shell, f"show ip route vrf {args['vpn']}")


def op_disp_ip6_route(shell, args, cmd):
    return _frr(shell, "show ipv6 route")


def op_disp_ip6_route_vpn(shell, args, cmd):
    return _frr(shell, f"show ipv6 route vrf {args['vpn']}")


def op_disp_fib(shell, args, cmd):
    return shell.node.backend.vpp("show ip fib")


def op_disp_if_brief(shell, args, cmd):
    n = shell.node
    rows = ["Interface                         IP Address/Mask    Physical   Protocol   Media"]
    for st in n.ifs.values():
        rows.append(
            f"{st['huawei']:<33} {(st.get('ipv4') or 'unassigned'):<18} "
            f"{'up' if st.get('admin_up') else 'down':<10} up         {st.get('media')}"
        )
    return "\n".join(rows)


def op_disp_if(shell, args, cmd):
    n = shell.node
    return n.backend.vpp("show interface") or "\n".join(st["huawei"] for st in n.ifs.values())


def op_disp_vpn(shell, args, cmd):
    n = shell.node
    text = [f"{name} RD {body.get('rd', '')}" for name, body in n.vrfs.items()]
    text.append(n.backend.vtysh("show vrf"))
    return "\n".join(text)


def op_disp_vpn_name(shell, args, cmd):
    n = shell.node
    body = n.vrfs.get(args["name"], {})
    text = [f"{args['name']} RD {body.get('rd', '')}"]
    for item in body.get("targets") or []:
        text.append(f" vpn-target {item['rt']} {item['direction']}")
    text.append(n.backend.vtysh(f"show vrf {args['name']}"))
    return "\n".join(text)


def op_disp_ospf(shell, args, cmd):
    return _frr(shell, "show ip ospf neighbor") + "\n" + _frr(shell, "show ip ospf")


def op_disp_ospf_peer(shell, args, cmd):
    return _frr(shell, "show ip ospf neighbor")


def op_disp_ospf_route(shell, args, cmd):
    return _frr(shell, "show ip ospf route")


def op_disp_ospf_brief(shell, args, cmd):
    return _frr(shell, "show ip ospf")


def op_disp_ospf_lsdb(shell, args, cmd):
    return _frr(shell, "show ip ospf database")


def op_disp_ospf_if(shell, args, cmd):
    return _frr(shell, "show ip ospf interface")


def op_disp_bgp_sum(shell, args, cmd):
    return _frr(shell, "show bgp summary")


def op_disp_bgp_peer(shell, args, cmd):
    return _frr(shell, "show bgp summary")


def op_disp_bgp_peer_verbose(shell, args, cmd):
    return _frr(shell, "show bgp neighbors")


def op_disp_bgp_peer_ip(shell, args, cmd):
    return _frr(shell, f"show bgp neighbors {args['ip']}")


def op_disp_bgp_rib(shell, args, cmd):
    return _frr(shell, "show bgp ipv4 unicast")


def op_disp_bgp_vpn_all(shell, args, cmd):
    return _frr(shell, "show bgp ipv4 vpn")


def op_disp_bgp_vpn_peer(shell, args, cmd):
    return _frr(shell, "show bgp ipv4 vpn summary")


def op_disp_bgp_vpn_vrf(shell, args, cmd):
    return _frr(shell, f"show bgp vrf {args['vpn']} ipv4")


def op_disp_bgp_evpn(shell, args, cmd):
    return _frr(shell, "show bgp l2vpn evpn summary") + "\n" + _frr(shell, "show bgp l2vpn evpn route")


def op_disp_bgp_evpn_peer(shell, args, cmd):
    return _frr(shell, "show bgp l2vpn evpn summary")


def op_disp_bgp_evpn_rib(shell, args, cmd):
    return _frr(shell, "show bgp l2vpn evpn route")


def op_disp_bgp_ipv6(shell, args, cmd):
    return _frr(shell, "show bgp ipv6 unicast")


def op_disp_isis(shell, args, cmd):
    return _frr(shell, "show isis neighbor") + "\n" + _frr(shell, "show isis summary")


def op_disp_isis_peer(shell, args, cmd):
    return _frr(shell, "show isis neighbor")


def op_disp_isis_if(shell, args, cmd):
    return _frr(shell, "show isis interface")


def op_disp_isis_route(shell, args, cmd):
    return _frr(shell, "show isis route")


def op_disp_isis_lsdb(shell, args, cmd):
    return _frr(shell, "show isis database")


def op_disp_bfd(shell, args, cmd):
    return _frr(shell, "show bfd peers") + "\n" + shell.node.backend.vpp("show bfd sessions")


def op_disp_bfd_name(shell, args, cmd):
    found = next((item for item in shell.node.bfd if item["name"] == args["name"]), None)
    extra = _frr(shell, f"show bfd peer {found['peer']}") if found else ""
    return f"session {args['name']}\n" + _frr(shell, "show bfd peers") + ("\n" + extra if extra else "")


def op_disp_acl(shell, args, cmd):
    n = shell.node
    lines = []
    for acl, rules in n.engine.acls.items():
        lines.append(f"ACL {acl}")
        for r in rules:
            lines.append(f" rule {r.rule_id} {r.action} {r.proto} src {r.src} dst {r.dst} dport {r.dport}")
    lines.append("---- VPP ----")
    lines.append(n.backend.vpp("show acl-plugin acl"))
    return "\n".join(lines)


def op_disp_srv6(shell, args, cmd):
    n = shell.node
    n.reconcile_srv6_from_vpp()
    lines = [f"Locator {n.srv6.get('locator')} {n.srv6.get('prefix')}"]
    for op in n.srv6.get("opcodes") or []:
        lines.append(f" {op['sid']} {op['behavior']} vpn {op.get('vpn', '')}")
    for pol in n.srv6.get("policies") or []:
        lines.append(
            f" policy {pol['name']} endpoint {pol['endpoint']} color {pol['color']} "
            f"bsid {pol['bsid']} next {pol['next']} steer {pol.get('steer', '')}"
        )
    lines.append("---- VPP ----")
    lines.append(n.backend.vpp("show sr localsids"))
    lines.append(n.backend.vpp("show sr policies"))
    return "\n".join(lines)


def op_disp_srv6_loc(shell, args, cmd):
    return _frr(shell, "show segment-routing srv6 locator") + "\n" + _frr(shell, "show running-config segment-routing")


def op_disp_srv6_loc_name(shell, args, cmd):
    name = args["name"]
    return _frr(shell, f"show segment-routing srv6 locator {name}") + "\n" + _frr(shell, "show running-config segment-routing")


def op_disp_rpol(shell, args, cmd):
    return _frr(shell, "show route-map")


def op_disp_rpol_name(shell, args, cmd):
    return _frr(shell, f"show route-map {args['name']}")


def op_disp_plist(shell, args, cmd):
    return _frr(shell, "show ip prefix-list")


def op_disp_plist_name(shell, args, cmd):
    return _frr(shell, f"show ip prefix-list {args['name']}")


def op_disp_plist6(shell, args, cmd):
    return _frr(shell, "show ipv6 prefix-list")


def op_disp_vlan(shell, args, cmd):
    rows = []
    for v in shell.node.vlans.values():
        rows.append(f"VLAN {v['id']} {v.get('description', '')} if {v.get('interface', '')} bridge {v.get('bridge', '')}")
    return "\n".join(rows) or "No VLAN"


def op_disp_evpn(shell, args, cmd):
    n = shell.node
    rows = ["L2 EVPN"]
    for item in n.l2evpn:
        rows.append(f" vni {item['vni']} rd {item['rd']} rt {item['rt']} mac {item['mac']} {item['interface']}")
    rows.append(n.backend.vtysh("show bgp l2vpn evpn route type macip"))
    rows.append(n.backend.vpp("show bridge-domain"))
    rows.append(n.backend.vpp("show l2fib verbose"))
    return "\n".join(rows)


def op_disp_qos(shell, args, cmd):
    n = shell.node
    lines = [f"{k}: CIR {v['cir']} kbps PIR {v['pir']} kbps" for k, v in n.engine.qos.items()]
    lines.append(n.backend.vpp("show policer"))
    return "\n".join(lines)


def op_disp_apn(shell, args, cmd):
    from .profile import APN_CAPACITY
    n = shell.node
    lines = [f"capacity {APN_CAPACITY} used {len(n.engine.apn)}"]
    for inst in n.engine.apn.values():
        lines.append(f" {inst.name} id {inst.apn_id} dst {inst.dst} packets {inst.packets}")
    return "\n".join(lines)


def op_disp_ifit(shell, args, cmd):
    n = shell.node
    lines = []
    for inst in n.engine.ifit.values():
        lines.append(
            f"{inst.name} period {inst.period}s vpn {inst.vpn} if {inst.interface} "
            f"tx {inst.tx} rx {inst.rx} loss {n.engine.ifit_loss(inst.name)} e2e={inst.e2e} hop={inst.hop}"
        )
    return "\n".join(lines) or "No IFIT instance"


def op_disp_ipsec(shell, args, cmd):
    from .profile import IPSEC_POLICY_CAPACITY
    n = shell.node
    lines = [f"capacity policy {IPSEC_POLICY_CAPACITY} active {len(n.engine.sas)}"]
    for sa in n.engine.sas:
        lines.append(f" SA {sa.get('name')} alg {sa.get('alg')} mode {sa.get('mode')} plane {sa.get('dataplane')}")
    lines.append("---- VPP ----")
    lines.append(n.backend.vpp("show ipsec sa"))
    return "\n".join(lines)


def op_disp_nat(shell, args, cmd):
    n = shell.node
    lines = [f"NAT66 {item}" for item in n.engine.nat66]
    lines.append(n.backend.vpp("show nat66 static mappings"))
    return "\n".join(lines)


def op_disp_nat64(shell, args, cmd):
    n = shell.node
    return f"prefix {n.engine.nat64_prefix} pool {n.engine.nat64_pool}\n" + n.backend.vpp("show nat64 prefix")


def op_disp_ztna(shell, args, cmd):
    n = shell.node
    return json.dumps({"policies": n.engine.ztna, "decisions": n.engine.ztna_decisions[-5:]}, ensure_ascii=False, indent=2)


def op_disp_ips(shell, args, cmd):
    return json.dumps(shell.node.engine.capability(), ensure_ascii=False, indent=2)


def op_disp_modules(shell, args, cmd):
    mods = sorted(shell.node.profile.enabled)
    return "Enabled modules:\n" + "\n".join(f"  {m}" for m in mods)


def op_disp_log(shell, args, cmd):
    path = shell.node.root / "audit.log"
    if not path.exists():
        return "Info: 审计日志为空"
    return "\n".join(path.read_text(encoding="utf-8").splitlines()[-40:])


def op_disp_alarm(shell, args, cmd):
    path = shell.node.root / "alarms.json"
    if not path.exists():
        return "Info: 当前无活动告警"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not data:
        return "Info: 当前无活动告警"
    return "\n".join(f"{k} [{v.get('severity')}] {v.get('ts')} {v.get('text')}" for k, v in data.items())


def op_disp_cpu(shell, args, cmd):
    return "CPU: virtualized, see host"


def op_disp_mem(shell, args, cmd):
    return _frr(shell, "show memory")


def op_disp_users(shell, args, cmd):
    return "User-intf  Delay  Type  User\n+ 0        00:00  CLI   console"


def op_disp_rip(shell, args, cmd):
    return _frr(shell, "show ip rip")


def op_disp_vrrp(shell, args, cmd):
    lines = [f"vrrp {item['vrid']} {item['vip']} {item['interface']}" for item in shell.node.vrrp]
    lines.append(_frr(shell, "show vrrp"))
    return "\n".join(lines)
