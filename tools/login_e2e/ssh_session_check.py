# 模拟 SSH 命令行会话（不需要 paramiko）：假通道驱动 sshd.Manager._cli。
# 用法：python3 tools/login_e2e/ssh_session_check.py src tools/ne_behavior_check.py
import os, sys, tempfile, types, socket
sys.path.insert(0, sys.argv[1])
os.environ["NE_BOOTSTRAP"] = "empty"
from pathlib import Path
import importlib.util
spec = importlib.util.spec_from_file_location("chk", sys.argv[2]); chk = importlib.util.module_from_spec(spec); spec.loader.exec_module(chk)
from ge_ne import hub, aaa, sshd
root = tempfile.mkdtemp()
n = chk._boot(root)
from ge_ne.cli import Shell
Shell(n).run_lines(["system-view", 'header shell information "Welcome NOC"', "user-interface maximum-vty 1", "return"])
hub.register("sshne", n)
class Chan:
    def __init__(self, data): self.data = [d.encode() for d in data]; self.out = b""
    def settimeout(self, t): pass
    def recv(self, n):
        if not self.data: return b""
        return self.data.pop(0)
    def sendall(self, b): self.out += b
    def close(self): pass
r = aaa.authenticate(Path(root), "admin", chk.PW, "ssh", peer="10.1.1.1", via="SSH")
srv = types.SimpleNamespace(user="admin", level=r.level, peer="10.1.1.1:5000", auth=r, kind="cli")
m = sshd.Manager("sshne", Path(root))
m.sessions[1] = {"id": 1, "type": "cli", "user": "admin", "peer": "10.1.1.1:5000"}
ch = Chan(["y\r", "Init@pass123\r", "New@pass2026\r", "New@pass2026\r", "system-view\r", "sysname SSH-R\r", "return\r", "save\r", "y\r", "display users\r", "quit\r"])
m._cli(ch, srv, 1)
out = ch.out.decode()
print(out[-1500:])
print("PASSWORD CHANGED:", aaa.authenticate(Path(root), "admin", "New@pass2026", "ssh").ok)
print("SYSNAME:", n.sysname)
