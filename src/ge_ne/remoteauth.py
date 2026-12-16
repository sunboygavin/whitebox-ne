"""集中认证：RADIUS / HWTACACS 模板、AAA 认证/授权/记账方案、域，以及登录时的判定。

命令与华为 VRP 一致：

    radius-server template rd1
     radius-server shared-key cipher <密钥>
     radius-server authentication 10.1.1.1 1812
     radius-server authentication 10.1.1.2 1812 secondary
     radius-server accounting 10.1.1.1 1813
    hwtacacs-server template tac
     hwtacacs-server authentication 10.1.1.3
     hwtacacs-server authorization 10.1.1.3
     hwtacacs-server accounting 10.1.1.3
     hwtacacs-server shared-key cipher <密钥>
    aaa
     authentication-scheme tac
      authentication-mode hwtacacs local
     authorization-scheme tac
      authorization-mode hwtacacs local
      authorization-cmd 3 hwtacacs local
     accounting-scheme tac
      accounting-mode hwtacacs
     domain default_admin
      authentication-scheme tac
      authorization-scheme tac
      accounting-scheme tac
      hwtacacs-server tac

判定规则（与华为一致）：
- 用户名带 @域 时按该域，不带时按 default_admin 域；域没配方案时用 default 方案（只认本地）。
- 认证方式按顺序尝试；服务器“不通/无应答”才换下一种方式，服务器明确拒绝就失败，不回落本地。
- RADIUS 用户级别取华为私有属性 Huawei-Exec-Privilege；HWTACACS 用户级别由授权（service=shell 的 priv-lvl）给出。
- authorization-cmd <级别> hwtacacs [local]：该级别用户每条命令先问 HWTACACS 服务器，服务器不通且带 local 时按本地级别判断。
- 共享密钥只存可逆密文（%^%#…%^%#），配置回放与审计里都看不到明文。
"""

from __future__ import annotations

import ipaddress
import json
import threading
import time
import uuid
from pathlib import Path

from . import radius, tacacs

DEFAULT_DOMAIN = "default_admin"
AUTHEN_MODES = ("hwtacacs", "radius", "local")
AUTHOR_MODES = ("hwtacacs", "local", "if-authenticated", "none")
ACCT_MODES = ("hwtacacs", "radius", "none")

SYSTEM_PATTERNS = [
    "radius-server template <RADIUS-TMPL>",
    "undo radius-server template <RADIUS-TMPL>",
    "hwtacacs-server template <HWTACACS-TMPL>",
    "undo hwtacacs-server template <HWTACACS-TMPL>",
]
AAA_PATTERNS = [
    "authentication-scheme <AUTHEN-SCHEME>",
    "undo authentication-scheme <AUTHEN-SCHEME>",
    "authorization-scheme <AUTHOR-SCHEME>",
    "undo authorization-scheme <AUTHOR-SCHEME>",
    "accounting-scheme <ACCT-SCHEME>",
    "undo accounting-scheme <ACCT-SCHEME>",
    "domain <DOMAIN>",
    "undo domain <DOMAIN>",
]
RADIUS_PATTERNS = [
    "radius-server shared-key cipher <STRING>",
    "undo radius-server shared-key",
    "radius-server authentication <IPADDR> <1-65535> [ secondary ]",
    "undo radius-server authentication <IPADDR> <1-65535>",
    "radius-server accounting <IPADDR> <1-65535> [ secondary ]",
    "undo radius-server accounting <IPADDR> <1-65535>",
    "radius-server timeout <1-10>",
    "undo radius-server timeout",
    "radius-server retransmit <1-5>",
    "undo radius-server retransmit",
    "radius-server user-name domain-included",
    "undo radius-server user-name domain-included",
]
HWTACACS_PATTERNS = [
    "hwtacacs-server shared-key cipher <STRING>",
    "undo hwtacacs-server shared-key",
    "hwtacacs-server { authentication | authorization | accounting } <IPADDR> [ <1-65535> ] [ secondary ]",
    "undo hwtacacs-server { authentication | authorization | accounting } <IPADDR> [ <1-65535> ]",
    "hwtacacs-server timer response-timeout <1-300>",
    "undo hwtacacs-server timer response-timeout",
    "hwtacacs-server user-name domain-included",
    "undo hwtacacs-server user-name domain-included",
]
AUTHEN_PATTERNS = [
    "authentication-mode { hwtacacs | radius | local } [ { hwtacacs | radius | local } ] [ { hwtacacs | radius | local } ]",
    "undo authentication-mode",
]
AUTHOR_PATTERNS = [
    "authorization-mode { hwtacacs | local | if-authenticated | none } "
    "[ { hwtacacs | local | if-authenticated | none } ] [ { hwtacacs | local | if-authenticated | none } ]",
    "undo authorization-mode",
    "authorization-cmd <0-15> hwtacacs [ local ]",
    "undo authorization-cmd <0-15>",
]
ACCT_PATTERNS = [
    "accounting-mode { hwtacacs | radius | none }",
    "undo accounting-mode",
]
DOMAIN_PATTERNS = [
    "authentication-scheme <AUTHEN-SCHEME>",
    "undo authentication-scheme",
    "authorization-scheme <AUTHOR-SCHEME>",
    "undo authorization-scheme",
    "accounting-scheme <ACCT-SCHEME>",
    "undo accounting-scheme",
    "radius-server <RADIUS-TMPL>",
    "undo radius-server",
    "hwtacacs-server <HWTACACS-TMPL>",
    "undo hwtacacs-server",
]
USER_PATTERNS = [
    "test-aaa <STRING> <STRING> { radius-template <RADIUS-TMPL> | hwtacacs-template <HWTACACS-TMPL> }",
]
DISPLAY_PATTERNS = [
    "display radius-server configuration [ template <RADIUS-TMPL> ]",
    "display hwtacacs-server template [ <HWTACACS-TMPL> ]",
    "display authentication-scheme [ <AUTHEN-SCHEME> ]",
    "display authorization-scheme [ <AUTHOR-SCHEME> ]",
    "display accounting-scheme [ <ACCT-SCHEME> ]",
    "display domain [ name <DOMAIN> ]",
]
VIEWS = {
    "radius-tmpl": RADIUS_PATTERNS,
    "hwtacacs-tmpl": HWTACACS_PATTERNS,
    "aaa-authen": AUTHEN_PATTERNS,
    "aaa-author": AUTHOR_PATTERNS,
    "aaa-acct": ACCT_PATTERNS,
    "aaa-domain": DOMAIN_PATTERNS,
}
PARENT = {"radius-tmpl": "system", "hwtacacs-tmpl": "system", "aaa-authen": "aaa", "aaa-author": "aaa",
          "aaa-acct": "aaa", "aaa-domain": "aaa"}
