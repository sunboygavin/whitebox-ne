"""不依赖守护进程的单元测试：国密、引擎、规格行、CLI 干跑。"""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ge_ne import gm
from ge_ne.backend import DryBackend
from ge_ne.bootstrap import lines
from ge_ne.cli import NeStoppedError, Shell, attach, ne_alive
from ge_ne.engine import AclRule, ApnInstance, DataEngine, IfitInstance
from ge_ne.node import Node
from ge_ne.profile import (
    APN_CAPACITY,
    IFIT_HEAD_CAPACITY,
    SECURITY_MODULES,
    SID_CAPACITY,
    load_profile,
)
from ge_ne.spec_rows import ROWS

# 这里的用例按演示出厂配置断言；生产缺省出厂配置为空（NE_BOOTSTRAP=empty）
os.environ.setdefault("NE_BOOTSTRAP", "demo")


def setUpModule():  # noqa: N802  两个用例文件一起跑时各用各的出厂配置
    os.environ["NE_BOOTSTRAP"] = "demo"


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
            "security-policy",
            "rule name r1",
            "source-zone trust",
            "destination-zone untrust",
            "source-address 10.1.1.0 24",
            "destination-address 10.9.0.0 mask 255.255.255.0",
            "service tcp",
            "action permit",
        ])
        self.assertNotIn("Error:", text, text)
        pol = node.srv6["policies"][0]
        self.assertEqual(pol["bsid"], "2001:db8:a::b1")
        self.assertEqual(pol["steer"], "10.20.1.0/24")
        self.assertEqual(node.ifs["GE0/0/0"]["bandwidth"], 1000000)
        rule = node.firewall["rules"][-1]
        self.assertEqual(rule["src"], ["10.1.1.0/24"])
        self.assertEqual(rule["dst"], ["10.9.0.0/24"])
        self.assertEqual(rule["service"], ["tcp"])
        self.assertIn("不支持", shell.execute("application http"))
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


class CliAttachTest(unittest.TestCase):
    def test_dead_ne_is_rejected_without_offline(self):
        with self.assertRaises(NeStoppedError):
            attach("__no_such_ne__")

    def test_ne_alive_uses_socket_not_pid(self):
        self.assertFalse(ne_alive({"vpp_sock": "", "frr": "__no_such_inst__"}))
        # 容器内 PID（如 supervisor_pid=1）不能作为判活依据
        self.assertFalse(ne_alive({"vpp_sock": "/tmp/__no_sock__.sock", "frr": "__no_such_inst__",
                                   "supervisor_pid": 1, "vpp_pid": 10}))
        d = tempfile.mkdtemp()
        sock_path = str(Path(d) / "vpp.sock")
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(sock_path)
        srv.listen(1)
        try:
            self.assertTrue(ne_alive({"vpp_sock": sock_path, "frr": "__no_such_inst__"}))
        finally:
            srv.close()


class InterleavedSessionsReplayTest(unittest.TestCase):
    """多个会话交错配置：回放记录要带上各自的视图上下文，重启（回放）后配置一份不少"""

    def test_interleaved_sessions_replay_identically(self):
        import difflib

        n = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp())
        a, b = Shell(n), Shell(n)
        seq = [(a, "system-view"), (b, "system-view"), (a, "interface GE0/0/0"), (b, "interface GE0/0/1"),
               (a, "description AAA"), (b, "description BBB"), (a, "interface GE0/0/2"), (a, "description CCC"),
               (b, "quit"), (b, "ospf 1 router-id 1.1.1.1"), (a, "mtu 1400"), (b, "area 0"),
               (b, "network 10.0.0.0 0.0.0.255"), (b, "quit"), (b, "quit"), (b, "bgp 100"),
               (b, "peer 1.1.1.2 as-number 200"), (a, "quit"), (a, "sysname ZZ"), (a, "return"), (b, "return")]
        for sh, c in seq:
            self.assertNotIn("Error", sh.execute(c), c)
        m = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp())
        r = Shell(m)
        out = r.run_lines(n.applied_cli) or ""
        self.assertNotIn("Error", out, "\n".join(n.applied_cli))
        c1 = Shell(n).execute("display current-configuration")
        c2 = r.execute("display current-configuration")
        self.assertEqual(c1, c2, "\n".join(difflib.unified_diff(c1.splitlines(), c2.splitlines(), lineterm="")))
        self.assertNotIn(" interface GE0/0/2", c1)  # 换接口的命令不能记成上一个接口的配置


class LifecycleContainerTest(unittest.TestCase):
    """容器网元从宿主机看：PID 是容器内编号，按 socket 判活（合入 2a25ae6 的判活思路）"""

    def _root(self, netns, sock):
        import json as _j

        d = Path(tempfile.mkdtemp())
        (d / "runtime.json").write_text(_j.dumps({"netns": netns, "vpp_sock": sock, "frr": "__none__",
                                                  "supervisor_pid": 1}))
        (d / "lifecycle.json").write_text(_j.dumps({"phase": "ready", "pid": 1}))
        return d

    def test_container_ne_alive_by_socket(self):
        from ge_ne import lifecycle

        d = tempfile.mkdtemp()
        sock_path = str(Path(d) / "vpp.sock")
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(sock_path)
        srv.listen(1)
        try:
            self.assertEqual(lifecycle.state(self._root(None, sock_path))["phase"], "ready")
            # 宿主机网元（有 netns）仍按 PID 判：PID 1 不是网元主程序 → 已停止
            self.assertEqual(lifecycle.state(self._root("cpe1", sock_path))["phase"], "stopped")
        finally:
            srv.close()
        self.assertEqual(lifecycle.state(self._root(None, sock_path))["phase"], "stopped")

    def test_offline_attach_is_read_only(self):
        import json as _j
        from unittest import mock

        root = Path(tempfile.mkdtemp())
        (root / "runtime.json").write_text(_j.dumps({"netns": None, "profile": "routing", "frr": "__none__",
                                                     "vpp_sock": "/tmp/__no_sock__", "datapath": "cpbridge"}))
        with mock.patch("ge_ne.lifecycle.root_of", return_value=root):
            sh = attach("offline-x", offline=True)
        self.assertTrue(getattr(sh, "offline", False))
        self.assertIn("sysname", sh.execute("display current-configuration"))
        out = sh.execute("system-view")
        self.assertTrue(out.startswith("Error"), out)


