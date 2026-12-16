"""? 帮助与 Tab 补全：取值不明显的参数要能列出可选项并直接选择（2026-12-16 走查意见）。

- 固定取值（Telemetry 采样路径、安全策略预定义服务、ACL 协议 / ICMP 类型名 / 端口名）：只能从列表里选；
- 引用型参数（VPN 实例、命名 ACL、安全区域、采样组、AAA 方案……）：列出设备上已有的对象；
- ACL 规则按基本/高级、IPv4/IPv6 分树，? 只列这类 ACL 能写的规则项；
- 旧写法（启动配置回放）继续可用。
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("NE_BOOTSTRAP", "empty")

from ge_ne.backend import DryBackend  # noqa: E402
from ge_ne.cli import Shell  # noqa: E402
from ge_ne.node import Node  # noqa: E402
from ge_ne.profile import load_profile  # noqa: E402
from ge_ne.telemetry import PATHS  # noqa: E402


def fresh(profile: str = "routing"):
    os.environ["NE_PROFILE"] = profile
    n = Node(load_profile(profile), DryBackend(), tempfile.mkdtemp(prefix="wb-help-"))
    return n, Shell(n)


def run(sh, *lines) -> list[str]:
    return [sh.execute(l) or "" for l in lines]


def words(help_text: str) -> list[str]:
    return [l.split()[0] for l in help_text.splitlines() if l.strip()]


class TelemetryPathTest(unittest.TestCase):
    def test_sensor_path_is_selected(self):
        n, sh = fresh()
        run(sh, "system-view", "telemetry", "sensor-group g1")
        out = sh.help("sensor-path ?")
        for p, (desc, _) in PATHS.items():
            self.assertIn(p, out)
            self.assertIn(desc, out)
        self.assertNotIn("<TEXT>", out)
        # 缩写 + 大小写不敏感，展开成规范写法
        self.assertEqual(sh.execute("sensor-path huawei-devm:devm/CPU"), "")
        self.assertIn("huawei-devm:devm/cpuInfos/cpuInfo", n.telemetry["sensor_groups"]["g1"]["paths"])
        # 列表外的路径不能填
        self.assertIn("Wrong parameter", sh.execute("sensor-path huawei-xx:foo/bar"))
        # Tab：唯一前缀补全成整条路径
        self.assertEqual(sh.complete("sensor-path openconfig-b"),
                         ["sensor-path openconfig-bgp:bgp/neighbors/neighbor/state "])
        self.assertEqual(len(sh.complete("sensor-path ")), len(PATHS))

    def test_groups_listed(self):
        n, sh = fresh()
        run(sh, "system-view", "telemetry", "sensor-group cpu", "sensor-path huawei-devm:devm/cpuInfos/cpuInfo",
            "quit", "destination-group col", "quit", "subscription s1")
        self.assertIn("cpu", words(sh.help("sensor-group ?")))
        self.assertIn("col", words(sh.help("destination-group ?")))
        self.assertEqual(sh.complete("sensor-group c"), ["sensor-group cpu "])
        run(sh, "quit")
        self.assertIn("s1", words(sh.help("subscription ?")))
        run(sh, "return")
        self.assertIn("cpu", words(sh.help("display telemetry sensor ?")))


class ReferenceTest(unittest.TestCase):
    def test_vpn_instance(self):
        n, sh = fresh()
        run(sh, "system-view", "ip vpn-instance blue", "ipv4-family", "route-distinguisher 100:1", "quit", "quit",
            "ip vpn-instance red", "quit")
        out = sh.help("ip vpn-instance ?")
        self.assertIn("<VPN>", out)
        self.assertIn("RD 100:1", out)
        run(sh, "interface GE0/0/1")
        self.assertEqual(words(sh.help("ip binding vpn-instance ?"))[1:], ["blue", "red"])
        self.assertEqual(sh.complete("ip binding vpn-instance b"), ["ip binding vpn-instance blue "])
        self.assertEqual(sh.help("ip binding vpn-instance r?").split()[0], "red")
        run(sh, "return")
        self.assertIn("blue", sh.help("display ip routing-table vpn-instance ?"))
        self.assertIn("blue", sh.help("ping -vpn-instance ?"))
        # 只是提示，不做存在性校验（新建、回放都不能拦）
        self.assertEqual(run(sh, "system-view", "ip vpn-instance green")[1], "")

    def test_interface_names(self):
        n, sh = fresh()
        run(sh, "system-view", "interface GE0/0/1", "description uplink", "quit")
        out = sh.help("interface ?")
        self.assertIn("GE0/0/1", out)
        self.assertIn("uplink", out)
        self.assertIn("display interface GE0/0/1 ", sh.complete("display interface GE0/0/"))

    def test_named_acl_and_zone(self):
        n, sh = fresh("security")
        run(sh, "system-view", "acl name web", "quit", "acl ipv6 name web6", "quit", "interface GE0/0/1")
        out = sh.help("traffic-filter inbound acl name ?")
        self.assertIn("web", out)
        self.assertNotIn("web6", out)
        self.assertIn("web6", sh.help("traffic-filter inbound acl ipv6 name ?"))
        run(sh, "quit", "security-policy", "rule name allow-web")
        zones = words(sh.help("source-zone ?"))
        for z in ("trust", "untrust", "dmz", "local"):
            self.assertIn(z, zones)
        out = sh.help("service ?")
        self.assertIn("TCP 端口 443", out)
        self.assertIn("protocol", out)
        self.assertIn("Wrong parameter", sh.execute("service nosuch"))
        run(sh, "quit")
        self.assertIn("allow-web", sh.help("rule move ?"))

    def test_aaa_refs(self):
        n, sh = fresh()
        run(sh, "system-view", "aaa", "authentication-scheme as1", "quit", "domain d1")
        out = words(sh.help("authentication-scheme ?"))
        self.assertIn("as1", out)
        self.assertIn("default", out)
        run(sh, "quit")
        self.assertIn("d1", words(sh.help("domain ?")))

    def test_config_section(self):
        n, sh = fresh()
        run(sh, "system-view", "ip vpn-instance blue", "quit", "return")
        out = words(sh.help("display current-configuration configuration ?"))
        self.assertIn("ip", out)
        self.assertIn("sysname", out)
        self.assertIn("ip vpn-instance blue", sh.execute("display current-configuration configuration ip vpn-instance"))


class AclRuleTest(unittest.TestCase):
    def test_basic_vs_advanced(self):
        n, sh = fresh()
        run(sh, "system-view", "acl 2000")
        self.assertEqual(sorted(words(sh.help("rule 5 permit ?"))), ["<cr>", "fragment", "source"])
        # 基本 ACL 写协议：仍给出具体原因
        self.assertIn("基本 ACL", sh.execute("rule permit tcp destination-port eq 80"))
        run(sh, "quit", "acl 3000")
        top = words(sh.help("rule 5 permit ?"))
        for p in ("tcp", "udp", "icmp", "ip", "gre"):
            self.assertIn(p, top)
        self.assertNotIn("icmpv6", top)
        tcp = words(sh.help("rule 5 permit tcp ?"))
        self.assertIn("destination-port", tcp)
        self.assertNotIn("icmp-type", tcp)
        ip = words(sh.help("rule 5 permit ip ?"))
        self.assertNotIn("destination-port", ip)
        self.assertEqual(words(sh.help("rule permit tcp destination-port ?")), ["eq", "gt", "lt", "range"])
        self.assertIn("https", sh.help("rule permit tcp destination-port eq ?"))
        self.assertIn("echo-reply", sh.help("rule permit icmp icmp-type ?"))
        # 缩写 + ICMP 类型名
        self.assertEqual(sh.execute("rule 10 perm icmp icmp-type echo-r"), "")
        self.assertEqual(sh.execute("rule 15 permit tcp source 10.1.0.0 0.0.0.255 destination-port eq www"), "")
        cfg = n.running_config()
        self.assertIn(" rule 10 permit icmp icmp-type echo-reply", cfg)
        self.assertIn(" rule 15 permit tcp source 10.1.0.0 0.0.0.255 destination-port eq 80", cfg)
        rule = next(r for r in n.acl["ipv4"]["3000"]["rules"] if r["id"] == 10)
        self.assertEqual(rule["icmp"], [0, 0])

    def test_ipv6_tree(self):
        n, sh = fresh()
        run(sh, "system-view", "acl ipv6 3001")
        top = words(sh.help("rule permit ?"))
        self.assertIn("icmpv6", top)
        self.assertNotIn("icmp", top)
        self.assertIn("<0-128>", sh.help("rule permit icmpv6 source 2001:db8:: ?"))
        self.assertIn("neighbor-solicitation", sh.help("rule permit icmpv6 icmp-type ?"))
        self.assertEqual(sh.execute("rule 5 permit icmpv6 icmp-type neighbor-solicitation"), "")
        rule = n.acl["ipv6"]["3001"]["rules"][0]
        self.assertEqual(rule["icmp"], [135, 0])

    def test_legacy_forms_still_replay(self):
        n, sh = fresh()
        out = run(sh, "system-view", "acl 3000", "rule 5 permit source 10.0.0.0 0.0.0.255",
                  "rule 10 permit icmp icmp-type 8", "quit")
        self.assertEqual(out[2:4], ["", ""])
        cfg = n.running_config()
        self.assertIn(" rule 5 permit source 10.0.0.0 0.0.0.255", cfg)
        self.assertIn(" rule 10 permit icmp icmp-type 8", cfg)


if __name__ == "__main__":
    unittest.main()
