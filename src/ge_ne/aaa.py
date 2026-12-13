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
        # Console（本机 necli 交互登录）：缺省不认证、15 级，与本设备原行为一致；可改为 aaa / password
        "console": {"auth": "none", "level": 15, "idle_timeout": 600},
        "max_vty": 5,
        "header": {},
        # STelnet 客户端：首次连接是否允许确认保存服务器公钥（华为缺省关闭）、服务器名 → 公钥绑定
        "ssh_client": {"first_time": False, "peers": {}},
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
    def __init__(self, ok: bool, level: int = 0, reason: str = "", last: dict | None = None,
                 failed_since: int = 0, must_change: bool = False, method: str = "local", domain: str = ""):
        self.ok = ok
        self.method = method  # local / radius / hwtacacs：哪种方式认证通过的
        self.domain = domain  # 用户所在 AAA 域（记账、命令授权按域的方案）
        self.level = level
        self.reason = reason
        self.last = last  # 上一次成功登录 {"ts", "ip", "via"}，首次登录为 None
        self.failed_since = failed_since  # 上次成功登录以来的失败次数
        self.must_change = must_change  # 仍在用初始口令，登录后提示修改


# 与华为 local-user wrong-password retry-interval 一致：retry-interval 分钟内连续失败 retry-time 次，
# 锁定 block-time 分钟。缺省沿用本设备原来的 5 分钟内 5 次、锁 5 分钟。
LOCK_DEFAULT = {"interval": 5, "times": LOCK_THRESHOLD, "block": LOCK_SECONDS // 60}


def lock_policy(aaa_cfg: dict | None) -> dict:
    pol = dict(LOCK_DEFAULT)
    pol.update((aaa_cfg or {}).get("wrong_password") or {})
    return pol


def _fail_path(root: Path) -> Path:
    return root / "aaa-fail.json"


def _fails(root: Path) -> dict:
    try:
        return json.loads(_fail_path(root).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_fails(root: Path, data: dict) -> None:
    p = _fail_path(root)
    tmp = p.with_name(f".aaa-fail.json.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def locked_for(root: Path, user: str) -> int:
    """用户还要锁定多少秒（0 表示没锁）"""
    rec = _fails(root).get(user) or {}
    return max(0, int(rec.get("until", 0) - time.time()))


def unlock(root: Path, user: str) -> bool:
    """local-user X state active 解锁（与华为一致）。返回原来是否处于锁定。"""
    fails = _fails(root)
    rec = fails.pop(user, None)
    if rec is None:
        return False
    _save_fails(root, fails)
    return rec.get("until", 0) > time.time()


# ---- 登录记录：上次登录时间/地址、期间失败次数（登录后提示，与华为一致）----
def _login_path(root: Path) -> Path:
    return root / "aaa-login.json"


def login_records(root: Path) -> dict:
    try:
        return json.loads(_login_path(root).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_login(root: Path, data: dict) -> None:
    p = _login_path(root)
    tmp = p.with_name(f".aaa-login.json.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


# ---- 初始口令：首次开局自动建的管理员口令，登录后提示修改 ----
def _initial_path(root: Path) -> Path:
    return root / "aaa-initial.json"


def mark_initial(root: Path, user: str, stored_hash: str) -> None:
    try:
        data = json.loads(_initial_path(root).read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data[user] = stored_hash
    p = _initial_path(root)
    p.write_text(json.dumps(data), encoding="utf-8")
    os.chmod(p, 0o600)


def is_initial(root: Path, user: str, stored_hash: str) -> bool:
    """口令密文与开局时记下的一致：还没改过初始口令（改过口令后密文必然不同，配置回放也不影响判断）"""
    try:
        data = json.loads(_initial_path(root).read_text(encoding="utf-8"))
    except Exception:
        return False
    return bool(stored_hash) and data.get(user) == stored_hash


def authenticate(root: Path, user: str, password: str, service: str, peer: str = "", via: str = "") -> AuthResult:
    """service: stelnet / snetconf / http / terminal。从磁盘读最新配置（会话进程与 CLI 进程分离）。
    peer/via 用于登录记录（来源地址、登录方式），可不填。

    按用户所在域（用户@域，不带域时 default_admin）的认证方案依次尝试 hwtacacs / radius / local：
    远端服务器不通才换下一种，服务器明确拒绝就失败（与华为一致）。没配方案时只认本地用户。"""
    try:
        state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    except Exception:
        return AuthResult(False, reason="配置不可读")
    aaa_cfg = state.get("aaa") or {}
    from . import remoteauth

    p = remoteauth.plan(aaa_cfg, user)
    if p.error:
        return AuthResult(False, reason=p.error)
    if p.modes == ["local"]:
        res = _authenticate_local(root, state, p.bare, password, service, peer, via)
        res.domain = p.domain
        return res
    left = locked_for(root, user)
    if left:
        return AuthResult(False, reason=f"用户已被锁定（还剩 {left // 60 + 1} 分钟）")
    unreachable = []
    for mode in p.modes:
        if mode == "local":
            res = _authenticate_local(root, state, p.bare, password, service, peer, via)
            res.domain = p.domain
            if unreachable:
                res.reason = (res.reason + "；" if res.reason else "") + "远端服务器不通，已回落本地认证"
            return res
        out = remoteauth.remote_login(root, state, p, mode, password, peer)
        if out.status == "accept":
            if service in ("stelnet", "snetconf"):
                su = (aaa_cfg.get("ssh_users") or {}).get(user) or (aaa_cfg.get("ssh_users") or {}).get(p.bare)
                if su and su.get("service") not in (service, "all"):
                    return AuthResult(False, reason=f"ssh user 未开通 {service}")
            return _login_ok(root, user, out.level, peer, via or service, method=mode, domain=p.domain)
        if out.status == "reject":
            msg = _login_fail(root, user, aaa_cfg, known=True)
            extra = out.reason if out.reason and not out.reason.endswith("拒绝") else ""
            return AuthResult(False, reason=f"{mode.upper()} 服务器拒绝" + (f"（{extra}）" if extra else "")
                              + (f"；{msg}" if "锁定" in msg else ""), method=mode, domain=p.domain)
        unreachable.append(out.reason)
    return AuthResult(False, reason="认证服务器都不通：" + "；".join(r for r in unreachable if r), domain=p.domain)


def _login_ok(root: Path, user: str, level: int, peer: str, via: str, method: str = "local", domain: str = "",
              must_change: bool = False) -> AuthResult:
    fails = _fails(root)
    if user in fails:
        fails.pop(user, None)
        _save_fails(root, fails)
    logins = login_records(root)
    lr = logins.get(user) or {}
    res = AuthResult(True, int(level), last=lr.get("last"), failed_since=int(lr.get("failed_since", 0)),
                     must_change=must_change, method=method, domain=domain)
    logins[user] = {"last": {"ts": time.time(), "ip": peer or "-", "via": via}, "failed_since": 0}
    try:
        _save_login(root, logins)
    except OSError:
        pass
    return res


def _login_fail(root: Path, user: str, aaa_cfg: dict, known: bool) -> str:
    """记一次失败，返回给用户看的原因（达到次数时锁定）"""
    pol = lock_policy(aaa_cfg)
    fails = _fails(root)
    rec = fails.get(user) or {}
    now = time.time()
    window = float(pol["interval"]) * 60
    times = [t for t in (rec.get("t") or []) if now - t < window] + [now]
    if len(times) >= int(pol["times"]):
        rec = {"t": [], "until": now + float(pol["block"]) * 60}
    else:
        rec = {"t": times, "until": 0}
    fails[user] = rec
    _save_fails(root, fails)
    if known:
        logins = login_records(root)
        lr = logins.setdefault(user, {})
        lr["failed_since"] = int(lr.get("failed_since", 0)) + 1
        try:
            _save_login(root, logins)
        except OSError:
            pass
    if rec.get("until"):
        return f"用户名或口令错误，已连续失败 {pol['times']} 次，锁定 {pol['block']} 分钟"
    return "用户名或口令错误"


def _authenticate_local(root: Path, state: dict, user: str, password: str, service: str, peer: str = "",
                        via: str = "") -> AuthResult:
    aaa = state.get("aaa") or {}
    users = aaa.get("users") or {}
    u = users.get(user)
    left = locked_for(root, user)
    if left:
        return AuthResult(False, reason=f"用户已被锁定（还剩 {left // 60 + 1} 分钟）")
    ok = bool(u) and u.get("state", "active") == "active" and verify_password(password, u.get("hash", ""))
    if ok:
        need = "ssh" if service in ("stelnet", "snetconf") else service
        if need not in (u.get("services") or []):
            return AuthResult(False, reason=f"用户未开通 {need} 服务")
        if service in ("stelnet", "snetconf"):
            su = (aaa.get("ssh_users") or {}).get(user)
            if su and su.get("service") not in (service, "all"):
                return AuthResult(False, reason=f"ssh user 未开通 {service}")
        return _login_ok(root, user, int(u.get("level", 0)), peer, via or service,
                         must_change=is_initial(root, user, u.get("hash", "")))
    if u and u.get("state", "active") != "active" and verify_password(password, u.get("hash", "")):
        return AuthResult(False, reason="用户已被阻塞（state block）")
    return AuthResult(False, reason=_login_fail(root, user, aaa, known=bool(u)))


def login_banner(res: AuthResult, tz_fmt=None) -> list[str]:
    """登录成功后的提示（上次登录、期间失败次数），各登录方式共用"""
    out = []
    fmt = tz_fmt or (lambda ts: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)))
    if res.last:
        out.append(f"      The last login time is {fmt(res.last.get('ts', 0))} from {res.last.get('ip', '-')} "
                   f"through {str(res.last.get('via', '-')).upper()}.")
    if res.failed_since:
        out.append(f"Warning: There {'has' if res.failed_since == 1 else 'have'} been {res.failed_since} "
                   f"unsuccessful login attempt{'' if res.failed_since == 1 else 's'} since the last successful login.")
    return out


def level_allows(level: int, line: str, view: str) -> bool:
    """命令级别检查（line 已展开为全称）"""
    if level >= 3:
        return True
    w = line.split()
    if not w:
        return True
    first = w[0]
    if w == ["diagnose"] or w[:2] == ["display", "component"]:
        return False  # 诊断视图与组件原始状态只给 3 级以上
    if first in ("ping", "tracert", "quit", "return", "screen-length"):
        return True
    if first == "stelnet" and view == "user":
        return True  # 华为 stelnet 客户端是 0 级命令（登录对端要对端的账号口令）
    if level >= 1 and first == "display":
        return True
    if level >= 2 and first not in ("save", "reset", "reboot", "aaa", "local-user", "user-interface",
                                    "stelnet", "ssh", "netconf", "undo", "free", "configuration", "license",
                                    "radius-server", "hwtacacs-server", "test-aaa", "rsa", "ecc",
                                    "peer-public-key", "public-key-code"):
        return True
    if level >= 2 and first == "undo" and len(w) > 1 and w[1] not in (
            "local-user", "stelnet", "ssh", "netconf", "user-interface", "configuration",
            "radius-server", "hwtacacs-server", "rsa", "ecc", "peer-public-key", "public-key-code"):
        return not view.startswith(("aaa", "radius", "hwtacacs", "pubkey"))
    return False


def mask_secret(line: str) -> str:
    """审计日志里把口令换成 ******"""
    line = re.sub(r"(password\s+(?:irreversible-cipher|cipher|simple)\s+)(\S+)", r"\1******", line)
    # IPsec 预共享密钥、SNMP 团体名/USM 口令同样不进审计
    line = re.sub(r"(pre-shared-key\s+(?:cipher|simple)\s+)(\S+)", r"\1******", line)
    line = re.sub(r"(community\s+(?:read|write)\s+(?:(?:cipher|simple)\s+)?)(\S+)", r"\1******", line)
    line = re.sub(r"(securityname\s+(?:cipher\s+)?)(\S+)", r"\1******", line)
    if "usm-user" in line:  # SNMPv3 用户口令（AAA 的 authentication-mode radius local 不是口令）
        line = re.sub(r"((?:authentication|privacy)-mode\s+\S+\s+(?:(?:cipher|simple)\s+)?)(\S+)", r"\1******", line)
    line = re.sub(r"((?:radius|hwtacacs)-server\s+shared-key\s+(?:(?:cipher|simple)\s+)?)(\S+)", r"\1******", line)
    # test-aaa 用户 口令 ...：口令不进审计
    line = re.sub(r"^(\s*test-aaa\s+\S+\s+)(\S+)", r"\1******", line)
    return line
