"""IPv6：接口使能/ND/RA、OSPFv3、BGP4+ 地址族、IS-IS IPv6 撤销、配置回放。转发面和路由进程用 DryBackend 记录下发命令。"""

from __future__ import annotations

import os
import sys
import tempfile
import json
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


class VpnDisplayTest(_Base):
    def test_display_shows_effective_rd_per_family(self):
        self.ok("system-view", "ip vpn-instance v1", "route-distinguisher 1:1", "vpn-target 100:1 both evpn",
                "ipv6-family", "quit", "quit",
                "ip vpn-instance v2", "ipv4-family", "route-distinguisher 2:2", "quit", "ipv6-family", "quit", "quit")
        out = self.sh.execute("display ip vpn-instance")
        self.assertRegex(out, r"v1\s+1:1\s+IPv6")
        self.assertRegex(out, r"v2\s+2:2\s+IPv4")
        self.assertRegex(out, r"v2\s+-\s+IPv6")
        verb = self.sh.execute("display ip vpn-instance verbose")
        self.assertIn("未配置，地址族不可用", verb.split("v2,")[1])


class IsisV6UndoTest(_Base):
    def test_undo_isis_ipv6_and_isis_enable(self):
        self.ok("system-view", "isis 1", "network-entity 49.0001.0000.0000.0001.00", "ipv6 enable topology ipv6", "quit",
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


class IsisDualStackTest(_Base):
    """与华为一致：IS-IS 的 IPv4、IPv6 分开使能（进程下 ipv6 enable，接口上 isis ipv6 enable）"""

    def frr_since(self, n0: int) -> str:
        return "\n".join(ln for c in self.node.backend.calls[n0:] if c[0] == "frr" for ln in c[1])

    def test_isis_enable_is_ipv4_only(self):
        self.ok("system-view", "isis 1", "network-entity 49.0001.0000.0000.0001.00", "quit")
        f = "\n".join(self.frr())
        self.assertNotIn("topology ipv6-unicast", f.replace("no topology ipv6-unicast", ""))
        n0 = len(self.node.backend.calls)
        self.ok("interface GE0/0/1", "ip address 10.1.1.1 24", "ipv6 enable", "ipv6 address 2001:db8:1::1 64",
                "isis enable 1")
        f = self.frr_since(n0)
        self.assertIn("ip router isis 1", f)
        self.assertNotIn("ipv6 router isis", f)
        out = self.run_("isis ipv6 enable 1")
        self.assertIn("没有使能 IPv6", out)
        blk = self.cfg().split("interface GE0/0/1")[1].split("#")[0]
        self.assertIn(" isis enable 1", blk)
        self.assertNotIn("isis ipv6 enable", blk)

    def test_process_ipv6_topology(self):
        self.ok("system-view", "isis 1", "network-entity 49.0001.0000.0000.0001.00", "ipv6 enable topology ipv6", "quit",
                "interface GE0/0/1", "ipv6 enable", "ipv6 address 2001:db8:1::1 64", "isis ipv6 enable 1", "quit")
        f = "\n".join(self.frr())
        self.assertIn("topology ipv6-unicast", f)
        self.assertIn("ipv6 router isis 1", f)
        c = self.cfg()
        self.assertIn("isis 1\n network-entity 49.0001.0000.0000.0001.00\n is-level level-1-2\n"
                      " ipv6 enable topology ipv6\n", c)
        self.assertIn(" isis ipv6 enable 1", c)
        self.assertNotIn(" isis enable 1", c)  # 只开了 IPv6
        # 单拓扑
        self.ok("isis 1", "ipv6 enable topology standard", "quit")
        self.assertIn("no topology ipv6-unicast", self.frr()[-2])
        self.assertIn(" ipv6 enable topology standard", self.cfg())
        # 进程撤销 IPv6：接口上的 IPv6 IS-IS 一起停
        n0 = len(self.node.backend.calls)
        self.ok("isis 1", "undo ipv6 enable", "quit")
        self.assertIn("no ipv6 router isis 1", self.frr_since(n0))
        self.assertNotIn("isis ipv6 enable", self.cfg())

    def test_srv6_locator_needs_isis_ipv6(self):
        self.ok("system-view", "segment-routing ipv6", "locator MAIN ipv6-prefix 2001:db8:a:: 64 static 16", "quit",
                "isis 1", "network-entity 49.0001.0000.0000.0001.00")
        out = self.run_("segment-routing ipv6 locator MAIN")
        self.assertIn("ipv6 enable topology ipv6", out)
        self.ok("ipv6 enable topology ipv6", "segment-routing ipv6 locator MAIN")
        out = self.run_("undo ipv6 enable")
        self.assertIn("locator", out)

    def test_migrate_old_config(self):
        from ge_ne.startup import migrate_cli

        old = ["system-view", "isis 1", "network-entity 49.0001.0000.0000.0001.00", "quit",
               "interface GE0/0/0", "isis enable 1", "undo isis ipv6 enable", "quit",
               "interface LoopBack0", "isis enable 1", "quit", "interface GE0/0/2", "isis enable 1", "undo isis enable",
               "return"]
        new = migrate_cli(old, 1)
        self.assertEqual(new[1:3], ["isis 1", "ipv6 enable topology ipv6"])
        self.assertEqual(new[6:9], ["isis enable 1", "isis ipv6 enable 1", "undo isis ipv6 enable"])
        self.assertEqual(new[11:13], ["isis enable 1", "isis ipv6 enable 1"])
        self.assertEqual(new[-4:], ["isis ipv6 enable 1", "undo isis enable", "undo isis ipv6 enable", "return"])
        self.assertEqual(migrate_cli(old, 2), old)
        # 回放转换后的旧配置：行为与旧版本一致（GE0/0/0 只剩 IPv4，LoopBack0 双栈）
        self.ok("system-view", "interface GE0/0/0", "ipv6 enable", "ipv6 address 2001:db8::1 64", "quit",
                "interface LoopBack0", "ipv6 address 2001:db8:ff::1 128", "quit",
                "interface GE0/0/2", "ipv6 enable", "ipv6 address 2001:db8:2::1 64", "return")
        self.sh.run_lines(new, source="startup")
        c = self.cfg()
        self.assertNotIn("isis ipv6 enable", c.split("interface GE0/0/0")[1].split("#")[0])
        self.assertIn("isis ipv6 enable 1", c.split("interface LoopBack0")[1].split("#")[0])
        self.assertNotIn("isis", c.split("interface GE0/0/2")[1].split("#")[0])

    def test_saved_payload_has_format(self):
        import json

        self.ok("system-view", "sysname X", "return")
        self.node.save()
        self.assertEqual(json.loads((Path(self.root) / "state.json").read_text(encoding="utf-8"))["cli_format"], 3)


class ConfigLayoutTest(_Base):
    def test_telemetry_aaa_oam_separated(self):
        self.ok("system-view", "clock timezone BJ add 08:00:00", "snmp-agent", "ntp-service unicast-server 1.2.3.4",
                "radius-server template r1", "quit", "aaa", "local-user netops password irreversible-cipher Huawei@2026",
                "quit")
        self.ok("telemetry", "sensor-group S", "sensor-path huawei-devm:devm/cpuInfos/cpuInfo", "quit", "quit")
        lines = self.cfg().splitlines()
        i = lines.index("telemetry")
        j = lines.index("#", i)
        self.assertTrue(all(x.startswith(" ") for x in lines[i + 1:j]))
        for key in ("clock timezone", "snmp-agent", "ntp-service", "radius-server template", "aaa"):
            j = next(k for k, x in enumerate(lines) if x.startswith(key))
            self.assertEqual(lines[j - 1], "#", key)

    def test_hardware_padding_removed(self):
        for cmd in ("display fan", "display power", "display temperature", "display elabel",
                    "display patch-information", "display health", "display mpls ldp session",
                    "display traffic policy"):
            out = self.sh.execute(cmd) or ""
            self.assertTrue("Unrecognized" in out or "Wrong parameter" in out, cmd + ": " + out)
        out = self.sh.execute("display device")
        for bad in ("Weight", "Dimensions", "Power", "规格声明"):
            self.assertNotIn(bad, out)
        self.assertIn("Service ports", out)


class TelemetryTest(_Base):
    CFG = ("system-view", "telemetry", "sensor-group SG1",
           "sensor-path huawei-ifm:ifm/interfaces/interface/mib-statistics",
           "sensor-path openconfig-bgp:bgp/neighbors/neighbor/state", "quit",
           "destination-group DG1", "ipv4-address 192.0.2.10 port 57000 protocol grpc no-tls",
           "ipv6-address 2001:db8::10 port 57001 protocol grpc", "quit",
           "subscription S1", "sensor-group SG1 sample-interval 1000", "destination-group DG1", "quit", "quit")

    def test_config_render_and_replay(self):
        self.ok(*self.CFG)
        c = self.cfg()
        blk = c[c.index("\ntelemetry\n") + 1:]
        blk = blk[:blk.index("\n#")]
        self.assertEqual(blk.splitlines(), [
            "telemetry", " sensor-group SG1", "  sensor-path huawei-ifm:ifm/interfaces/interface/mib-statistics",
            "  sensor-path openconfig-bgp:bgp/neighbors/neighbor/state", " destination-group DG1",
            "  ipv4-address 192.0.2.10 port 57000 protocol grpc no-tls",
            "  ipv6-address 2001:db8::10 port 57001 protocol grpc", " subscription S1",
            "  sensor-group SG1 sample-interval 1000", "  destination-group DG1"])
        # 回放当前配置得到同样的配置
        from ge_ne.telemetry import _plan

        senders, jobs = _plan(self.node.telemetry)
        self.assertEqual(sorted(senders), ["S1|192.0.2.10|57000", "S1|2001:db8::10|57001"])
        self.assertFalse(senders["S1|192.0.2.10|57000"]["tls"])
        self.assertTrue(senders["S1|2001:db8::10|57001"]["tls"])
        self.assertEqual(jobs, {("S1", "SG1", 1000): ["huawei-ifm:ifm/interfaces/interface/mib-statistics",
                                                      "openconfig-bgp:bgp/neighbors/neighbor/state"]})

    def test_validation(self):
        out = self.run_("system-view", "telemetry", "sensor-group A", "sensor-path huawei-xx:foo")
        self.assertIn("Wrong parameter", out)  # 采样路径只能从支持的路径里选
        out = self.run_("quit", "destination-group D", "ipv4-address 1.1.1.1 port 1 vpn-instance v protocol grpc")
        self.assertIn("管理网", out)
        out = self.run_("quit", "subscription S", "sensor-group NOPE sample-interval 1000")
        self.assertIn("不存在", out)
        out = self.run_("sensor-group A")
        self.assertIn("sample-interval", out)
        out = self.run_("sensor-group A sample-interval 10")
        self.assertIn("最小 50", out)
        out = self.run_("encoding gpb")
        self.assertIn("JSON", out)
        self.ok("sensor-group A sample-interval 100", "quit")
        out = self.run_("undo sensor-group A")
        self.assertIn("正被订阅 S 引用", out)
        self.ok("subscription S", "undo sensor-group A", "quit", "undo sensor-group A", "undo subscription S")

    def test_old_simulated_features_migrated(self):
        from ge_ne.startup import migrate_cli

        old = ["system-view", "apn instance app1 id 1", "match destination 10.9.0.10", "quit",
               "ifit instance f1", "period 10", "flow vpn vpn1 interface GE0/0/0", "quit",
               "dns resolve", "dns server 8.8.8.8", "dhcp enable", "ip pool p1", "network 10.1.1.0 mask 255.255.255.0",
               "quit", "nat64 prefix 64:ff9b:: 96", "nat64 pool 198.51.100.10 198.51.100.20",
               "nat66 static local 2001:db8:10::1 external 2001:db8:20::1", "ztna policy corp", "user alice", "quit",
               "ips enable", "alg enable", "interface GE0/0/0", "qos car cir 100000 pir 200000", "ip address dhcp-alloc",
               "return"]
        self.assertEqual(migrate_cli(old, 2), [
            "system-view", "nat64 prefix 64:ff9b:: 96", "nat64 address-group 1 198.51.100.10 198.51.100.20",
            "nat66 static local 2001:db8:10::1 global 2001:db8:20::1", "interface GE0/0/0",
            "qos car inbound cir 100000 pir 200000", "return"])

    def test_old_sample_interval_migrated(self):
        from ge_ne.startup import migrate_cli

        self.assertEqual(migrate_cli(["system-view", "telemetry sample-interval 50", "sysname A"], 2),
                         ["system-view", "sysname A"])
        out = self.run_("system-view", "telemetry sample-interval 50")
        self.assertIn("Error", out)

    def test_service_args_roundtrip(self):
        from ge_ne.telemetry import build_message, decode_service_args, encode_service_args

        msg = build_message("CPE1", "S1", "huawei-devm:devm/cpuInfos/cpuInfo", 7, 1000, 1000,
                            [{"devm": {"cpuInfos": {"cpuInfo": [{"systemCpuUsage": 12}]}}}])
        raw = encode_service_args(300, data_json=msg)
        d = decode_service_args(raw)
        self.assertEqual(d["ReqId"], 300)
        tm = json.loads(d["data_json"])
        self.assertEqual((tm["node_id_str"], tm["subscription_id_str"], tm["collection_id"]), ("CPE1", "S1", 7))
        rows = json.loads(tm["data_str"])["row"]
        self.assertEqual(rows[0]["content"]["devm"]["cpuInfos"]["cpuInfo"][0]["systemCpuUsage"], 12)

    def test_sampler_parses_dataplane_counters(self):
        from ge_ne.telemetry import Sampler, prometheus

        self.ok("system-view", "interface GE0/0/1", "ip address 10.1.1.1 24", "return")
        vpp = self.node.ifs["GE0/0/1"]["vpp"]
        show_if = (f"              Name               Idx    State  MTU (L3/IP4/IP6/MPLS)     Counter          Count\n"
                   f"{vpp}                         2      up          1500/0/0/0     rx packets                    10\n"
                   f"                                                                    rx bytes                    1000\n"
                   f"                                                                    tx packets                     5\n"
                   f"                                                                    tx bytes                     500\n"
                   f"                                                                    drops                          3\n"
                   f"                                                                    rx-multicast                   2\n")
        b = self.node.backend
        b.vpp = lambda line: show_if if line == "show interface" else (
            "total: 256.00M, used: 45.50M" if "main-heap" in line else "")
        b.vtysh = lambda *c: json.dumps({"default": {"ipv4Unicast": {"peers": {"3.3.3.3": {
            "remoteAs": 100, "state": "Established", "pfxRcd": 4, "peerUptimeMsec": 1000}}}}})
        s = Sampler(self.node)
        r = s.rows("huawei-ifm:ifm/interfaces/interface/mib-statistics")
        st = r[0]["ifm"]["interfaces"]["interface"][0]
        self.assertEqual(st["name"], "GE0/0/1")
        self.assertEqual((st["mib-statistics"]["receive-packet"], st["mib-statistics"]["send-byte"],
                          st["mib-statistics"]["receive-drop-packet"],
                          st["mib-statistics"]["receive-multicast-packet"]), (10, 500, 3, 2))
        bgp = s.rows("openconfig-bgp:bgp/neighbors/neighbor/state")[0]["bgp"]["neighbors"]["neighbor"][0]["state"]
        self.assertEqual((bgp["session-state"], bgp["prefixes-received"], bgp["network-instance"]),
                         ("ESTABLISHED", 4, "_public_"))
        mem = s.rows("huawei-devm:devm/memoryInfos/memoryInfo")[0]["devm"]["memoryInfos"]["memoryInfo"][0]
        self.assertEqual(mem["doMemoryTotal"], 256 * 1024)
        text = prometheus(s)
        self.assertIn('ne_interface_receive_packets_total{interface="GE0/0/1"} 10', text)
        self.assertIn('ne_bgp_peer_established{peer="3.3.3.3",vpn="_public_",afi="ipv4Unicast"} 1', text)


class BfdTest(_Base):
    def test_huawei_bind_syntax_render_and_undo(self):
        self.ok("system-view", "interface GE0/0/0", "ip address 10.1.1.1 24", "quit",
                "bfd b1 bind peer-ip 10.1.1.2 interface GE0/0/0", "min-tx-interval 150", "commit", "quit")
        f = "\n".join(self.frr())
        self.assertIn("peer 10.1.1.2 interface ge000", f)
        self.assertIn("transmit-interval 150", f)
        c = self.cfg()
        self.assertIn("bfd b1 bind peer-ip 10.1.1.2 interface GE0/0/0\n min-tx-interval 150\n min-rx-interval 100\n"
                      " detect-multiplier 3\n#", c)
        # 旧写法：bfd 视图 session，只写 session 不带参数也建会话
        self.ok("bfd", "session w2 peer 10.1.1.3 interface GE0/0/0", "quit", "quit")
        self.assertIn("bfd w2 bind peer-ip 10.1.1.3", self.cfg())
        n0 = len(self.node.backend.calls)
        self.ok("undo bfd w2")
        self.assertIn("no peer 10.1.1.3 interface ge000", "\n".join(
            ln for c_ in self.node.backend.calls[n0:] if c_[0] == "frr" for ln in c_[1]))
        self.assertNotIn("w2", self.cfg())
        self.assertIn("不存在", self.run_("undo bfd w2"))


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
        out = self.run_("quit", "acl ipv6 3001", "rule 7 permit icmp")
        self.assertNotIn("Error", out)  # IPv6 ACL 里 icmp 是 icmpv6 的缩写（关键字按唯一前缀展开）
        self.assertIn("rule 7 permit icmpv6", self.cfg())
        out = self.run_("quit", "acl 3002", "rule permit icmpv6")
        self.assertIn("IPv4 ACL 里用 icmp", out)
        out = self.run_("quit", "acl ipv6 3001")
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
    SR = ("system-view", "segment-routing ipv6", "encapsulation source-address 2001:db8:ff::1",
          "locator MAIN ipv6-prefix 2001:db8:a:: 64 static 16", "quit", "quit", "bgp 100", "router-id 1.1.1.1", "quit")

    def evpn_lines(self) -> str:
        f = self.frr()
        i = max(i for i, x in enumerate(f) if x == "address-family l2vpn evpn")
        return "\n".join(f[i:f.index("exit-address-family", i)])

    def test_rd_per_family_v4_rd_not_used_for_v6(self):
        """只在 ipv4-family 配 RD：IPv6 地址族没有 RD，不能用，也不会借 IPv4 的 RD"""
        self.ok(*self.SR, "ip vpn-instance vpn1", "ipv4-family", "route-distinguisher 1.1.1.1:1",
                "vpn-target 100:1 both evpn", "quit", "ipv6-family", "quit", "quit")
        out = self.run_("bgp 100", "ipv6-family vpn-instance vpn1")
        self.assertIn("没有配置 RD", out)
        self.assertEqual(self.sh.prompt(), "[CPE-RT-bgp]")
        self.ok("ipv4-family vpn-instance vpn1", "advertise l2vpn evpn", "quit", "quit")
        ev = self.evpn_lines()
        self.assertIn("advertise ipv4 unicast", ev)
        self.assertNotIn("advertise ipv6 unicast", ev)

    def test_rd_per_family_must_match_when_both_used(self):
        self.ok(*self.SR, "ip vpn-instance vpn1", "ipv4-family", "route-distinguisher 1:1", "vpn-target 100:1 both evpn",
                "quit", "ipv6-family", "route-distinguisher 2:2", "vpn-target 100:1 both evpn", "quit", "quit",
                "bgp 100", "ipv4-family vpn-instance vpn1", "quit")
        out = self.run_("ipv6-family vpn-instance vpn1")
        self.assertIn("只能用一个 RD", out)
        # 改成相同 RD 后可以用；之后再把 IPv6 的 RT 改得不同会被拒绝
        self.ok("quit", "ip vpn-instance vpn1", "ipv6-family", "undo route-distinguisher", "route-distinguisher 1:1",
                "quit", "quit", "bgp 100", "ipv6-family vpn-instance vpn1", "advertise l2vpn evpn", "quit", "quit")
        self.assertIn("advertise ipv6 unicast", self.evpn_lines())
        out = self.run_("ip vpn-instance vpn1", "ipv6-family", "vpn-target 100:9 both evpn")
        self.assertIn("VPN Target", out)
        self.assertIn("vpn-target 100:1 both evpn", self.cfg().split(" ipv6-family\n")[1].split("#")[0])
        self.assertNotIn("100:9", self.cfg())
        out = self.run_("undo route-distinguisher")
        self.assertIn("BGP 下还有", out)

    def test_common_rd_in_instance_view(self):
        self.ok(*self.SR, "ip vpn-instance vpn1", "route-distinguisher 1:1", "vpn-target 100:1 both evpn",
                "ipv4-family", "quit", "ipv6-family", "quit", "quit",
                "bgp 100", "ipv4-family vpn-instance vpn1", "advertise l2vpn evpn", "quit",
                "ipv6-family vpn-instance vpn1", "import-route direct", "advertise l2vpn evpn",
                "segment-routing ipv6 locator MAIN evpn", "segment-routing ipv6 best-effort evpn", "quit", "quit")
        ev = self.evpn_lines()
        self.assertIn("rd 1:1", ev)
        self.assertIn("route-target import 100:1", ev)
        self.assertIn("advertise ipv4 unicast", ev)
        self.assertIn("advertise ipv6 unicast", ev)
        c = self.cfg()
        self.assertIn("ip vpn-instance vpn1\n route-distinguisher 1:1\n vpn-target 100:1 both evpn\n ipv4-family\n"
                      " ipv6-family\n#", c)
        self.assertIn(" ipv6-family vpn-instance vpn1\n  import-route direct\n  advertise l2vpn evpn", c)
        # 实例视图有通用 RD 时地址族下不能再配
        out = self.run_("ip vpn-instance vpn1", "ipv6-family", "route-distinguisher 3:3")
        self.assertIn("通用 RD", out)

    def test_instance_rd_conflicts_with_family_rd(self):
        self.ok(*self.SR, "ip vpn-instance vpn1", "ipv4-family", "route-distinguisher 1:1", "quit")
        out = self.run_("route-distinguisher 5:5")
        self.assertIn("地址族下已经配置了 RD", out)

    def test_rd_change_needs_undo(self):
        self.ok(*self.SR, "ip vpn-instance vpn1", "ipv4-family", "route-distinguisher 1:1")
        out = self.run_("route-distinguisher 2:2")
        self.assertIn("undo route-distinguisher", out)

    def test_ipv6_family_required(self):
        out = self.run_(*self.SR, "ip vpn-instance v2", "route-distinguisher 1:1", "ipv4-family", "quit", "quit",
                        "bgp 100", "ipv6-family vpn-instance v2")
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