KW_HELP = {
    "radius-server": "RADIUS 服务器",
    "hwtacacs-server": "HWTACACS（TACACS+）服务器",
    "template": "服务器模板",
    "shared-key": "与服务器之间的共享密钥",
    "secondary": "备用服务器（主用不通时使用）",
    "retransmit": "无应答时重发次数",
    "timeout": "等待应答的时间（秒）",
    "timer": "定时器",
    "response-timeout": "等待应答的时间（秒）",
    "authentication-scheme": "认证方案",
    "authorization-scheme": "授权方案",
    "accounting-scheme": "记账方案",
    "accounting-mode": "记账方式",
    "authorization-mode": "授权方式",
    "authorization-cmd": "命令行授权（该级别用户每条命令先问 HWTACACS 服务器）",
    "if-authenticated": "认证通过即授权",
    "domain": "AAA 域（用户名 用户@域；不带域时用 default_admin）",
    "hwtacacs": "HWTACACS（TACACS+）",
    "radius": "RADIUS",
    "local": "本地用户",
    "accounting": "记账",
    "authorization": "授权",
    "user-name": "发给服务器的用户名",
    "domain-included": "带域名（用户@域）；undo 后只发 @ 前的部分",
    "test-aaa": "测试用户名口令能否通过 RADIUS/HWTACACS 服务器认证",
    "radius-template": "用 RADIUS 模板测试",
    "hwtacacs-template": "用 HWTACACS 模板测试",
}

_NAME_OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")


def prompt(view: str, ctx: dict) -> str | None:
    return {
        "radius-tmpl": f"radius-{ctx.get('radius_tmpl')}",
        "hwtacacs-tmpl": f"hwtacacs-{ctx.get('hwtacacs_tmpl')}",
        "aaa-authen": f"aaa-authen-{ctx.get('authen_scheme')}",
        "aaa-author": f"aaa-author-{ctx.get('author_scheme')}",
        "aaa-acct": f"aaa-accounting-{ctx.get('acct_scheme')}",
        "aaa-domain": f"aaa-domain-{ctx.get('domain')}",
    }.get(view)


def ensure(a: dict) -> dict:
    for k in ("radius", "hwtacacs", "authen_schemes", "author_schemes", "acct_schemes", "domains"):
        if not isinstance(a.get(k), dict):
            a[k] = {}
    return a


def _bad_name(name: str) -> str:
    if not 1 <= len(name) <= 32 or not set(name) <= _NAME_OK:
        return "Error: 名称长度 1-32，只能含字母、数字和 - _ ."
    return ""


def _enter(shell, view: str, key: str, name: str) -> str:
    shell.stack.append(view)
    shell.ctx[key] = name
    return ""


def _servers(lst: list, ip: str, port: int, secondary: bool) -> None:
    """主用、备用各一台；同一角色新配的替换旧的"""
    lst[:] = [s for s in lst if not (s[0] == ip and s[1] == port) and bool(s[2]) != secondary]
    lst.append([ip, port, secondary])
    lst.sort(key=lambda s: s[2])


