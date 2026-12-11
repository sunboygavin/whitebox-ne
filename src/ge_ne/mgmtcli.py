"""管理面命令：AAA 本地用户、STelnet/SSH、user-interface vty、NETCONF 及其 display。

命令形式与华为 VRP 一致；配置写进 node.aaa / node.mgmt，SSH/NETCONF 服务（sshd.py）
每 2 秒读一次配置对账，无需重启网元。
"""

from __future__ import annotations

import json
import time

from . import aaa
from . import sshd

# 命令树（cmdtree.VIEWS 引用）
SYSTEM_PATTERNS = [
    "aaa",
    "stelnet server enable",
    "undo stelnet server enable",
    "snetconf server enable",
    "undo snetconf server enable",
    "ssh server port <1-65535>",
    "undo ssh server port",
    "ssh user <STRING>",
    "ssh user <STRING> authentication-type password",
    "ssh user <STRING> service-type { stelnet | snetconf | all }",
    "undo ssh user <STRING>",
    "user-interface vty <0-4> [ <0-4> ]",
    "netconf",
    "undo netconf",
]
AAA_PATTERNS = [
    "local-user <STRING> password { irreversible-cipher | cipher } <STRING>",
    "local-user <STRING> service-type { ssh | terminal | telnet | http | ftp } "
    "[ { ssh | terminal | telnet | http | ftp } ] [ { ssh | terminal | telnet | http | ftp } ] "
    "[ { ssh | terminal | telnet | http | ftp } ]",
    "local-user <STRING> privilege level <0-15>",
    "local-user <STRING> state { active | block }",
    "undo local-user <STRING>",
]
VTY_PATTERNS = [
    "authentication-mode { aaa | password | none }",
    "protocol inbound { ssh | telnet | all }",
    "user privilege level <0-15>",
    "idle-timeout <0-35791> [ <0-59> ]",
    "undo idle-timeout",
]
NETCONF_PATTERNS = [
    "protocol inbound ssh port <1-65535>",
    "undo protocol inbound ssh",
    "idle-timeout <0-35791> [ <0-59> ]",
    "undo idle-timeout",
]
DISPLAY_PATTERNS = [
    "display local-user [ username <STRING> ]",
    "display ssh server status",
    "display ssh server session",
    "display ssh user-information [ <STRING> ]",
    "display netconf session",
    "display netconf capability",
    "display netconf statistics",
    "display user-interface",
    "display users [ all ]",
    "display aaa configuration",
]
KW_HELP = {
    "aaa": "进入 AAA 视图",
    "local-user": "本地用户",
    "irreversible-cipher": "不可逆密文口令（推荐）",
    "cipher": "密文口令（本设备同样按不可逆方式存储）",
    "service-type": "用户可用的服务类型",
    "privilege": "用户级别",
    "state": "用户状态",
    "block": "阻塞（禁止登录）",
    "active": "激活",
    "stelnet": "STelnet（SSH 命令行）",
    "snetconf": "NETCONF over SSH",
    "user-interface": "用户界面",
    "vty": "虚拟终端（SSH 登录）",
    "authentication-mode": "认证方式",
    "inbound": "允许的接入协议",
    "idle-timeout": "空闲超时（分钟 秒）",
    "netconf": "NETCONF",
    "authentication-type": "SSH 认证方式",
}


def _shell_view_entry(shell, view: str, ctx: dict | None = None) -> str:
    shell.stack.append(view)
    if ctx:
        shell.ctx.update(ctx)
    return ""