class CliDryTest(unittest.TestCase):
    def test_empty_line_does_not_crash(self):
        for blank in ("", "   ", "\t  ", "\n"):
            shell = Shell(Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp()))
            self.assertEqual(shell.execute(blank), "", repr(blank))
            self.assertEqual(shell.execute(blank, source="internal"), "", repr(blank))

    def test_repeated_commands_are_idempotent(self):
        """重复下发同一条配置（华为上幂等）不能在 current-configuration 里出现多份。"""
        node = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp())
        shell = Shell(node)
        for c in ["system-view", "ospf 1 router-id 1.1.1.1", "area 0", "network 10.0.0.0 0.0.0.255",
                  "network 10.0.0.0 0.0.0.255", "quit", "quit", "ospf 1", "area 0.0.0.0",
                  "network 10.0.0.0 0.0.0.255", "quit", "area 1", "network 20.0.0.0 0.0.0.255", "return",
                  "system-view", "bgp 65000", "peer 1.1.1.2 as-number 65001", "peer 1.1.1.2 as-number 65002",
                  "return"]:
            self.assertNotIn("Error", shell.execute(c), c)
        cfg = shell.execute("display current-configuration")
        self.assertEqual(cfg.count("network 10.0.0.0 0.0.0.255"), 1, cfg)
        self.assertEqual(cfg.count(" area "), 2, cfg)  # 0.0.0.0 和 0.0.0.1，不多出 "area 0"
        self.assertIn("area 0.0.0.1\n  network 20.0.0.0", cfg)
        self.assertEqual(cfg.count("peer 1.1.1.2 as-number"), 1, cfg)
        self.assertIn("peer 1.1.1.2 as-number 65002", cfg)

    def test_failed_commands_not_recorded_and_secondary_address(self):
        """带 ^ 定位的报错也是失败：不能进回放记录、不能出现在配置里。从地址 sub 与华为一致。"""
        node = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp())
        shell = Shell(node)
        for c in ["system-view", "interface GE0/0/1", "description A", "description B", "mtu 1400", "mtu 1500",
                  "ip address 10.1.1.1 255.255.255.0", "ip address 10.2.2.1 255.255.255.0 sub", "foo bar",
                  "isis cost abc", "quit", "ospf 1 router-id 1.1.1.1", "nonsense", "return"]:
            shell.execute(c)
        self.assertNotIn("foo", " ".join(node.applied_cli))
        self.assertNotIn("nonsense", " ".join(node.applied_cli))
        cfg = shell.execute("display current-configuration")
        for bad in ("foo", "nonsense", "isis cost abc", "description A", "mtu 1400"):
            self.assertNotIn(bad, cfg)
        self.assertIn(" ip address 10.2.2.1 255.255.255.0 sub", cfg)
        self.assertEqual(cfg.count(" description "), 1, cfg)
        shell.execute("system-view")
        shell.execute("interface GE0/0/1")
        self.assertIn("从地址", shell.execute("undo ip address 10.1.1.1 255.255.255.0"))
        self.assertEqual(shell.execute("undo ip address 10.2.2.1 255.255.255.0 sub"), "")
        self.assertEqual(shell.execute("undo description"), "")
        self.assertNotIn("description", shell.execute("display this"))

    def test_secrets_masked_in_logs(self):
        from ge_ne.aaa import mask_secret

        for ln in ("snmp-agent community read cipher NetRead@2026",
                   "snmp-agent target-host trap address udp-domain 1.1.1.1 params securityname NetRead@2026 v2c",
                   "snmp-agent usm-user v3 u1 authentication-mode sha2-256 cipher NetRead@2026",
                   "local-user a password irreversible-cipher NetRead@2026",
                   "pre-shared-key cipher NetRead@2026"):
            self.assertNotIn("NetRead@2026", mask_secret(ln), ln)

    def test_nonexistent_physical_port_rejected(self):
        node = Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp())
        node.phys_ports = ["GE0/0/0", "GE0/0/1"]
        shell = Shell(node)
        shell.execute("system-view")
        for bad in ("interface GE0/0/9", "interface GE0/0/9.100", "interface GigabitEthernet0/0/7"):
            out = shell.execute(bad)
            self.assertIn("不存在", out, bad)
            self.assertEqual(shell.view, "system", bad)
        self.assertEqual(shell.execute("interface GE0/0/1"), "")
        self.assertEqual(shell.view, "interface")

    def test_routing_bootstrap_and_security_gate(self):
        os.environ["NE_PROFILE"] = "routing"
        profile = load_profile("routing")
        root = tempfile.mkdtemp(prefix="wb-dry-")
        node = Node(profile, DryBackend(), root)
        shell = Shell(node)
        text = shell.run_lines(lines("routing", "legacy"))
        self.assertNotIn("Error:", text, text)
        self.assertIn("system-view", node.applied_cli)
        self.assertIn("ip route-static 10.9.0.0 255.255.255.0 10.1.1.2", node.running_config())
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
        self.assertIn("1", node.ipsec["ike_proposals"])
        self.assertEqual(node.ipsec["proposals"]["1"]["enc"], "aes-256")
        alg = shell.execute("diagnose alg ftp")
        self.assertIn("ftp", alg)
        ips = shell.execute("diagnose ips scan")
        self.assertIn("block", ips)


if __name__ == "__main__":
    unittest.main()