def _set_key(shell, rec: dict, value: str, prefix: str) -> str:
    from . import oam

    root = shell.node.root
    if oam.is_cipher(value):
        try:
            oam.decrypt(root, value)
        except Exception:  # noqa: BLE001
            return "Error: 密文无法解开（不是本设备生成的密文，请用明文重新配置）"
        c = value
    else:
        if not 1 <= len(value) <= 128 or " " in value or "?" in value:
            return "Error: 共享密钥长度 1-128，不能含空格和问号"
        c = oam.encrypt(root, value)
    rec["key"] = c
    shell._applied_line = f"{prefix} shared-key cipher {c}"
    return ""


def handle_config(shell, parts: list[str], raw: str) -> str | None:
    node = shell.node
    v = shell.view
    a = ensure(node.aaa)
    undo = parts[0] == "undo"
    p = parts[1:] if undo else parts

    if v == "system" and len(p) == 3 and p[0] in ("radius-server", "hwtacacs-server") and p[1] == "template":
        kind = "radius" if p[0] == "radius-server" else "hwtacacs"
        name = p[2]
        err = _bad_name(name)
        if err:
            return err
        if undo:
            if name not in a[kind]:
                return f"Error: The template {name} does not exist."
            used = [d for d, rec in a["domains"].items() if rec.get(kind) == name]
            if used:
                return f"Error: 模板 {name} 正被域 {', '.join(sorted(used))} 引用，先在域里 undo {p[0]}"
            a[kind].pop(name)
            node.save()
            return ""
        if name not in a[kind]:
            if len(a[kind]) >= 16:
                return "Error: 模板最多 16 个"
            a[kind][name] = ({"key": "", "auth": [], "acct": [], "timeout": 5, "retransmit": 3} if kind == "radius"
                             else {"key": "", "auth": [], "author": [], "acct": [], "timeout": 5})
            node.save()
        return _enter(shell, f"{kind}-tmpl", f"{kind}_tmpl", name)

    if v == "aaa" and len(p) == 2 and p[0] in ("authentication-scheme", "authorization-scheme", "accounting-scheme",
                                                 "domain"):
        name = p[1]
        err = _bad_name(name) if p[0] != "domain" or len(name) <= 64 else "Error: 域名最长 64 个字符"
        if p[0] == "domain" and not err and not set(name) <= _NAME_OK:
            err = "Error: 域名只能含字母、数字和 - _ ."
        if err:
            return err
        key, view, ctx = {
            "authentication-scheme": ("authen_schemes", "aaa-authen", "authen_scheme"),
            "authorization-scheme": ("author_schemes", "aaa-author", "author_scheme"),
            "accounting-scheme": ("acct_schemes", "aaa-acct", "acct_scheme"),
            "domain": ("domains", "aaa-domain", "domain"),
        }[p[0]]
        if undo:
            if name == "default" and p[0] != "domain" or name == DEFAULT_DOMAIN and p[0] == "domain":
                if name in a[key]:
                    a[key].pop(name)
                    node.save()
                return ""  # 缺省方案/缺省域删不掉，恢复成缺省内容（与华为一致）
            if name not in a[key]:
                return f"Error: {name} does not exist."
            if p[0] != "domain":
                field = {"authen_schemes": "authen", "author_schemes": "author", "acct_schemes": "acct"}[key]
                used = [d for d, rec in a["domains"].items() if rec.get(field) == name]
                if used:
                    return f"Error: 方案 {name} 正被域 {', '.join(sorted(used))} 引用"
            a[key].pop(name)
            node.save()
            return ""
        if name not in a[key]:
            a[key][name] = {}
            node.save()
        return _enter(shell, view, ctx, name)

    if v == "radius-tmpl":
        rec = a["radius"].get(shell.ctx.get("radius_tmpl"))
        if rec is None:
            return "Error: 模板已被删除"
        if p[:2] == ["radius-server", "shared-key"]:
            if undo:
                rec["key"] = ""
            else:
                err = _set_key(shell, rec, p[3], "radius-server")
                if err:
                    return err
        elif len(p) >= 4 and p[0] == "radius-server" and p[1] in ("authentication", "accounting"):
            lst = rec["auth" if p[1] == "authentication" else "acct"]
            ip, port = str(ipaddress.ip_address(p[2])), int(p[3])
            if undo:
                before = len(lst)
                lst[:] = [s for s in lst if not (s[0] == ip and s[1] == port)]
                if len(lst) == before:
                    return "Error: 该服务器没有配置"
            else:
                _servers(lst, ip, port, len(p) > 4 and p[4] == "secondary")
        elif p[:2] == ["radius-server", "timeout"]:
            rec["timeout"] = 5 if undo else int(p[2])
        elif p[:2] == ["radius-server", "retransmit"]:
            rec["retransmit"] = 3 if undo else int(p[2])
        elif p[:2] == ["radius-server", "user-name"]:
            rec["strip_domain"] = undo
        else:
            return None
        node.save()
        return ""

    if v == "hwtacacs-tmpl":
        rec = a["hwtacacs"].get(shell.ctx.get("hwtacacs_tmpl"))
        if rec is None:
            return "Error: 模板已被删除"
        if p[:2] == ["hwtacacs-server", "shared-key"]:
            if undo:
                rec["key"] = ""
            else:
                err = _set_key(shell, rec, p[3], "hwtacacs-server")
                if err:
                    return err
        elif len(p) >= 3 and p[0] == "hwtacacs-server" and p[1] in ("authentication", "authorization", "accounting"):
            lst = rec[{"authentication": "auth", "authorization": "author", "accounting": "acct"}[p[1]]]
            ip = str(ipaddress.ip_address(p[2]))
            rest = p[3:]
            port = int(rest[0]) if rest and rest[0].isdigit() else 49
            secondary = "secondary" in rest
            if undo:
                before = len(lst)
                lst[:] = [s for s in lst if not (s[0] == ip and s[1] == port)]
                if len(lst) == before:
                    return "Error: 该服务器没有配置"
            else:
                _servers(lst, ip, port, secondary)
        elif p[:3] == ["hwtacacs-server", "timer", "response-timeout"]:
            rec["timeout"] = 5 if undo else int(p[3])
        elif p[:2] == ["hwtacacs-server", "user-name"]:
            rec["strip_domain"] = undo
        else:
            return None
        node.save()
        return ""

    if v == "aaa-authen":
        rec = a["authen_schemes"].setdefault(shell.ctx.get("authen_scheme"), {})
        if p[:1] != ["authentication-mode"]:
            return None
        if undo:
            rec.pop("modes", None)
        else:
            modes = p[1:]
            if len(set(modes)) != len(modes):
                return "Error: 认证方式不能重复"
            if "local" in modes and modes[-1] != "local":
                return "Error: local 只能放在最后（远端服务器不通时回落本地）"
            rec["modes"] = modes
        node.save()
        return ""

    if v == "aaa-author":
        rec = a["author_schemes"].setdefault(shell.ctx.get("author_scheme"), {})
        if p[:1] == ["authorization-mode"]:
            if undo:
                rec.pop("modes", None)
            else:
                modes = p[1:]
                if len(set(modes)) != len(modes):
                    return "Error: 授权方式不能重复"
                for last in ("none", "if-authenticated"):
                    if last in modes and modes[-1] != last:
                        return f"Error: {last} 只能放在最后"
                rec["modes"] = modes
        elif p[:1] == ["authorization-cmd"]:
            cmd = rec.setdefault("cmd", {})
            if undo:
                cmd.pop(p[1], None)
            else:
                cmd[p[1]] = p[2:]
        else:
            return None
        node.save()
        return ""

    if v == "aaa-acct":
        rec = a["acct_schemes"].setdefault(shell.ctx.get("acct_scheme"), {})
        if p[:1] != ["accounting-mode"]:
            return None
        if undo:
            rec.pop("mode", None)
        else:
            rec["mode"] = p[1]
        node.save()
        return ""

    if v == "aaa-domain":
        rec = a["domains"].setdefault(shell.ctx.get("domain"), {})
        field = {"authentication-scheme": ("authen", "authen_schemes"),
                 "authorization-scheme": ("author", "author_schemes"),
                 "accounting-scheme": ("acct", "acct_schemes"),
                 "radius-server": ("radius", "radius"),
                 "hwtacacs-server": ("hwtacacs", "hwtacacs")}.get(p[0]) if p else None
        if field is None:
            return None
        if undo:
            rec.pop(field[0], None)
        else:
            name = p[1]
            if name not in a[field[1]] and not (field[1].endswith("_schemes") and name == "default"):
                return f"Error: {p[0].replace('-server', ' template').replace('-scheme', ' scheme')} {name} 不存在，先创建"
            rec[field[0]] = name
        node.save()
        return ""
    return None