def handle_config(shell, parts: list[str], raw: str) -> str | None:
    node = shell.node
    v = shell.view
    a = aaa.ensure_aaa(node)
    m = aaa.ensure_mgmt(node)
    undo = parts[0] == "undo"
    p = parts[1:] if undo else parts

    if v == "system":
        if parts == ["aaa"]:
            return _shell_view_entry(shell, "aaa")
        if p[:3] == ["stelnet", "server", "enable"]:
            m["stelnet"] = not undo
            node.save()
            return "Info: Succeeded in starting the STELNET server." if not undo else "Info: Succeeded in stopping the STELNET server."
        if p[:3] == ["snetconf", "server", "enable"]:
            m["snetconf"] = not undo
            node.save()
            return ""
        if p[:3] == ["ssh", "server", "port"]:
            m["ssh_port"] = 22 if undo else int(p[3])
            node.save()
            return ""
        if p[:2] == ["ssh", "user"] and len(p) >= 3:
            user = p[2]
            if undo:
                a["ssh_users"].pop(user, None)
                node.save()
                return ""
            su = a["ssh_users"].setdefault(user, {"auth": "password", "service": "all"})
            if len(p) >= 5 and p[3] == "authentication-type":
                if p[4] != "password":
                    return "Error: 目前只支持 password 认证"
                su["auth"] = "password"
            elif len(p) >= 5 and p[3] == "service-type":
                su["service"] = p[4]
            node.save()
            return ""
        if p[:2] == ["user-interface", "vty"]:
            return _shell_view_entry(shell, "ui-vty", {"vty": " ".join(p[2:])})
        if p == ["netconf"]:
            node.require("netconf")
            if undo:
                m["netconf"] = {"enabled": False, "port": 0, "idle_timeout": 0}
                node.netconf = False
                node.save()
                return ""
            m["netconf"]["enabled"] = True
            node.netconf = True
            node.save()
            return _shell_view_entry(shell, "netconf")
        return None

    if v == "aaa":
        if p[:1] != ["local-user"] or len(p) < 2:
            return None
        user = p[1]
        if not (1 <= len(user) <= 64) or any(c in user for c in ' /\\:*?"<>|@\''):
            return "Error: 用户名长度 1-64，不能含空格及 / \\ : * ? \" < > | @ '"
        if undo:
            if user not in a["users"]:
                return f"Error: The user {user} does not exist."
            a["users"].pop(user)
            a["ssh_users"].pop(user, None)
            node.save()
            return ""
        u = a["users"].get(user)
        if len(p) >= 5 and p[2] == "password":
            pw = p[4]
            if aaa.is_hash(pw):
                h = pw
            else:
                err = aaa.password_policy(pw, user)
                if err:
                    return f"Error: {err}"
                h = aaa.hash_password(pw)
            u = a["users"].setdefault(user, {"services": [], "level": 0, "state": "active"})
            u["hash"] = h
            # 配置回放与审计里只留密文
            shell._applied_line = f"local-user {user} password irreversible-cipher {h}"
            node.save()
            return ""
        if u is None:
            return f"Error: The user {user} does not exist. 先配置口令: local-user {user} password irreversible-cipher <口令>"
        if len(p) >= 4 and p[2] == "service-type":
            u["services"] = sorted(set(p[3:]))
        elif len(p) >= 5 and p[2:4] == ["privilege", "level"]:
            u["level"] = int(p[4])
        elif len(p) >= 4 and p[2] == "state":
            u["state"] = p[3]
        else:
            return None
        node.save()
        return ""

    if v == "ui-vty":
        vty = m["vty"]
        if p[:1] == ["authentication-mode"] and len(p) >= 2:
            if p[1] != "aaa":
                return "Error: 出于安全考虑只支持 authentication-mode aaa"
            vty["auth"] = "aaa"
        elif p[:2] == ["protocol", "inbound"] and len(p) >= 3:
            if p[2] in ("telnet", "all"):
                return "Error: 出于安全考虑不提供 Telnet，只支持 protocol inbound ssh"
            vty["protocol"] = "ssh"
        elif p[:3] == ["user", "privilege", "level"]:
            vty["level"] = int(p[3])
        elif p[:1] == ["idle-timeout"]:
            vty["idle_timeout"] = 600 if undo else int(p[1]) * 60 + (int(p[2]) if len(p) > 2 else 0)
        else:
            return None
        node.save()
        return ""

    if v == "netconf":
        nc = m["netconf"]
        if p[:3] == ["protocol", "inbound", "ssh"]:
            if undo:
                nc["port"] = 0
            else:
                nc["port"] = int(p[4])
            node.save()
            return ""
        if p[:1] == ["idle-timeout"]:
            nc["idle_timeout"] = 0 if undo else int(p[1]) * 60 + (int(p[2]) if len(p) > 2 else 0)
            node.save()
            return ""
        return None
    return None