class CpbridgeNodeTest(unittest.TestCase):
    """FRR+VPP 合一模式：地址、路由、接口状态只配 FRR，由 zebra 经 VPP API 下发。"""

    def _shell(self):
        tmp = tempfile.mkdtemp()
        backend = DryBackend(datapath="cpbridge")
        node = Node(load_profile("routing"), backend, tmp)
        return Shell(node), backend

    def test_address_and_route_go_only_to_frr(self):
        sh, be = self._shell()
        for ln in ["system-view", "interface GE0/0/0", "ip address 10.0.0.1 255.255.255.0",
                   "shutdown", "undo shutdown", "quit",
                   "ip route-static 10.9.0.0 255.255.255.0 10.0.0.2"]:
            self.assertFalse(sh.execute(ln).startswith("Error"), ln)
        kinds = {c[0] for c in be.calls}
        self.assertNotIn("ip", kinds, "合一模式不应再配内核接口")
        vpp_lines = [c[1] for c in be.calls if c[0] == "vpp"]
        self.assertFalse(any("ip route add" in v or "ip address" in v for v in vpp_lines))
        frr = [" ".join(c[1]) for c in be.calls if c[0] == "frr"]
        self.assertTrue(any("ip address 10.0.0.1/24" in f for f in frr))
        self.assertTrue(any("shutdown" in f and "no shutdown" not in f for f in frr))
        self.assertTrue(any("ip route 10.9.0.0/24 10.0.0.2" in f for f in frr))

    def test_loopback_created_in_vpp_with_tag(self):
        sh, be = self._shell()
        sh.execute("system-view")
        sh.execute("interface LoopBack0")
        vpp_lines = [c[1] for c in be.calls if c[0] == "vpp"]
        self.assertIn("create loopback interface", vpp_lines)
        self.assertTrue(any(v.startswith("set interface tag loop0 loopb0") for v in vpp_lines))

    def test_subinterface_created_in_vpp(self):
        sh, be = self._shell()
        sh.execute("system-view")
        sh.execute("interface GE0/0/0.100")
        vpp_lines = [c[1] for c in be.calls if c[0] == "vpp"]
        self.assertIn("create sub-interfaces host-ge000 100", vpp_lines)

    def test_bgp_address_family_commands(self):
        sh, be = self._shell()
        for ln in ["system-view", "bgp 65001", "router-id 1.1.1.1", "peer 10.0.0.2 as-number 65002",
                   "ipv4-family unicast", "network 192.168.1.0 255.255.255.0", "import-route direct",
                   "quit", "bgp 65001"]:
            self.assertEqual(sh.execute(ln), "", ln)
        frr = [" ".join(c[1]) for c in be.calls if c[0] == "frr"]
        self.assertTrue(any("network 192.168.1.0/24" in f for f in frr))
        self.assertTrue(any("redistribute connected" in f for f in frr))
        self.assertEqual(sh.node.bgp["router_id"], "1.1.1.1", "再次进入 bgp 视图不应改 router-id")


class Srv6EvpnCliTest(unittest.TestCase):
    """L3EVPN over SRv6 华为命令：生成 zebra_vpp.conf 与 FRR 配置。"""

    def _shell(self):
        tmp = tempfile.mkdtemp()
        backend = DryBackend(datapath="cpbridge")
        node = Node(load_profile("routing"), backend, tmp)
        return Shell(node), backend, node

    def test_pe_be_te_config(self):
        sh, be, node = self._shell()
        lines = [
            "system-view",
            "interface LoopBack0", "ip address 1.1.1.1 255.255.255.255", "ipv6 address 2001:db8:ff::1 128", "quit",
            "isis 1", "network-entity 49.0001.0000.0000.0001.00", "is-level level-2", "ipv6 enable topology ipv6", "quit",
            "segment-routing ipv6", "encapsulation source-address 2001:db8:ff::1",
            "locator MAIN ipv6-prefix 2001:db8:a:: 64 static 16", "quit",
            "segment-list SL1", "index 10 sid ipv6 2001:db8:c::1", "quit",
            "srv6-te policy P1 endpoint 2001:db8:ff::3 color 101",
            "candidate-path preference 100", "segment-list SL1", "quit", "quit", "quit",
            "isis 1", "segment-routing ipv6 locator MAIN", "quit",
            "route-policy C101 permit node 10", "apply extcommunity color 0:101", "quit",
            "ip vpn-instance vpn1", "ipv4-family", "route-distinguisher 1.1.1.1:1",
            "vpn-target 100:1 both evpn", "import route-policy C101 evpn", "quit", "quit",
            "interface GE0/0/1", "ip binding vpn-instance vpn1", "ip address 10.10.1.1 255.255.255.0", "quit",
            "bgp 100", "router-id 1.1.1.1", "peer 3.3.3.3 as-number 100",
            "peer 3.3.3.3 connect-interface LoopBack0",
            "l2vpn-family evpn", "peer 3.3.3.3 enable", "quit",
            "ipv4-family vpn-instance vpn1", "import-route direct", "advertise l2vpn evpn",
            "segment-routing ipv6 locator MAIN evpn", "segment-routing ipv6 best-effort evpn",
            "segment-routing ipv6 traffic-engineer evpn", "quit",
        ]
        for ln in lines:
            out = sh.execute(ln)
            self.assertFalse((out or "").startswith("Error"), f"{ln}: {out}")
        conf = (Path(node.root) / "zebra_vpp.conf").read_text()
        self.assertIn("encap-source 2001:db8:ff::1", conf)
        self.assertIn("vrf vpn1 table 1001 mode te-be color 101", conf)
        self.assertIn("policy P1 color 101 endpoint 2001:db8:ff::3", conf)
        self.assertIn("candidate P1 preference 100 segments 2001:db8:c::1 weight 1", conf)
        frr = "\n".join(" | ".join(c[1]) for c in be.calls if c[0] == "frr")
        self.assertIn("router bgp 100 vrf vpn1", frr)
        self.assertIn("sid vpn export auto", frr)
        self.assertIn("nexthop vpn export 2001:db8:ff::1", frr)
        self.assertIn("encapsulation srv6", frr)
        self.assertIn("route-target import 100:1", frr)
        self.assertIn("neighbor 3.3.3.3 update-source 1.1.1.1", frr)
        self.assertIn("redistribute ipv6 static level-2 route-map SRV6-LOCATORS", frr)
        self.assertIn("set sr-te color 101", frr)
        vpp = [c[1] for c in be.calls if c[0] == "vpp"]
        self.assertIn("set interface ip table host-ge001 1001", vpp)
        self.assertIn("interface ge001 vrf vpn1 | ip address 10.10.1.1/24", frr)
        cfg = node.running_config()
        self.assertIn("srv6-te policy P1 endpoint 2001:db8:ff::3 color 101", cfg)
        self.assertIn(" ip binding vpn-instance vpn1", cfg)

    def test_p_end_sid(self):
        sh, be, node = self._shell()
        for ln in ["system-view", "segment-routing ipv6",
                   "locator P ipv6-prefix 2001:db8:c:: 64 static 16", "opcode ::1 end"]:
            self.assertFalse((sh.execute(ln) or "").startswith("Error"), ln)
        conf = (Path(node.root) / "zebra_vpp.conf").read_text()
        self.assertIn("local-sid 2001:db8:c::1 end", conf)


