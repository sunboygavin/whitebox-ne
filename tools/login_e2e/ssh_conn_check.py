# 模拟多个 SSH 命令行会话同时在线（不需要 paramiko）：假的 Transport/通道驱动 sshd.Manager._conn，
# 验证统一会话表（display users 的 VTY 号）、配置锁、free user-interface vty、VTY 上限。
# 用法：python3 tools/login_e2e/ssh_conn_check.py src tools/ne_behavior_check.py
import os, sys, tempfile, threading, queue, time, types
sys.path.insert(0, sys.argv[1])
os.environ["NE_BOOTSTRAP"] = "empty"
from pathlib import Path
import importlib.util
spec = importlib.util.spec_from_file_location("chk", sys.argv[2]); chk = importlib.util.module_from_spec(spec); spec.loader.exec_module(chk)
from ge_ne import hub, aaa, sshd
from ge_ne.cli import Shell

root = tempfile.mkdtemp()
n = chk._boot(root)
Shell(n).run_lines(["system-view", "aaa",
                    "local-user alice password irreversible-cipher Pass@2026aa1", "local-user alice service-type ssh",
                    "local-user alice privilege level 15",
                    "local-user bob password irreversible-cipher Pass@2026bb2", "local-user bob service-type ssh",
                    "local-user bob privilege level 15", "quit", "user-interface maximum-vty 2", "return"])
h = hub.register("sshne", n)


class Chan:
    def __init__(self):
        self.q = queue.Queue(); self.out = b""; self.closed = False; self.lock = threading.Lock()
    def settimeout(self, t): pass
    def recv(self, k):
        while not self.closed:
            try:
                return self.q.get(timeout=0.1)
            except queue.Empty:
                continue
        return b""
    def sendall(self, b):
        with self.lock:
            self.out += b
    def send_exit_status(self, rc): pass
    def close(self): self.closed = True
    def text(self):
        with self.lock:
            return self.out.decode(errors="replace")
    def type(self, line):
        self.q.put((line + "\r").encode())
    def wait(self, pat, t=5):
        end = time.time() + t
        while time.time() < end:
            if pat in self.text():
                return True
            time.sleep(0.05)
        return False


def fake_paramiko(user, pw, chan):
    class T:
        def __init__(self, conn): pass
        def add_server_key(self, k): pass
        def start_server(self, server):
            r = aaa.authenticate(Path(root), user, pw, "ssh", peer="10.1.1.%d" % (len(user)), via="SSH")
            server.user, server.level, server.kind, server.auth = user, r.level, "cli", r
            server.event.set()
        def accept(self, t): return chan
        def is_active(self): return True
        def close(self): chan.close()
    return types.SimpleNamespace(Transport=T)


m = sshd.Manager("sshne", Path(root))
m.keys = []


def login(user, pw):
    ch = Chan()
    orig = sshd.paramiko
    sshd.paramiko = fake_paramiko(user, pw, ch)
    th = threading.Thread(target=m._conn, args=(None, f"10.1.1.{len(user)}:5000", 22, {}), daemon=True)
    th.start()
    ch.wait(">")
    sshd.paramiko = orig
    return ch, th


res = {}
a, ta = login("alice", "Pass@2026aa1")
b, tb = login("bob", "Pass@2026bb2")
a.type("display users"); a.wait("bob")
t = a.text()
res["display users 列出两个 VTY 会话并标出自己"] = "VTY 0" in t and "VTY 1" in t and any(
    ln.startswith("+") and "alice" in ln for ln in t.replace("\r", "").splitlines())
c, tc = login("bob", "Pass@2026bb2")
res["超过 VTY 上限的登录被拒绝"] = "maximum" in c.text()
a.type("configuration exclusive"); a.wait("锁定")
b.type("system-view"); res["配置锁对其他 SSH 会话生效"] = b.wait("locked by other user")
a.type("undo configuration exclusive"); a.wait("已释放")
a.type("free user-interface vty 1"); a.wait("[Y/N]")
a.type("y"); a.wait("强制下线")
tb.join(5)
res["free user-interface vty 把对方断开"] = (not tb.is_alive()) and "freed by the administrator" in b.text()
res["被踢后会话表里没有它"] = all(r["user"] != "bob" for r in h.list_sessions())
a.type("quit"); ta.join(5)
res["退出后会话表清空"] = h.list_sessions() == []
for k, v in res.items():
    print("PASS" if v else "FAIL", k)
if os.environ.get("E2E_LOG"):
    open(os.environ["E2E_LOG"], "w").write(a.text() + "\n=====\n" + b.text() + "\n=====\n" + c.text())
