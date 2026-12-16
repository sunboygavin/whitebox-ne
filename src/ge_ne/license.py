"""License：一个版本，安全能力按 License 打开。

- License 文件是 JSON：serial、esn、features（目前只有 security）、issued、expires（可空）、customer，
  加 Ed25519 签名（对去掉 signature 的规范化 JSON 签）。
- 绑定设备 ESN，不支持通配。
- 信任的公钥放在 /etc/whitebox-ne/license/*.pub（PEM），测试/实验室可用 NE_LICENSE_PUBKEY_DIR 指向别的目录。
  仓库里不带任何正式私钥；签发用 tools/license_tool.py。
- 导入（license active）只做校验并装到 <网元目录>/license/active.lic，重启后生效：
  转发面的堆大小、插件在启动时就定了，和真实设备“License 激活后重启生效”的特性一致。
- 过期后有 60 天宽限期：宽限期内照常打开并报告警，过了宽限期按基础款启动。
"""

from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

FEATURES = {"security": "安全能力（IPsec、安全区域与安全策略、NAT44/NAT64/NAT66、防 IP 欺骗）"}
GRACE_DAYS = 60
ACTIVE_NAME = "active.lic"
_FNAME = re.compile(r"[A-Za-z0-9._-]{1,64}")

USER_PATTERNS = [
    "license active <LIC-FILE>",
    "license verify <LIC-FILE>",
    "license revoke",
]
DISPLAY_PATTERNS = [
    "display license",
    "display license esn",
    "display license verbose",
]
KW_HELP = {
    "active": "激活 License 文件（重启后生效）",
    "verify": "校验 License 文件",
    "revoke": "注销当前 License（重启后生效）",
}


def pubkey_dir() -> Path:
    return Path(os.environ.get("NE_LICENSE_PUBKEY_DIR") or "/etc/whitebox-ne/license")


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


_BAD_SERIAL = {"", "0", "none", "default string", "to be filled by o.e.m.", "not specified", "system serial number"}


def device_esn(root: Path | str | None = None) -> str:
    """设备序列号。顺序：NE_ESN（实验室/测试）、DMI 序列号、machine-id、网元目录里首次生成的 esn 文件。"""
    env = os.environ.get("NE_ESN", "").strip()
    if env:
        return env.upper()
    serial = _read("/sys/class/dmi/id/product_serial")
    if serial.lower() not in _BAD_SERIAL:
        return serial.upper()
    mid = _read("/etc/machine-id")
    if mid:
        return mid.upper()
    if root is None:
        return ""
    p = Path(root) / "esn"
    val = _read(str(p))
    if not val:
        val = uuid.uuid4().hex.upper()
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(val + "\n", encoding="utf-8")
        except OSError:
            return ""
    return val.upper()


def canonical(body: dict) -> bytes:
    data = {k: v for k, v in body.items() if k != "signature"}
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _load_keys() -> list[tuple[str, object]]:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_pem_public_key

    keys = []
    d = pubkey_dir()
    if not d.is_dir():
        return keys
    for p in sorted(d.glob("*.pub")):
        try:
            k = load_pem_public_key(p.read_bytes())
        except (OSError, ValueError):
            continue
        if isinstance(k, Ed25519PublicKey):
            raw = k.public_bytes(Encoding.Raw, PublicFormat.Raw)
            keys.append((hashlib.sha256(raw).hexdigest()[:16], k))
    return keys


@dataclass
class LicenseState:
    status: str = "none"  # none / valid / grace / invalid
    reason: str = ""
    data: dict = field(default_factory=dict)
    path: str = ""

    @property
    def features(self) -> set[str]:
        if self.status in ("valid", "grace"):
            return set(self.data.get("features") or [])
        return set()

    @property
    def serial(self) -> str:
        return str(self.data.get("serial") or "")

    @property
    def edition(self) -> str:
        return "security" if "security" in self.features else "routing"