class FrrMapTest(unittest.TestCase):
    """FRR 全量命令的华为写法：? 合并显示、执行时还原成 FRR 命令。"""

    def _shell(self):
        backend = DryBackend(datapath="cpbridge")
        node = Node(load_profile("routing"), backend, tempfile.mkdtemp())
        return Shell(node), backend

    def test_generated_commands_render_to_frr(self):
        sh, be = self._shell()
        for ln in ["system-view", "ip ip-prefix PL seq 5 permit 10.0.0.0/8 le 24",
                   "bgp 100", "peer 3.3.3.3 as-number 100", "peer 3.3.3.3 route-limit 1000",
                   "l2vpn-family evpn", "peer 3.3.3.3 route-policy RP import"]:
            out = sh.execute(ln)
            self.assertFalse((out or "").startswith("Error"), f"{ln}: {out}")
        frr = [" | ".join(c[1]) for c in be.calls if c[0] == "frr"]
        self.assertTrue(any(f.endswith("ip prefix-list PL seq 5 permit 10.0.0.0/8 le 24") for f in frr), frr)
        self.assertTrue(any("router bgp 100 | neighbor 3.3.3.3 maximum-prefix 1000" in f for f in frr))
        self.assertTrue(any("address-family l2vpn evpn | neighbor 3.3.3.3 route-map RP in" in f for f in frr))

    def test_help_merges_native_and_generated(self):
        sh, _ = self._shell()
        sh.execute("system-view")
        sh.execute("bgp 100")
        text = sh.help("peer 3.3.3.3 ?")
        for kw in ("as-number", "connect-interface", "route-limit", "keep-all-routes", "reflect-client"):
            self.assertIn(kw, text)
        self.assertIn("display bgp l2vpn evpn ", sh.complete("dis bgp l2vpn ev"))


class VrpCliHelpTest(unittest.TestCase):
    def setUp(self):
        self.sh = Shell(Node(load_profile("routing"), DryBackend(), tempfile.mkdtemp()))

    def test_question_mark_lists_keywords(self):
        out = self.sh.execute("display ?")
        for kw in ("version", "ip", "ospf", "bgp", "interface", "current-configuration"):
            self.assertIn(kw, out)

    def test_partial_word_question_mark(self):
        out = self.sh.execute("dis?")
        self.assertIn("display", out)
        self.assertNotIn("system-view", out)

    def test_cr_and_params(self):
        out = self.sh.execute("display ip routing-table ?")
        self.assertIn("<cr>", out)
        self.assertIn("protocol", out)
        self.assertIn("<A.B.C.D>", out)

    def test_abbreviation_and_unknown(self):
        self.assertEqual(self.sh.execute("sys"), "")
        self.assertEqual(self.sh.view, "system")
        self.assertEqual(self.sh.execute("int GE0/0/0"), "")
        self.assertEqual(self.sh.execute("ip add 10.1.1.1 24"), "")
        self.assertIn("Unrecognized command", self.sh.execute("foo bar"))

    def test_parent_view_command_from_interface(self):
        self.sh.execute("system-view")
        self.sh.execute("interface GE0/0/0")
        # VRP：接口视图里直接敲系统视图命令，自动退到系统视图执行
        self.assertEqual(self.sh.execute("interface GE0/0/1"), "")
        self.assertEqual(self.sh.ctx["if"], "GE0/0/1")

    def test_tab_completion(self):
        self.assertEqual(self.sh.complete("dis ip routi"), ["display ip routing-table "])
        self.assertIn("display ip router-id ", self.sh.complete("dis ip rou"))

    def test_all_bootstrap_lines_are_in_command_tree(self):
        for prof in ("routing", "security"):
            sh = Shell(Node(load_profile(prof), DryBackend(), tempfile.mkdtemp()))
            for ln in lines(prof, "legacy") + lines(prof, "cpbridge"):
                out = sh.execute(ln)
                self.assertNotIn("Unrecognized command", out or "", f"{prof}: {ln}")


