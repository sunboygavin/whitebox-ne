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
    "ssh server-source { all-interface | -i <IFNAME> }",
    "undo ssh server-source { all-interface | -i <IFNAME> }",
    "ssh user <SSH-USER>",
    "ssh user <SSH-USER> service-type { stelnet | snetconf | all }",
    "undo ssh user <SSH-USER>",
    "user-interface vty <0-4> [ <0-4> ]",
    "user-interface console 0",
    "user-interface maximum-vty <1-21>",
    "undo user-interface maximum-vty",
    "header login information <TEXT>",
    "header shell information <TEXT>",
    "undo header { login | shell }",
    "netconf",
    "undo netconf",
]
AAA_PATTERNS = [
    "local-user <LOCAL-USER> password { irreversible-cipher | cipher } <STRING>",
    "local-user <LOCAL-USER> service-type { ssh | terminal | telnet | http | ftp } "
    "[ { ssh | terminal | telnet | http | ftp } ] [ { ssh | terminal | telnet | http | ftp } ] "
    "[ { ssh | terminal | telnet | http | ftp } ]",
    "local-user <LOCAL-USER> privilege level <0-15>",
    "local-user <LOCAL-USER> state { active | block }",
    "undo local-user <LOCAL-USER>",
    "local-user wrong-password retry-interval <5-1440> retry-time <3-32> block-time <5-1440>",
    "undo local-user wrong-password",
]
VTY_PATTERNS = [
    "authentication-mode { aaa | password | none }",
    "protocol inbound { ssh | telnet | all }",
    "user privilege level <0-15>",
    "idle-timeout <0-35791> [ <0-59> ]",
    "undo idle-timeout",
]
CONSOLE_PATTERNS = [
    "authentication-mode { aaa | password | none }",
    "set authentication password cipher <STRING>",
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
    "display local-user [ username <LOCAL-USER> ]",
    "display ssh server status",
    "display ssh server session",
    "display ssh user-information [ <SSH-USER> ]",
    "display netconf session",
    "display netconf capability",
    "display netconf statistics",
    "display user-interface",
    "display users [ all ]",
    "display aaa configuration",
    "display header",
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
    "server-source": "SSH 服务在哪些业务接口上提供（带内管理）", "all-interface": "所有公网业务接口",
    "snetconf": "NETCONF over SSH",
    "user-interface": "用户界面",
    "vty": "虚拟终端（SSH 登录）",
    "authentication-mode": "认证方式",
    "inbound": "允许的接入协议",
    "idle-timeout": "空闲超时（分钟 秒）",
    "netconf": "NETCONF",
    "authentication-type": "SSH 认证方式",
    "console": "Console 口（本机 necli）",
    "maximum-vty": "同时在线的 VTY（SSH 命令行）用户数上限",
    "header": "登录提示信息",
    "login": "认证前显示",
    "shell": "登录成功后显示",
    "information": "提示文字",
    "wrong-password": "口令错误锁定策略",
    "retry-interval": "统计失败次数的时间窗（分钟）",
    "retry-time": "时间窗内允许失败的次数",
    "block-time": "锁定时长（分钟）",
    "set": "设置",
    "authentication": "认证",
}


def _shell_view_entry(shell, view: str, ctx: dict | None = None) -> str:
    shell.stack.append(view)
    if ctx:
        shell.ctx.update(ctx)
    return ""