# ------------------------------------------------------------------ 运行配置与显示
def running_config(node) -> tuple[list[str], list[str]]:
    """返回（系统视图下的模板块，aaa 视图里的方案与域行）"""
    a = ensure(node.aaa)
    top: list[str] = []
    for name in sorted(a["radius"]):
        r = a["radius"][name]
        top.append(f"radius-server template {name}")
        if r.get("key"):
            top.append(f" radius-server shared-key cipher {r['key']}")
        for ip, port, sec in r.get("auth") or []:
            top.append(f" radius-server authentication {ip} {port}" + (" secondary" if sec else ""))
        for ip, port, sec in r.get("acct") or []:
            top.append(f" radius-server accounting {ip} {port}" + (" secondary" if sec else ""))
        if int(r.get("timeout", 5)) != 5:
            top.append(f" radius-server timeout {r['timeout']}")
        if int(r.get("retransmit", 3)) != 3:
            top.append(f" radius-server retransmit {r['retransmit']}")
        if r.get("strip_domain"):
            top.append(" undo radius-server user-name domain-included")
        top.append("#")
    for name in sorted(a["hwtacacs"]):
        r = a["hwtacacs"][name]
        top.append(f"hwtacacs-server template {name}")
        for key, word in (("auth", "authentication"), ("author", "authorization"), ("acct", "accounting")):
            for ip, port, sec in r.get(key) or []:
                top.append(f" hwtacacs-server {word} {ip}" + (f" {port}" if port != 49 else "")
                           + (" secondary" if sec else ""))
        if r.get("key"):
            top.append(f" hwtacacs-server shared-key cipher {r['key']}")
        if int(r.get("timeout", 5)) != 5:
            top.append(f" hwtacacs-server timer response-timeout {r['timeout']}")
        if r.get("strip_domain"):
            top.append(" undo hwtacacs-server user-name domain-included")
        top.append("#")
    inner: list[str] = []
    for name in sorted(a["authen_schemes"]):
        inner.append(f" authentication-scheme {name}")
        if a["authen_schemes"][name].get("modes"):
            inner.append(f"  authentication-mode {' '.join(a['authen_schemes'][name]['modes'])}")
    for name in sorted(a["author_schemes"]):
        rec = a["author_schemes"][name]
        inner.append(f" authorization-scheme {name}")
        if rec.get("modes"):
            inner.append(f"  authorization-mode {' '.join(rec['modes'])}")
        for lvl in sorted(rec.get("cmd") or {}, key=int):
            inner.append(f"  authorization-cmd {lvl} {' '.join(rec['cmd'][lvl])}")
    for name in sorted(a["acct_schemes"]):
        inner.append(f" accounting-scheme {name}")
        if a["acct_schemes"][name].get("mode"):
            inner.append(f"  accounting-mode {a['acct_schemes'][name]['mode']}")
    for name in sorted(a["domains"]):
        rec = a["domains"][name]
        inner.append(f" domain {name}")
        for key, word in (("authen", "authentication-scheme"), ("author", "authorization-scheme"),
                          ("acct", "accounting-scheme"), ("radius", "radius-server"), ("hwtacacs", "hwtacacs-server")):
            if rec.get(key):
                inner.append(f"  {word} {rec[key]}")
    return top, inner


