"""AAA 本地用户：口令存储、认证、权限级别。

口令只存不可逆密文（PBKDF2-SHA256，格式 $1w$<迭代次数>$<盐>$<摘要>，base64），
配置回放（startup-config、display current-configuration）里出现的也是密文。

服务类型与华为一致：local-user X service-type ssh / terminal / telnet / http / ftp。
SSH 上的 STelnet（命令行）与 NETCONF 再由 ssh user X service-type {stelnet|snetconf|all}
细分；没有配 ssh user 时两者都允许。

权限级别 0–15：0 参观（ping/tracert）、1 监控（display）、2 配置、3–15 管理（含 AAA、save、reset）。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from pathlib import Path

SERVICE_TYPES = ("ssh", "terminal", "telnet", "http", "ftp")
SSH_SERVICES = ("stelnet", "snetconf", "all")
HASH_PREFIX = "$1w$"
ITERATIONS = 100_000
LOCK_THRESHOLD = 5  # 连续失败次数
LOCK_SECONDS = 300


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"{HASH_PREFIX}{ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def is_hash(text: str) -> bool:
    return text.startswith(HASH_PREFIX) and text.count("$") == 4


def verify_password(password: str, stored: str) -> bool:
    if not is_hash(stored):
        return False
    _, _, it, salt, dk = stored.split("$")
    calc = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(it))
    return hmac.compare_digest(calc, base64.b64decode(dk))


def password_policy(password: str, user: str = "") -> str:
    """返回空串表示合规，否则返回错误说明（与华为设备的口令复杂度要求一致）"""
    if not 8 <= len(password) <= 128:
        return "口令长度必须为 8–128 个字符"
    kinds = sum(bool(re.search(p, password)) for p in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9]"))
    if kinds < 2:
        return "口令至少包含大写字母、小写字母、数字、特殊字符中的两种"
    if user and (user.lower() in password.lower() or user[::-1].lower() in password.lower()):
        return "口令不能包含用户名或用户名的倒序"
    if " " in password or "?" in password:
        return "口令不能包含空格和问号"
    return ""


def default_aaa() -> dict:
    return {"users": {}, "ssh_users": {}}


def ensure_aaa(node) -> dict:
    a = node.aaa if isinstance(node.aaa, dict) else {}
    a.setdefault("users", {})
    a.setdefault("ssh_users", {})
    node.aaa = a
    return a


def mgmt_defaults() -> dict:
    return {
        "stelnet": False,
        "ssh_port": 22,
        "netconf": {"enabled": False, "port": 0, "idle_timeout": 0},
        "vty": {"auth": "aaa", "protocol": "ssh", "idle_timeout": 600, "level": 0},
    }


def ensure_mgmt(node) -> dict:
    m = getattr(node, "mgmt", None)
    if not isinstance(m, dict):
        m = {}
    base = mgmt_defaults()
    for k, v in base.items():
        if isinstance(v, dict):
            cur = m.get(k) if isinstance(m.get(k), dict) else {}
            m[k] = {**v, **cur}
        else:
            m.setdefault(k, v)
    node.mgmt = m
    return m


class AuthResult:
    def __init__(self, ok: bool, level: int = 0, reason: str = ""):
        self.ok = ok
        self.level = level
        self.reason = reason


def _fail_path(root: Path) -> Path:
    return root / "aaa-fail.json"


def _fails(root: Path) -> dict:
    try:
        return json.loads(_fail_path(root).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_fails(root: Path, data: dict) -> None:
    p = _fail_path(root)
    p.write_text(json.dumps(data), encoding="utf-8")
    os.chmod(p, 0o600)


def authenticate(root: Path, user: str, password: str, service: str) -> AuthResult:
    """service: stelnet / snetconf / http。从磁盘读最新配置（会话进程与 CLI 进程分离）。"""
    try:
        state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    except Exception:
        return AuthResult(False, reason="配置不可读")
    aaa = state.get("aaa") or {}
    users = aaa.get("users") or {}
    u = users.get(user)
    fails = _fails(root)
    rec = fails.get(user) or {"n": 0, "until": 0}
    now = time.time()
    if rec.get("until", 0) > now:
        return AuthResult(False, reason="用户已被锁定")
    ok = bool(u) and u.get("state", "active") == "active" and verify_password(password, u.get("hash", ""))
    if ok:
        need = "ssh" if service in ("stelnet", "snetconf") else service
        if need not in (u.get("services") or []):
            return AuthResult(False, reason=f"用户未开通 {need} 服务")
        if service in ("stelnet", "snetconf"):
            su = (aaa.get("ssh_users") or {}).get(user)
            if su and su.get("service") not in (service, "all"):
                return AuthResult(False, reason=f"ssh user 未开通 {service}")
        if user in fails:
            fails.pop(user, None)
            _save_fails(root, fails)
        return AuthResult(True, int(u.get("level", 0)))
    rec["n"] = rec.get("n", 0) + 1
    if rec["n"] >= LOCK_THRESHOLD:
        rec = {"n": 0, "until": now + LOCK_SECONDS}
    fails[user] = rec
    _save_fails(root, fails)
    return AuthResult(False, reason="用户名或口令错误")


def level_allows(level: int, line: str, view: str) -> bool:
    """命令级别检查（line 已展开为全称）"""
    if level >= 3:
        return True
    w = line.split()
    if not w:
        return True
    first = w[0]
    if first in ("ping", "tracert", "quit", "return", "screen-length"):
        return True
    if level >= 1 and first == "display":
        return True
    if level >= 2 and first not in ("save", "reset", "reboot", "aaa", "local-user", "user-interface",
                                    "stelnet", "ssh", "netconf", "undo"):
        return True
    if level >= 2 and first == "undo" and len(w) > 1 and w[1] not in (
            "local-user", "stelnet", "ssh", "netconf", "user-interface"):
        return view != "aaa"
    return False


def mask_secret(line: str) -> str:
    """审计日志里把口令换成 ******"""
    line = re.sub(r"(password\s+(?:irreversible-cipher|cipher|simple)\s+)(\S+)", r"\1******", line)
    # IPsec 预共享密钥、SNMP 团体名/USM 口令同样不进审计
    line = re.sub(r"(pre-shared-key\s+(?:cipher|simple)\s+)(\S+)", r"\1******", line)
    line = re.sub(r"(community\s+(?:read|write)\s+(?:(?:cipher|simple)\s+)?)(\S+)", r"\1******", line)
    line = re.sub(r"(securityname\s+(?:cipher\s+)?)(\S+)", r"\1******", line)
    line = re.sub(r"((?:authentication|privacy)-mode\s+\S+\s+(?:(?:cipher|simple)\s+)?)(\S+)", r"\1******", line)
    line = re.sub(r"(radius-server\s+shared-key\s+(?:(?:cipher|simple)\s+)?)(\S+)", r"\1******", line)
    return line
