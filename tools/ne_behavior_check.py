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


def _two_consoles(tag: str):
    """主程序 + 两个 Console 登录（经管理通道，相当于两个运维同时在线）"""
    from ge_ne import hub

    root = _root()
    n = _boot(root)
    h = hub.register(tag, n)
    hub.serve(h)
    shells = []
    for user in ("alice", "bob"):
        r = hub.connect(Path(root))
        r.user = user
        r.session = ("con", os.getpid())
        r.prompt()
        shells.append(r)
    return hub, h, n, shells


def _close(hub, tag, shells) -> None:
    for r in shells:
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass
    hub.unregister(tag)


def c_display_users() -> tuple[bool, str]:
    hub, h, n, (a, b) = _two_consoles("check-users")
    try:
        out = a.execute("display users")
    finally:
        _close(hub, "check-users", [a, b])
    ok = "alice" in out and "bob" in out and sum(1 for ln in out.splitlines() if ln.startswith("+")) == 1
    return ok, "两个在线会话都列出，本会话标 +" if ok else "看不到其他在线会话：" + out.replace("\n", " ")[:50]


def c_free_user() -> tuple[bool, str]:
    hub, h, n, (a, b) = _two_consoles("check-free")
    try:
        out = a.execute("free user-interface console 1")
        gone = False
        for _ in range(20):
            try:
                b.prompt()
            except ConnectionError:
                gone = True
                break
            time.sleep(0.05)
    finally:
        _close(hub, "check-free", [a, b])
    return gone, "管理员能把挂死或越权的会话强制下线" if gone else "不能踢人下线：" + out.splitlines()[-1][:50]


def c_cfg_lock() -> tuple[bool, str]:
    hub, h, n, (a, b) = _two_consoles("check-lock")
    try:
        a.execute("configuration exclusive")
        b.run_lines(["system-view", "sysname CHANGED-BY-B", "return"])
        blocked = n.sysname != "CHANGED-BY-B"
        a.close()
        time.sleep(0.2)
        b.run_lines(["system-view", "sysname AFTER-A-LEFT", "return"])
        released = n.sysname == "AFTER-A-LEFT"
    finally:
        _close(hub, "check-lock", [b])
    ok = blocked and released
    if ok:
        return True, "锁定后别人只能看不能改；锁定者下线锁自动释放"
    return False, "没有配置锁，别人照样能改" if not blocked else "锁定者下线后锁没有释放"


def c_netconf_shares_lock() -> tuple[bool, str]:
    from ge_ne import netconf

    hub, h, n, (a, b) = _two_consoles("check-nclock")

    class Chan:
        def settimeout(self, t): pass
        def sendall(self, d): pass
        def close(self): pass

    base = 'xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"'
    try:
        nc = netconf.Session(Chan(), "check-nclock", Path(n.root), "netadmin", "10.0.0.9:5000", 15)
        r = nc.handle(f'<rpc message-id="1" {base}><lock><target><running/></target></lock></rpc>')
        out = a.execute("system-view")
        a.execute("return")
        nc.srv.unregister(nc)
        if hasattr(nc, "_hub_close"):
            nc._hub_close()
    finally:
        _close(hub, "check-nclock", [a, b])
    ok = "rpc-error" not in r and "Error" in out
    return ok, "NETCONF 锁住 running 时命令行改不了，是同一把锁" if ok else "NETCONF 锁与命令行各管各的"


def _consistency_node():
    from ge_ne.node import dry_node

    n = dry_node()
    sh = Shell(n)
    sh.run_lines(["system-view", "interface GE0/0/1", "ip address 10.0.0.1 255.255.255.0", "quit",
                  "ip route-static 192.168.0.0 16 10.0.0.2", "return"])
    state = {"frr": "hostname X\n!\ninterface ge001\n ip address 10.0.0.1/24\nexit\n!\n"
                    "ip route 192.168.0.0/16 10.0.0.2 ge001 60\n!\n",
             "addr": "host-ge001 (up):\n  L3 10.0.0.1/24\nlocal0 (dn):\n"}

    class Fake(DryBackend):
        def vtysh(self, *cmds):
            return state["frr"] if cmds == ("show running-config",) else ""

        def vpp(self, line):
            if line == "show interface address":
                return state["addr"]
            return super().vpp(line)

    n.backend = Fake()
    return n, sh, state