class MgmtPlaneTest(unittest.TestCase):
    """AAA、NETCONF 模型、ping/tracert 参数、静态路由、运维面配置（离线，不需要网元）。"""

    def _shell(self):
        tmp = tempfile.mkdtemp()
        node = Node(load_profile("routing"), DryBackend(datapath="cpbridge"), tmp)
        return Shell(node), node

    def test_aaa_password_hash_and_policy(self):
        from ge_ne import aaa

        h = aaa.hash_password("Abc@12345")
        self.assertTrue(aaa.is_hash(h))
        self.assertTrue(aaa.verify_password("Abc@12345", h))
        self.assertFalse(aaa.verify_password("abc@12345", h))
        self.assertTrue(aaa.password_policy("short"))
        self.assertTrue(aaa.password_policy("alllowercase"))
        self.assertTrue(aaa.password_policy("Admin@123", "admin"))
        self.assertEqual(aaa.password_policy("Good@Pass1", "ops"), "")
        self.assertTrue(aaa.level_allows(1, "display version", "user"))
        self.assertFalse(aaa.level_allows(1, "system-view", "user"))
        self.assertTrue(aaa.level_allows(2, "system-view", "user"))
        self.assertFalse(aaa.level_allows(2, "aaa", "system"))
        self.assertTrue(aaa.level_allows(0, "ping 1.1.1.1", "user"))

    def test_local_user_stored_as_cipher(self):
        sh, node = self._shell()
        out = sh.run_lines(["system-view", "aaa", "local-user op1 password irreversible-cipher Op@123456",
                            "local-user op1 service-type ssh", "local-user op1 privilege level 3"])
        self.assertNotIn("Error", out)
        rc = node.running_config()
        self.assertIn("local-user op1 password irreversible-cipher $1w$", rc)
        self.assertNotIn("Op@123456", rc)
        self.assertNotIn("Op@123456", " ".join(node.applied_cli))
        audit = (node.root / "audit.log").read_text(encoding="utf-8")
        self.assertNotIn("Op@123456", audit)

    def test_ping_tracert_parse(self):
        from ge_ne import diag

        o = diag.parse_ping(["-vpn-instance", "vpn1", "-a", "10.1.1.1", "-c", "3", "-s", "200", "-h", "9", "-f", "10.2.2.2"])
        self.assertEqual((o["vpn"], o["src"], o["count"], o["size"], o["ttl"], o.get("df")), ("vpn1", "10.1.1.1", 3, 200, 9, True))
        self.assertTrue(diag.parse_ping(["ipv6", "2001:db8::1"])["ipv6"])
        with self.assertRaises(diag.DiagError):
            diag.parse_ping(["-c", "0", "1.1.1.1"])
        with self.assertRaises(diag.DiagError):
            diag.parse_ping(["-x", "1.1.1.1"])
        t = diag.parse_tracert(["-f", "2", "-m", "5", "-w", "100", "3.3.3.3"])
        self.assertEqual((t["first"], t["max"], t["timeout"]), (2, 5, 100))

    def test_cmdtree_option_sets(self):
        from ge_ne import cmdtree

        for line in ("ping -vpn-instance vpn1 -a 10.1.1.1 -c 3 10.2.2.2", "ping ipv6 -c 2 2001:db8::1",
                     "tracert -m 5 -w 1000 3.3.3.3", "ip route-static vpn-instance v 10.0.0.0 8 10.1.1.1 preference 70 tag 3",
                     "ip route-static 0.0.0.0 0 NULL0"):
            view = "system" if line.startswith("ip ") else "user"
            m = cmdtree.walk(view, line.split())
            self.assertTrue(m.ok and m.node.terminal, line)
        self.assertFalse(cmdtree.walk("user", "ping -c 3".split()).node.terminal)

    def test_static_route_vpn_and_format(self):
        sh, node = self._shell()
        out = sh.run_lines(["system-view", "ip vpn-instance v1", "ipv4-family", "route-distinguisher 1:1", "quit", "quit",
                            "ip route-static vpn-instance v1 192.168.0.0 255.255.0.0 10.10.1.10 preference 70 description to-ce",
                            "ip route-static 0.0.0.0 0 10.0.0.1", "ip route-static 10.9.0.0 24 NULL0"])
        self.assertNotIn("Error", out)
        rc = node.running_config()
        self.assertIn("ip route-static vpn-instance v1 192.168.0.0 255.255.0.0 10.10.1.10 preference 70 description to-ce", rc)
        self.assertIn("ip route-static 0.0.0.0 0.0.0.0 10.0.0.1", rc)
        self.assertIn("ip route-static 10.9.0.0 255.255.255.0 NULL0", rc)
        frr = repr(node.backend.calls)
        self.assertIn("ip route 192.168.0.0/16 10.10.1.10 70 vrf v1", frr)
        self.assertIn("ip route 10.9.0.0/24 blackhole 60", frr)
        out = sh.run_lines(["undo ip route-static 10.9.0.0 24"])
        self.assertNotIn("NULL0", node.running_config())

    def test_netconf_model_diff_and_filter(self):
        import xml.etree.ElementTree as ET
        from ge_ne import netconf as nc

        state = {"sysname": "R1", "ifs": {"GE0/0/0": {"ipv4": "10.0.0.1/24", "admin_up": True}},
                 "routes": [{"family": "ipv4", "cidr": "1.1.1.0/24", "nh": "10.0.0.2"}]}
        m = nc.model_from_state(state)
        cfg = ET.fromstring(
            f'<config xmlns="{nc.NS_BASE}"><system xmlns="{nc.NS_SYS}"><hostname>R2</hostname></system>'
            f'<interfaces xmlns="{nc.NS_IF}"><interface><name>LoopBack5</name><description>x</description>'
            f'<ipv4 xmlns="{nc.NS_IP}"><address><ip>5.5.5.5</ip><prefix-length>32</prefix-length></address></ipv4>'
            f'</interface></interfaces></config>')
        new = nc.apply_config(m, cfg, "merge")
        cmds = nc.diff_to_cli(m, new)
        self.assertEqual(cmds[0], "sysname R2")
        self.assertIn("ip address 5.5.5.5 255.255.255.255", cmds)
        bad = ET.fromstring(f'<config xmlns="{nc.NS_BASE}"><interfaces xmlns="{nc.NS_IF}"><interface><name>GE0/0/0</name>'
                            f'<ipv4 xmlns="{nc.NS_IP}"><address><ip>999.1.1.1</ip><prefix-length>24</prefix-length>'
                            f'</address></ipv4></interface></interfaces></config>')
        with self.assertRaises(nc.RpcError) as cm:
            nc.apply_config(m, bad, "merge")
        self.assertEqual(cm.exception.tag, "invalid-value")
        data = ET.Element("data")
        nc.model_to_xml(new, data)
        flt = ET.fromstring(f'<filter><interfaces xmlns="{nc.NS_IF}"><interface><name>LoopBack5</name></interface></interfaces></filter>')
        res = ET.tostring(nc.subtree_filter(data, flt), encoding="unicode")
        self.assertIn("LoopBack5", res)
        self.assertNotIn("GE0/0/0", res)
        self.assertNotIn("hostname", res)

    def test_oam_snmp_cipher_and_display(self):
        sh, node = self._shell()
        out = sh.run_lines(["system-view", "snmp-agent community read public"])
        self.assertIn("Error", out)
        out = sh.run_lines(["snmp-agent sys-info version v2c v3", "snmp-agent community read WbRead@2026",
                            "snmp-agent usm-user v3 u1 authentication-mode sha Auth@12345",
                            "info-center loghost 192.0.2.1 facility local5 level warning",
                            "ntp-service unicast-server 192.0.2.2"])
        self.assertNotIn("Error", out)
        rc = node.running_config()
        self.assertIn("snmp-agent community read cipher %^%#", rc)
        self.assertNotIn("WbRead@2026", rc)
        self.assertNotIn("WbRead@2026", " ".join(node.applied_cli))
        self.assertIn("info-center loghost 192.0.2.1 facility local5 level warning", rc)
        self.assertIn("ntp-service unicast-server 192.0.2.2", rc)
        # 回放密文配置仍能还原明文
        from ge_ne import oam

        line = next(l for l in node.applied_cli if l.startswith("snmp-agent community"))
        self.assertEqual(oam.decrypt(node.root, line.split()[-1]), "WbRead@2026")

    def test_display_pipe_and_sections(self):
        sh, node = self._shell()
        sh.run_lines(["system-view", "interface LoopBack0", "ip address 1.1.1.1 32", "quit", "isis 1",
                      "network-entity 49.0001.0000.0000.0001.00", "cost-style wide", "quit",
                      "interface LoopBack0", "isis enable 1", "isis cost 20", "return"])
        out = sh.execute("display current-configuration | include ^isis")
        self.assertEqual(out.strip(), "isis 1")
        out = sh.execute("display current-configuration interface LoopBack0")
        self.assertIn("isis cost 20", out)
        self.assertIn("isis enable 1", out)
        out = sh.execute("display current-configuration configuration isis")
        self.assertIn("cost-style wide", out)
        self.assertTrue(sh.execute("display current-configuration | count").startswith("Total lines:"))


