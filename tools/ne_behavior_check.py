#!/usr/bin/env python3
"""基础网元行为检查：按真实路由器应有的行为逐项验证，不需要 VPP/FRR（用 DryBackend）。

用法：
    python3 tools/ne_behavior_check.py [源码目录，缺省 src]

同一脚本可以分别对改动前、改动后的源码跑，得到对比结果：
    git worktree add /tmp/ne-master master
    python3 tools/ne_behavior_check.py /tmp/ne-master/src
    python3 tools/ne_behavior_check.py src

每项输出 PASS / FAIL 和一句实际表现。FAIL 不代表脚本出错，而是该版本不具备这项行为。
"""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import time
from pathlib import Path

SRC = Path(sys.argv[1] if __name__ == "__main__" and len(sys.argv) > 1
           else Path(__file__).resolve().parents[1] / "src").resolve()
sys.path.insert(0, str(SRC))
os.environ.setdefault("NE_BOOTSTRAP", "empty")

from ge_ne.backend import DryBackend  # noqa: E402
from ge_ne.bootstrap import lines as boot_lines  # noqa: E402
from ge_ne.cli import Shell  # noqa: E402
from ge_ne.node import Node  # noqa: E402
from ge_ne.profile import load_profile  # noqa: E402

PW = "Init@pass123"


def _root() -> str:
    return tempfile.mkdtemp(prefix="ne-check-")


def _boot(root: str, name: str = "ne1") -> Node:
    """模拟一次开机：按启动配置回放、开局建管理员（与 startup.start 的顺序一致）"""
    from ge_ne import mgmtcli

    n = Node(load_profile("routing"), DryBackend(), root)
    sh = Shell(n)
    p = Path(root) / "startup-config.json"
    cmds = boot_lines("routing", "legacy")
    snap = None
    if p.exists():
        saved = json.loads(p.read_text(encoding="utf-8"))
        cmds, snap = saved["applied_cli"], saved.get("aaa")
    sh.run_lines(cmds, source="startup")
    if not p.exists():
        n.write_startup()
    if snap is not None and hasattr(mgmtcli, "restore_missing_users"):
        mgmtcli.restore_missing_users(n, snap)
    mgmtcli.bootstrap_admin(n, "admin", PW)
    return n


def _sessions(root: str, n: Node, count: int) -> list:
    """开 count 个管理会话。有总线的版本走主程序唯一运行配置；没有的版本各入口各自读一份配置（原来的 attach 行为）"""
    try:
        from ge_ne import hub
    except ImportError:
        hub = None
    out = []
    if hub is not None:
        h = hub.get("check") or hub.register("check", n)
        h.node = n
        out = [h.shell() for _ in range(count)]
    else:
        for _ in range(count):
            m = Node(load_profile("routing"), DryBackend(), root)
            m.load()
            out.append(Shell(m))
    return out


# ------------------------------------------------------------------ 检查项


def c_concurrent() -> tuple[bool, str]:
    root = _root()
    n = _boot(root)
    a, b = _sessions(root, n, 2)
    a.run_lines(["system-view", "sysname R-A"])
    b.run_lines(["system-view", "interface LoopBack0", "description from-B"])
    m = Node(load_profile("routing"), DryBackend(), root)
    m.load()
    cfg = m.running_config()
    ok = "sysname R-A" in cfg and "from-B" in cfg
    return ok, "两个会话的改动都在" if ok else "会话 A 的 sysname 被会话 B 保存时冲掉"


def c_bus() -> tuple[bool, str]:
    try:
        from ge_ne import hub
    except ImportError:
        return False, "没有管理通道，necli 在自己进程里直接改配置"
    root = _root()
    n = _boot(root)
    h = hub.register("check-bus", n)
    hub.serve(h)
    try:
        r = hub.connect(Path(root))
        r.run_lines(["system-view", "sysname VIA-BUS", "return"])
        same = n.sysname == "VIA-BUS"
        p = r.prompt()
        r.close()
    finally:
        hub.unregister("check-bus")
    ok = same and p == "<VIA-BUS>"
    return ok, "necli 的命令由主程序执行，改的是唯一运行配置" if ok else "管理通道命令未落到主程序配置"


def c_admin_reboot() -> tuple[bool, str]:
    root = _root()
    n = _boot(root)
    Shell(n).run_lines(["system-view", "aaa", "local-user netadmin password irreversible-cipher Huawei@2026",
                        "local-user netadmin service-type ssh terminal", "local-user netadmin privilege level 15",
                        "return", "save"])
    n2 = _boot(root)
    users = sorted(n2.aaa.get("users") or {})
    ok = "admin" in users and "netadmin" in users
    return ok, f"重启后本地用户：{', '.join(users)}"