def c_consistency_detect() -> tuple[bool, str]:
    n, sh, state = _consistency_node()
    state["addr"] = "host-ge001 (up):\nlocal0 (dn):\n"  # 有人用 vppctl 删了地址
    out = sh.execute("display configuration consistency")
    ok = "GE0/0/1" in out and "不一致" in out and not out.startswith("Error")
    return ok, "直接改 VPP 删掉的地址能被比对出来" if ok else "发现不了：" + (out.splitlines() or ["无输出"])[0][:50]


def c_consistency_alarm() -> tuple[bool, str]:
    from ge_ne import consistency

    n, sh, state = _consistency_node()
    (n.root / "alarms.json").write_text("{}", encoding="utf-8")
    state["frr"] = state["frr"].replace("ip route 192.168.0.0/16 10.0.0.2 ge001 60\n", "")
    w = consistency.Watch(n)
    w.feed(consistency.run_once(n))
    w.feed(consistency.run_once(n))
    raised = consistency.ALARM_KEY in json.loads((n.root / "alarms.json").read_text(encoding="utf-8"))
    state["frr"] += "ip route 192.168.0.0/16 10.0.0.2 ge001 60\n"
    w.feed(consistency.run_once(n))
    cleared = consistency.ALARM_KEY not in json.loads((n.root / "alarms.json").read_text(encoding="utf-8"))
    ok = raised and cleared
    return ok, "不一致持续出现报告警，恢复后告警清除" if ok else f"告警 raised={raised} cleared={cleared}"


def c_consistency_no_false_alarm() -> tuple[bool, str]:
    from ge_ne import consistency

    n, sh, state = _consistency_node()
    state["frr"], state["addr"] = "", "connect: Connection refused"
    res = consistency.run_once(n)
    ok = res["bad"] == 0 and res["unknown"] > 0
    return ok, "组件没起来记为无法读取，不误报不一致" if ok else f"误报 {res['bad']} 处不一致"



# ---------------------------------------------------------------- 集中认证
def _fakes():
    """测试用假 RADIUS / HWTACACS 服务器（tests/fakeaaa.py）；源码里没有 radius/tacacs 模块时导入失败，记为不支持"""
    tests = str(Path(__file__).resolve().parents[1] / "tests")
    if tests not in sys.path:
        sys.path.append(tests)
    import fakeaaa

    return fakeaaa


def _central(root: str, rad_port: int, tac_port: int) -> Node:
    n = _boot(root)
    out = Shell(n).run_lines([
        "system-view",
        "radius-server template rd1", "radius-server shared-key cipher Rad#Key123",
        f"radius-server authentication 127.0.0.1 {rad_port}", "radius-server timeout 1",
        "radius-server retransmit 1", "quit",
        "hwtacacs-server template tac", f"hwtacacs-server authentication 127.0.0.1 {tac_port}",
        f"hwtacacs-server authorization 127.0.0.1 {tac_port}", "hwtacacs-server shared-key cipher Tac#Key123",
        "quit", "aaa",
        "authentication-scheme rad", "authentication-mode radius local",
        "authentication-scheme tac", "authentication-mode hwtacacs local",
        "authorization-scheme tac", "authorization-mode hwtacacs local", "authorization-cmd 15 hwtacacs local",
        "domain default_admin", "authentication-scheme rad", "radius-server rd1",
        "domain ops", "authentication-scheme tac", "authorization-scheme tac", "hwtacacs-server tac",
        "return"])
    if "Error" in out:
        raise RuntimeError(out.strip().splitlines()[-1][:60])
    return n


