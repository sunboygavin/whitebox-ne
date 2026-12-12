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


if __name__ == "__main__":
    unittest.main()
