"""基础网元行为：融合后的唯一运行配置、管理通道、启动与登录。复用 tools/ne_behavior_check.py 的检查项。"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("NE_BOOTSTRAP", "empty")


def setUpModule():  # noqa: N802  两个用例文件一起跑时各用各的出厂配置
    os.environ["NE_BOOTSTRAP"] = "empty"

_spec = importlib.util.spec_from_file_location("ne_behavior_check", ROOT / "tools" / "ne_behavior_check.py")
chk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chk)


class BehaviorChecks(unittest.TestCase):
    pass


def _make(fn):
    def test(self):
        ok, detail = fn()
        self.assertTrue(ok, detail)

    return test


for _i, (_group, _title, _fn) in enumerate(chk.CHECKS):
    setattr(BehaviorChecks, f"test_{_i:02d}_{_fn.__name__}", _make(_fn))


class BusTest(unittest.TestCase):
    def setUp(self):
        from ge_ne import hub

        self.hub = hub
        self.root = tempfile.mkdtemp(prefix="wb-bus-")
        self.node = chk._boot(self.root)
        self.h = hub.register("bus-test", self.node)
        hub.serve(self.h)

    def tearDown(self):
        self.hub.unregister("bus-test")

    def test_interactive_confirm_over_bus(self):
        r = self.hub.connect(Path(self.root))
        try:
            r.interactive = True
            r.execute("system-view")
            r.execute("sysname BUS-1")
            r.execute("return")
            r.execute("save")
            self.assertIn("[Y/N]", r.prompt())
            out = r.execute("y")
            self.assertNotIn("Error", out)
            self.assertEqual(r.prompt(), "<BUS-1>")
            self.assertTrue((Path(self.root) / "startup-config.json").read_text().find("BUS-1") >= 0)
        finally:
            r.close()

    def test_help_and_complete_over_bus(self):
        r = self.hub.connect(Path(self.root))
        try:
            self.assertIn("display", r.help("?"))
            self.assertTrue(any(c.startswith("display") for c in r.complete("disp")))
        finally:
            r.close()

    def test_sessions_keep_own_view(self):
        a = self.hub.connect(Path(self.root))
        b = self.hub.connect(Path(self.root))
        try:
            a.execute("system-view")
            self.assertTrue(a.prompt().startswith("["))
            self.assertTrue(b.prompt().startswith("<"))
        finally:
            a.close()
            b.close()

    def test_level_enforced_over_bus(self):
        r = self.hub.connect(Path(self.root))
        try:
            r.level = 1
            out = r.execute("system-view")
            self.assertIn("Error", out)
        finally:
            r.close()

    def test_socket_is_private(self):
        mode = os.stat(Path(self.root) / "mgmt.sock").st_mode & 0o777
        self.assertEqual(mode, 0o600)


class StartupConfigTest(unittest.TestCase):
    def test_corrupt_startup_falls_back_to_backup(self):
        from ge_ne.cli import Shell
        from ge_ne.startup import load_startup

        root = tempfile.mkdtemp(prefix="wb-sc-")
        n = chk._boot(root)
        Shell(n).run_lines(["system-view", "sysname FIRST", "return", "save"])
        Shell(n).run_lines(["system-view", "sysname SECOND", "return", "save"])
        p = Path(root) / "startup-config.json"
        p.write_text('{"applied_cli": [', encoding="utf-8")  # 模拟保存时掉电写坏
        data = load_startup(Path(root), n)
        self.assertIn("sysname FIRST", "\n".join(data.get("applied_cli") or []))
        self.assertIn("startup-config-corrupt", (Path(root) / "alarms.json").read_text(encoding="utf-8")
                      if (Path(root) / "alarms.json").exists() else str(getattr(n, "alarms", "")))

    def test_reset_saved_configuration_removes_backup(self):
        from ge_ne.cli import Shell
        from ge_ne.startup import load_startup

        root = tempfile.mkdtemp(prefix="wb-sc-")
        n = chk._boot(root)
        Shell(n).run_lines(["save", "save", "reset saved-configuration"])
        self.assertEqual(load_startup(Path(root), n), {})


class LifecycleTest(unittest.TestCase):
    def test_wait_ready_times_out_when_main_program_absent(self):
        from ge_ne import lifecycle

        root = Path(tempfile.mkdtemp(prefix="wb-lc-"))
        self.assertEqual(lifecycle.state(root)["phase"], "absent")
        t0 = time.time()
        st = lifecycle.wait_ready(root, 1, interval=0.2)
        self.assertNotEqual(st["phase"], "ready")
        self.assertLess(time.time() - t0, 5)

    def test_reboot_refused_when_not_ready(self):
        from ge_ne import lifecycle

        root = Path(tempfile.mkdtemp(prefix="wb-lc-"))
        self.assertTrue(lifecycle.request_reboot(root))


class SessionTest(unittest.TestCase):
    """统一会话表、free user-interface、configuration exclusive（经管理通道，相当于多个 Console 同时登录）"""

    def setUp(self):
        from ge_ne import hub

        self.hub = hub
        self.root = tempfile.mkdtemp(prefix="wb-sess-")
        self.node = chk._boot(self.root)
        self.h = hub.register("sess-test", self.node)
        hub.serve(self.h)
        self.opened = []

    def tearDown(self):
        for r in self.opened:
            r.close()
        self.hub.unregister("sess-test")

    def _login(self, user="admin"):
        r = self.hub.connect(Path(self.root))
        r.user = user
        r.session = ("con", os.getpid())
        r.prompt()  # 第一个带会话号的请求登记会话
        self.opened.append(r)
        return r

    def test_display_users_lists_all_and_marks_self(self):
        a, b = self._login("alice"), self._login("bob")
        out = a.execute("display users")
        self.assertIn("CON 0", out)
        self.assertIn("CON 1", out)
        mine = [ln for ln in out.splitlines() if ln.startswith("+")]
        self.assertEqual(len(mine), 1)
        self.assertIn("alice", mine[0])

    def test_lock_blocks_other_sessions(self):
        a, b = self._login("alice"), self._login("bob")
        self.assertIn("锁定", a.execute("configuration exclusive"))
        out = b.execute("system-view")
        self.assertIn("locked by other user", out)
        self.assertIn("alice", out)
        self.assertIn("locked by other user", b.execute("save"))
        self.assertNotIn("Error", b.execute("display version"))  # 查看不受影响
        self.assertIn("alice", b.execute("display configuration-occupied user"))
        self.assertIn("Error", b.execute("undo configuration exclusive"))  # 不是锁定者不能解
        a.execute("system-view")
        self.assertNotIn("Error", a.execute("sysname LOCKED-BY-A"))
        a.execute("return")
        a.execute("undo configuration exclusive")
        b.execute("system-view")
        self.assertNotIn("Error", b.execute("sysname FREE-AGAIN"))

    def test_lock_released_when_holder_leaves(self):
        a, b = self._login("alice"), self._login("bob")
        a.execute("configuration exclusive")
        a.close()
        self.opened.remove(a)
        for _ in range(50):
            if self.h.cfg_holder() is None:
                break
            time.sleep(0.05)
        self.assertNotIn("Error", b.execute("system-view"))

    def test_session_already_in_system_view_is_blocked(self):
        a, b = self._login("alice"), self._login("bob")
        b.execute("system-view")
        a.execute("configuration exclusive")
        self.assertIn("locked by other user", b.execute("sysname X"))
        self.assertEqual(b.execute("quit"), "")  # 退出视图不拦

    def test_free_user_interface(self):
        a, b = self._login("alice"), self._login("bob")
        self.assertIn("Error", a.execute("free user-interface console 0"))  # 不能踢自己
        b.execute("configuration exclusive")
        a.interactive = True
        a.execute("free user-interface console 1")
        self.assertIn("[Y/N]", a.prompt())
        self.assertIn("强制下线", a.execute("y"))
        with self.assertRaises(ConnectionError):
            for _ in range(20):
                b.prompt()
                time.sleep(0.05)
        self.assertIsNone(self.h.cfg_holder())  # 被踢的人持有的锁随之释放
        self.assertNotIn("CON 1", a.execute("display users"))
        audit = (Path(self.root) / "audit.log").read_text(encoding="utf-8") if (Path(self.root) / "audit.log").exists() else ""
        self.assertIn("free user-interface", audit + "".join(
            p.read_text(encoding="utf-8") for p in Path(self.root).glob("audit*")))

    def test_free_needs_management_level(self):
        a, b = self._login("alice"), self._login("bob")
        a.level = 2
        self.assertIn("Error", a.execute("free user-interface console 1"))
        self.assertIn("Error", a.execute("configuration exclusive"))

    def test_lock_not_in_config_record(self):
        a = self._login("alice")
        a.execute("configuration exclusive")
        a.execute("undo configuration exclusive")
        self.assertNotIn("exclusive", " ".join(self.node.applied_cli))

    def test_web_style_session_cannot_lock_and_is_blocked(self):
        a = self._login("alice")
        w = self.h.shell()  # Web 请求：没有会话号
        self.assertIn("Error", w.execute("configuration exclusive"))
        a.execute("configuration exclusive")
        self.assertIn("locked by other user", w.execute("system-view"))

    def test_netconf_lock_is_the_same_lock(self):
        from ge_ne import netconf

        class Chan:
            def settimeout(self, t): pass
            def sendall(self, b): pass
            def close(self): pass

        base = 'xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"'
        lock = f'<rpc message-id="1" {base}><lock><target><running/></target></lock></rpc>'
        unlock = f'<rpc message-id="2" {base}><unlock><target><running/></target></unlock></rpc>'
        edit = (f'<rpc message-id="3" {base}><edit-config><target><running/></target><config>'
                '<system xmlns="urn:ietf:params:xml:ns:yang:ietf-system"><hostname>NC-1</hostname></system>'
                '</config></edit-config></rpc>')
        a = self._login("alice")
        nc = netconf.Session(Chan(), "sess-test", Path(self.root), "netadmin", "10.0.0.9:5000", 15)
        try:
            r = nc.handle(lock)
            self.assertNotIn("rpc-error", r)
            self.assertIn("NETCONF 0", a.execute("display users"))
            self.assertIn("netadmin", a.execute("system-view"))  # NETCONF 锁住 running，命令行改不了
            self.assertIn("Error", a.execute("configuration exclusive"))
            self.assertNotIn("rpc-error", nc.handle(unlock))
            self.assertNotIn("Error", a.execute("configuration exclusive"))
            self.assertIn("lock-denied", nc.handle(lock))  # 命令行锁了，NETCONF 也锁不了、改不了
            self.assertIn("in-use", nc.handle(edit))
            a.execute("undo configuration exclusive")
            self.assertNotIn("rpc-error", nc.handle(edit))
        finally:
            nc.srv.unregister(nc)
            nc._hub_close()
        self.assertNotIn("NETCONF", a.execute("display users"))

    def test_vty_numbers_reuse_lowest_free(self):
        k0 = self.h.open_session("vty", 10, "u0")
        k1 = self.h.open_session("vty", 11, "u1")
        self.h.close_session(k0)
        k2 = self.h.open_session("vty", 12, "u2")
        self.assertEqual(self.h.find_ui("vty", 0)["key"], k2)
        self.assertEqual(self.h.find_ui("vty", 1)["key"], k1)
        killed = []
        k3 = self.h.open_session("vty", 13, "u3", kill=lambda: killed.append(1))
        self.assertTrue(self.h.free(k3))
        self.assertEqual(killed, [1])



FRR_OK = """frr version 8.4.4
hostname CPE-RT
!
interface ge001
 ip address 10.0.0.1/24
 ip address 10.0.1.1/24
 ipv6 address 2001:db8::1/64
