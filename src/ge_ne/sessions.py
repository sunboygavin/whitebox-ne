"""会话管理命令（与华为 VRP 一致，均在用户视图、管理级）：

    display users [ all ]                     在线会话（Console、VTY、NETCONF），+ 标出本会话
    free user-interface { console | vty } <n> 强制把某个会话下线（交互会话先确认）
    configuration exclusive                   锁定配置：其他会话只能查看，不能改配置、不能 save
    undo configuration exclusive              解锁（只有锁定者能解；锁定者下线后锁自动释放）
    display configuration-occupied user       谁锁定了配置

会话表与配置锁在主程序里（hub）。主程序外直接读写配置的旧方式没有会话表，这几条命令报错说明。
"""

from __future__ import annotations

import time

USER_PATTERNS = [
    "free user-interface { console | vty } <0-14>",
    "configuration exclusive",
    "undo configuration exclusive",
]
DISPLAY_PATTERNS = [
    "display configuration-occupied user",
]
KW_HELP = {
    "free": "强制结束会话（用户下线）",
    "exclusive": "独占配置（其他用户只能查看）",
    "configuration": "配置",
    "configuration-occupied": "配置锁定信息",
}


def _hub(shell):
    return getattr(shell, "hub", None)


def _no_hub() -> str:
    return "Error: 网元主程序没有提供会话管理（主程序未运行或版本较旧），该命令不可用。"


def handle_user(shell, line: str) -> str | None:
    if shell.view != "user":
        return None
    w = line.split()
    h = _hub(shell)
    me = shell.session_key() if hasattr(shell, "session_key") else None
    if w[:2] == ["free", "user-interface"] and len(w) == 4:
        if h is None:
            return _no_hub()
        kind = {"console": "con", "vty": "vty"}[w[2]]
        tgt = h.find_ui(kind, int(w[3]))
        label = f"{w[2].upper() if kind == 'vty' else 'CON'} {w[3]}"
        if tgt is None:
            return f"Error: 用户界面 {label} 上没有在线用户。"
        if tgt["key"] == me:
            return "Error: 不能结束当前会话自己所在的用户界面（退出请用 quit）。"

        def _free() -> str:
            if not h.free(tgt["key"]):
                return f"Info: {label} 上的用户已经下线。"
            shell.node.audit(shell.source, f"free user-interface {w[2]} {w[3]} (user {tgt['user']}, "
                                           f"{tgt.get('peer') or '本机'})", "")
            return f"Info: {label} 上的用户 {tgt['user']} 已被强制下线。"

        if getattr(shell, "interactive", False):
            return shell.ask(f"Warning: User interface {label} ({tgt['user']}) will be freed. "
                             "Continue? [Y/N]:", _free)
        return _free()
    if w == ["configuration", "exclusive"]:
        if h is None:
            return _no_hub()
        err = h.lock_cfg(me)
        if err:
            return err
        return "Info: 配置已被本会话锁定，其他用户只能查看。完成后执行 undo configuration exclusive 解锁（退出登录也会自动解锁）。"
    if w == ["undo", "configuration", "exclusive"]:
        if h is None:
            return _no_hub()
        if h.cfg_holder() is None:
            return "Info: 配置没有被锁定。"
        err = h.unlock_cfg(me)
        return err or "Info: 配置锁已释放。"
    return None


def display_occupied(shell) -> str:
    h = _hub(shell)
    if h is None:
        return _no_hub()
    from .hub import ui_name

    r = h.cfg_holder()
    if r is None:
        return "Info: 配置没有被任何用户锁定。"
    return "\n".join([
        "  -------------------------------------------------------------------",
        "  The information of current configuration occupied user(s) :",
        f"  Occupied time  : {r.get('locked_since', '')}",
        f"  User name      : {r['user']}",
        f"  User interface : {ui_name(r)}{'  (本会话)' if r['key'] == shell.session_key() else ''}",
        f"  IP address     : {r.get('peer') or '-'}",
        "  -------------------------------------------------------------------",
    ])


def display_users(shell) -> str | None:
    """主程序会话表里的 display users；不在主程序里返回 None（由调用方按旧方式显示）"""
    h = _hub(shell)
    if h is None:
        return None
    from .hub import ui_name

    me = shell.session_key()
    holder = h.cfg_holder()
    rows = ["  User-intf   Delay    Type     Network Address        AuthenStatus  AuthorcmdFlag  Username"]
    listed = h.list_sessions()
    if not any(r["key"] == me for r in listed):
        # necli -c / 脚本 / Web 下发的一次性会话不进会话表，但执行 display users 的人总能看到自己（与真机一致）
        src = getattr(shell, "source", "cli")
        ui, typ = {"cli": ("CON 0", "console"), "web": ("WEB 0", "Web"), "ssh": ("VTY -", "SSH")}.get(src, ("CON 0", src))
        rows.append(f"+ {ui:<11} 00:00:00 {typ:<8} {'-':<22} {'pass' if getattr(shell, 'auth', None) else 'no':<13} "
                    f"no             {getattr(shell, 'user', '') or '-'}")
    for r in listed:
        mark = "+" if r["key"] == me else " "
        typ = {"con": "console", "vty": "SSH", "netconf": "NETCONF"}.get(r["kind"], r["kind"])
        lock = "  (configuration exclusive)" if holder and holder["key"] == r["key"] else ""
        rows.append(f"{mark} {ui_name(r):<11} {_delay(r.get('active')):<8} {typ:<8} {(r.get('peer') or '-'):<22} "
                    f"{'pass' if r.get('auth') != 'none' else 'no':<13} no             {r['user']}{lock}")
    return "\n".join(rows)


def _delay(active) -> str:
    if not active:
        return "00:00:00"
    sec = max(0, int(time.time() - float(active)))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"
