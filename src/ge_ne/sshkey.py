"""SSH 公钥登录：对端公钥（rsa / ecc peer-public-key）与 ssh user 认证方式。

命令与华为 VRP 一致（公钥用 OpenSSH 格式，即 ~/.ssh/id_rsa.pub 那一行）：

    rsa peer-public-key key1 encoding-type openssh
     public-key-code begin
      ssh-rsa AAAAB3NzaC1yc2E... user@host
     public-key-code end
     peer-public-key end
    ssh user admin authentication-type rsa
    ssh user admin assign rsa-key key1

认证方式：password（只认口令）、rsa / ecc（只认公钥）、password-rsa / password-ecc（公钥和口令都要）、
all（公钥或口令任一）。只用公钥登录时，有同名本地用户就按它的级别和状态，没有就按 user-interface vty 的级别。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import struct
from pathlib import Path

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

KEY_TYPES = {"rsa": ("ssh-rsa",), "ecc": ("ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521")}
AUTH_TYPES = ("password", "rsa", "ecc", "password-rsa", "password-ecc", "all")

SYSTEM_PATTERNS = [
    "{ rsa | ecc } peer-public-key <PEER-KEY> [ encoding-type openssh ]",
    "undo { rsa | ecc } peer-public-key <PEER-KEY>",
    "ssh user <SSH-USER> authentication-type { password | rsa | ecc | password-rsa | password-ecc | all }",
    "ssh user <SSH-USER> assign { rsa-key | ecc-key } <PEER-KEY>",
    "undo ssh user <SSH-USER> assign { rsa-key | ecc-key }",
]
PUBKEY_PATTERNS = [
    "public-key-code begin",
    "peer-public-key end",
]
CODE_PATTERNS = [
    "public-key-code end",
    "<TEXT>",
]
DISPLAY_PATTERNS = [
    "display { rsa | ecc } peer-public-key [ brief ]",
    "display { rsa | ecc } peer-public-key name <PEER-KEY>",
]
KW_HELP = {
    "rsa": "RSA 密钥",
    "ecc": "ECC（ECDSA）密钥",
    "peer-public-key": "对端（登录用户）的公钥",
    "encoding-type": "公钥编码格式",
    "openssh": "OpenSSH 格式（ssh-rsa AAAA... 那一行）",
    "public-key-code": "公钥内容",
    "begin": "开始输入公钥",
    "end": "结束",
    "assign": "给 SSH 用户指定公钥",
    "rsa-key": "RSA 公钥",
    "ecc-key": "ECC 公钥",
    "password-rsa": "公钥和口令都要验证",
    "password-ecc": "公钥和口令都要验证",
    "all": "公钥或口令任一通过即可",
    "brief": "简要信息",
}


def prompt(view: str, ctx: dict) -> str | None:
    if view == "pubkey":
        return f"{ctx.get('pk_kind', 'rsa')}-public-key"
    if view == "pubkey-code":
        return f"{ctx.get('pk_kind', 'rsa')}-key-code"
    return None


def ensure(a: dict) -> dict:
    if not isinstance(a.get("peer_keys"), dict):
        a["peer_keys"] = {}
    a.setdefault("users", {})
    a.setdefault("ssh_users", {})  # 出厂配置还没建 SSH 用户时直接 ssh user X authentication-type 不能报错
    return a


def parse_openssh(kind: str, text: str) -> tuple[dict | None, str]:
    """把输入的公钥文本解析成 {key_type, b64, comment}。允许分几行粘贴。"""
    tokens = text.split()
    if len(tokens) < 2:
        return None, "公钥格式不对：应为 OpenSSH 格式，如 ssh-rsa AAAAB3... user@host"
    ktype = tokens[0]
    if ktype not in KEY_TYPES[kind]:
        return None, f"公钥类型 {ktype} 与 {kind} 不符（{kind} 接受 {', '.join(KEY_TYPES[kind])}）"
    parts, rest = [], []
    for i, t in enumerate(tokens[1:], 1):
        if all(c.isalnum() or c in "+/=" for c in t):
            parts.append(t)
        else:
            rest = tokens[i:]
            break
    b64 = "".join(parts)
    try:
        blob = base64.b64decode(b64, validate=True)
        ln = struct.unpack("!I", blob[:4])[0]
        inner = blob[4:4 + ln].decode()
    except (binascii.Error, struct.error, UnicodeDecodeError, ValueError):
        return None, "公钥内容不是合法的 base64"
    if inner != ktype:
        return None, "公钥内容与类型不符（复制时可能截断了）"
    try:  # 按 RFC 4253 / 5656 把整个公钥解出来，截断或改过的会在这里失败
        key = serialization.load_ssh_public_key(f"{ktype} {b64}".encode())
    except (ValueError, TypeError, UnsupportedAlgorithm):
        return None, "公钥内容不完整（复制时可能截断了）"
    if isinstance(key, rsa.RSAPublicKey) and key.key_size < 2048:
        return None, f"RSA 公钥只有 {key.key_size} 位，至少要 2048 位"
    return {"key_type": ktype, "b64": b64, "comment": " ".join(rest)[:64]}, ""


def fingerprint(b64: str) -> str:
    d = hashlib.sha256(base64.b64decode(b64)).digest()
    return "SHA256:" + base64.b64encode(d).decode().rstrip("=")


def handle_config(shell, parts: list[str], raw: str) -> str | None:
    node = shell.node
    v = shell.view
    a = ensure(node.aaa)
    undo = parts[0] == "undo"
    p = parts[1:] if undo else parts

    if v == "system" and len(p) >= 3 and p[0] in KEY_TYPES and p[1] == "peer-public-key":
        kind, name = p[0], p[2]
        if not 1 <= len(name) <= 40 or not all(c.isalnum() or c in "-_.:" for c in name):
            # ':' 是给 IPv6 服务器地址用的（STelnet 首次连接按服务器地址给公钥命名）
            return "Error: 公钥名称长度 1-40，只能含字母、数字和 - _ . :"
        if undo:
            rec = a["peer_keys"].get(name)
            if not rec or rec.get("kind") != kind:
                return f"Error: The public key {name} does not exist."
            used = [u for u, su in (a.get("ssh_users") or {}).items() if su.get("key") == name]
            if used:
                first = sorted(used)[0]
                return (f"Error: 公钥 {name} 正被 ssh user {', '.join(sorted(used))} 使用，"
                        f"先执行 undo ssh user {first} assign {kind}-key")
            from . import sshclient

            servers = sshclient.key_users(node, name)
            if servers:
                return (f"Error: 公钥 {name} 正被服务器 {', '.join(servers)} 使用，"
                        f"先执行 undo ssh client peer {servers[0]} assign {kind}-key")
            a["peer_keys"].pop(name)
            node.save()
            return ""
        if len(p) == 3 or p[3:] != ["encoding-type", "openssh"]:
            return "Error: 目前只支持 OpenSSH 格式：{rsa | ecc} peer-public-key <名称> encoding-type openssh"
        cur = a["peer_keys"].get(name)
        if cur and cur.get("kind") != kind:
            return f"Error: 名称 {name} 已被 {cur['kind']} 公钥使用"
        shell.stack.append("pubkey")
        shell.ctx.update({"pk_name": name, "pk_kind": kind, "pk_buf": []})
        return ""

    if v == "system" and len(p) >= 4 and p[:2] == ["ssh", "user"] and p[3] in ("authentication-type", "assign"):
        user = p[2]
        su = a["ssh_users"].setdefault(user, {"auth": "password", "service": "all"})
        if p[3] == "authentication-type":
            su["auth"] = p[4]
        elif undo:
            su.pop("key", None)
        else:
            kind = p[4].split("-")[0]
            rec = a["peer_keys"].get(p[5])
            if not rec or rec.get("kind") != kind:
                return f"Error: The {kind} public key {p[5]} does not exist."
            su["key"] = p[5]
        node.save()
        return ""

    if v == "pubkey":
        if p == ["public-key-code", "begin"]:
            shell.stack.append("pubkey-code")
            shell.ctx["pk_buf"] = []
            return ""
        if p == ["peer-public-key", "end"]:
            name = shell.ctx.get("pk_name")
            shell.stack.pop()
            if name not in a["peer_keys"]:
                return "Warning: 没有输入公钥内容，公钥没有建立。"
            return ""
        return None

    if v == "pubkey-code":
        if p == ["public-key-code", "end"]:
            kind, name = shell.ctx.get("pk_kind", "rsa"), shell.ctx.get("pk_name")
            text = " ".join(shell.ctx.get("pk_buf") or [])
            shell.stack.pop()
            rec, err = parse_openssh(kind, text)
            if err:
                return f"Error: {err}"
            a["peer_keys"][name] = {"kind": kind, **rec}
            node.save()
            return ""
        buf = shell.ctx.setdefault("pk_buf", [])
        if sum(len(x) for x in buf) + len(raw) > 16384:
            return "Error: 公钥内容过长"
        buf.append(raw.strip())
        return ""
    return None


def running_config(node) -> list[str]:
    a = ensure(node.aaa)
    lines: list[str] = []
    for name in sorted(a["peer_keys"]):
        k = a["peer_keys"][name]
        lines += [f"{k['kind']} peer-public-key {name} encoding-type openssh",
                  " public-key-code begin",
                  f"  {k['key_type']} {k['b64']}" + (f" {k['comment']}" if k.get("comment") else ""),
                  " public-key-code end",
                  " peer-public-key end",
                  "#"]
    return lines


def handle_display(shell, what: str) -> str | None:
    w = what.split()
    if len(w) < 2 or w[0] not in KEY_TYPES or w[1] != "peer-public-key":
        return None
    a = ensure(shell.node.aaa)
    kind = w[0]
    keys = {n: k for n, k in a["peer_keys"].items() if k.get("kind") == kind}
    if len(w) >= 4 and w[2] == "name":
        k = keys.get(w[3])
        if not k:
            return f"Error: The public key {w[3]} does not exist."
        return "\n".join([f"  Key name    : {w[3]}", f"  Key type    : {k['key_type']}",
                          f"  Fingerprint : {fingerprint(k['b64'])}",
                          f"  Comment     : {k.get('comment') or '-'}",
                          "  Key code    :", f"    {k['key_type']} {k['b64']}"])
    rows = ["  Key name                         Key type             Fingerprint",
            "  ---------------------------------------------------------------------------"]
    for n in sorted(keys):
        rows.append(f"  {n:<32} {keys[n]['key_type']:<20} {fingerprint(keys[n]['b64'])}")
    rows.append(f"  Total: {len(keys)}")
    return "\n".join(rows)


# ------------------------------------------------------------------ 登录时用（sshd）
def _state(root: Path) -> dict:
    try:
        return json.loads((Path(root) / "state.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def auth_type(root: Path, user: str) -> str:
    su = ((_state(root).get("aaa") or {}).get("ssh_users") or {}).get(user) or {}
    return su.get("auth", "password")


def allowed(auth: str, password_done: bool) -> str:
    """paramiko get_allowed_auths 的返回。password-rsa/password-ecc 先口令后公钥（公钥查询阶段不能证明持有私钥，
    所以不能先认公钥再放行口令）。"""
    if auth == "password":
        return "password"
    if auth in ("rsa", "ecc"):
        return "publickey"
    if auth.startswith("password-"):
        return "publickey" if password_done else "password"
    return "publickey,password"


def key_matches(root: Path, user: str, key_type: str, b64: str) -> bool:
    a = _state(root).get("aaa") or {}
    su = (a.get("ssh_users") or {}).get(user) or {}
    auth = su.get("auth", "password")
    if auth == "password" or not su.get("key"):
        return False
    k = (a.get("peer_keys") or {}).get(su["key"]) or {}
    want_kind = "ecc" if auth.endswith("ecc") else "rsa" if auth.endswith("rsa") else k.get("kind")
    if k.get("kind") != want_kind:
        return False
    import hmac

    return k.get("key_type") == key_type and hmac.compare_digest(k.get("b64", ""), b64)


def key_login_level(root: Path, user: str) -> tuple[bool, int, str]:
    """只用公钥登录时的级别：有同名本地用户按它（状态、服务类型都要满足），没有就按 vty 级别"""
    st = _state(root)
    a = st.get("aaa") or {}
    u = (a.get("users") or {}).get(user)
    if u is not None:
        if u.get("state", "active") != "active":
            return False, 0, "用户已被阻塞（state block）"
        if "ssh" not in (u.get("services") or []):
            return False, 0, "用户未开通 ssh 服务"
        return True, int(u.get("level", 0)), ""
    vty = ((st.get("mgmt") or {}).get("vty") or {})
    return True, int(vty.get("level", 0)), ""