exit
!
ip route 172.16.0.0/12 blackhole 60
ip route 192.168.0.0/16 10.0.0.2 ge001 60
!
router ospf
 ospf router-id 1.1.1.1
exit
!
"""
VPP_ADDR_OK = """host-ge001 (up):
  L3 10.0.0.1/24
  L3 10.0.1.1/24
  L3 2001:db8::1/64
local0 (dn):
"""
VPP_IF_OK = """              Name               Idx    State  MTU (L3/IP4/IP6/MPLS)     Counter          Count
host-ge001                        1      up          9000/0/0/0
local0                            0     down          0/0/0/0
"""


class ConsistencyTest(unittest.TestCase):
    """配置库与 FRR/VPP 实际状态比对：模拟有人直接用 vtysh/vppctl 改了、组件没起来"""

    def setUp(self):
        from ge_ne.backend import DryBackend
        from ge_ne.cli import Shell
        from ge_ne.node import dry_node

        self.n = dry_node()
        self.sh = Shell(self.n)
        self.sh.run_lines(["system-view", "interface GE0/0/1", "ip address 10.0.0.1 255.255.255.0",
                           "ip address 10.0.1.1 24 sub", "ipv6 enable", "ipv6 address 2001:db8::1 64",
                           "undo shutdown", "quit", "ip route-static 192.168.0.0 16 10.0.0.2",
                           "ip route-static 172.16.0.0 12 NULL0", "ospf 1 router-id 1.1.1.1", "quit", "return"])
        self.out = {"frr": FRR_OK, "addr": VPP_ADDR_OK, "if": VPP_IF_OK}
        out = self.out

        class Fake(DryBackend):
            def vtysh(self, *cmds):
                return out["frr"] if cmds == ("show running-config",) else ""

            def vpp(self, line):
                if line == "show interface address":
                    return out["addr"]
                if line == "show interface":
                    return out["if"]
                return super().vpp(line)

        self.n.backend = Fake()
        (self.n.root / "alarms.json").write_text("{}", encoding="utf-8")

    def _run(self):
        from ge_ne import consistency

        return consistency.run_once(self.n)

    def test_all_consistent(self):
        res = self._run()
        self.assertEqual(res["bad"], 0, res["items"])
        self.assertEqual(res["unknown"], 0)
        self.assertGreaterEqual(res["total"], 6)

    def test_address_removed_in_vpp(self):
        self.out["addr"] = VPP_ADDR_OK.replace("  L3 10.0.1.1/24\n", "")
        res = self._run()
        bad = [x["item"] for x in res["items"] if x["result"] == "不一致"]
        self.assertEqual(bad, ["GE0/0/1 地址（转发面）"])

    def test_extra_address_added_in_frr(self):
        self.out["frr"] = FRR_OK.replace(" ip address 10.0.1.1/24\n", " ip address 10.0.1.1/24\n ip address 10.9.9.9/24\n")
        res = self._run()
        self.assertEqual([x["item"] for x in res["items"] if x["result"] == "不一致"], ["GE0/0/1 地址（控制面）"])

    def test_route_and_protocol_missing_in_frr(self):
        self.out["frr"] = FRR_OK.replace("ip route 192.168.0.0/16 10.0.0.2 ge001 60\n", "").replace(
            "router ospf\n ospf router-id 1.1.1.1\nexit\n", "")
        bad = {x["item"] for x in self._run()["items"] if x["result"] == "不一致"}
        self.assertEqual(bad, {"静态路由 192.168.0.0/16 下一跳 10.0.0.2（控制面）", "OSPF 1 进程（控制面）"})

    def test_admin_state_changed_in_vpp(self):
        self.out["if"] = VPP_IF_OK.replace("1      up", "1      down")
        bad = [x["item"] for x in self._run()["items"] if x["result"] == "不一致"]
        self.assertEqual(bad, ["GE0/0/1 管理状态（转发面）"])

    def test_component_down_is_unknown_not_mismatch(self):
        self.out["frr"] = ""
        self.out["addr"] = "vpp# connect: Connection refused"
        res = self._run()
        self.assertEqual(res["bad"], 0)
        self.assertGreater(res["unknown"], 0)

    def test_alarm_after_two_runs_and_clears(self):
        import json as _json

        from ge_ne import consistency

        w = consistency.Watch(self.n)
        self.out["addr"] = VPP_ADDR_OK.replace("  L3 10.0.1.1/24\n", "")
        alarms = lambda: _json.loads((self.n.root / "alarms.json").read_text(encoding="utf-8"))  # noqa: E731
        w.feed(self._run())
        self.assertNotIn(consistency.ALARM_KEY, alarms())  # 一次不报（可能是回放中的瞬时状态）
        w.feed(self._run())
        self.assertIn(consistency.ALARM_KEY, alarms())
        self.assertIn("GE0/0/1", alarms()[consistency.ALARM_KEY]["text"])
        self.out["addr"] = VPP_ADDR_OK
        w.feed(self._run())
        self.assertNotIn(consistency.ALARM_KEY, alarms())

    def test_display_command(self):
        self.out["addr"] = VPP_ADDR_OK.replace("  L3 10.0.1.1/24\n", "")
        out = self.sh.execute("display configuration consistency")
        self.assertIn("不一致 1", out)
        self.assertIn("GE0/0/1 地址（转发面）", out)
        self.assertNotIn("OSPF 1 进程", out)  # 缺省只列有问题的
        self.assertIn("OSPF 1 进程", self.sh.execute("display configuration consistency verbose"))
        self.assertNotIn("consistency", " ".join(self.n.applied_cli))


if __name__ == "__main__":
    unittest.main()


class IntegrationTest(unittest.TestCase):
    """网元整合：用户面对的是一台网元，内部组件（路由协议模块、转发模块）的名字、原始回显、
    原始报错都不露出来；排障用的原始状态只在 diagnose 视图（3 级以上）里看"""

    def setUp(self):
        import json

        from ge_ne.backend import DryBackend
        from ge_ne.cli import Shell
        from ge_ne.node import Node
        from ge_ne.profile import load_profile

        self.json = json
        root = tempfile.mkdtemp(prefix="wb-integ-")
        self.n = Node(load_profile("routing"), DryBackend(), root)
        self.sh = Shell(self.n)
        self.sh.run_lines(["system-view", "interface GE0/0/1", "ip address 10.0.0.1 255.255.255.0", "quit",
                           "ospf 1 router-id 1.1.1.1", "area 0", "network 10.0.0.0 0.0.0.255", "return"],
                          source="startup")
        self.lx = self.n.ifs["GE0/0/1"]["linux"]
        self.answers: dict[str, str] = {}
        orig = self.n.backend.vtysh

        def vtysh(*cmds):
            orig(*cmds)
            return self.answers.get(" ".join(cmds), "")

        self.n.backend.vtysh = vtysh

    def test_error_text_hides_component(self):
        from ge_ne import facade

        self.assertEqual(facade.error_text(self.n, "% Unknown command: foo\n% Configuration failed."),
                         "Error: Unrecognized command found at '^' position.")
        out = facade.error_text(self.n, f"Error description: interface {self.lx} not found")
        self.assertIn("GE0/0/1", out)
        self.assertNotIn(self.lx, out)

    def test_ospf_tables_in_huawei_format(self):
        j = self.json.dumps
        self.answers["show ip ospf database json"] = j({"areas": {"0.0.0.0": {"routerLinkStates": [
            {"lsId": "1.1.1.1", "advertisedRouter": "1.1.1.1", "lsaAge": 30, "length": 36,
             "sequenceNumber": "0x80000003"}]}}})
        self.answers["show ip ospf interface json"] = j({"interfaces": {self.lx: {
            "ospfEnabled": True, "area": "0.0.0.0", "ipAddress": "10.0.0.1", "networkType": "BROADCAST",
            "state": "DR", "cost": 1, "priority": 1, "drAddress": "10.0.0.1", "bdrAddress": "0.0.0.0"}}})
        self.answers["show ip ospf route json"] = j({"10.0.0.0/24": {"routeType": "N", "cost": 1, "area": "0.0.0.0",
                                                                    "nexthops": [{"ip": " ", "directlyAttachedTo": self.lx}]}})
        lsdb = self.sh.execute("display ospf lsdb")
        self.assertIn("Link State Database", lsdb)
        self.assertRegex(lsdb, r"Router\s+1\.1\.1\.1\s+1\.1\.1\.1\s+30\s+36\s+80000003")
        itf = self.sh.execute("display ospf interface")
        self.assertRegex(itf, r"10\.0\.0\.1\s+Broadcast\s+DR\s+1\s+1\s+10\.0\.0\.1\s+0\.0\.0\.0\s+GE0/0/1")
        rt = self.sh.execute("display ospf routing")
        self.assertIn("10.0.0.0/24", rt)
        self.assertIn("Total Nets: 1", rt)
        for out in (lsdb, itf, rt):
            self.assertNotIn(self.lx, out)

    def test_bfd_and_isis_in_huawei_format(self):
        self.answers["show bfd peers json"] = self.json.dumps([
            {"id": 11, "remote-id": 22, "peer": "10.0.0.2", "status": "up", "interface": self.lx}])
        out = self.sh.execute("display bfd session all")
        self.assertRegex(out, r"11\s+22\s+10\.0\.0\.2\s+Up\s+S_IP_PEER\s+GE0/0/1")
        self.assertIn("Total UP/DOWN Session Number : 1/0", out)
        self.sh.run_lines(["system-view", "isis 1", "network-entity 49.0001.0000.0000.0001.00", "return"])
        self.answers["show isis database"] = (
            "Area 1:\nIS-IS Level-2 link-state database:\nLSP ID                  PduLen  SeqNumber   Chksum  Holdtime  ATT/P/OL\n"
            "ne1.00-00            *    120  0x00000005  0x1a2b    1100    0/0/0\n    1 LSPs")
        lsdb = self.sh.execute("display isis lsdb")
        self.assertIn("Level-2 Link State Database", lsdb)
        self.assertIn("ne1.00-00*", lsdb)
        self.assertIn("Total LSP(s): 1", lsdb)

    def test_version_and_errors_name_modules(self):
        ver = self.sh.execute("display version")
        self.assertIn("RM", ver)
        self.assertIn("FWD", ver)
        self.assertNotRegex(ver, r"FRR|VPP|vtysh|vppctl")
        self.assertEqual(self.sh._unify_notices(f"Error: VPP 拒绝 VRRP 配置：{self.lx} bad"),
                         "Error: 转发模块 拒绝 VRRP 配置：GE0/0/1 bad")

    def test_diagnose_view_needs_level_3(self):
        from ge_ne.node import is_error

        self.answers["show version"] = "FRRouting 8.4.4 (ne1)."
        self.assertTrue(is_error(self.sh.execute("display component control-plane show version")))
        self.sh.level = 2
        self.sh.execute("system-view")
        self.assertTrue(is_error(self.sh.execute("diagnose")))
        self.sh.execute("return")
        self.sh.level = 3
        self.sh.execute("system-view")
        self.assertEqual(self.sh.execute("diagnose"), "")
        self.assertTrue(self.sh.prompt().endswith("-diagnose]"))
        self.assertIn("FRRouting", self.sh.execute("display component control-plane show version"))
        self.assertIn("FRRouting", self.sh.execute("display component control-plane version"))
        self.assertTrue(is_error(self.sh.execute("display component control-plane version;reload")))
        audit = (self.n.root / "audit.log").read_text(encoding="utf-8") if (self.n.root / "audit.log").exists() else ""
        if audit:
            self.assertIn("display component control-plane", audit)

    def test_display_process_uses_module_names(self):
        (self.n.root / "process.json").write_text(self.json.dumps({
            "supervisor_pid": 1, "since": "-", "updated": "-",
            "children": [{"name": "zebra", "pid": 10, "state": "running", "uptime": 5, "restarts": 0,
                          "restarts_5min": 0, "last_exit": None},
                         {"name": "vpp", "pid": 11, "state": "running", "uptime": 5, "restarts": 1,
                          "restarts_5min": 1, "last_exit": "signal SIGKILL"}],
            "events": ["2026-12-12 10:00:00 VPP exited (signal SIGKILL); hot restart of the whole NE"]}),
            encoding="utf-8")
        out = self.sh.execute("display process")
        self.assertIn("RM ", out)
        self.assertIn("FWD ", out)
        self.assertNotRegex(out, r"\bzebra\b|\bvpp\b|VPP")
        self.sh.level = 3
        self.sh.run_lines(["system-view", "diagnose"])
        raw = self.sh.execute("display component status")
        self.assertIn("zebra", raw)