def _srv_rows(lst: list, what: str) -> list[str]:
    if not lst:
        return [f"  {what:<34}: -"]
    return [f"  {what + (' (secondary)' if s[2] else ' (primary)'):<34}: {s[0]}:{s[1]}" for s in lst]


def handle_display(shell, what: str) -> str | None:
    a = ensure(shell.node.aaa)
    w = what.split()
    if w[:2] == ["radius-server", "configuration"]:
        only = w[3] if len(w) >= 4 else ""
        if only and only not in a["radius"]:
            return f"Error: The template {only} does not exist."
        rows = []
        for name in sorted(a["radius"]):
            if only and name != only:
                continue
            r = a["radius"][name]
            rows += ["  ------------------------------------------------------------",
                     f"  Server-template name          : {name}",
                     f"  Shared-key                    : {'******' if r.get('key') else '-（未配置）'}",
                     f"  Timeout-interval(in second)   : {r.get('timeout', 5)}",
                     f"  Retransmission                : {r.get('retransmit', 3)}",
                     f"  Domain-included               : {'No' if r.get('strip_domain') else 'Yes'}"]
            rows += _srv_rows(r.get("auth") or [], "Authentication server")
            rows += _srv_rows(r.get("acct") or [], "Accounting server")
        return "\n".join(rows) if rows else "Info: 没有配置 RADIUS 模板"
    if w[:2] == ["hwtacacs-server", "template"]:
        only = w[2] if len(w) >= 3 else ""
        if only and only not in a["hwtacacs"]:
            return f"Error: The template {only} does not exist."
        rows = []
        for name in sorted(a["hwtacacs"]):
            if only and name != only:
                continue
            r = a["hwtacacs"][name]
            rows += ["  ------------------------------------------------------------",
                     f"  HWTACACS-server template name : {name}",
                     f"  Shared-key                    : {'******' if r.get('key') else '-（未配置）'}",
                     f"  Response timeout(in second)   : {r.get('timeout', 5)}",
                     f"  Domain-included               : {'No' if r.get('strip_domain') else 'Yes'}"]
            rows += _srv_rows(r.get("auth") or [], "Authentication server")
            rows += _srv_rows(r.get("author") or [], "Authorization server")
            rows += _srv_rows(r.get("acct") or [], "Accounting server")
        return "\n".join(rows) if rows else "Info: 没有配置 HWTACACS 模板"
    if w[:1] == ["authentication-scheme"]:
        names = [w[1]] if len(w) > 1 else sorted(set(a["authen_schemes"]) | {"default"})
        rows = []
        for n in names:
            if n not in a["authen_schemes"] and n != "default":
                return f"Error: The scheme {n} does not exist."
            rows.append(f"  Authentication-scheme-name : {n:<20} Authentication-method : "
                        f"{' '.join(authen_modes(a, n))}")
        return "\n".join(rows)
    if w[:1] == ["authorization-scheme"]:
        names = [w[1]] if len(w) > 1 else sorted(set(a["author_schemes"]) | {"default"})
        rows = []
        for n in names:
            if n not in a["author_schemes"] and n != "default":
                return f"Error: The scheme {n} does not exist."
            rec = a["author_schemes"].get(n) or {}
            rows.append(f"  Authorization-scheme-name  : {n:<20} Authorization-method : {' '.join(author_modes(a, n))}")
            for lvl in sorted(rec.get("cmd") or {}, key=int):
                rows.append(f"    Command-authorization level {lvl:<2}: {' '.join(rec['cmd'][lvl])}")
        return "\n".join(rows)
    if w[:1] == ["accounting-scheme"]:
        names = [w[1]] if len(w) > 1 else sorted(set(a["acct_schemes"]) | {"default"})
        rows = []
        for n in names:
            if n not in a["acct_schemes"] and n != "default":
                return f"Error: The scheme {n} does not exist."
            rows.append(f"  Accounting-scheme-name     : {n:<20} Accounting-method : {acct_mode(a, n)}")
        return "\n".join(rows)
    if w[:1] == ["domain"]:
        names = [w[2]] if len(w) >= 3 else sorted(set(a["domains"]) | {DEFAULT_DOMAIN})
        rows = []
        for n in names:
            if n not in a["domains"] and n != DEFAULT_DOMAIN:
                return f"Error: The domain {n} does not exist."
            d = a["domains"].get(n) or {}
            rows += ["  ------------------------------------------------------------",
                     f"  Domain-name                   : {n}",
                     f"  Authentication-scheme-name    : {d.get('authen', 'default')}",
                     f"  Authorization-scheme-name     : {d.get('author', 'default')}",
                     f"  Accounting-scheme-name        : {d.get('acct', 'default')}",
                     f"  RADIUS-server-template        : {d.get('radius', '-')}",
                     f"  HWTACACS-server-template      : {d.get('hwtacacs', '-')}"]
        return "\n".join(rows)
    return None