def running_config(node) -> list[str]:
    a = aaa.ensure_aaa(node)
    m = aaa.ensure_mgmt(node)
    lines: list[str] = []
    if a["users"]:
        lines.append("aaa")
        for name in sorted(a["users"]):
            u = a["users"][name]
            lines.append(f" local-user {name} password irreversible-cipher {u.get('hash', '')}")
            lines.append(f" local-user {name} privilege level {u.get('level', 0)}")
            if u.get("services"):
                lines.append(f" local-user {name} service-type {' '.join(u['services'])}")
            if u.get("state", "active") != "active":
                lines.append(f" local-user {name} state {u['state']}")
        lines.append("#")
    if m.get("stelnet"):
        lines.append("stelnet server enable")
    if m.get("snetconf"):
        lines.append("snetconf server enable")
    if int(m.get("ssh_port") or 22) != 22:
        lines.append(f"ssh server port {m['ssh_port']}")
    for name in sorted(a["ssh_users"]):
        su = a["ssh_users"][name]
        lines.append(f"ssh user {name}")
        lines.append(f"ssh user {name} authentication-type {su.get('auth', 'password')}")
        lines.append(f"ssh user {name} service-type {su.get('service', 'all')}")
    if m.get("stelnet") or a["ssh_users"]:
        lines.append("#")
    vty = m["vty"]
    lines.append("user-interface vty 0 4")
    lines.append(f" authentication-mode {vty.get('auth', 'aaa')}")
    if vty.get("level"):
        lines.append(f" user privilege level {vty['level']}")
    lines.append(f" protocol inbound {vty.get('protocol', 'ssh')}")
    it = int(vty.get("idle_timeout") or 0)
    if it != 600:
        lines.append(f" idle-timeout {it // 60} {it % 60}")
    lines.append("#")
    nc = m["netconf"]
    if nc.get("enabled"):
        lines.append("netconf")
        if nc.get("port"):
            lines.append(f" protocol inbound ssh port {nc['port']}")
        if nc.get("idle_timeout"):
            lines.append(f" idle-timeout {nc['idle_timeout'] // 60} {nc['idle_timeout'] % 60}")
        lines.append("#")
    return lines


def _sessions(node) -> dict:
    return sshd.status(node.root)