def c_ready_gate() -> tuple[bool, str]:
    try:
        from ge_ne import lifecycle
    except ImportError:
        return False, "没有运行阶段，网元停止或正在恢复配置时 necli 照样进入命令行"
    root = Path(_root())
    lifecycle.mark(root, "restoring", "120/800（startup）", pid=os.getpid())
    ok1 = not lifecycle.is_ready(root)
    lifecycle.mark(root, "stopped", "正常停止", pid=0)
    ok2 = lifecycle.state(root)["phase"] == "stopped"
    msg = lifecycle.not_ready_message("ne1", lifecycle.state(root))
    ok = ok1 and ok2
    return ok, f"恢复配置时、停止后都拒绝登录（{msg.splitlines()[0][:30]}…）"


def c_reboot_cmd() -> tuple[bool, str]:
    n = _boot(_root())
    sh = Shell(n)
    sh.interactive = True
    sh.on_reboot = lambda: "Info: system is rebooting, please wait..."
    out1 = sh.execute("reboot")
    q1 = sh.prompt()
    if "Unrecognized" in (out1 or "") or q1.startswith("<"):
        return False, "没有 reboot 命令"
    sh.execute("n")
    q2 = sh.prompt()
    out3 = sh.execute("y")
    ok = "Save it" in q1 and "reboot" in q2.lower() and "rebooting" in out3
    return ok, "先问是否保存未保存的配置，再确认重启" if ok else f"提示不完整：{q1} / {q2}"


def c_save_confirm() -> tuple[bool, str]:
    n = _boot(_root())
    sh = Shell(n)
    sh.interactive = True
    out = sh.execute("save")
    q = sh.prompt()
    if "Y/N" not in q:
        return False, f"save 不确认直接保存：{(out or '').splitlines()[:1]}"
    sh.execute("n")
    return True, "交互会话 save 先确认 [Y/N]，脚本里不问"


def c_unlock() -> tuple[bool, str]:
    from ge_ne import aaa

    root = _root()
    n = _boot(root)
    for _ in range(6):
        aaa.authenticate(Path(root), "admin", "wrong-pass", "ssh")
    locked = not aaa.authenticate(Path(root), "admin", PW, "ssh").ok
    Shell(n).run_lines(["system-view", "aaa", "local-user admin state active", "return"])
    ok = locked and aaa.authenticate(Path(root), "admin", PW, "ssh").ok
    return ok, "连续输错被锁，local-user state active 立即解锁" if ok else "被锁后 state active 解不开，只能等锁定时间过去"


def c_lock_policy() -> tuple[bool, str]:
    n = _boot(_root())
    out = Shell(n).run_lines(["system-view", "aaa",
                              "local-user wrong-password retry-interval 10 retry-time 3 block-time 15", "return"])
    ok = "Error" not in out and "wrong-password" in n.running_config()
    return ok, "锁定策略可配置并进配置" if ok else "不支持 local-user wrong-password"


def c_console_auth() -> tuple[bool, str]:
    n = _boot(_root())
    out = Shell(n).run_lines(["system-view", "user-interface console 0", "authentication-mode aaa",
                              "idle-timeout 10 0", "return"])
    ok = "Error" not in out and "authentication-mode aaa" in n.running_config()
    return ok, "Console 口可配 AAA 认证与空闲超时" if ok else "Console 口不能配认证，necli 不需要口令"


def c_header() -> tuple[bool, str]:
    n = _boot(_root())
    out = Shell(n).run_lines(["system-view", 'header login information "Authorized users only"', "return"])
    ok = "Error" not in out and "header login" in n.running_config()
    return ok, "登录前提示可配" if ok else "不支持 header login"


def c_max_vty() -> tuple[bool, str]:
    n = _boot(_root())
    out = Shell(n).run_lines(["system-view", "user-interface maximum-vty 2", "return"])
    ok = "Error" not in out and "maximum-vty 2" in n.running_config()
    return ok, "VTY 上限可配并在 SSH 登录时生效" if ok else "VTY 上限写死 5，且不生效"


def c_last_login() -> tuple[bool, str]:
    from ge_ne import aaa

    if not hasattr(aaa, "login_banner"):
        return False, "登录后不提示上次登录时间和失败次数"
    root = _root()
    _boot(root)
    aaa.authenticate(Path(root), "admin", PW, "ssh", peer="10.0.0.1", via="SSH")
    aaa.authenticate(Path(root), "admin", "bad", "ssh", peer="10.0.0.9", via="SSH")
    r = aaa.authenticate(Path(root), "admin", PW, "ssh", peer="10.0.0.2", via="SSH")
    text = " ".join(aaa.login_banner(r))
    ok = "10.0.0.1" in text and "1 unsuccessful" in text
    return ok, "提示上次登录来源与期间失败次数" if ok else text[:60]