def summary(a: dict) -> list[str]:
    """display aaa configuration 里用"""
    ensure(a)
    d = a["domains"].get(DEFAULT_DOMAIN) or {}
    return [
        f"  Default admin domain               : {DEFAULT_DOMAIN}",
        f"  Authentication scheme              : {d.get('authen', 'default')} ({' '.join(authen_modes(a, d.get('authen', 'default')))})",
        f"  Authorization scheme               : {d.get('author', 'default')} ({' '.join(author_modes(a, d.get('author', 'default')))})",
        f"  Accounting scheme                  : {d.get('acct', 'default')} ({acct_mode(a, d.get('acct', 'default'))})",
        f"  RADIUS templates                   : {len(a['radius'])}",
        f"  HWTACACS templates                 : {len(a['hwtacacs'])}",
        f"  Domains                            : {len(set(a['domains']) | {DEFAULT_DOMAIN})}",
    ]


# ------------------------------------------------------------------ 判定
def authen_modes(a: dict, scheme: str) -> list[str]:
    return list(((a.get("authen_schemes") or {}).get(scheme) or {}).get("modes") or ["local"])


def author_modes(a: dict, scheme: str) -> list[str]:
    return list(((a.get("author_schemes") or {}).get(scheme) or {}).get("modes") or ["local"])


def acct_mode(a: dict, scheme: str) -> str:
    return ((a.get("acct_schemes") or {}).get(scheme) or {}).get("mode") or "none"


class Plan:
    def __init__(self, user: str, bare: str, domain: str, rec: dict, modes: list[str], error: str = ""):
        self.user = user
        self.bare = bare
        self.domain = domain
        self.rec = rec
        self.modes = modes
        self.error = error


def plan(a: dict, user: str) -> Plan:
    a = a or {}
    domains = a.get("domains") or {}
    if "@" in user:
        bare, dom = user.rsplit("@", 1)
        if dom not in domains and dom != DEFAULT_DOMAIN:
            return Plan(user, bare, dom, {}, [], error=f"域 {dom} 不存在")
    else:
        bare, dom = user, DEFAULT_DOMAIN
    rec = domains.get(dom) or {}
    scheme = rec.get("authen", "default")
    if scheme != "default" and scheme not in (a.get("authen_schemes") or {}):
        return Plan(user, bare, dom, rec, [], error=f"域 {dom} 引用的认证方案 {scheme} 不存在")
    return Plan(user, bare, dom, rec, authen_modes(a, scheme))


def _nas(state: dict) -> str:
    return str(state.get("sysname") or "")


def _key(root: Path, rec: dict) -> str:
    from . import oam

    k = rec.get("key") or ""
    if not k:
        return ""
    try:
        return oam.decrypt(root, k)
    except Exception:  # noqa: BLE001
        return ""


class Outcome:
    def __init__(self, status: str, level: int = 0, reason: str = ""):
        self.status = status  # accept / reject / unreachable
        self.level = level
        self.reason = reason


def _uname(tmpl: dict, user: str) -> str:
    """发给服务器的用户名：缺省带域（与华为 user-name domain-included 一致），undo 后去掉 @域"""
    return user.rsplit("@", 1)[0] if tmpl.get("strip_domain") else user