def handle_config(shell, parts: list[str], raw: str) -> str | None:
    from . import remoteauth, sshclient, sshkey

    for mod in (remoteauth, sshkey):
        out = mod.handle_config(shell, parts, raw)
        if out is not None:
            return out
    out = sshclient.handle_config(shell, parts)
    if out is not None:
        return out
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
        if p[:2] == ["ssh", "server-source"] and len(p) >= 3:
            src = m.get("server_source") or {"all": False, "ifs": []}
            if p[2] == "all-interface":
                src["all"] = not undo
            elif p[2] == "-i" and len(p) >= 4:
                from .ports import parse_interface

                try:
                    ifn = parse_interface(p[3])["huawei"]
                except ValueError as exc:
                    return f"Error: {exc}"
                if undo:
                    if ifn not in src["ifs"]:
                        return f"Error: 接口 {ifn} 不是 SSH 服务源接口"
                    src["ifs"].remove(ifn)
                else:
                    if ifn not in node.ifs:
                        return f"Error: 接口 {ifn} 不存在"
                    if not ((node.ifs[ifn].get("ipv4") or node.ifs[ifn].get("ipv6"))):
                        return f"Error: 接口 {ifn} 没有 IP 地址"
                    if ifn not in src["ifs"]:
                        if len(src["ifs"]) >= 5:
                            return "Error: SSH 服务源接口最多 5 个"
                        src["ifs"].append(ifn)
            else:
                return None
            m["server_source"] = src if (src["all"] or src["ifs"]) else None
            node.save()
            return ""
        if p[:2] == ["ssh", "user"] and len(p) >= 3:
            user = p[2]
            if undo:
                a["ssh_users"].pop(user, None)
                node.save()
                return ""
            su = a["ssh_users"].setdefault(user, {"auth": "password", "service": "all"})
            if len(p) >= 5 and p[3] == "service-type":
                su["service"] = p[4]
            node.save()
            return ""
        if p[:2] == ["user-interface", "vty"]:
            return _shell_view_entry(shell, "ui-vty", {"vty": " ".join(p[2:])})
        if p[:2] == ["user-interface", "console"]:
            return _shell_view_entry(shell, "ui-con")
        if p[:2] == ["user-interface", "maximum-vty"]:
            m["max_vty"] = 5 if undo else int(p[2])
            node.save()
            return ""
        if p[:1] == ["header"] and len(p) >= 2 and p[1] in ("login", "shell"):
            hdr = m.setdefault("header", {})
            if undo:
                hdr.pop(p[1], None)
            else:
                text = raw.split("information", 1)[1].strip() if "information" in raw else ""
                if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
                    text = text[1:-1]
                if not text:
                    return "Error: 提示文字不能为空"
                if len(text) > 2000:
                    return "Error: 提示文字最长 2000 个字符"
                hdr[p[1]] = text
            node.save()
            return ""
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
        if p[1] == "wrong-password":
            if undo:
                a.pop("wrong_password", None)
            else:
                a["wrong_password"] = {"interval": int(p[3]), "times": int(p[5]), "block": int(p[7])}
            node.save()
            return ""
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
            if p[3] == "active" and shell.source != "startup" and aaa.unlock(node.root, user):
                node.save()
                return f"Info: 用户 {user} 已解除锁定。"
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

    if v == "ui-con":
        con = m["console"]
        if p[:1] == ["authentication-mode"] and len(p) >= 2:
            if p[1] == "password" and not con.get("hash"):
                # 与华为一致：先有口令再切到 password 方式，免得把自己关在外面
                return "Error: 请先配置口令：set authentication password cipher <口令>"
            con["auth"] = p[1]
            if p[1] == "aaa" and not any("terminal" in (u.get("services") or []) and u.get("state", "active") == "active"
                                         for u in a["users"].values()):
                node.save()
                return ("Warning: 还没有开通 terminal 服务的本地用户，Console 交互登录将无法通过认证。"
                        "先配置：aaa / local-user <用户> service-type terminal")
        elif p[:4] == ["set", "authentication", "password", "cipher"] and len(p) >= 5:
            pw = p[4]
            if aaa.is_hash(pw):
                h = pw
            else:
                err = aaa.password_policy(pw)
                if err:
                    return f"Error: {err}"
                h = aaa.hash_password(pw)
            con["hash"] = h
            shell._applied_line = f"set authentication password cipher {h}"
        elif p[:3] == ["user", "privilege", "level"]:
            con["level"] = 15 if undo else int(p[3])
        elif p[:1] == ["idle-timeout"]:
            con["idle_timeout"] = 600 if undo else int(p[1]) * 60 + (int(p[2]) if len(p) > 2 else 0)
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
    from . import remoteauth, sshkey

    a = aaa.ensure_aaa(node)
    m = aaa.ensure_mgmt(node)
    lines: list[str] = []
    top, inner = remoteauth.running_config(node)
    lines += top
    if inner:
        lines.append("aaa")
        lines += inner
        if not a["users"] and a.get("wrong_password"):
            wp = a["wrong_password"]
            lines.append(f" local-user wrong-password retry-interval {wp['interval']} retry-time {wp['times']} "
                         f"block-time {wp['block']}")
        if not a["users"]:
            lines.append("#")
    if a["users"]:
        if not inner:
            lines.append("aaa")
        for name in sorted(a["users"]):
            u = a["users"][name]
            lines.append(f" local-user {name} password irreversible-cipher {u.get('hash', '')}")
            lines.append(f" local-user {name} privilege level {u.get('level', 0)}")
            if u.get("services"):
                lines.append(f" local-user {name} service-type {' '.join(u['services'])}")
            if u.get("state", "active") != "active":
                lines.append(f" local-user {name} state {u['state']}")
        wp = a.get("wrong_password")
        if wp:
            lines.append(f" local-user wrong-password retry-interval {wp['interval']} retry-time {wp['times']} "
                         f"block-time {wp['block']}")
        lines.append("#")
    elif a.get("wrong_password") and not inner:
        wp = a["wrong_password"]
        lines += ["aaa", f" local-user wrong-password retry-interval {wp['interval']} retry-time {wp['times']} "
                         f"block-time {wp['block']}", "#"]
    hdr = m.get("header") or {}
    for kind in ("login", "shell"):
        if hdr.get(kind):
            lines.append(f'header {kind} information "{hdr[kind]}"')
    if hdr:
        lines.append("#")
    if m.get("stelnet"):
        lines.append("stelnet server enable")
    if m.get("snetconf"):
        lines.append("snetconf server enable")
    if int(m.get("ssh_port") or 22) != 22:
        lines.append(f"ssh server port {m['ssh_port']}")
    ss = m.get("server_source") or {}
    if ss.get("all"):
        lines.append("ssh server-source all-interface")
    for ifn in ss.get("ifs") or []:
        lines.append(f"ssh server-source -i {ifn}")
    keys = sshkey.running_config(node)
    if keys and lines and lines[-1] != "#":
        lines.append("#")
    lines += keys
    for name in sorted(a["ssh_users"]):
        su = a["ssh_users"][name]
        lines.append(f"ssh user {name}")
        lines.append(f"ssh user {name} authentication-type {su.get('auth', 'password')}")
        if su.get("key"):
            kind = (a.get("peer_keys") or {}).get(su["key"], {}).get("kind", "rsa")
            lines.append(f"ssh user {name} assign {kind}-key {su['key']}")
        lines.append(f"ssh user {name} service-type {su.get('service', 'all')}")
    from . import sshclient

    client = sshclient.running_config(node)
    lines += client
    if m.get("stelnet") or a["ssh_users"] or client:
        lines.append("#")
    if int(m.get("max_vty") or 5) != 5:
        lines.append(f"user-interface maximum-vty {m['max_vty']}")
    con = m["console"]
    lines.append("user-interface con 0")
    lines.append(f" authentication-mode {con.get('auth', 'none')}")
    if con.get("hash"):
        lines.append(f" set authentication password cipher {con['hash']}")
    if int(con.get("level", 15)) != 15:
        lines.append(f" user privilege level {con['level']}")
    cit = int(con.get("idle_timeout", 600))
    if cit != 600:
        lines.append(f" idle-timeout {cit // 60} {cit % 60}")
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
    from . import remoteauth, sshclient, sshkey

    for mod in (remoteauth, sshkey, sshclient):
        out = mod.handle_display(shell, what)
        if out is not None:
            return out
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
            st = "A" if u.get("state", "active") == "active" else "B"
            left = aaa.locked_for(node.root, name)
            if left:
                st = "L"
            rows.append(f"  {name:<24} {st:<6} {am:<9} {u.get('level', 0)}"
                        + (f"    (锁定，还剩 {left // 60 + 1} 分钟；local-user {name} state active 可立即解锁)" if left else ""))
        if only and only not in a["users"]:
            return f"Error: The user {only} does not exist."
        rows += ["  ----------------------------------------------------------------",
                 f"  Total 1, printed {len(rows) - 3}" if only else f"  Total {len(a['users'])}, printed {len(a['users'])}",
                 "  State: A--Active  B--Block  L--Locked(wrong password)  "
                 "AuthMask: S--SSH  T--Terminal  t--Telnet  H--HTTP  F--FTP"]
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
            f" Server source (data plane)          :"
            + (", ".join((["all-interface"] if (m.get("server_source") or {}).get("all") else [])
                         + list((m.get("server_source") or {}).get("ifs") or [])) or "none（只在管理网监听）"),
        ] + [f" In-band listener {k:<19}:{v.get('state')}  {' '.join(v.get('listen') or [])}"
             for k, v in sorted((st.get("inband") or {}).items()) if isinstance(v, dict)]
          + ([f" Error                               :{st['error']}"] if st.get("error") else []))
    if w[:2] == ["configuration-occupied", "user"]:
        from . import sessions

        return sessions.display_occupied(shell)
    if w[:1] == ["users"]:
        from . import sessions

        out = sessions.display_users(shell)
        if out is not None:
            return out
    if w[:3] == ["ssh", "server", "session"] or w[:1] == ["users"]:
        st = _sessions(node)
        me = getattr(shell, "session", None)
        rows = ["  User-intf   Delay    Type     Network Address        AuthenStatus  AuthorcmdFlag  Username"]
        for c in console_sessions(node.root):
            mark = "+" if me == ("con", c["pid"]) else " "
            rows.append(f"{mark} CON 0       {_delay(c.get('active')):<8} console  -                      "
                        f"{'pass' if c.get('auth') != 'none' else 'no':<13} no             {c.get('user', '')}")
        vty = 0
        for s in st.get("sessions") or []:
            kind = {"cli": "SSH", "exec": "SSH", "netconf": "NETCONF"}.get(s.get("type"), s.get("type"))
            mark = "+" if me == ("vty", s.get("id")) else " "
            intf = f"VTY {vty}" if s.get("type") in ("cli", "exec") else "NETCONF"
            if s.get("type") in ("cli", "exec"):
                vty += 1
            rows.append(f"{mark} {intf:<11} {_delay(s.get('active')):<8} {kind:<8} {s.get('peer', ''):<22} "
                        f"pass          no             {s.get('user', '')}")
        return "\n".join(rows)
    if w[:2] == ["ssh", "user-information"]:
        only = w[2] if len(w) >= 3 else ""
        rows = []
        for name, su in sorted(a["ssh_users"].items()):
            if only and name != only:
                continue
            rows += [f" User Name             : {name}", f" Authentication type   : {su.get('auth', 'password')}",
                     f" User public key name  : {su.get('key') or '-'}", " Sftp directory        : -",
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
        con = m["console"]
        it = int(vty.get("idle_timeout") or 0)
        cit = int(con.get("idle_timeout", 600))
        auth_flag = {"aaa": "A", "password": "P", "none": "N"}
        nvty = int(m.get("max_vty") or 5)
        return "\n".join([
            "  Idx  Type     Tx/Rx      Modem Privi ActualPrivi Auth  Int",
            f"  0    CON 0    9600       -     {con.get('level', 15):<5} -           {auth_flag.get(con.get('auth'), 'N'):<5} -",
        ] + [f"  {129 + i}  VTY {i:<4} -          -     {vty.get('level', 0):<5} -           A     -" for i in range(nvty)] + [
            "  UI(s) not in async mode -or- with no modem control.",
            f"  console: authentication-mode {con.get('auth')}, idle-timeout {cit // 60} {cit % 60}",
            f"  vty: authentication-mode {vty.get('auth')}, protocol inbound {vty.get('protocol')}, "
            f"idle-timeout {it // 60} {it % 60}, maximum-vty {nvty}",
            "  Auth: A--AAA  P--Password  N--None",
        ])
    if w[:1] == ["header"]:
        hdr = m.get("header") or {}
        return "\n".join([f" Login header : {hdr.get('login') or '-'}",
                          f" Shell header : {hdr.get('shell') or '-'}"])
    if w[:2] == ["aaa", "configuration"]:
        return "\n".join([
            "  Domain-name-delimiter              : @",
        ] + remoteauth.summary(a) + [
            f"  Local users                        : {len(a['users'])}",
            f"  Wrong-password retry-interval      : {aaa.lock_policy(a)['interval']} minute(s)",
            f"  Wrong-password retry-time          : {aaa.lock_policy(a)['times']}",
            f"  Wrong-password block-time          : {aaa.lock_policy(a)['block']} minute(s)",
        ])
    return None


def bootstrap_admin(node, user: str, password: str) -> bool:
    """网元首次启动没有任何本地用户时，用管理口令文件里的口令建一个 15 级管理员。

    建用户的命令写进配置记录（applied_cli），与人工敲的命令一样随 save 进启动配置；
    否则另建了别的用户并保存后，重启时这个管理员会丢（旧版本的问题）。"""
    from .cli import Shell

    a = aaa.ensure_aaa(node)
    aaa.ensure_mgmt(node)
    if a["users"]:
        return False
    h = aaa.hash_password(password)
    sh = Shell(node)
    out = sh.run_lines(["return", "system-view", "aaa",
                        f"local-user {user} password irreversible-cipher {h}",
                        f"local-user {user} service-type http ssh terminal",
                        f"local-user {user} privilege level 15",
                        "return"], source="bootstrap")
    if user not in a["users"]:  # 命令没走通（不应发生）：退回直接建
        a["users"][user] = {"hash": h, "services": ["http", "ssh", "terminal"], "level": 15, "state": "active"}
        node.note(f"bootstrap admin fallback: {out[:200]}")
    a["users"][user]["created"] = time.strftime("%F %T")
    node.save()
    aaa.mark_initial(node.root, user, h)
    return True


def restore_missing_users(node, snapshot_aaa: dict | None) -> list[str]:
    """旧版本开局自动建的管理员不在配置记录里，按记录回放后会丢。配置快照（启动配置/运行配置里的 aaa）
    里有、回放后却没有的用户，按快照补回并写进配置记录。返回补回的用户名。"""
    snap = ((snapshot_aaa or {}).get("users") or {})
    a = aaa.ensure_aaa(node)
    missing = [u for u in snap if u not in a["users"] and aaa.is_hash(snap[u].get("hash", ""))]
    if not missing:
        return []
    from .cli import Shell

    lines = ["return", "system-view", "aaa"]
    for u in missing:
        rec = snap[u]
        lines.append(f"local-user {u} password irreversible-cipher {rec['hash']}")
        if rec.get("services"):
            lines.append(f"local-user {u} service-type {' '.join(rec['services'])}")
        lines.append(f"local-user {u} privilege level {int(rec.get('level', 0))}")
        if rec.get("state", "active") != "active":
            lines.append(f"local-user {u} state {rec['state']}")
    lines.append("return")
    Shell(node).run_lines(lines, source="bootstrap")
    node.save()
    return [u for u in missing if u in a["users"]]


def console_dir(root) -> "Path":
    from pathlib import Path

    return Path(root) / "console-sessions"


def console_sessions(root) -> list[dict]:
    """本机 necli 交互会话（Console）。进程已退出的记录顺手清掉。"""
    import os

    out = []
    d = console_dir(root)
    if not d.is_dir():
        return out
    for f in sorted(d.glob("*.json")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
            os.kill(int(rec["pid"]), 0)
        except ProcessLookupError:
            try:
                f.unlink()
            except OSError:
                pass
            continue
        except Exception:  # noqa: BLE001
            continue
        out.append(rec)
    return out


def _delay(active) -> str:
    """display users 的 Delay 列：距上次输入的时间"""
    if not active:
        return "00:00:00"
    sec = max(0, int(time.time() - float(active)))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def change_own_password(shell, user: str, new: str) -> str:
    """登录后修改自己的口令（初始口令提示用）。走正常配置命令，进配置记录与审计；返回空串表示成功。"""
    err = aaa.password_policy(new, user)
    if err:
        return f"Error: {err}"
    stack, ctx = list(shell.stack), dict(shell.ctx)
    try:
        out = shell.run_lines(["return", "system-view", "aaa",
                               f"local-user {user} password irreversible-cipher {new}", "return"],
                              source=getattr(shell, "source", "cli"))
    finally:
        shell.stack, shell.ctx = stack, ctx
    from .node import is_error

    for ln in (out or "").splitlines():
        if is_error(ln):
            return ln
    return ""