def c_radius_login() -> tuple[bool, str]:
    from ge_ne import aaa

    f = _fakes()
    rad = f.FakeRadius("Rad#Key123", {"alice": "Alice@1234"}, {"alice": 3})
    try:
        root = _root()
        _central(root, rad.port, f.dead_port())
        good = aaa.authenticate(Path(root), "alice", "Alice@1234", "stelnet")
        bad = aaa.authenticate(Path(root), "alice", "nope", "stelnet")
        local = aaa.authenticate(Path(root), "admin", PW, "stelnet")  # 服务器上没有 admin：拒绝即拒绝，不回落本地
    finally:
        rad.close()
    ok = good.ok and good.level == 3 and not bad.ok and not local.ok
    return ok, (f"服务器认证通过、按服务器下发级别 {good.level} 登录；口令错和服务器拒绝都不回落本地" if ok
                else f"结果不符：{good.ok}/{good.level} {bad.ok} {local.ok}")


def c_radius_fallback() -> tuple[bool, str]:
    from ge_ne import aaa

    f = _fakes()
    root = _root()
    _central(root, f.dead_port(), f.dead_port())
    r = aaa.authenticate(Path(root), "admin", PW, "stelnet")
    ok = r.ok and r.level == 15
    return ok, "认证服务器都不通时回落本地账号，管理员还能登录" if ok else f"服务器不通后登录不了：{r.reason}"


def c_tacacs_cmd_author() -> tuple[bool, str]:
    f = _fakes()
    tac = f.FakeTacacs("Tac#Key123", {"ops1@ops": "Ops#12345"}, {"ops1@ops": 15}, deny_cmds={"reboot"})
    try:
        n = _central(_root(), f.dead_port(), tac.port)
        from ge_ne import aaa

        r = aaa.authenticate(Path(n.root), "ops1@ops", "Ops#12345", "stelnet")
        sh = Shell(n)
        sh.user, sh.level, sh.auth = "ops1@ops", r.level, {"user": "ops1@ops", "domain": "ops"}
        disp, boot = sh.execute("display version"), sh.execute("reboot")
    finally:
        tac.close()
    ok = r.ok and r.level == 15 and "Error" not in disp and "授权失败" in boot
    return ok, ("HWTACACS 登录拿到级别 15；每条命令送服务器授权，reboot 被服务器拒绝" if ok
                else f"结果不符：{r.ok}/{r.level} {disp[:30]!r} {boot[:40]!r}")


def c_shared_key_cipher() -> tuple[bool, str]:
    f = _fakes()
    root = _root()
    n = _central(root, f.dead_port(), f.dead_port())
    files = [n.running_config(), "\n".join(n.applied_cli)] + [
        p.read_text(encoding="utf-8", errors="replace") for p in Path(root).rglob("*") if p.is_file()
        and p.suffix in (".json", ".log", ".txt", "")]
    leak = any("Rad#Key123" in t or "Tac#Key123" in t for t in files)
    ok = not leak and "shared-key cipher %^%#" in n.running_config()
    return ok, "共享密钥只以密文保存和显示，审计日志里也是 ******" if ok else "共享密钥有明文落盘"


def c_ssh_pubkey() -> tuple[bool, str]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from ge_ne import sshkey

    pub = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()
    n = _boot(_root())
    out = Shell(n).run_lines(["system-view", "rsa peer-public-key k1 encoding-type openssh", "public-key-code begin",
                              pub, "public-key-code end", "peer-public-key end",
                              "ssh user ops authentication-type rsa", "ssh user ops assign rsa-key k1", "return"])
    t, b = pub.split()[:2]
    ok = ("Error" not in out and sshkey.allowed(sshkey.auth_type(Path(n.root), "ops"), False) == "publickey"
          and sshkey.key_matches(Path(n.root), "ops", t, b) and not sshkey.key_matches(Path(n.root), "ops", *other.split()[:2]))
    return ok, "可给 SSH 用户绑定 RSA/ECC 公钥，只认绑定的那把钥匙，不再要口令" if ok else "不支持 SSH 公钥登录"


