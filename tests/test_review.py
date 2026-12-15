"""CLI 走查报告（2026-12-15）逐项回归：参数语义、VPN 地址族、命名 ACL、配置原子性、生成命令归位、一致性巡检。

每个用例对应报告里的一个编号，断言的是“执行后模型 / 下发命令 / 显示配置”三方一致，不只是“不抛异常”。
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("NE_BOOTSTRAP", "empty")

from ge_ne.backend import CommandError, DryBackend  # noqa: E402
from ge_ne.cli import Shell  # noqa: E402
from ge_ne.node import Node  # noqa: E402
from ge_ne.profile import load_profile  # noqa: E402


def fresh(profile: str = "routing", backend=None):
    os.environ["NE_PROFILE"] = profile
    n = Node(load_profile(profile), backend or DryBackend(), tempfile.mkdtemp(prefix="wb-rv-"))
    return n, Shell(n)


def run(sh, *lines) -> list[str]:
    return [sh.execute(l) or "" for l in lines]


def frr_lines(n) -> list[str]:
    out = []
    for c in n.backend.calls:
        if c[0] == "frr":
            out += list(c[1]) if isinstance(c[1], (list, tuple)) else [c[1]]
    return out


VPN = ["system-view", "ip vpn-instance vpn1", "ipv4-family", "route-distinguisher 100:1",
       "vpn-target 100:1 both", "quit", "quit", "bgp 100"]


class BgpVpnAfTest(unittest.TestCase):
    def test_h3_vpn_peer_lands_in_vrf(self):
        n, sh = fresh()
        run(sh, *VPN, "peer 192.0.2.99 as-number 65099", "ipv4-family vpn-instance vpn1")
        self.assertEqual(sh.execute("peer 192.0.2.98 as-number 65098"), "")
        self.assertEqual(sh.view, "bgp-vpn-af", "VPN 地址族里的 peer as-number 不应退回 BGP 视图")
        self.assertEqual(sh.execute("peer 192.0.2.98 enable"), "")
        # 公网邻居在 VPN 地址族里不存在
        self.assertIn("不存在", sh.execute("peer 192.0.2.99 enable"))
        self.assertEqual([p["ip"] for p in n.bgp["peers"]], ["192.0.2.99"])
        self.assertEqual([p["ip"] for p in n.bgp["vpn"]["vpn1"]["peers"]], ["192.0.2.98"])
        calls = [list(c[1:]) if not isinstance(c[1], (list, tuple)) else list(c[1]) for c in n.backend.calls
                 if c[0] == "frr"]
        self.assertTrue(any(c[:2] == ["router bgp 100 vrf vpn1", "neighbor 192.0.2.98 remote-as 65098"]
                            for c in calls), calls)
        cfg = n.running_config()
        blk = cfg[cfg.index(" ipv4-family vpn-instance vpn1"):]
        self.assertIn("  peer 192.0.2.98 as-number 65098", blk)
        self.assertNotIn("ipv4-family unicast", cfg)

    def test_h4_undo_peer_enable_is_native_and_cleans(self):
        n, sh = fresh()
        run(sh, "system-view", "bgp 100", "peer 192.0.2.97 as-number 100", "ipv4-family unicast",
            "peer 192.0.2.97 enable")
        self.assertEqual(sh.execute("undo peer 192.0.2.97 enable"), "")
        self.assertFalse(n.gen_lines, "undo peer enable 不应走生成命令")
        self.assertIn("  undo peer 192.0.2.97 enable", n.running_config())
        run(sh, "quit", "undo peer 192.0.2.97")
        cfg = n.running_config()
        self.assertNotIn("192.0.2.97", cfg)
        self.assertNotIn("192.0.2.97", str(n.bgp.get("af_peers")) + str(n.bgp.get("af_peers_off")))

    def test_h5_vpn_network(self):
        n, sh = fresh()
        run(sh, *VPN, "ipv4-family vpn-instance vpn1")
        self.assertEqual(sh.execute("network 10.5.5.0 255.255.255.0"), "")
        self.assertIn("network 10.5.5.0/24", frr_lines(n))
        self.assertIn("  network 10.5.5.0 255.255.255.0", n.running_config())
        self.assertIn("主机位", sh.execute("network 10.5.5.1 24"))
        self.assertEqual(sh.execute("undo network 10.5.5.0 24"), "")
        self.assertNotIn("network 10.5.5.0", n.running_config())

    def test_h6_undo_vpn_instance_and_af(self):
        n, sh = fresh()
        run(sh, *VPN, "ipv4-family vpn-instance vpn1", "peer 10.1.1.2 as-number 65001", "quit", "quit")
        self.assertIn("BGP 下还有", sh.execute("undo ip vpn-instance vpn1"))
        run(sh, "bgp 100")
        self.assertEqual(sh.execute("undo ipv4-family vpn-instance vpn1"), "")
        self.assertIn("no router bgp 100 vrf vpn1", frr_lines(n))
        run(sh, "quit")
        self.assertEqual(sh.execute("undo ip vpn-instance vpn1"), "")
        self.assertNotIn("vpn1", n.vrfs)
        self.assertEqual(sh.execute("display bgp vpnv4 all peer").count("Error"), 0)

    def test_bgp_view_network_and_timers(self):
        n, sh = fresh()
        run(sh, "system-view", "bgp 100", "peer 192.0.2.1 as-number 100")
        self.assertEqual(sh.execute("network 10.1.2.0 24"), "")
        self.assertIn("  network 10.1.2.0 255.255.255.0", n.running_config())
        self.assertIn("Error", sh.execute("peer 192.0.2.1 timer keepalive 60 hold 100"))  # M5
        self.assertEqual(sh.execute("peer 192.0.2.1 timer keepalive 30 hold 90"), "")
        self.assertEqual(sh.execute("peer 192.0.2.1 timer keepalive 30 hold 0"), "")


class ParamTest(unittest.TestCase):
    def test_m1_m3_masks_and_host_addresses(self):
        n, sh = fresh()
        run(sh, "system-view", "interface GE0/0/0")
        self.assertIn("Wrong parameter", sh.execute("ip address 10.99.99.1 64"))
        self.assertIn("Wrong parameter", sh.execute("ip address 10.99.99.1 255.255.0.255"))
        self.assertIn("网段地址或广播地址", sh.execute("ip address 10.99.99.0 24"))
        self.assertIn("网段地址或广播地址", sh.execute("ip address 10.99.99.255 24"))
        self.assertEqual(sh.execute("ip address 10.1.1.0 31"), "")  # /31 点到点可以用网段号
        self.assertEqual(n.ifs["GE0/0/0"]["ipv4"], "10.1.1.0/31")

    def test_m2_ospf_wildcard_contiguous(self):
        n, sh = fresh()
        run(sh, "system-view", "ospf 1 router-id 1.1.1.1", "area 0")
        self.assertIn("Wrong parameter", sh.execute("network 10.99.99.0 0.0.255.0"))
        self.assertEqual(sh.execute("network 10.99.99.0 0.0.0.255"), "")

    def test_m4_m7_param_families(self):
        n, sh = fresh()
        run(sh, "system-view", "interface GE0/0/0")
        self.assertIn("Wrong parameter", sh.execute("undo ipv6 address 10.1.1.0/24"))
        run(sh, "quit", "ip vpn-instance v7")
        self.assertIn("Wrong parameter", sh.execute("route-distinguisher not-an-rd"))
        self.assertIn("Wrong parameter", sh.execute("vpn-target garbage both"))
        for rd in ("100:1", "1.1.1.1:5", "4200000000:7", "1.2:3"):
            self.assertEqual(sh.execute(f"route-distinguisher {rd}"), "", rd)
            sh.execute("undo route-distinguisher")
        self.assertIn("Wrong parameter", sh.execute("route-distinguisher 4200000000:70000"))  # 4 字节 AS 只配 2 字节编号


class AclNameTest(unittest.TestCase):
    def test_h2_named_acl_end_to_end(self):
        n, sh = fresh("security")
        run(sh, "system-view", "acl name web", "rule 5 permit tcp destination-port eq 80", "quit",
            "interface GE0/0/1", "traffic-filter inbound acl name web", "quit")
        self.assertIn("Advanced ACL web", sh.execute("display acl all"))
        cfg = n.running_config()
        self.assertIn("acl name web advance", cfg)
        self.assertIn(" traffic-filter inbound acl name web", cfg)
        self.assertIn("引用", sh.execute("undo acl name web"))
        # 配置回放一致
        n2, sh2 = fresh("security")
        sh2.run_lines(["system-view"] + [l.strip() for l in cfg.splitlines() if l.strip() and not l.startswith("#")])
        self.assertEqual(n2.running_config(), cfg)


class AtomicityTest(unittest.TestCase):
    def test_a1_new_address_rejected_keeps_old(self):
        class Rejecting(DryBackend):
            def frr_set(self, *lines):
                if any(l == "ip address 10.1.1.2/24" for l in lines):
                    raise CommandError("% rejected")
                return super().frr_set(*lines)

        n, sh = fresh(backend=Rejecting())
        n.backend.datapath = "cpbridge"
        run(sh, "system-view", "interface GE0/0/0", "ip address 10.1.1.1 24")
        self.assertIn("Error", sh.execute("ip address 10.1.1.2 24") or "Error")
        self.assertEqual(n.ifs["GE0/0/0"]["ipv4"], "10.1.1.1/24")
        self.assertNotIn("no ip address 10.1.1.1/24", frr_lines(n), "新地址失败时不能先删旧地址")


class GenLinesTest(unittest.TestCase):
    def test_a2_generated_commands_in_block_and_undo(self):
        n, sh = fresh()
        run(sh, "system-view", "bgp 100", "peer 1.1.1.1 as-number 100", "peer 1.1.1.1 weight 100",
            "peer 1.1.1.1 weight 200")
        cfg = n.running_config()
        self.assertIn(" peer 1.1.1.1 weight 200", cfg)
        self.assertNotIn("weight 100", cfg)
        self.assertNotIn("# 以下经华为形式", cfg)
        self.assertIn("peer 1.1.1.1 weight 200", sh.execute("display this"))
        sh.execute("undo peer 1.1.1.1 weight")
        self.assertNotIn("weight", n.running_config())
        self.assertFalse(n.gen_lines)

    def test_a2_entering_views_and_object_delete(self):
        n, sh = fresh()
        run(sh, "system-view", "key chain KC", "key 1", "key-string abc", "quit", "quit")
        cfg = n.running_config()
        self.assertIn("key chain KC\n key 1\n  key-string abc", cfg)
        sh.execute("undo key chain KC")
        self.assertFalse(n.gen_lines, "删掉 key chain 时它下面的命令一起删")
        run(sh, "bgp 100", "peer 1.1.1.1 as-number 100", "peer 1.1.1.1 weight 7", "undo peer 1.1.1.1")
        self.assertFalse(n.gen_lines, "邻居删了，它的生成属性也要删")


class ConsistencyTest(unittest.TestCase):
    def test_a4_bgp_peers_and_vpn_routes(self):
        from ge_ne import consistency as c

        frr = ("router bgp 100\n neighbor 1.1.1.1 remote-as 100\n neighbor 9.9.9.9 remote-as 200\n"
               " address-family ipv4 unicast\n  no neighbor 1.1.1.1 activate\n exit-address-family\nexit\n"
               "vrf vpn1\n ip route 10.9.0.0/16 10.1.1.2\nexit-vrf\n")
        exp = {"ifs": [], "protos": [], "bgp_asn": "100",
               "routes": [{"family": "ipv4", "cidr": "10.9.0.0/16", "nh": "10.1.1.2", "targets": ["10.1.1.2"],
                           "vrf": "vpn1"}],
               "peers": [{"vrf": "", "ip": "1.1.1.1", "asn": "100", "off": True}]}
        items = c.compare(exp, {"frr": c.parse_frr(frr), "vpp_addr": {}, "vpp_state": {}})
        bad = [i["item"] for i in items if i["result"] != c.OK]
        self.assertEqual(bad, ["BGP 邻居 9.9.9.9（控制面）"])


if __name__ == "__main__":
    unittest.main()