class IpsecCliTest(unittest.TestCase):
    """IPsec（IKEv2，隧道接口）：华为命令 → VPP ikev2/ipip 下发、运行配置、密钥不落明文"""

    def _shell(self, profile="security"):
        tmp = tempfile.mkdtemp()
        backend = DryBackend(datapath="cpbridge")
        node = Node(load_profile(profile), backend, tmp)
        return Shell(node), backend

    CFG = ["system-view",
           "interface GE0/0/0", "ip address 192.0.2.1 255.255.255.0", "quit",
           "ike proposal 10", "encryption-algorithm aes-256", "authentication-algorithm sha2-256", "dh group14",
           "quit",
           "ike peer HQ", "undo version 1", "pre-shared-key cipher Test@123", "ike-proposal 10",
           "remote-address 192.0.2.2", "dpd type periodic", "dpd idle-time 10", "quit",
           "ipsec proposal P1", "esp authentication-algorithm sha2-256", "esp encryption-algorithm aes-gcm-256",
           "quit",
           "ipsec profile PF1", "ike-peer HQ", "proposal P1", "quit",
           "interface Tunnel1", "ip address 172.16.0.1 255.255.255.252", "tunnel-protocol ipsec",
           "source GE0/0/0", "destination 192.0.2.2", "ipsec profile PF1", "quit",
           "ip route-static 10.2.0.0 255.255.255.0 Tunnel1"]

    def test_config_programs_vpp(self):
        sh, be = self._shell()
        for ln in self.CFG:
            out = sh.execute(ln)
            self.assertFalse(out.startswith("Error"), f"{ln}: {out}")
        vpp = [c[1] for c in be.calls if c[0] == "vpp"]
        self.assertIn("create ipip tunnel src 192.0.2.1 dst 192.0.2.2 instance 1", vpp)
        self.assertIn("set interface tag ipip1 tun1", vpp)
        self.assertIn("ikev2 profile add tun1", vpp)
        self.assertIn("ikev2 profile set tun1 tunnel ipip1", vpp)
        self.assertIn("ikev2 profile set tun1 auth shared-key-mic string Test@123", vpp)
        self.assertIn("ikev2 profile set tun1 ike-crypto-alg aes-cbc 256 ike-integ-alg hmac-sha2-256-128 "
                      "ike-dh modp-2048", vpp)
        self.assertIn("ikev2 profile set tun1 esp-crypto-alg aes-gcm-16 256", vpp)
        self.assertIn("ikev2 profile set tun1 responder host-ge000 192.0.2.2", vpp)
        self.assertIn("ikev2 set liveness 10 3", vpp)
        frr = [" ".join(c[1]) for c in be.calls if c[0] == "frr"]
        self.assertTrue(any("interface tun1" in f and "ip address 172.16.0.1/30" in f for f in frr))
        self.assertTrue(any("ip route 10.2.0.0/24 tun1" in f for f in frr), frr[-3:])

    def test_running_config_and_secret(self):
        sh, be = self._shell()
        for ln in self.CFG:
            sh.execute(ln)
        rc = sh.execute("display current-configuration")
        for want in ("ike proposal 10", "ike peer HQ", " ike-proposal 10", " remote-address 192.0.2.2",
                     "ipsec proposal P1", " esp encryption-algorithm aes-gcm-256", "ipsec profile PF1",
                     " ike-peer HQ", "interface Tunnel1", " tunnel-protocol ipsec", " source GE0/0/0",
                     " destination 192.0.2.2", " ipsec profile PF1"):
            self.assertIn(want, rc)
        self.assertNotIn("Test@123", rc)
        self.assertIn(" pre-shared-key cipher %^%#", rc)
        state = (sh.node.root / "state.json").read_text(encoding="utf-8")
        self.assertNotIn("Test@123", state, "state.json 与命令回放里不能有明文预共享密钥")
        audit = (sh.node.root / "audit.log").read_text(encoding="utf-8")
        self.assertNotIn("Test@123", audit)
        # 回放：密文命令能在另一台（同一密钥目录）还原
        sh2 = Shell(Node(load_profile("security"), DryBackend(datapath="cpbridge"), str(sh.node.root)))
        for ln in sh.node.applied_cli:
            out = sh2.execute(ln)
            self.assertFalse(out.startswith("Error"), f"{ln}: {out}")
        self.assertEqual(sh2.node.ipsec["ike_peers"]["HQ"]["remote"], "192.0.2.2")

    def test_rejects_weak_and_unsupported(self):
        sh, _ = self._shell()
        sh.execute("system-view")
        sh.execute("ike proposal 1")
        self.assertTrue(sh.execute("encryption-algorithm des").lstrip(" ^\n").startswith("Error"))
        self.assertTrue(sh.execute("dh group1").lstrip(" ^\n").startswith("Error"))
        sh.execute("quit")
        sh.execute("ike peer A")
        self.assertTrue(sh.execute("version 1").lstrip(" ^\n").startswith("Error"))
        self.assertTrue(sh.execute("ike-proposal 55").lstrip(" ^\n").startswith("Error"))
        self.assertTrue(sh.execute("pre-shared-key simple has space").lstrip(" ^\n").startswith("Error"))
        sh.execute("quit")
        sh.execute("ipsec proposal X")
        self.assertTrue(sh.execute("transform ah").lstrip(" ^\n").startswith("Error"))
        sh.execute("quit")
        sh.execute("ipsec profile Y")
        self.assertTrue(sh.execute("pfs dh-group14").lstrip(" ^\n").startswith("Error"))
        self.assertTrue(sh.execute("ike-peer NOPE").lstrip(" ^\n").startswith("Error"))

    def test_reference_protection_and_delete(self):
        sh, be = self._shell()
        for ln in self.CFG:
            sh.execute(ln)
        self.assertTrue(sh.execute("undo ipsec profile PF1").lstrip(" ^\n").startswith("Error"))
        self.assertTrue(sh.execute("undo ike peer HQ").lstrip(" ^\n").startswith("Error"))
        self.assertTrue(sh.execute("undo ike proposal 10").lstrip(" ^\n").startswith("Error"))
        self.assertFalse(sh.execute("undo ip route-static 10.2.0.0 255.255.255.0 Tunnel1").lstrip(" ^\n").startswith("Error"))
        self.assertEqual(sh.execute("undo interface Tunnel1"), "")
        vpp = [c[1] for c in be.calls if c[0] == "vpp"]
        self.assertIn("ikev2 profile del tun1", vpp)
        self.assertFalse(sh.execute("undo ipsec profile PF1").lstrip(" ^\n").startswith("Error"))

    def test_gre_tunnel(self):
        sh, be = self._shell("routing")
        for ln in ["system-view", "interface GE0/0/1", "ip address 198.51.100.1 255.255.255.0", "quit",
                   "interface Tunnel2", "tunnel-protocol gre", "source 198.51.100.1", "destination 198.51.100.9",
                   "ip address 172.16.9.1 255.255.255.252"]:
            out = sh.execute(ln)
            self.assertFalse(out.startswith("Error"), f"{ln}: {out}")
        vpp = [c[1] for c in be.calls if c[0] == "vpp"]
        self.assertIn("create gre tunnel src 198.51.100.1 dst 198.51.100.9 instance 2", vpp)
        self.assertIn("set interface tag gre2 tun2", vpp)
        self.assertTrue(sh.execute("ipsec profile X").lstrip(" ^\n").startswith("Error"))

    def test_routing_profile_requires_module(self):
        sh, _ = self._shell("routing")
        sh.execute("system-view")
        self.assertIn("未启用", sh.execute("ike proposal 10"))


