# 模拟网元主程序（无 VPP/FRR）：回放配置、开局建 admin、起管理通道、标记就绪
import os, sys, time, json
sys.path.insert(0, sys.argv[1])
base = sys.argv[2]
os.environ["NE_STATE_BASE"] = base
os.environ.setdefault("NE_BOOTSTRAP", "empty")
from pathlib import Path
from ge_ne import lifecycle, hub, mgmtcli
from ge_ne.backend import DryBackend
from ge_ne.node import Node
from ge_ne.cli import Shell
from ge_ne.profile import load_profile
from ge_ne.bootstrap import lines
root = Path(base) / "ne1"; root.mkdir(parents=True, exist_ok=True)
lifecycle.mark(root, "starting", "拉起转发面", pid=os.getpid())
time.sleep(float(sys.argv[3]) if len(sys.argv) > 3 else 0)
lifecycle.mark(root, "restoring", "0/10（startup）", pid=os.getpid())
n = Node(load_profile("routing"), DryBackend(), str(root))
Shell(n).run_lines(lines("routing", "legacy"), source="startup")
n.write_startup()
mgmtcli.bootstrap_admin(n, "admin", "Init@pass123")
Shell(n).run_lines(["system-view", "user-interface console 0", "authentication-mode aaa", "return",
                    "system-view", 'header login information "Authorized users only"', "return"])
h = hub.register("ne1", n); hub.serve(h)
lifecycle.mark(root, "ready", "配置已恢复", pid=os.getpid())
while True:
    time.sleep(1)
