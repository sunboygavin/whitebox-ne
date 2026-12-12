"""一个版本、安全能力按 License 打开：签名、ESN 绑定、到期宽限、重启生效、命令与权限。"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

import license_tool  # noqa: E402
from ge_ne import license as lic  # noqa: E402
from ge_ne.backend import DryBackend  # noqa: E402
from ge_ne.cli import Shell  # noqa: E402
from ge_ne.node import Node  # noqa: E402
from ge_ne.profile import SECURITY_MODULES, load_profile, profile_for  # noqa: E402

ESN = "TESTESN0001"
_SAVED = {}


def setUpModule():  # noqa: N802
    for k in ("NE_LICENSE_PUBKEY_DIR", "NE_ESN", "NE_ENABLE", "NE_BOOTSTRAP"):
        _SAVED[k] = os.environ.get(k)
    os.environ["NE_BOOTSTRAP"] = "empty"


def tearDownModule():  # noqa: N802
    for k, v in _SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _keypair(d: Path, name: str = "vendor") -> Ed25519PrivateKey:
    key = Ed25519PrivateKey.generate()
    (d / f"{name}.pub").write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return key


class LicenseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wb-lic-"))
        self.keys = self.tmp / "trust"
        self.keys.mkdir()
        self.key = _keypair(self.keys)
        self.root = self.tmp / "ne"
        self.root.mkdir()
        os.environ["NE_LICENSE_PUBKEY_DIR"] = str(self.keys)
        os.environ["NE_ESN"] = ESN
        os.environ.pop("NE_ENABLE", None)

    def _lic(self, esn=ESN, features=("security",), expires="", key=None) -> str:
        body = license_tool.sign(key or self.key, esn, list(features), expires, "test")
        return json.dumps(body)

    def _shell(self, edition="routing", level=15) -> Shell:
        sh = Shell(Node(load_profile(edition), DryBackend(), str(self.root)))
        sh.level = level
        return sh

    # ---- 校验 ----
    def test_valid_license_opens_security(self):
        (self.root / "license").mkdir()
        (self.root / "license" / "active.lic").write_text(self._lic())
        prof, note = profile_for(self.root, "routing")
        self.assertEqual(prof.name, "security")
        self.assertTrue(SECURITY_MODULES <= prof.enabled)
        self.assertEqual(note, "")

    def test_no_license_is_basic_and_ne_profile_does_not_grant(self):
        prof, note = profile_for(self.root, "security")
        self.assertEqual(prof.name, "routing")
        self.assertFalse(prof.on("ipsec"))
        self.assertIn("NE_PROFILE=security 已不再决定版本", note)

    def test_ne_enable_cannot_open_security_modules(self):
        os.environ["NE_ENABLE"] = "ipsec,ospfv3"
        try:
            prof = load_profile("routing")
        finally:
            os.environ.pop("NE_ENABLE", None)
        self.assertFalse(prof.on("ipsec"))
        self.assertTrue(prof.on("ospfv3"))  # 规格关闭项仍可用 NE_ENABLE 打开

    def test_rejects_other_esn_tamper_untrusted_key(self):
        st = lic.verify_text(self._lic(esn="OTHER"), ESN)
        self.assertEqual(st.status, "invalid")
        self.assertIn("ESN", st.reason)
        body = json.loads(self._lic())
        body["features"] = ["security"]
        body["customer"] = "someone else"
        st = lic.verify_text(json.dumps(body), ESN)
        self.assertEqual(st.status, "invalid")
        self.assertIn("签名", st.reason)
        st = lic.verify_text(self._lic(key=Ed25519PrivateKey.generate()), ESN)
        self.assertEqual(st.status, "invalid")
        self.assertEqual(lic.verify_text("not json", ESN).status, "invalid")
        st = lic.verify_text(self._lic(features=("security",)).replace('"security"', '"all"'), ESN)
        self.assertEqual(st.status, "invalid")

    def test_no_trusted_key_rejects(self):
        os.environ["NE_LICENSE_PUBKEY_DIR"] = str(self.tmp / "missing")
        st = lic.verify_text(self._lic(), ESN)
        self.assertEqual(st.status, "invalid")
        self.assertIn("公钥", st.reason)

    def test_expiry_grace(self):
        today = dt.date(2027, 1, 10)
        st = lic.verify_text(self._lic(expires="2027-01-01"), ESN, today)
        self.assertEqual(st.status, "grace")
        self.assertEqual(st.edition, "security")
        st = lic.verify_text(self._lic(expires="2027-01-01"), ESN, today + dt.timedelta(days=60))
        self.assertEqual(st.status, "invalid")
        self.assertEqual(st.edition, "routing")
        st = lic.verify_text(self._lic(expires="2027-12-31"), ESN, today)
        self.assertEqual(st.status, "valid")

    # ---- 命令 ----
    def test_active_takes_effect_after_reboot(self):
        (self.root / "cpe.lic").write_text(self._lic())
        sh = self._shell()
        self.assertIn("No", sh.execute("display license").splitlines()[-1])
        out = sh.execute("license verify cpe.lic")
        self.assertIn("校验通过", out)
        self.assertFalse((self.root / "license" / "active.lic").exists())
        out = sh.execute("license active cpe.lic")
        self.assertIn("重启设备（reboot）后生效", out)
        self.assertTrue((self.root / "license" / "active.lic").exists())
        disp = sh.execute("display license")
        self.assertIn("reboot to take effect", disp)
        self.assertIn("Running edition     : 基础款", disp)
        # 当前运行的仍是基础款，安全命令仍不可用
        self.assertFalse(sh.node.profile.on("ipsec"))
        # “重启”：按 License 重新建 Profile
        prof, _ = profile_for(self.root)
        self.assertEqual(prof.name, "security")
        (self.root / "runtime.json").write_text(json.dumps({"profile": "security", "license": prof.license.serial}))
        sh2 = Shell(Node(prof, DryBackend(), str(self.root)))
        disp = sh2.execute("display license")
        self.assertIn("License state       : Normal", disp)
        self.assertNotIn("reboot", disp)
        self.assertIn("安全款", sh2.execute("display version"))

    def test_active_rejects_bad_files(self):
        sh = self._shell()
        self.assertIn("不存在", sh.execute("license active nofile.lic"))
        self.assertIn("文件名", sh.execute("license active .hidden"))
        (self.root / "other.lic").write_text(self._lic(esn="OTHER"))
        out = sh.execute("license active other.lic")
        self.assertTrue(out.startswith("Error: License 校验失败"), out)
        self.assertFalse((self.root / "license" / "active.lic").exists())

    def test_revoke(self):
        (self.root / "cpe.lic").write_text(self._lic())
        sh = self._shell()
        sh.execute("license active cpe.lic")
        self.assertIn("已注销", sh.execute("license revoke"))
        self.assertEqual(lic.evaluate(self.root).status, "none")
        self.assertIn("没有激活", sh.execute("license revoke"))

    def test_level(self):
        (self.root / "cpe.lic").write_text(self._lic())
        sh = self._shell(level=2)
        out = sh.execute("license active cpe.lic")
        self.assertFalse((self.root / "license" / "active.lic").exists(), out)
        sh1 = self._shell(level=1)
        self.assertIn("ESN", sh1.execute("display license"))

    def test_esn_and_security_hint(self):
        sh = self._shell()
        self.assertIn(ESN, sh.execute("display license esn"))
        self.assertIn(ESN, sh.execute("display esn"))
        node = sh.node
        with self.assertRaises(Exception) as cm:
            node.profile.require("ipsec")
        self.assertIn("安全 License", str(cm.exception))

    def test_resources_command(self):
        env = dict(os.environ, NE_STATE_BASE=str(self.tmp), PYTHONPATH=str(ROOT / "src"))
        out = subprocess.run([sys.executable, "-m", "ge_ne.license", "resources", "ne"], env=env,
                             capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(out, ["256M", "full"])
        (self.root / "license").mkdir()
        (self.root / "license" / "active.lic").write_text(self._lic())
        out = subprocess.run([sys.executable, "-m", "ge_ne.license", "edition", "ne"], env=env,
                             capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out, "security")
        bad = subprocess.run([sys.executable, "-m", "ge_ne.license", "edition", "../x"], env=env,
                             capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)

    def test_tool_keygen_issue_verify(self):
        prefix = self.tmp / "issuer"
        self.assertEqual(license_tool.main(["keygen", "--out", str(prefix)]), 0)
        self.assertEqual(oct(os.stat(f"{prefix}.key").st_mode & 0o777), "0o600")
        out = self.tmp / "x.lic"
        self.assertEqual(license_tool.main(["issue", "--key", f"{prefix}.key", "--esn", ESN,
                                            "--out", str(out)]), 0)
        self.assertEqual(license_tool.main(["verify", "--pub", f"{prefix}.pub", "--esn", ESN, str(out)]), 0)
        self.assertEqual(license_tool.main(["verify", "--pub", f"{prefix}.pub", "--esn", "X", str(out)]), 1)


if __name__ == "__main__":
    unittest.main()