class FirewallTest(unittest.TestCase):
    """安全区域/安全策略/NAT：华为命令 → VPP acl-plugin（permit+reflect）与 nat44-ed"""

    CFG = ["system-view",
           "interface GE0/0/0", "ip address 192.0.2.11 255.255.255.0", "quit",
           "interface GE0/0/1", "ip address 10.1.0.1 255.255.255.0", "quit",
           "ip route-static 10.8.0.0 255.255.0.0 10.1.0.254",
           "firewall zone trust", "add interface GE0/0/1", "quit",
           "firewall zone untrust", "add interface GE0/0/0", "quit",
           "security-policy",
           "rule name lan-web", "source-zone trust", "destination-zone untrust", "service http",
           "service https", "service icmp", "action permit", "quit",
           "rule name web-in", "source-zone untrust", "destination-zone trust",
           "destination-address 10.1.0.10 32", "service protocol tcp destination-port 80", "action permit", "quit",
           "quit",
           "interface GE0/0/0", "nat outbound 2000",
           "nat server protocol tcp global current-interface 8080 inside 10.1.0.10 80", "quit"]

    def _shell(self):
        node = Node(load_profile("security"), DryBackend(datapath="cpbridge"), tempfile.mkdtemp())
        return Shell(node), node.backend

    def test_compile_and_program(self):
        sh, be = self._shell()
        for ln in self.CFG:
            out = sh.execute(ln)
            self.assertNotIn("Error", out, f"{ln}: {out}")
        from ge_ne import firewall

        acls = firewall.compile_acls(sh.node)
        self.assertEqual(set(acls), {"GE0/0/1"}, "在高优先级一侧（trust）接口上执行，WAN 口留给 NAT")
        in_rules = acls["GE0/0/1"]["in"]
        out_rules = acls["GE0/0/1"]["out"]
        # trust 网段 = 直连 + 静态路由；去往 trust 自己的不管
        # 前 5 条放行 ND（ICMPv6 133-137），接着才是 IPv4 区域规则
        self.assertTrue(all(" proto 58 " in x for x in in_rules[:5]))
        self.assertEqual(in_rules[5:7], ["permit src 0.0.0.0/0 dst 10.1.0.0/24", "permit src 0.0.0.0/0 dst 10.8.0.0/16"])
        self.assertIn("permit+reflect src 0.0.0.0/0 dst 0.0.0.0/0 proto 6 sport 0-65535 dport 80-80", in_rules)
        self.assertIn("deny src 0.0.0.0/0 dst 0.0.0.0/0", in_rules)
        self.assertLess(in_rules.index("permit+reflect src 0.0.0.0/0 dst 0.0.0.0/0 proto 1"),
                        in_rules.index("deny src 0.0.0.0/0 dst 0.0.0.0/0"))
        self.assertIn("permit+reflect src 0.0.0.0/0 dst 10.1.0.10/32 proto 6 sport 0-65535 dport 80-80", out_rules)
        self.assertIn("deny src 0.0.0.0/0 dst 0.0.0.0/0", out_rules)
        self.assertIn("permit src 0.0.0.0/0 dst 0.0.0.0/0", out_rules)
        self.assertEqual(out_rules[-1], "permit src ::/0 dst ::/0")
        vpp = [c[1] for c in be.calls if c[0] == "vpp"]
        self.assertTrue(any(v.startswith("set acl-plugin interface host-ge001 input acl") for v in vpp))
        self.assertTrue(any(v.startswith("set acl-plugin interface host-ge001 output acl") for v in vpp))
        self.assertIn("nat44 plugin enable sessions 64000", vpp)
        self.assertIn("set interface nat44 out host-ge000 output-feature", vpp)
        self.assertIn("nat44 add interface address host-ge000", vpp)
        self.assertIn("nat44 add static mapping tcp local 10.1.0.10 80 external host-ge000 8080", vpp)

    def test_idempotent_and_running_config(self):
        sh, be = self._shell()
        for ln in self.CFG:
            sh.execute(ln)
        n = len(be.calls)
        sh.execute("interface GE0/0/1")
        sh.execute("description lan")
        sh.execute("quit")
        acl_calls = [c for c in be.calls[n:] if c[0] == "vpp" and "acl" in c[1]]
        self.assertEqual(acl_calls, [], "无关改动不应重下发 ACL")
        rc = sh.execute("display current-configuration")
        for want in ("firewall zone trust", " add interface GE0/0/1", "security-policy", " rule name lan-web",
                     "  service http", "  service protocol tcp destination-port 80", "  action permit",
                     " nat outbound 2000", " nat server protocol tcp global current-interface 8080 inside 10.1.0.10 80"):
            self.assertIn(want, rc)
        # 回放还原
        sh2 = Shell(Node(load_profile("security"), DryBackend(datapath="cpbridge"), tempfile.mkdtemp()))
        for ln in sh.node.applied_cli:
            out = sh2.execute(ln)
            self.assertNotIn("Error", out, ln)
        self.assertEqual(firewall_rules(sh2), firewall_rules(sh))

    def test_errors(self):
        sh, _ = self._shell()
        sh.execute("system-view")
        self.assertIn("Error", sh.execute("undo firewall zone trust"))
        sh.execute("firewall zone mine")
        self.assertIn("Error", sh.execute("add interface GE0/0/1"), "没设优先级不能加接口")
        self.assertIn("Error", sh.execute("set priority 85"), "优先级不能与 trust 冲突")
        sh.execute("quit")
        sh.execute("interface GE0/0/0")
        self.assertIn("Error", sh.execute("nat outbound 2000 address-group 9"))