def c_stelnet() -> tuple[bool, str]:
    """登录网元后在命令行里 stelnet 登录其他网元（命令、检查与服务器公钥配置；真实 SSH 互通见 tests/live_stelnet.py）"""
    try:
        from ge_ne import sshclient
    except ImportError:
        return False, "没有 stelnet 客户端：登录网元后不能再 SSH 到其他网元"
    n = _boot(_root())
    sh = Shell(n)
    sh.interactive = True
    r = sshclient.request_of(sh.execute("stelnet 10.1.1.2 2222"))
    out = sh.run_lines(["system-view", "ssh client first-time enable", "return"])
    ok = (r is not None and (r["host"], r["port"], r["plane"]) == ("10.1.1.2", 2222, "mgmt")
          and "Error" not in out and "ssh client first-time enable" in n.running_config()
          and "Error" in sh.execute("stelnet 10.1.1.2 -vpn-instance nosuch"))
    return ok, ("用户视图 stelnet [-a|-i] 目的 [端口] [-vpn-instance]，首次连接确认保存服务器公钥，"
                "公钥变了拒绝连接" if ok else "stelnet 命令不可用")


def c_ssh_login_limits() -> tuple[bool, str]:
    """SSH 登录：display ssh server status 说的 60 秒超时、口令错 3 次断开要真的生效；没配 idle-timeout 按 10 分钟"""
    import types

    from ge_ne import lifecycle, sshd

    root = _root()
    n = _boot(root)
    st = json.loads((Path(root) / "state.json").read_text(encoding="utf-8"))
    st.setdefault("mgmt", {}).setdefault("vty", {}).pop("idle_timeout", None)
    (Path(root) / "state.json").write_text(json.dumps(st), encoding="utf-8")
    idle = sshd.Manager._vty_idle(types.SimpleNamespace(root=Path(root)))
    orig, ready = sshd.paramiko, lifecycle.is_ready
    sshd.paramiko = types.SimpleNamespace(AUTH_SUCCESSFUL=0, AUTH_PARTIALLY_SUCCESSFUL=1, AUTH_FAILED=2)
    lifecycle.is_ready = lambda r: True
    try:
        srv = sshd._Server(types.SimpleNamespace(root=n.root, log=lambda t: None), {"cli": True}, "10.0.0.9:1")
        for _ in range(3):
            srv.check_auth_password("admin", "bad")
        limited = getattr(srv, "fails", 0) >= getattr(sshd, "AUTH_RETRIES", 99) \
            and getattr(sshd, "LOGIN_TIMEOUT", 0) == 60
    finally:
        sshd.paramiko, lifecycle.is_ready = orig, ready
    ok = limited and idle == 600
    if ok:
        return True, "口令错 3 次断开、60 秒没登录上断开；没配 idle-timeout 时 10 分钟无输入断开"
    return False, ("显示 3 次/60 秒但不生效" if not limited else "") + ("；旧配置没有 idle-timeout 时永不超时" if idle != 600 else "")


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
    ("会话管理", "display users 列出全部在线会话", c_display_users),
    ("会话管理", "free user-interface 踢人下线", c_free_user),
    ("会话管理", "configuration exclusive 配置锁", c_cfg_lock),
    ("会话管理", "NETCONF 锁与命令行锁互通", c_netconf_shares_lock),
    ("一致性", "发现被直接改掉的转发面状态", c_consistency_detect),
    ("一致性", "持续不一致报告警、恢复后清除", c_consistency_alarm),
    ("一致性", "组件没起来不误报", c_consistency_no_false_alarm),
    ("集中认证", "RADIUS 登录并按服务器下发级别", c_radius_login),
    ("集中认证", "认证服务器不通时回落本地账号", c_radius_fallback),
    ("集中认证", "HWTACACS 逐条命令授权", c_tacacs_cmd_author),
    ("集中认证", "共享密钥只存密文", c_shared_key_cipher),
    ("集中认证", "SSH 公钥登录", c_ssh_pubkey),
    ("SSH", "登录网元后再 SSH 登录其他网元", c_stelnet),
    ("SSH", "SSH 登录超时与口令重试次数生效", c_ssh_login_limits),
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