def _parse_date(s: str) -> _dt.date | None:
    try:
        return _dt.date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def verify_text(text: str, esn: str, today: _dt.date | None = None) -> LicenseState:
    """校验 License 内容。不碰文件系统以外的东西。"""
    from cryptography.exceptions import InvalidSignature

    today = today or _dt.date.today()
    try:
        body = json.loads(text)
        if not isinstance(body, dict):
            raise ValueError
    except ValueError:
        return LicenseState("invalid", "文件格式不对（不是 License 文件）")
    for k in ("serial", "esn", "features", "issued", "signature"):
        if k not in body:
            return LicenseState("invalid", f"文件缺少字段 {k}", body)
    if not isinstance(body["features"], list) or not body["features"]:
        return LicenseState("invalid", "文件里没有功能项", body)
    unknown = [f for f in body["features"] if f not in FEATURES]
    if unknown:
        return LicenseState("invalid", f"不认识的功能项 {','.join(map(str, unknown))}", body)
    keys = _load_keys()
    if not keys:
        return LicenseState("invalid", f"设备上没有可信的 License 公钥（{pubkey_dir()}）", body)
    try:
        sig = base64.b64decode(str(body["signature"]), validate=True)
    except ValueError:
        return LicenseState("invalid", "签名格式不对", body)
    msg = canonical(body)
    ok = False
    for _kid, k in keys:
        try:
            k.verify(sig, msg)
            ok = True
            break
        except InvalidSignature:
            continue
    if not ok:
        return LicenseState("invalid", "签名校验失败（文件被改动，或不是可信方签发）", body)
    if not esn or str(body["esn"]).upper() != esn.upper():
        return LicenseState("invalid", f"License 绑定的 ESN（{body['esn']}）与本设备（{esn or '-'}）不一致", body)
    issued = _parse_date(str(body["issued"]))
    if issued is None:
        return LicenseState("invalid", "签发日期格式不对", body)
    exp_raw = body.get("expires") or ""
    if exp_raw:
        exp = _parse_date(str(exp_raw))
        if exp is None:
            return LicenseState("invalid", "到期日期格式不对", body)
        if today > exp + _dt.timedelta(days=GRACE_DAYS):
            return LicenseState("invalid", f"License 已于 {exp} 到期，{GRACE_DAYS} 天宽限期已过", body)
        if today > exp:
            left = (exp + _dt.timedelta(days=GRACE_DAYS) - today).days
            return LicenseState("grace", f"License 已于 {exp} 到期，宽限期还剩 {left} 天", body)
    return LicenseState("valid", "", body)


def license_dir(root: Path | str) -> Path:
    return Path(root) / "license"


def evaluate(root: Path | str) -> LicenseState:
    """读网元目录里已激活的 License。启动时按它决定打开哪些能力。"""
    p = license_dir(root) / ACTIVE_NAME
    if not p.exists():
        return LicenseState("none", "没有激活的 License")
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        return LicenseState("invalid", f"读不了 License 文件：{exc}", path=str(p))
    st = verify_text(text, device_esn(root))
    st.path = str(p)
    return st


def resources(edition: str) -> tuple[str, str]:
    """转发面资源：安全能力的 full 插件在 256M 堆上建 L2FIB 会 OOM，默认 512M。"""
    return ("512M", "full") if edition == "security" else ("256M", "full")


# ---------------- 命令 ----------------

def _file_arg(node, name: str) -> tuple[Path | None, str]:
    fname = os.path.basename(name)
    if not _FNAME.fullmatch(fname) or fname.startswith("."):
        return None, "Error: 文件名 1-64 个字符，只能包含字母、数字和 . _ -，且不能以 . 开头"
    p = node.root / fname
    if not p.is_file():
        return None, f"Error: 文件 {fname} 不存在（请先把 License 文件放到设备上）"
    return p, ""