def firewall_rules(sh):
    return [(r["name"], r["src_zone"], r["dst_zone"], r["src"], r["dst"], r["service"], r["action"])
            for r in sh.node.firewall["rules"]]


class LldpVrrpTest(unittest.TestCase):
    def test_lldp_and_vrrp_program_vpp(self):
        node = Node(load_profile("routing"), DryBackend(datapath="cpbridge"), tempfile.mkdtemp())
        sh = Shell(node)
        for ln in ["system-view", "sysname R1", "interface LoopBack0", "ip address 1.1.1.1 255.255.255.255", "quit",
                   "interface GE0/0/0", "description to-core", "quit",
                   "interface GE0/0/1", "ip address 10.1.0.2 255.255.255.0",
                   "vrrp vrid 1 virtual-ip 10.1.0.254", "vrrp vrid 1 priority 120",
                   "vrrp vrid 1 track interface GE0/0/0 reduced 30", "undo lldp enable", "quit",
                   "lldp enable"]:
            out = sh.execute(ln)
            self.assertNotIn("Error", out, f"{ln}: {out}")
        vpp = [c[1] for c in node.backend.calls if c[0] == "vpp"]
        self.assertIn("set lldp system-name R1 tx-interval 30 tx-hold 4", vpp)
        self.assertIn("set interface lldp host-ge000 port-desc to-core mgmt-ip4 1.1.1.1", vpp)
        self.assertIn("set interface lldp host-ge001 disable", vpp)
        self.assertIn("vrrp vr add host-ge001 vr_id 1 priority 120 interval 100 accept_mode 10.1.0.254", vpp)
        self.assertIn("vrrp proto start host-ge001 vr_id 1", vpp)
        rc = sh.execute("display current-configuration")
        for want in ("lldp enable", " vrrp vrid 1 virtual-ip 10.1.0.254", " vrrp vrid 1 priority 120",
                     " vrrp vrid 1 track interface GE0/0/0 reduced 30", " undo lldp enable"):
            self.assertIn(want, rc)
        sh.execute("interface GE0/0/1")
        self.assertIn("Error", sh.execute("vrrp vrid 2 virtual-ip 192.168.9.1"), "虚地址必须与接口同网段")
        self.assertIn("Error", sh.execute("vrrp vrid 3 priority 50"), "备份组不存在")