def _radius_auth(root: Path, state: dict, tmpl: dict, user: str, password: str, peer: str):
    user = _uname(tmpl, user)
    key = _key(root, tmpl)
    if not key:
        return Outcome("unreachable", reason="RADIUS 模板没有配置共享密钥")
    servers = tmpl.get("auth") or []
    if not servers:
        return Outcome("unreachable", reason="RADIUS 模板没有配置认证服务器")
    reasons = []
    for ip, port, _sec in servers:
        r = radius.authenticate((ip, int(port)), key, user, password, peer=peer, nas_id=_nas(state),
                                timeout=float(tmpl.get("timeout", 5)), retries=int(tmpl.get("retransmit", 3)))
        if r.status == "accept":
            return Outcome("accept", 0 if r.level is None else r.level, r.reason)
        if r.status == "reject":
            return Outcome("reject", reason=r.reason)
        reasons.append(r.reason)
    return Outcome("unreachable", reason="；".join(reasons))


def _tac(tmpl: dict, which: str) -> list:
    return tmpl.get(which) or tmpl.get("auth") or []


def _tacacs_auth(root: Path, tmpl: dict, user: str, password: str, peer: str):
    user = _uname(tmpl, user)
    key = _key(root, tmpl)
    servers = tmpl.get("auth") or []
    if not servers:
        return Outcome("unreachable", reason="HWTACACS 模板没有配置认证服务器")
    reasons = []
    for ip, port, _sec in servers:
        r = tacacs.authenticate((ip, int(port)), key, user, password, peer=peer, timeout=float(tmpl.get("timeout", 5)))
        if r.status == "accept":
            return Outcome("accept", reason=r.reason)
        if r.status == "reject":
            return Outcome("reject", reason=r.reason)
        reasons.append(r.reason)
    return Outcome("unreachable", reason="；".join(reasons))


def _tacacs_author(root: Path, tmpl: dict, user: str, args: list[str], level: int, peer: str):
    user = _uname(tmpl, user)
    key = _key(root, tmpl)
    servers = _tac(tmpl, "author")
    if not servers:
        return Outcome("unreachable", reason="HWTACACS 模板没有配置授权服务器")
    reasons = []
    for ip, port, _sec in servers:
        r = tacacs.authorize((ip, int(port)), key, user, args, level=level, peer=peer,
                             timeout=float(tmpl.get("timeout", 5)))
        if r.status == "accept":
            return Outcome("accept", 0 if r.level is None else r.level, r.reason)
        if r.status == "reject":
            return Outcome("reject", reason=r.reason)
        reasons.append(r.reason)
    return Outcome("unreachable", reason="；".join(reasons))


def remote_login(root: Path, state: dict, p: Plan, mode: str, password: str, peer: str) -> Outcome:
    """用一种远端方式认证（必要时再授权取级别）。返回 accept / reject / unreachable。"""
    a = state.get("aaa") or {}
    tname = p.rec.get(mode)
    tmpl = (a.get(mode) or {}).get(tname) if tname else None
    if tmpl is None:
        return Outcome("unreachable", reason=f"域 {p.domain} 没有绑定 {mode.upper()} 模板")
    if mode == "radius":
        return _radius_auth(root, state, tmpl, p.user, password, peer)
    res = _tacacs_auth(root, tmpl, p.user, password, peer)
    if res.status != "accept":
        return res
    # HWTACACS 的用户级别由授权给出
    scheme = p.rec.get("author", "default")
    users = a.get("users") or {}
    for m in author_modes(a, scheme):
        if m == "hwtacacs":
            r = _tacacs_author(root, tmpl, p.user, ["service=shell", "cmd="], 0, peer)
            if r.status == "accept":
                return Outcome("accept", r.level)
            if r.status == "reject":
                return Outcome("reject", reason=r.reason or "HWTACACS 授权拒绝")
            continue
        if m == "local":
            u = users.get(p.bare)
            if u and u.get("state", "active") == "active":
                return Outcome("accept", int(u.get("level", 0)))
            continue
        return Outcome("accept", 0)  # if-authenticated / none
    return Outcome("unreachable", reason="授权服务器无应答，且没有可回落的授权方式")


def author_cmd_modes(a: dict, domain: str, level: int) -> list[str] | None:
    rec = (a.get("domains") or {}).get(domain) or {}
    sch = (a.get("author_schemes") or {}).get(rec.get("author", "default")) or {}
    return (sch.get("cmd") or {}).get(str(level))


def authorize_cmd(node, auth: dict, level: int, line: str) -> str:
    """命令行授权。返回空串表示允许，否则返回拒绝原因。auth: {"user", "domain", "peer"}"""
    a = node.aaa or {}
    modes = author_cmd_modes(a, auth.get("domain") or DEFAULT_DOMAIN, level)
    if not modes:
        return ""
    w = line.split()
    if not w or w[0] in ("quit", "return"):
        return ""
    rec = (a.get("domains") or {}).get(auth.get("domain") or DEFAULT_DOMAIN) or {}
    tmpl = (a.get("hwtacacs") or {}).get(rec.get("hwtacacs") or "")
    if tmpl is None:
        out = Outcome("unreachable", reason="域没有绑定 HWTACACS 模板")
    else:
        args = ["service=shell", f"cmd={w[0]}"] + [f"cmd-arg={x}" for x in w[1:]] + ["cmd-arg=<cr>"]
        out = _tacacs_author(node.root, tmpl, auth.get("user") or "", args, level, auth.get("peer") or "")
    if out.status == "accept":
        return ""
    if out.status == "reject":
        return "命令授权失败（HWTACACS 服务器拒绝）" + (f"：{out.reason}" if out.reason else "")
    if "local" in modes[1:]:
        return ""  # 服务器不通回落本地：本地级别检查已经通过
    return f"命令授权失败（授权服务器无应答：{out.reason}）"