def _running(node) -> dict:
    try:
        rt = json.loads((node.root / "runtime.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rt = {}
    return {"edition": rt.get("profile") or node.profile.name, "serial": rt.get("license") or ""}


def _audit(node, text: str) -> None:
    try:
        node.note(text)
    except Exception:  # noqa: BLE001
        pass


def handle_user(shell, w: list[str]) -> str | None:
    node = shell.node
    if w[:1] != ["license"]:
        return None
    if len(w) == 3 and w[1] in ("active", "verify"):
        p, err = _file_arg(node, w[2])
        if p is None:
            return err
        st = verify_text(p.read_text(encoding="utf-8", errors="replace"), device_esn(node.root))
        if st.status == "invalid":
            return f"Error: License 校验失败：{st.reason}"
        if w[1] == "verify":
            note = f"（{st.reason}）" if st.reason else ""
            return f"Info: License 校验通过。序列号 {st.serial}，功能 {','.join(sorted(st.features))}{note}"

        def _do() -> str:
            d = license_dir(node.root)
            d.mkdir(parents=True, exist_ok=True)
            tmp = d / (ACTIVE_NAME + ".tmp")
            tmp.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
            os.chmod(tmp, 0o600)
            os.replace(tmp, d / ACTIVE_NAME)
            _audit(node, f"License activated: serial {st.serial}, features {','.join(sorted(st.features))}")
            run = _running(node)
            if run["serial"] == st.serial:
                return "Info: 该 License 已在使用中。"
            return (f"Info: License {st.serial} 已激活，功能 {','.join(sorted(st.features))}。"
                    "重启设备（reboot）后生效。")

        if getattr(shell, "interactive", False):
            return shell.ask(f"Warning: 将激活 License {st.serial}（功能 {','.join(sorted(st.features))}），"
                             "替换当前已激活的 License，重启后生效。Continue? [Y/N]:", _do)
        return _do()
    if w == ["license", "revoke"]:
        p = license_dir(node.root) / ACTIVE_NAME
        if not p.exists():
            return "Info: 当前没有激活的 License"

        def _rev() -> str:
            st = evaluate(node.root)
            p.unlink()
            _audit(node, f"License revoked: serial {st.serial or '-'}")
            return "Info: License 已注销，重启设备后安全能力关闭（相关配置恢复时会失败并报告警）。"

        if getattr(shell, "interactive", False):
            return shell.ask("Warning: 注销后重启，安全能力将关闭。Continue? [Y/N]:", _rev)
        return _rev()
    return None


def _state_word(st: LicenseState, run: dict) -> str:
    if st.status == "none":
        return "Not-activated" if not run["serial"] else "Revoked (reboot to take effect)"
    if st.status == "invalid":
        return f"Invalid（{st.reason}）"
    pending = st.serial != run["serial"]
    word = "Grace" if st.status == "grace" else "Normal"
    return word + (" (activated, reboot to take effect)" if pending else "")


def handle_display(node, w: list[str]) -> str | None:
    if w[:1] != ["license"]:
        return None
    esn = device_esn(node.root)
    if w == ["license", "esn"]:
        return f"ESN: {esn or '-'}"
    if w not in (["license"], ["license", "verbose"]):
        return None
    st = evaluate(node.root)
    run = _running(node)
    edition = "安全款" if run["edition"] == "security" else "基础款"
    rows = [
        f"Device ESN          : {esn or '-'}",
        f"Running edition     : {edition}",
        f"Active license file : {ACTIVE_NAME if st.status != 'none' else '-'}",
        f"License state       : {_state_word(st, run)}",
    ]
    if st.data:
        rows += [
            f"License serial      : {st.serial or '-'}",
            f"Customer            : {st.data.get('customer') or '-'}",
            f"Issued              : {st.data.get('issued') or '-'}",
            f"Expires             : {st.data.get('expires') or 'Permanent'}",
        ]
    rows += ["", " Item name   Allowed  Running  Description", " " + "-" * 60]
    for feat, desc in FEATURES.items():
        allowed = "Yes" if feat in st.features else "No"
        running = "Yes" if run["edition"] == "security" else "No"
        rows.append(f" {feat:<11} {allowed:<8} {running:<8} {desc}")
    if w == ["license", "verbose"]:
        mods = sorted(node.profile.enabled)
        rows += ["", f" Enabled modules ({len(mods)}): " + ", ".join(mods)]
        rows.append(f" Trusted key dir     : {pubkey_dir()}")
    return "\n".join(rows)


# ---------------- 给启动脚本用 ----------------

def main(argv: list[str] | None = None) -> int:
    import sys

    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2 or argv[0] not in ("edition", "resources"):
        print("用法: python3 -m ge_ne.license edition|resources <网元名>", file=sys.stderr)
        return 2
    name = argv[1]
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", name):
        print("网元名不合法", file=sys.stderr)
        return 2
    from .lifecycle import root_of

    root = root_of(name)
    ed = evaluate(root).edition
    if argv[0] == "edition":
        print(ed)
    else:
        print(*resources(ed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
