"""不依赖守护进程的单元测试：国密、引擎、规格行、CLI 干跑。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ge_ne import gm
from ge_ne.backend import DryBackend
from ge_ne.bootstrap import lines
from ge_ne.cli import Shell
from ge_ne.engine import AclRule, ApnInstance, DataEngine, IfitInstance
from ge_ne.node import Node
from ge_ne.profile import (
    APN_CAPACITY,
    IFIT_HEAD_CAPACITY,
    IPSEC_TUNNEL_CAPACITY,
    SECURITY_MODULES,
    SID_CAPACITY,
    load_profile,
)
from ge_ne.spec_rows import ROWS


class GmTest(unittest.TestCase):
    def test_sm3_empty_and_abc(self):
        self.assertEqual(
            gm.sm3(b"").hex(),
            "1ab21d8355cfa17f8e61194831e81a8f22bec8c728fefb747ed035eb5082aa2b",
        )
        self.assertEqual(
            gm.sm3(b"abc").hex(),
            "66c7f0f462eeedd9d1f2d46bdc10e4e24167c4875cf2f7a2297da02b8f4ba8e0",
        )

    def test_sm4_block(self):
        key = bytes.fromhex("0123456789abcdeffedcba9876543210")
        plain = bytes.fromhex("0123456789abcdeffedcba9876543210")
        rk = gm.sm4_key_schedule(key)
        ct = gm.sm4_encrypt_block(plain, rk)
        self.assertEqual(ct.hex(), "681edf34d206965e86b3e94f536e4246")
        self.assertEqual(gm.sm4_decrypt_block(ct, rk), plain)

    def test_sm2_sign_verify(self):
        d = int("128B2FA8BD433C6C068C8D803DFF79792A519A55171B1B650C23661D15897263", 16)
        k = int("6CB28D99385C175C94F94E934817663FC176D925DD72B727260DBAAE1FB2F96F", 16)
        msg = b"message digest"
        r, s = gm.sm2_sign(d, msg, k)
        # 与 py-gmssl（MIT）对同一私钥、同一 k、消息 "message digest" 的结果一致。
        self.assertEqual(
            f"{r:064x}",
            "611c15a886a1ae2b0a631f3db47b329e75e2daa1e83826252352e9efb7682f85",
        )
        self.assertEqual(
            f"{s:064x}",
            "e74d5fde03f646f642647cd4bdd01520702842df50708a6afe7d2868c9554a41",
        )
        self.assertTrue(gm.sm2_verify(gm.sm2_public_key(d), msg, (r, s)))


class EngineTest(unittest.TestCase):
    def test_apn_capacity_and_doh(self):
        eng = DataEngine(False)
        for i in range(8):
            eng.add_apn(ApnInstance(f"a{i}", i))
        blob = eng.encapsulate_apn("a1", b"payload")
        self.assertIn(b"APN1", blob)
        self.assertEqual(blob[0], 59)
        with self.assertRaises(ValueError):
            eng2 = DataEngine(False)
            for i in range(APN_CAPACITY + 1):
                eng2.add_apn(ApnInstance(f"n{i}", i % APN_CAPACITY))

    def test_ifit_periods_and_loss(self):
        eng = DataEngine(False)
        inst = IfitInstance("f", "vpn1", "GE0/0/0", "2001:db8::1", "2001:db8::2", 17, 1, 2, 10)
        eng.add_ifit(inst)
        eng.ifit_mark("f", b"\x45\x00", rx=False)
        eng.ifit_mark("f", b"\x45\x00", rx=True)
        eng.ifit_mark("f", b"\x45\x00", rx=False)
        self.assertEqual(eng.ifit_loss("f"), 1)
        with self.assertRaises(ValueError):
            eng.add_ifit(IfitInstance("bad", "v", "i", "a", "b", 17, 1, 2, 15))
        fresh = DataEngine(False)
        for i in range(IFIT_HEAD_CAPACITY):
            fresh.add_ifit(IfitInstance(f"h{i}", "v", "i", "a", "b", 17, 1, 2, 30))
        with self.assertRaises(ValueError):
            fresh.add_ifit(IfitInstance("overflow", "v", "i", "a", "b", 17, 1, 2, 60))

    def test_ipsec_all_algs_and_capacity(self):
        eng = DataEngine(True)
        algs = [
            "des-cbc",
            "3des-cbc",
            "aes-cbc-128",
            "aes-cbc-192",
            "aes-cbc-256",
            "aes-gcm-128",
            "aes-gcm-192",
            "aes-gcm-256",
            "sm4-cbc",
        ]
        for mode in ("tunnel", "transport"):
            for alg in algs:
                name = f"{alg}-{mode}"
                n = {"des-cbc": 8, "3des-cbc": 24, "aes-cbc-192": 24, "aes-cbc-256": 32,
                     "aes-gcm-192": 24, "aes-gcm-256": 32}.get(alg, 16)
                eng.add_proposal(name, encryption=alg, mode=mode, key=b"\x11" * n + b"\x22" * 8, spi=7)
                eng.ipsec_proposals[name]["key"] = (b"\x11" * n).hex()
                blob = eng.esp_protect(name, b"hello-cpe")
                self.assertNotIn(b"hello-cpe", blob)
                self.assertEqual(eng.esp_unprotect(name, blob), b"hello-cpe")
                self.assertEqual(blob[0], 1 if mode == "tunnel" else 0)
        for i in range(IPSEC_TUNNEL_CAPACITY):
            eng.add_sa({"name": f"s{i}", "alg": "aes-gcm-128"})
        with self.assertRaises(ValueError):
            eng.add_sa({"name": "overflow", "alg": "aes-gcm-128"})

    def test_nat_acl_alg_ztna_ips(self):
        eng = DataEngine(True)
        eng.add_nat66("2001:db8:10::1", "2001:db8:20::1")
        self.assertEqual(eng.translate_nat66("2001:db8:10::1", "2001:db8::9"), ("2001:db8:20::1", "2001:db8::9"))
        eng.set_nat64("64:ff9b::/96", ["198.51.100.10"])
        self.assertEqual(eng.embed_nat64("1.2.3.4"), "64:ff9b::0102:0304")
        eng.add_acl(AclRule("3000", 5, "permit", src="10.1.1.0/24", dst="10.9.0.0/24", proto="tcp", dport="80",
                            src6="2001:db8:1::", dst6="2001:db8:90::"))
        self.assertEqual(eng.match_acl("3000", {"src": "10.1.1.10", "dst": "10.9.0.10", "proto": "tcp", "dport": "80"}), "permit")
        self.assertEqual(eng.alg_detect(b"INVITE sip:a SIP/2.0\r\n"), "sip")
        self.assertEqual(eng.alg_detect(b"DESCRIBE rtsp://x RTSP/1.0\r\n"), "rtsp")
        self.assertIn("198,51,100,10", eng.alg_rewrite_ftp_port("PORT", "198.51.100.10", 2000))
        eng.add_ztna({"name": "corp", "users": ["alice"], "min_score": 60, "action": "permit", "dest": "any"})
        self.assertEqual(eng.ztna_eval("alice", 80, "any"), "permit")
        self.assertEqual(eng.ztna_eval("bob", 80, "any"), "deny")
        eng.load_builtin_signatures()
        hit = eng.scan(b"xx ${jndi:ldap://evil} yy")
        self.assertEqual(hit["action"], "block")
        self.assertEqual(eng.scan_archive([b"a", b"b"])["action"], "permit")
        self.assertEqual(eng.scan_archive([b"x"] * 101)["action"], "block")
        cap = eng.capability()
        self.assertGreaterEqual(cap["ips_target"], 15000)
        self.assertGreaterEqual(cap["app_target"], 4000)
        self.assertGreaterEqual(cap["url_cloud_target"], 500_000_000)
        self.assertLess(cap["ips_loaded"], 15000)
        color = eng.police if False else None
        eng.set_car("ge", 1000, 2000)
        self.assertEqual(eng.police("ge", 100), "green")


class L3VpnTest(unittest.TestCase):
    def test_overlay_is_ipv4_vpn_not_only_l2(self):
        from ge_ne.l3vpn import frr_lines

        lines = frr_lines(
            local_asn="65001",
            peer_asn="65002",
            router_id="10.0.0.1",
            local_v6="fd00:c::1",
            peer_v6="fd00:c::2",
            locator="MAIN",
            locator_prefix="2001:db8:a::/64",
            vrf="vpn1",
            rd="65001:1",
            rt="65001:1",
            local_prefix="10.10.1.0/24",
        )
        text = "\n".join(lines)
        self.assertIn("address-family ipv4 vpn", text)
        self.assertIn("network 10.10.1.0/24", text)
        self.assertIn("sid vpn export auto", text)
        self.assertIn("advertise ipv4 unicast", text)
        self.assertNotIn("type macip", text)

    def test_minimal_frr_bootstrap_keeps_bgp_and_qos(self):
        os.environ["NE_FRR_MINIMAL"] = "1"
        try:
            text = "\n".join(lines("routing"))
        finally:
            os.environ.pop("NE_FRR_MINIMAL", None)
        self.assertIn("bgp 65001", text)
        self.assertIn("qos car cir 100000 pir 200000", text)
        self.assertIn("locator MAIN", text)
        self.assertNotIn("ospf 1", text)
        self.assertNotIn("\nisis 1\n", "\n" + text + "\n")
        self.assertNotIn("\nbfd\n", "\n" + text + "\n")
        self.assertNotIn("rip 1", text)

    def test_core_plugins_keep_af_packet_and_policer(self):
        from ge_ne.startup import _write_vpp_startup

        os.environ["NE_VPP_PLUGINS"] = "core"
        os.environ["NE_VPP_HEAP"] = "64M"
        try:
            root = Path(tempfile.mkdtemp(prefix="wb-vpp-"))
            conf = _write_vpp_startup(root, "/run/vpp/cpe-a.sock", "cpe-a")
            text = conf.read_text(encoding="utf-8")
        finally:
            os.environ.pop("NE_VPP_PLUGINS", None)
            os.environ.pop("NE_VPP_HEAP", None)
        self.assertIn("plugin af_packet_plugin.so { enable }", text)
        self.assertIn("plugin policer_plugin.so { enable }", text)
        self.assertIn("main-heap-size 64M", text)
        self.assertNotIn("empty-plugins", text)

    def test_qos_car_survives_missing_policer_cli(self):
        from ge_ne.backend import CommandError

        class NoPolicer(DryBackend):
            def vpp_ok(self, line: str) -> str:
                if line.startswith("policer "):
                    raise CommandError("unknown command: policer")
                return super().vpp_ok(line)

        os.environ["NE_PROFILE"] = "routing"
        node = Node(load_profile("routing"), NoPolicer(), tempfile.mkdtemp(prefix="wb-car-"))
        spec = node.ensure_if("GE0/0/0")
        node.qos_car(spec, 100000, 200000)
        self.assertEqual(node.ifs["GE0/0/0"]["car"]["cir"], 100000)
        self.assertTrue(any("policer unavailable" in line for line in node.log))

    def test_locator_rehome_and_l2_evpn_command(self):
        from ge_ne.l2vpn import frr_lines as l2_lines

        os.environ["NE_PROFILE"] = "routing"
        node = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp(prefix="wb-l2-"))
        node.set_locator("MAIN", "2001:db8:a::", 64)
        node.add_opcode("::d4", "end-dt4", "vpn1")
        node.add_opcode("::d6", "end-dt6", "vpn1")
        node.set_locator("MAIN", "2001:db8:b::", 64)
        sids = {op["opcode"]: op["sid"] for op in node.srv6["opcodes"]}
        self.assertEqual(sids["::d4"], "2001:db8:b::d4")
        self.assertEqual(sids["::d6"], "2001:db8:b::d6")
        vpp = "\n".join(c[1] for c in node.backend.calls if c[0] == "vpp")
        self.assertIn("sr localsid del address 2001:db8:a::d4", vpp)
        self.assertIn("sr localsid address 2001:db8:b::d4 behavior end.dt4 0", vpp)
        shell = Shell(node)
        text = shell.run_lines([
            "system-view",
            "bgp 65001",
            "router-id 10.0.0.1",
            "quit",
            "evpn vni 100 rd 65001:100 rt 65001:100 mac 02:00:00:00:00:0a interface GE0/0/0.100",
        ])
        self.assertNotIn("Error:", text, text)
        self.assertEqual(node.l2evpn[0]["mac"], "02:00:00:00:00:0a")
        self.assertIn("create sub-interfaces", "\n".join(
            c[1] for c in node.backend.calls if c[0] == "vpp"
        ))
        rendered = "\n".join(l2_lines(
            local_asn="65001", peer_asn="65002", router_id="10.0.0.1",
            local_v6="fd00:c::1", peer_v6="fd00:c::2",
            vni="100", rd="65001:100", rt="65001:100", mac="02:00:00:00:00:0a",
        ))
        self.assertIn("address-family l2vpn evpn", rendered)
        self.assertIn("advertise-all-vni", rendered)
        self.assertIn("vni 100", rendered)
        self.assertNotIn("bgp local-mac", rendered)
        self.assertNotIn("address-family ipv4 vpn", rendered)

    def test_display_srv6_syncs_locator_from_vpp(self):
        class SidBackend(DryBackend):
            def vpp(self, line: str) -> str:
                self.calls.append(("vpp", line))
                if "show sr localsids" in line:
                    return "2001:db8:b::d4\nBehavior: DT4\n2001:db8:b::d6\nBehavior: DT6\n"
                return super().vpp(line)

        os.environ["NE_PROFILE"] = "routing"
        root = tempfile.mkdtemp(prefix="wb-sid-")
        node = Node(load_profile("routing"), SidBackend(), root)
        node.set_locator("MAIN", "2001:db8:a::", 64)
        node.add_opcode("::d4", "end-dt4", "vpn1")
        node.add_opcode("::d6", "end-dt6", "vpn1")
        node.applied_cli.append("prefix 2001:db8:a:: 64")
        node.save()
        text = Shell(node).execute("display srv6 local-sid")
        self.assertIn("Locator MAIN 2001:db8:b::/64", text)
        self.assertIn("2001:db8:b::d4", text)
        self.assertNotIn("2001:db8:a::d4", text.split("---- VPP ----")[0])
        self.assertIn("prefix 2001:db8:b:: 64", node.applied_cli)
        bridged = "\n".join(c[1] for c in node.backend.calls if c[0] == "vpp")
        self.assertNotIn("set interface l2 bridge", bridged)

    def test_srv6_policy_and_bandwidth_and_security_rule(self):
        os.environ["NE_PROFILE"] = "security"
        profile = load_profile("security")
        root = tempfile.mkdtemp(prefix="wb-pol-")
        node = Node(profile, DryBackend(), root)
        shell = Shell(node)
        text = shell.run_lines([
            "system-view",
            "segment-routing ipv6",
            "policy vpn1 endpoint 2001:db8:ffff::2 color 100 binding-sid 2001:db8:a::b1 next 2001:db8:b::d4",
            "steer l3 10.20.1.0/24 policy vpn1",
            "quit",
            "interface GE0/0/0",
            "bandwidth 1000000",
            "quit",
            "time-range work from 08:00 to 18:00",
            "security-policy",
            "rule name r1",
            "source-zone trust",
            "destination-zone untrust",
            "source-address 10.1.1.0/24",
            "destination-address 10.9.0.0/24",
            "source-ipv6 2001:db8:1::/64",
            "destination-ipv6 2001:db8:90::/64",
            "service tcp",
            "application http",
            "time-range work",
            "action permit",
        ])
        self.assertNotIn("Error:", text, text)
        pol = node.srv6["policies"][0]
        self.assertEqual(pol["bsid"], "2001:db8:a::b1")
        self.assertEqual(pol["steer"], "10.20.1.0/24")
        self.assertEqual(node.ifs["GE0/0/0"]["bandwidth"], 1000000)
        rule = node.engine.policies[-1]
        self.assertEqual(rule.src_addr, "10.1.1.0/24")
        self.assertEqual(rule.src6, "2001:db8:1::/64")
        self.assertEqual(rule.dst6, "2001:db8:90::/64")
        self.assertEqual(node.engine.time_ranges["work"]["from"], "08:00")
        vpp = "\n".join(c[1] for c in node.backend.calls if c[0] == "vpp")
        self.assertIn("sr policy add bsid 2001:db8:a::b1 next 2001:db8:b::d4", vpp)
        self.assertIn("sr steer l3 10.20.1.0/24 via bsid 2001:db8:a::b1", vpp)


class NetconfAuthTest(unittest.TestCase):
    def test_edit_config_without_password_is_rejected(self):
        from ge_ne.mgmt import netconf_reply

        root = Path(tempfile.mkdtemp(prefix="wb-nc-"))
        (root / "mgmt.user").write_text("admin\n", encoding="utf-8")
        (root / "mgmt.password").write_text("secret\n", encoding="utf-8")
        reply = netconf_reply(
            "unused",
            b"<edit-config><cmd>system-view</cmd><cmd>ip route-static 1.2.3.0 255.255.255.0 1.2.3.1</cmd></edit-config>",
            root=root,
        )
        self.assertIn(b"access-denied", reply)
        self.assertNotIn(b"<ok/>", reply)

    def test_edit_config_with_password_is_not_denied(self):
        from ge_ne.mgmt import rpc_authorized

        root = Path(tempfile.mkdtemp(prefix="wb-nc-"))
        (root / "mgmt.user").write_text("admin\n", encoding="utf-8")
        (root / "mgmt.password").write_text("secret\n", encoding="utf-8")
        text = "<edit-config><mgmt-user>admin</mgmt-user><mgmt-password>secret</mgmt-password><cmd>display version</cmd></edit-config>"
        self.assertTrue(rpc_authorized(text, root))
        self.assertFalse(rpc_authorized("<edit-config><cmd>system-view</cmd></edit-config>", root))


class SpecTest(unittest.TestCase):
    def test_every_excel_row_present(self):
        basic = [r for r in ROWS if r["sheet"] == "GE基础款"]
        secure = [r for r in ROWS if r["sheet"] == "GE安全款"]
        self.assertEqual(len(basic), 36)
        self.assertEqual(len(secure), 45)
        self.assertEqual({r["row"] for r in basic}, set(range(3, 39)))
        self.assertEqual({r["row"] for r in secure}, set(range(3, 48)))
        for row in ROWS:
            self.assertTrue(row["cpe"])
            self.assertTrue(row["evidence"])
            self.assertTrue(row["plane"])

    def test_profile_gates_match_column_d(self):
        os.environ.pop("NE_ENABLE", None)
        os.environ.pop("NE_DISABLE", None)
        routing = load_profile("routing")
        security = load_profile("security")
        for row in ROWS:
            mod = row["module_id"]
            if row["kind"] == "feature_off":
                self.assertNotIn(mod, routing.enabled)
                self.assertNotIn(mod, security.enabled)
            elif row["kind"] == "security_on":
                self.assertNotIn(mod, routing.enabled)
                self.assertIn(mod, security.enabled)
            elif row["kind"] == "capacity" and mod in SECURITY_MODULES:
                self.assertNotIn(mod, routing.enabled)
                self.assertIn(mod, security.enabled)
            elif row["kind"] in ("feature_on", "capacity") and mod not in ("hardware", "perf"):
                self.assertIn(mod, routing.enabled, row)
                self.assertIn(mod, security.enabled, row)
        self.assertEqual(SID_CAPACITY, 128)
        self.assertGreaterEqual(APN_CAPACITY, 1024)


class CliDryTest(unittest.TestCase):
    def test_routing_bootstrap_and_security_gate(self):
        os.environ["NE_PROFILE"] = "routing"
        profile = load_profile("routing")
        root = tempfile.mkdtemp(prefix="wb-dry-")
        node = Node(profile, DryBackend(), root)
        shell = Shell(node)
        text = shell.run_lines(lines("routing"))
        self.assertNotIn("Error:", text, text)
        self.assertIn("system-view", node.applied_cli)
        self.assertIn("10.9.0.0/24", node.running_config())
        saved = shell.execute("save")
        self.assertIn("启动配置", saved)
        self.assertTrue((Path(root) / "startup-config.json").exists())
        self.assertIn("2001:db8:a::/64", node.running_config())
        self.assertEqual(len(node.srv6["opcodes"]), 2)
        shell.execute("system-view")
        denied = shell.execute("ipsec proposal 1")
        self.assertIn("未启用", denied)
        ospfv3 = shell.execute("ospfv3 1")
        self.assertIn("否", ospfv3)

    def test_security_bootstrap(self):
        os.environ["NE_PROFILE"] = "security"
        profile = load_profile("security")
        root = tempfile.mkdtemp(prefix="wb-dry-sec-")
        node = Node(profile, DryBackend(), root)
        shell = Shell(node)
        text = shell.run_lines(lines("security"))
        self.assertNotIn("Error:", text, text)
        self.assertTrue(node.engine.nat66)
        self.assertIn("64:ff9b::/96", node.engine.nat64_prefix)
        self.assertGreaterEqual(len(node.engine.ipsec_proposals), 2)
        diag = shell.execute("diagnose ipsec encrypt 1")
        self.assertIn("ok=True", diag)
        alg = shell.execute("diagnose alg ftp")
        self.assertIn("ftp", alg)
        ips = shell.execute("diagnose ips scan")
        self.assertIn("block", ips)


class CliHelpTest(unittest.TestCase):
    def setUp(self):
        os.environ["NE_PROFILE"] = "routing"
        self.node = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp(prefix="wb-help-"))
        self.shell = Shell(self.node)

    def _frr(self) -> str:
        return "\n".join(" ".join(c[1]) if isinstance(c[1], tuple) else str(c[1]) for c in self.node.backend.calls if c[0] == "frr")

    def test_question_and_prefix_and_tab(self):
        from ge_ne.grammar import completions, help_text

        top = self.shell.execute("?")
        self.assertIn("system-view", top)
        self.assertIn("display", top)
        self.assertIn("quit", top)
        self.assertNotIn("ipsec", top.split("display")[0])
        nxt = self.shell.execute("display ?")
        self.assertIn("ip", nxt)
        self.assertIn("bgp", nxt)
        self.assertIn("路由", nxt)
        prefix = self.shell.execute("dis?")
        self.assertIn("display", prefix)
        self.assertNotIn("diagnose", prefix)
        cr = self.shell.execute("display ip routing-table ?")
        self.assertIn("vpn-instance", cr)
        self.assertIn("<cr>", cr)
        self.assertEqual(completions("user", "dis"), ["display"])
        self.assertIn("ip", completions("user", "display "))
        self.assertIn("bgp", completions("user", "display "))
        self.assertIn("route-static", completions("system", "ip route-"))
        self.assertIn("routing-table", completions("user", "display ip "))
        # 帮助查询不写入运行配置
        self.assertEqual(self.node.applied_cli, [])
        ambiguous = self.shell.execute("d")
        self.assertIn("不唯一", ambiguous)
        self.assertIn("display", help_text("user", "d?"))

    def test_vpn_routes_and_bgp_families_hit_frr(self):
        text = self.shell.run_lines([
            "system-view",
            "ip vpn-instance vpn1",
            "route-distinguisher 65001:1",
            "ipv4-family",
            "vpn-target 65001:1 both",
            "quit",
            "quit",
            "bgp 65001",
            "router-id 10.0.0.1",
            "peer 10.1.1.2 as-number 65002",
            "peer 10.1.1.2 ebgp-max-hop 10",
            "ipv4-family unicast",
            "network 10.9.0.0 24",
            "quit",
            "ipv4-family vpnv4",
            "peer 10.1.1.2 enable",
            "quit",
            "ipv4-family vpn-instance vpn1",
            "network 10.10.1.0 255.255.255.0",
            "import-route direct",
            "segment-routing ipv6 locator MAIN",
            "advertise l2vpn evpn",
            "quit",
            "l2vpn-family evpn",
            "peer 10.1.1.2 enable",
            "quit",
            "quit",
            "ip route-static vpn-instance vpn1 10.20.1.0 255.255.255.0 10.20.1.1 preference 100",
            "ip ip-prefix PFX index 10 permit 10.10.1.0 24 greater-equal 24 less-equal 32",
            "route-policy RP permit node 10",
            "if-match ip-prefix PFX",
            "apply local-preference 200",
            "quit",
            "interface GE0/0/1",
            "ip binding vpn-instance vpn1",
            "ospf enable 1 area 0.0.0.0",
            "vrrp vrid 1 virtual-ip 10.1.2.254",
            "return",
        ])
        self.assertNotIn("Error:", text, text)
        frr = self._frr()
        self.assertIn("address-family ipv4 vpn", frr)
        self.assertIn("neighbor 10.1.1.2 activate", frr)
        self.assertIn("router bgp 65001 vrf vpn1", frr)
        self.assertIn("network 10.10.1.0/24", frr)
        self.assertIn("redistribute connected", frr)
        self.assertIn("sid vpn export auto", frr)
        self.assertIn("rt vpn both 65001:1", frr)
        self.assertIn("address-family l2vpn evpn", frr)
        self.assertIn("advertise ipv4 unicast", frr)
        self.assertIn("neighbor 10.1.1.2 ebgp-multihop 10", frr)
        self.assertIn("ip route 10.20.1.0/24 10.20.1.1 100 vrf vpn1", frr)
        vpp = "\n".join(c[1] for c in self.node.backend.calls if c[0] == "vpp")
        self.assertIn("ip route add 10.20.1.0/24 via 10.20.1.1 table ", vpp)
        self.shell.execute("system-view")
        undone = self.shell.execute(
            "undo ip route-static vpn-instance vpn1 10.20.1.0 255.255.255.0 10.20.1.1"
        )
        self.assertNotIn("Error:", undone, undone)
        frr = self._frr()
        vpp = "\n".join(c[1] for c in self.node.backend.calls if c[0] == "vpp")
        self.assertIn("no ip route 10.20.1.0/24 10.20.1.1 100 vrf vpn1", frr)
        self.assertIn("ip route del 10.20.1.0/24 via 10.20.1.1 table ", vpp)
        self.assertIn("ip prefix-list PFX seq 10 permit 10.10.1.0/24 ge 24 le 32", frr)
        self.assertIn("route-map RP permit 10", frr)
        self.assertIn("match ip address prefix-list PFX", frr)
        self.assertIn("set local-preference 200", frr)
        self.assertIn("interface ge001 vrf vpn1", frr)
        self.assertIn("ip ospf area 0.0.0.0", frr)
        self.assertIn("vrrp 1 ip 10.1.2.254", frr)
        self.shell.execute("display ip routing-table vpn-instance vpn1")
        self.shell.execute("display bgp vpnv4 all routing-table")
        self.shell.execute("display bgp vpnv4 vpn-instance vpn1 routing-table")
        self.shell.execute("display bgp l2vpn evpn")
        self.shell.execute("dis bgp peer")
        self.shell.execute("display bgp peer verbose")
        self.shell.execute("display route-policy RP")
        self.shell.execute("display ip ip-prefix PFX")
        self.shell.execute("display segment-routing ipv6 locator MAIN")
        shown = [c[1] for c in self.node.backend.calls if c[0] == "vtysh"]
        flat = [" ".join(item) for item in shown]
        self.assertIn("show ip route vrf vpn1", flat)
        self.assertIn("show bgp ipv4 vpn", flat)
        self.assertIn("show bgp vrf vpn1 ipv4", flat)
        self.assertTrue(any("show bgp l2vpn evpn" in line for line in flat))
        self.assertIn("show bgp summary", flat)
        self.assertIn("show bgp neighbors", flat)
        self.assertIn("show route-map RP", flat)
        self.assertIn("show ip prefix-list PFX", flat)
        self.assertTrue(any(line.startswith("show segment-routing srv6 locator MAIN") for line in flat))

    def test_spec_off_stays_off_and_ipv6_bgp_is_gated(self):
        self.shell.execute("system-view")
        self.assertIn("否", self.shell.execute("ospfv3 1"))
        self.assertIn("否", self.shell.execute("tilfa enable"))
        self.assertIn("否", self.shell.execute("vpn-frr"))
        self.shell.execute("bgp 65001")
        denied = self.shell.execute("ipv6-family unicast")
        self.assertIn("否", denied)
        denied_peer = self.shell.execute("peer fd00:c::2 as-number 65002")
        self.assertIn("否", denied_peer)
        os.environ["NE_ENABLE"] = "ospfv3"
        try:
            node = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp(prefix="wb-ospf6-"))
            shell = Shell(node)
            text = shell.run_lines(["system-view", "ospfv3 1"])
            self.assertNotIn("Error:", text, text)
            frr = "\n".join(" ".join(c[1]) for c in node.backend.calls if c[0] == "frr")
            self.assertIn("router ospf6", frr)
            self.assertNotIn("router ospfv3", frr)
        finally:
            os.environ.pop("NE_ENABLE", None)
        os.environ["NE_ENABLE"] = "bgp4plus"
        try:
            node = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp(prefix="wb-bgp6-"))
            shell = Shell(node)
            text = shell.run_lines([
                "system-view",
                "bgp 65001",
                "ipv6-family unicast",
                "network 2001:db8:90:: 64",
                "quit",
                "peer fd00:c::2 as-number 65002",
            ])
            self.assertNotIn("Error:", text, text)
            frr = "\n".join(" ".join(c[1]) for c in node.backend.calls if c[0] == "frr")
            self.assertIn("address-family ipv6 unicast", frr)
            self.assertIn("network 2001:db8:90::/64", frr)
            self.assertIn("neighbor fd00:c::2 remote-as 65002", frr)
        finally:
            os.environ.pop("NE_ENABLE", None)


if __name__ == "__main__":
    unittest.main()
