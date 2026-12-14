"""IPv6：接口使能/ND/RA、OSPFv3、BGP4+ 地址族、IS-IS IPv6 撤销、配置回放。转发面和路由进程用 DryBackend 记录下发命令。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("NE_BOOTSTRAP", "empty")

from ge_ne.backend import DryBackend  # noqa: E402
from ge_ne.cli import Shell  # noqa: E402
from ge_ne.node import Node  # noqa: E402
from ge_ne.profile import load_profile  # noqa: E402


class _Base(unittest.TestCase):
    enable = ""

    def setUp(self):
        self._old = os.environ.get("NE_ENABLE")
        if self.enable:
            os.environ["NE_ENABLE"] = self.enable
        else:
            os.environ.pop("NE_ENABLE", None)
        self.root = tempfile.mkdtemp(prefix="wb-v6-")
        self.node = Node(load_profile("routing"), DryBackend(), self.root)
        self.sh = Shell(self.node)

    def tearDown(self):
        if self._old is None:
            os.environ.pop("NE_ENABLE", None)
        else:
            os.environ["NE_ENABLE"] = self._old

    def run_(self, *lines: str) -> str:
        out = []
        for ln in lines:
            r = self.sh.execute(ln)
            out.append(r or "")
        return "\n".join(out)

    def ok(self, *lines: str) -> str:
        out = self.run_(*lines)
        self.assertNotIn("Error", out, out)
        return out

    def vpp(self) -> list[str]:
        return [c[1] for c in self.node.backend.calls if c[0] == "vpp"]

    def frr(self) -> list[str]:
        return [ln for c in self.node.backend.calls if c[0] == "frr" for ln in c[1]]

    def cfg(self) -> str:
        return self.sh.execute("display current-configuration")


class NdRaTest(_Base):
    def test_ipv6_enable_idempotent_and_ra_halted_by_default(self):
        self.ok("system-view", "interface GE0/0/1", "ipv6 enable", "ipv6 enable",
                "ipv6 address 2001:db8:1::1 64", "quit")
        v = self.vpp()
        self.assertTrue(any(x.startswith("enable ip6 interface") for x in v))
        self.assertTrue(any(x.endswith("ra-suppress") and "no ra-suppress" not in x for x in v), v)
        c = self.cfg()
        self.assertIn(" ipv6 enable", c)
        self.assertIn(" ipv6 address 2001:db8:1::1 64", c.lower())
        self.assertNotIn("ipv6 nd ra halt", c.split("interface GE0/0/1")[1].split("#")[0].replace("undo ipv6 nd ra halt", ""))

    def test_ra_on_advertises_interface_prefix_and_options(self):
        self.ok("system-view", "interface GE0/0/1", "ipv6 enable", "ipv6 address 2001:db8:1::1 64",
                "undo ipv6 nd ra halt", "ipv6 nd ra max-interval 100", "ipv6 nd ra min-interval 30",
                "ipv6 nd autoconfig managed-address-flag", "ipv6 nd autoconfig other-flag",
                "ipv6 nd ra prefix 2001:db8:99:: 64 3600 1800 no-autoconfig", "quit")
        v = self.vpp()
        self.assertTrue(any("no ra-suppress" in x for x in v), v)
        self.assertTrue(any("ra-interval 100 30" in x for x in v), v)
        self.assertTrue(any(x.endswith(" ra-managed-config-flag") and " no " not in x for x in v), v)
        self.assertTrue(any("prefix 2001:db8:1::/64 2592000 604800" in x for x in v), v)
        self.assertTrue(any("prefix 2001:db8:99::/64 3600 1800 no-autoconfig" in x for x in v), v)
        c = self.cfg()
        for want in ("undo ipv6 nd ra halt", "ipv6 nd ra max-interval 100", "ipv6 nd ra min-interval 30",
                     "ipv6 nd autoconfig managed-address-flag", "ipv6 nd autoconfig other-flag",
                     "ipv6 nd ra prefix 2001:db8:99:: 64 3600 1800 no-autoconfig"):
            self.assertIn(want, c.lower() if want.islower() else c)
        # 撤销前缀后转发面也撤
        self.ok("interface GE0/0/1", "undo ipv6 nd ra prefix 2001:db8:99:: 64", "quit")
        self.assertTrue(any("no prefix 2001:db8:99::/64" in x for x in self.vpp()))
        self.assertNotIn("2001:db8:99::", self.cfg().lower())

    def test_ra_interval_bounds(self):
        out = self.run_("system-view", "interface GE0/0/1", "ipv6 enable", "ipv6 nd ra min-interval 500")
        self.assertIn("Error", out)  # 500 > 0.75 * 600

    def test_undo_ipv6_enable_needs_no_address(self):
        out = self.run_("system-view", "interface GE0/0/1", "ipv6 enable", "ipv6 address 2001:db8:1::1 64",
                        "undo ipv6 enable")
        self.assertIn("Error", out)
        self.ok("undo ipv6 address 2001:db8:1::1 64", "undo ipv6 enable")
        self.assertNotIn(" ipv6 enable", self.cfg().split("interface GE0/0/1")[1].split("#")[0])

    def test_replay_restores_nd(self):
        self.ok("system-view", "interface GE0/0/1", "ipv6 enable", "ipv6 address 2001:db8:1::1 64",
                "undo ipv6 nd ra halt", "ipv6 nd autoconfig other-flag", "quit", "quit", "save")
        self.run_("y")
        n2 = Node(load_profile("routing"), DryBackend(), self.root)
        import json
        saved = json.loads((Path(self.root) / "startup-config.json").read_text(encoding="utf-8"))
        sh2 = Shell(n2)
        sh2.run_lines(saved["applied_cli"], source="startup")
        v = [c[1] for c in n2.backend.calls if c[0] == "vpp"]
        self.assertTrue(any("no ra-suppress" in x for x in v), v)
        self.assertIn("ipv6 nd autoconfig other-flag", sh2.execute("display current-configuration"))

    def test_display_ipv6_interface_accepts_name(self):
        self.ok("system-view", "interface GE0/0/1", "ipv6 enable", "ipv6 address 2001:db8:1::1 64", "return")
        out = self.sh.execute("display ipv6 interface GE0/0/1")
        self.assertNotIn("Error", out)
        self.assertIn("2001:DB8:1::1", out.upper())


class Ospfv3Test(_Base):
    enable = "ospfv3,bgp4plus"

    def test_ospfv3_config_render_and_frr(self):
        self.ok("system-view", "ospfv3 1", "router-id 1.1.1.1", "import-route static", "area 0", "quit", "quit",
                "interface GE0/0/1", "ipv6 enable", "ipv6 address 2001:db8:1::1 64", "ospfv3 1 area 0",
                "ospfv3 cost 20", "ospfv3 network-type p2p", "quit")
        f = "\n".join(self.frr())
        self.assertIn("router ospf6", f)
        self.assertIn("ospf6 router-id 1.1.1.1", f)
        self.assertIn("ipv6 ospf6 area 0", f)
        c = self.cfg()
        self.assertIn("ospfv3 1", c)
        self.assertIn(" router-id 1.1.1.1", c)
        self.assertIn(" ospfv3 1 area 0.0.0.0", c)
        self.assertIn(" ospfv3 cost 20", c)
        self.assertIn(" ospfv3 network-type p2p", c)
        self.ok("interface GE0/0/1", "undo ospfv3 1 area", "quit", "undo ospfv3 1")
        c = self.cfg()
        self.assertNotIn("ospfv3 1", c)  # 进程和接口 area 都撤了；接口 cost / network-type 与华为一样保留
        self.assertIn("no router ospf6", "\n".join(self.frr()))

    def test_ospfv3_interface_needs_ipv6(self):
        out = self.run_("system-view", "ospfv3 1", "router-id 1.1.1.1", "quit", "interface GE0/0/2", "ospfv3 1 area 0")
        self.assertIn("Error", out)

    def test_ospfv3_off_by_default(self):
        os.environ.pop("NE_ENABLE", None)
        n = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp())
        sh = Shell(n)
        sh.execute("system-view")
        out = sh.execute("ospfv3 1")
        self.assertIn("Error", out)
        self.assertIn("NE_ENABLE=ospfv3", out)


class Bgp4PlusTest(_Base):
    enable = "ospfv3,bgp4plus"

    def test_ipv6_family_render(self):
        self.ok("system-view", "bgp 65001", "router-id 1.1.1.1", "peer 2001:db8:12::2 as-number 65002",
                "peer 2001:db8:12::2 ebgp-max-hop 3", "peer 2001:db8:12::2 password cipher Test@123",
                "ipv6-family unicast", "peer 2001:db8:12::2 enable", "network 2001:db8:61:: 64", "quit", "quit")
        c = self.cfg()
        blk = c.split("bgp 65001")[1]
        self.assertIn("peer 2001:db8:12::2 as-number 65002", blk)
        self.assertIn("peer 2001:db8:12::2 ebgp-max-hop 3", blk)
        self.assertRegex(blk, r"peer 2001:db8:12::2 password cipher \S+")
        self.assertNotIn("Test@123", blk)
        v6 = blk.split("ipv6-family unicast")[1]
        self.assertIn("network 2001:db8:61:: 64", v6)
        self.assertIn("peer 2001:db8:12::2 enable", v6)
        if "ipv4-family unicast" in blk:
            self.assertNotIn("2001:db8:61::", blk.split("ipv4-family unicast")[1].split("ipv6-family")[0])
        # 同一密码再显示一遍内容不变（确定性）
        self.assertEqual(c, self.cfg())

    def test_peer_attr_undo_and_multihop_nh_check(self):
        self.ok("system-view", "bgp 65001", "peer 2001:db8:ff::2 as-number 65002",
                "peer 2001:db8:ff::2 ebgp-max-hop 2", "peer 2001:db8:ff::2 description to-R62",
                "peer 2001:db8:ff::2 timer keepalive 10 hold 30")
        f = "\n".join(self.frr())
        self.assertIn("neighbor 2001:db8:ff::2 ebgp-multihop 2", f)
        self.assertIn("neighbor 2001:db8:ff::2 disable-connected-check", f)
        self.ok("undo peer 2001:db8:ff::2 ebgp-max-hop", "undo peer 2001:db8:ff::2 description",
                "undo peer 2001:db8:ff::2 timer keepalive")
        f = "\n".join(self.frr())
        self.assertIn("no neighbor 2001:db8:ff::2 ebgp-multihop", f)
        self.assertIn("no neighbor 2001:db8:ff::2 disable-connected-check", f)
        self.assertIn("no neighbor 2001:db8:ff::2 timers", f)
        blk = self.cfg().split("bgp 65001")[1]
        self.assertIn("peer 2001:db8:ff::2 as-number 65002", blk)
        for gone in ("ebgp-max-hop", "description", "timer keepalive"):
            self.assertNotIn(gone, blk)
        out = self.run_("undo peer 2001:db8:77::1 description")
        self.assertIn("Error", out)

    def test_af_enable_unknown_peer(self):
        out = self.run_("system-view", "bgp 65001", "ipv6-family unicast", "peer 2001:db8:77::1 enable")
        self.assertIn("Error", out)


class IsisV6UndoTest(_Base):
    def test_undo_isis_ipv6_and_isis_enable(self):
        self.ok("system-view", "isis 1", "network-entity 49.0001.0000.0000.0001.00", "ipv6 enable", "quit",
                "interface GE0/0/1", "ipv6 enable", "ipv6 address 2001:db8:1::1 64", "isis enable 1",
                "isis ipv6 enable 1", "quit")
        blk = self.cfg().split("interface GE0/0/1")[1].split("#")[0]
        self.assertIn("isis ipv6 enable", blk)
        self.ok("interface GE0/0/1", "undo isis ipv6 enable", "quit")
        self.assertIn("no ipv6 router isis", "\n".join(self.frr()))
        blk = self.cfg().split("interface GE0/0/1")[1].split("#")[0]
        self.assertNotIn("isis ipv6 enable", blk)
        self.ok("interface GE0/0/1", "undo isis enable", "quit")
        self.assertIn("no ip router isis", "\n".join(self.frr()))
        blk = self.cfg().split("interface GE0/0/1")[1].split("#")[0]
        self.assertNotIn("isis", blk)


class AclTrafficFilterTest(_Base):
    def test_acl_v4_v6_and_traffic_filter(self):
        self.ok("system-view", "acl number 3000", "rule 5 permit tcp source 10.1.0.0 0.0.0.255 destination-port eq 80",
                "rule deny ip", "quit",
                "acl ipv6 number 3000", "description v6-in", "rule 5 deny icmpv6 source 2001:db8:1::/64",
                "rule 10 permit tcp source 2001:db8:1:: 64 destination-port range 1000 2000", "quit",
                "interface GE0/0/1", "traffic-filter inbound acl 3000", "traffic-filter inbound acl ipv6 3000", "quit")
        c = self.cfg()
        self.assertIn("acl number 3000", c)
        self.assertIn(" rule 5 permit tcp source 10.1.0.0 0.0.0.255 destination-port eq 80", c)
        self.assertIn(" rule 10 deny ip", c)  # 自动编号按步长 5
        self.assertIn("acl ipv6 number 3000", c)
        self.assertIn(" rule 5 deny icmpv6 source 2001:db8:1::/64", c)
        self.assertIn(" traffic-filter inbound acl 3000", c)
        self.assertIn(" traffic-filter inbound acl ipv6 3000", c)
        v = self.vpp()
        acl_cmds = [x for x in v if x.startswith("set acl-plugin acl ")]
        self.assertTrue(acl_cmds)
        last = acl_cmds[-1]
        self.assertIn("permit src 10.1.0.0/24 dst 0.0.0.0/0 proto 6 sport 0-65535 dport 80-80", last)
        self.assertIn("deny src 0.0.0.0/0 dst 0.0.0.0/0", last)
        self.assertIn("deny src 2001:db8:1::/64 dst ::/0 proto 58", last)
        self.assertIn("permit src ::/0 dst ::/0", last)  # IPv6 未命中放行
        self.assertTrue(any(x.startswith("set acl-plugin interface host-ge001 input acl") for x in v), v)
        out = self.sh.execute("display acl ipv6 3000")
        self.assertIn("Advanced IPv6 ACL 3000", out)
        self.assertIn("GE0/0/1 inbound", out)
        out = self.sh.execute("display traffic-filter applied-record")
        self.assertIn("acl ipv6 3000", out)
        self.ok("interface GE0/0/1", "undo traffic-filter inbound acl ipv6 3000",
                "undo traffic-filter inbound", "quit")
        self.assertNotIn("traffic-filter", self.cfg())

    def test_acl_errors(self):
        out = self.run_("system-view", "acl 2000", "rule permit tcp destination-port eq 80")
        self.assertIn("基本 ACL", out)
        out = self.run_("rule permit source 2001:db8::1")
        self.assertIn("IPv6", out)
        out = self.run_("quit", "acl ipv6 3001", "rule permit icmp")
        self.assertIn("icmpv6", out)
        out = self.run_("rule permit tcp source 10.0.0.0 0.255.0.255")
        self.assertIn("Error", out)
        out = self.run_("undo rule 99")
        self.assertIn("不存在", out)


class Vrrp6Test(_Base):
    def test_vrrp6(self):
        out = self.run_("system-view", "interface GE0/0/1", "vrrp6 vrid 1 virtual-ip 2001:db8:1::100")
        self.assertIn("Error", out)  # 接口没有 IPv6
        self.ok("ipv6 enable", "ipv6 address 2001:db8:1::2 64")
        out = self.run_("vrrp6 vrid 1 virtual-ip 2001:db8:1::100")
        self.assertIn("链路本地", out)
        self.ok("vrrp6 vrid 1 virtual-ip FE80::1 link-local", "vrrp6 vrid 1 virtual-ip 2001:db8:1::100",
                "vrrp6 vrid 1 priority 120", "vrrp6 vrid 1 timer advertise 50", "quit")
        v = self.vpp()
        self.assertTrue(any("vrrp vr add host-ge001 vr_id 1 ipv6 priority 120 interval 50 accept_mode fe80::1 2001:db8:1::100"
                            in x for x in v), v)
        self.assertTrue(any(x == "vrrp proto start host-ge001 vr_id 1 ipv6" for x in v))
        c = self.cfg()
        self.assertIn(" vrrp6 vrid 1 virtual-ip FE80::1 link-local", c)
        self.assertIn(" vrrp6 vrid 1 virtual-ip 2001:DB8:1::100", c)
        self.assertIn(" vrrp6 vrid 1 timer advertise 50", c)
        out = self.run_("interface GE0/0/1", "vrrp6 vrid 1 virtual-ip 2001:db8:9::1")
        self.assertIn("不在接口网段", out)
        out = self.run_("undo vrrp6 vrid 1 virtual-ip FE80::1")
        self.assertIn("先删除全局虚地址", out)
        self.ok("undo vrrp6 vrid 1")
        self.assertNotIn("vrrp6", self.cfg())


class Ipv6VpnTest(_Base):
    def test_vpn_ipv6_family_and_bgp(self):
        self.ok("system-view", "segment-routing ipv6", "encapsulation source-address 2001:db8:ff::1",
                "locator MAIN ipv6-prefix 2001:db8:a:: 64 static 16", "quit", "quit",
                "ip vpn-instance vpn1", "ipv4-family", "route-distinguisher 1.1.1.1:1", "vpn-target 100:1 both evpn",
                "quit", "ipv6-family", "vpn-target 100:6 both evpn", "quit", "quit",
                "bgp 100", "router-id 1.1.1.1", "ipv6-family vpn-instance vpn1")
        self.assertEqual(self.sh.prompt(), "[CPE-RT-bgp-6-vpn1]")
        self.ok("import-route direct", "advertise l2vpn evpn", "segment-routing ipv6 locator MAIN evpn",
                "segment-routing ipv6 best-effort evpn", "quit", "quit")
        f = "\n".join(self.frr())
        self.assertIn("address-family ipv6 unicast", f)
        self.assertIn("advertise ipv6 unicast", f)
        self.assertIn("route-target import 100:6", f)   # 两个地址族的 RT 合并到 VRF
        self.assertIn("route-target import 100:1", f)
        c = self.cfg()
        self.assertIn(" ipv6-family\n  vpn-target 100:6 both evpn", c)
        self.assertIn(" ipv6-family vpn-instance vpn1\n  import-route direct\n  advertise l2vpn evpn", c)

    def test_ipv6_family_required(self):
        out = self.run_("system-view", "ip vpn-instance v2", "ipv4-family", "quit", "quit", "bgp 100",
                        "ipv6-family vpn-instance v2")
        self.assertIn("ipv6-family", out)
        self.assertIn("Error", out)


class CliMiscTest(_Base):
    def test_exit_sentinel_not_leaked(self):
        out = self.sh.run_lines(["system-view", "quit", "quit"])
        self.assertNotIn("__EXIT__", str(out))

    def test_display_ipv6_routing_table_forms_parse(self):
        for ln in ("display ipv6 routing-table 2001:db8::1", "display ipv6 routing-table 2001:db8:: 64",
                   "display ipv6 routing-table statistics", "display ipv6 routing-table protocol ospfv3",
                   "display bgp ipv6 routing-table", "display bgp ipv6 peer"):
            out = self.sh.execute(ln)
            self.assertNotIn("Unrecognized", out or "", ln)
            self.assertNotIn("Incomplete", out or "", ln)


if __name__ == "__main__":
    unittest.main()