def handle_display(shell, what: str) -> str | None:
    node = shell.node
    w = what.split()
    a = aaa.ensure_aaa(node)
    m = aaa.ensure_mgmt(node)
    if w[:1] == ["local-user"]:
        only = w[2] if len(w) >= 3 and w[1] == "username" else ""
        rows = ["  ----------------------------------------------------------------",
                "  User-name                State  AuthMask  AdminLevel",
                "  ----------------------------------------------------------------"]
        mask = {"ssh": "S", "terminal": "T", "telnet": "t", "http": "H", "ftp": "F"}
        for name in sorted(a["users"]):
            if only and name != only:
                continue
            u = a["users"][name]
            am = "".join(mask[s] for s in u.get("services") or [] if s in mask) or "-"
            rows.append(f"  {name:<24} {('A' if u.get('state', 'active') == 'active' else 'B'):<6} {am:<9} {u.get('level', 0)}")
        if only and only not in a["users"]:
            return f"Error: The user {only} does not exist."
        rows += ["  ----------------------------------------------------------------",
                 f"  Total 1, printed {len(rows) - 3}" if only else f"  Total {len(a['users'])}, printed {len(a['users'])}"]
        return "\n".join(rows)
    if w[:3] == ["ssh", "server", "status"]:
        st = _sessions(node)
        port = int(m.get("ssh_port") or 22)
        lst = (st.get("listen") or {}).get(str(port), {})
        nc = m["netconf"]
        nlst = (st.get("listen") or {}).get(str(nc.get("port")), {}) if nc.get("port") else {}
        return "\n".join([
            " SSH version                         :2.0",
            " SSH connection timeout              :60 seconds",
            " SSH server key generating interval  :0 hours",
            " SSH authentication retries          :3 times",
            " SFTP server                         :Disable",
            f" Stelnet server                      :{'Enable' if m.get('stelnet') else 'Disable'}",
            f" Stelnet server port                 :{port}  ({lst.get('state', 'not listening')})",
            f" SNETCONF server                     :{'Enable' if (m.get('snetconf') or nc.get('enabled')) else 'Disable'}",
            f" NETCONF port                        :{nc.get('port') or '-'}  ({nlst.get('state', 'not listening') if nc.get('port') else '-'})",
            f" Management namespace                :{st.get('netns', '-')}",
        ] + ([f" Error                               :{st['error']}"] if st.get("error") else []))
    if w[:3] == ["ssh", "server", "session"] or w[:1] == ["users"]:
        st = _sessions(node)
        rows = ["  User-intf   Delay   Type     Network Address        AuthenStatus  AuthorcmdFlag  Username"]
        rows.append("+ CON0        00:00:00 console  -                      pass          no             console")
        for i, s in enumerate(st.get("sessions") or []):
            kind = {"cli": "SSH", "exec": "SSH", "netconf": "NETCONF"}.get(s.get("type"), s.get("type"))
            rows.append(f"  VTY {i:<6}  -        {kind:<8} {s.get('peer', ''):<22} pass          no             {s.get('user', '')}")
        return "\n".join(rows)
    if w[:2] == ["ssh", "user-information"]:
        only = w[2] if len(w) >= 3 else ""
        rows = []
        for name, su in sorted(a["ssh_users"].items()):
            if only and name != only:
                continue
            rows += [f" User Name             : {name}", " Authentication type   : password",
                     " User public key name  : -", f" Sftp directory        : -",
                     f" Service type          : {su.get('service', 'all')}", ""]
        return "\n".join(rows) or "Info: 没有配置 SSH 用户（未配置时 AAA 用户可同时使用 STelnet 与 NETCONF）"
    if w[:2] == ["netconf", "session"]:
        try:
            data = json.loads((node.root / "netconf-sessions.json").read_text(encoding="utf-8"))
        except Exception:
            data = {}
        rows = ["-------------------------------------------------------------------------------",
                "Session-id  User-name        Source-host           Login-time                 In-RPCs  Lock",
                "-------------------------------------------------------------------------------"]
        for s in data.get("sessions") or []:
            rows.append(f"{s['id']:<11} {s['user']:<16} {s['peer']:<21} {s['since']:<26} {s['in_rpcs']:<8} {','.join(s.get('locks') or []) or '-'}")
        rows.append(f"Total sessions: {len(data.get('sessions') or [])}")
        return "\n".join(rows)
    if w[:2] == ["netconf", "statistics"]:
        try:
            data = json.loads((node.root / "netconf-sessions.json").read_text(encoding="utf-8"))
        except Exception:
            return "Info: NETCONF 服务尚未收到过会话"
        return "\n".join([f" NETCONF start time : {data.get('start', '')}"] +
                         [f" {k:<19}: {v}" for k, v in (data.get("stats") or {}).items()])
    if w[:2] == ["netconf", "capability"]:
        from .netconf import CAPABILITIES

        return "\n".join(["Capabilities:"] + [f"  {c}" for c in CAPABILITIES])
    if w[:1] == ["user-interface"]:
        vty = m["vty"]
        it = int(vty.get("idle_timeout") or 0)
        return "\n".join([
            "  Idx  Type     Tx/Rx      Modem Privi ActualPrivi Auth  Int",
            "+ 0    CON 0    9600       -     15    15          N     -",
        ] + [f"  {129 + i}  VTY {i}    -          -     {vty.get('level', 0):<5} -           A     -" for i in range(5)] + [
            "  UI(s) not in async mode -or- with no modem control.",
            f"  vty: authentication-mode {vty.get('auth')}, protocol inbound {vty.get('protocol')}, "
            f"idle-timeout {it // 60} {it % 60}",
        ])
    if w[:2] == ["aaa", "configuration"]:
        return "\n".join([
            "  Domain-name-delimiter              : @",
            "  Authentication scheme              : default (local)",
            "  Authorization scheme               : default (local)",
            f"  Local users                        : {len(a['users'])}",
            f"  Login failures before lock         : {aaa.LOCK_THRESHOLD}",
            f"  Lock time                          : {aaa.LOCK_SECONDS // 60} minute(s)",
        ])
    return None


def bootstrap_admin(node, user: str, password: str) -> bool:
    """网元首次启动没有任何本地用户时，用管理口令文件里的口令建一个 15 级管理员"""
    a = aaa.ensure_aaa(node)
    aaa.ensure_mgmt(node)
    if a["users"]:
        return False
    a["users"][user] = {"hash": aaa.hash_password(password), "services": ["http", "ssh", "terminal"],
                        "level": 15, "state": "active", "created": time.strftime("%F %T")}
    node.save()
    return True