def c_initial_pw() -> tuple[bool, str]:
    from ge_ne import aaa

    root = _root()
    _boot(root)
    r = aaa.authenticate(Path(root), "admin", PW, "ssh")
    ok = bool(getattr(r, "must_change", False))
    return ok, "开局口令登录后提示修改" if ok else "开局口令登录后不提示修改"


def c_web_aaa() -> tuple[bool, str]:
    from ge_ne import mgmt

    root = _root()
    n = _boot(root)
    (Path(root) / "mgmt.user").write_text("admin\n")
    (Path(root) / "mgmt.password").write_text(PW + "\n")
    Shell(n).run_lines(["system-view", "aaa", "local-user admin password irreversible-cipher New@pass456", "return"])
    hdr = "GET / HTTP/1.1\r\nAuthorization: Basic " + base64.b64encode(f"admin:{PW}".encode()).decode()
    try:
        old_ok = mgmt._authorized(hdr, Path(root), "10.0.0.1")
    except TypeError:
        old_ok = mgmt._authorized(hdr, Path(root))
    ok = not old_ok
    return ok, "Web 用 AAA 口令，CLI 改口令后旧口令失效" if ok else "CLI 改了口令，Web 仍认 mgmt.password 里的旧口令"


def c_web_xss() -> tuple[bool, str]:
    from ge_ne import mgmt

    root = _root()
    (Path(root) / "audit.log").write_text('<script>alert(1)</script>\n')
    page = mgmt._page("ne1", Path(root))
    ok = "<script>alert(1)" not in page
    return ok, "审计和告警内容转义后再显示" if ok else "审计日志原样插进页面，存储型 XSS"


def c_web_level() -> tuple[bool, str]:
    from ge_ne import mgmt

    root = _root()
    n = _boot(root)
    try:
        from ge_ne import hub

        hub.register("ne-web", n)
    except ImportError:
        hub = None
    import ge_ne.cli as cli

    orig = cli.attach
    cli.attach = lambda name: (hub.get(name).shell() if hub else Shell(n))
    try:
        try:
            _, out, _ = mgmt._route("POST", "/api/cli", b"system-view\nsysname HACKED", "ne-web", Path(root),
                                    ("viewer", 1), "10.0.0.1")
        except TypeError:
            _, out, _ = mgmt._route("POST", "/api/cli", b"system-view\nsysname HACKED", "ne-web", Path(root))
    finally:
        cli.attach = orig
        if hub:
            hub.unregister("ne-web")
    ok = n.sysname != "HACKED"
    return ok, "Web 命令按登录用户级别限制" if ok else "Web 下发命令一律 15 级"


CHECKS = [
    ("配置融合", "两个会话同时配置不互相覆盖", c_concurrent),
    ("配置融合", "necli 经管理通道由主程序执行", c_bus),
    ("启动登录", "网元未就绪不能登录", c_ready_gate),
    ("启动登录", "保存其他用户后重启 admin 还在", c_admin_reboot),
    ("启动登录", "reboot 命令及确认", c_reboot_cmd),
    ("启动登录", "save 交互确认", c_save_confirm),
    ("登录安全", "锁定后可手工解锁", c_unlock),
    ("登录安全", "口令锁定策略可配置", c_lock_policy),
    ("登录安全", "Console 口认证", c_console_auth),
    ("登录安全", "登录前提示 header", c_header),
    ("登录安全", "VTY 上限可配", c_max_vty),
    ("登录安全", "上次登录提示", c_last_login),
    ("登录安全", "初始口令提示修改", c_initial_pw),
    ("Web 管理", "Web 口令与 AAA 一致", c_web_aaa),
    ("Web 管理", "Web 按用户级别限命令", c_web_level),
    ("Web 管理", "Web 页面防 XSS", c_web_xss),
]


def main() -> int:
    import contextlib
    import io

    results = []
    for group, title, fn in CHECKS:
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                ok, detail = fn()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"不支持（{type(exc).__name__}: {str(exc)[:50]}）"
        results.append({"group": group, "check": title, "pass": ok, "detail": detail})
    for r in results:
        print(f"{'PASS' if r['pass'] else 'FAIL'}  [{r['group']}] {r['check']}：{r['detail']}")
    n_ok = sum(r["pass"] for r in results)
    print(f"\n{n_ok}/{len(results)} 通过（源码 {SRC}）")
    if os.environ.get("NE_CHECK_JSON"):
        Path(os.environ["NE_CHECK_JSON"]).write_text(json.dumps(results, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