# ------------------------------------------------------------------ 记账
def _read_state(root: Path) -> dict:
    try:
        return json.loads((Path(root) / "state.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _acct_target(state: dict, domain: str):
    a = state.get("aaa") or {}
    rec = (a.get("domains") or {}).get(domain) or {}
    mode = acct_mode(a, rec.get("acct", "default"))
    if mode == "none":
        return None, None
    tmpl = (a.get(mode) or {}).get(rec.get(mode) or "")
    if not tmpl:
        return None, None
    return mode, tmpl


def _send_acct(root: Path, sess: dict, start: bool) -> None:
    state = _read_state(root)
    mode, tmpl = _acct_target(state, sess.get("domain") or DEFAULT_DOMAIN)
    if mode is None:
        return
    key = _key(Path(root), tmpl)
    elapsed = int(time.time() - sess.get("start", time.time()))
    for ip, port, _sec in tmpl.get("acct") or []:
        if mode == "radius":
            if not key:
                return
            r = radius.account((ip, int(port)), key, _uname(tmpl, sess["user"]), "start" if start else "stop", sess["id"],
                               session_time=elapsed, peer=sess.get("peer", ""), nas_id=_nas(state),
                               timeout=float(tmpl.get("timeout", 5)), retries=int(tmpl.get("retransmit", 3)))
        else:
            args = [f"task_id={sess['id'][:8]}", "service=shell", f"start_time={int(sess.get('start', 0))}"]
            if not start:
                args += [f"stop_time={int(time.time())}", f"elapsed_time={elapsed}"]
            r = tacacs.account((ip, int(port)), key, _uname(tmpl, sess["user"]), start, args, level=int(sess.get("level", 0)),
                               peer=sess.get("peer", ""), timeout=float(tmpl.get("timeout", 5)))
        if r.status == "accept":
            return
    _note(root, f"accounting {'start' if start else 'stop'} for {sess.get('user')} not acknowledged")


def _note(root: Path, text: str) -> None:
    try:
        with (Path(root) / "aaa-remote.log").open("a", encoding="utf-8") as fh:
            fh.write(time.strftime("%F %T ") + text + "\n")
    except OSError:
        pass


def acct_start(root: Path, auth: dict | None) -> dict | None:
    """登录成功后开始记账（后台发送，不拖慢登录）。返回记账会话，退出时交给 acct_stop。"""
    if not auth:
        return None
    mode, _tmpl = _acct_target(_read_state(root), auth.get("domain") or DEFAULT_DOMAIN)
    if mode is None:
        return None
    sess = {**auth, "id": uuid.uuid4().hex, "start": time.time()}
    t = threading.Thread(target=_send_acct, args=(root, sess, True), name="acct-start")
    t.start()
    sess["_start_thread"] = t
    return sess


def acct_stop(root: Path, sess: dict | None, wait: float = 0) -> None:
    if not sess:
        return
    def run():
        first = sess.get("_start_thread")
        if first is not None:  # 结束记录必须排在开始记录之后
            first.join()
        _send_acct(root, sess, False)

    t = threading.Thread(target=run, name="acct-stop")
    t.start()
    if wait:
        t.join(wait)


# ------------------------------------------------------------------ test-aaa
def test_aaa(shell, parts: list[str]) -> str:
    """test-aaa 用户 口令 { radius-template | hwtacacs-template } 模板名"""
    user, password, kind, name = parts[1], parts[2], parts[3], parts[4]
    a = ensure(shell.node.aaa)
    mode = "radius" if kind == "radius-template" else "hwtacacs"
    tmpl = a[mode].get(name)
    if tmpl is None:
        return f"Error: The template {name} does not exist."
    state = {"sysname": getattr(shell.node, "sysname", ""), "aaa": a}
    if mode == "radius":
        r = _radius_auth(shell.node.root, state, tmpl, user, password, "")
    else:
        r = _tacacs_auth(shell.node.root, tmpl, user, password, "")
        if r.status == "accept":
            au = _tacacs_author(shell.node.root, tmpl, user, ["service=shell", "cmd="], 0, "")
            if au.status == "accept":
                r.level = au.level
            elif au.status == "reject":
                return "Error: Account test failed.（认证通过，但授权被服务器拒绝）"
    if r.status == "accept":
        return f"Info: Account test succeeded. (User level: {r.level})"
    if r.status == "reject":
        why = r.reason if r.reason and "拒绝" in r.reason else (f"服务器拒绝：{r.reason}" if r.reason else "服务器拒绝")
        return f"Error: Account test failed.（{why}）"
    return f"Error: Account test time out.（{r.reason}）"
