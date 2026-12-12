# 模拟 Console（necli）真实终端登录：用伪终端驱动 necli，主程序用 fake_startup.py 模拟（无 VPP/FRR）。
# 用法：python3 tools/login_e2e/console_check.py src
import os, pty, sys, time, select, subprocess, shutil, tempfile
SRC = sys.argv[1]
base = tempfile.mkdtemp(prefix="e2e-")
env = dict(os.environ, NE_STATE_BASE=base, PYTHONPATH=SRC, NE_BOOTSTRAP="empty")
here = os.path.dirname(os.path.abspath(__file__))
log = []

def spawn(args):
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(sys.executable, [sys.executable, "-m", "ge_ne.cli", "--name", "ne1"] + args, env)
    return pid, fd

PEND = {}

def expect(fd, pat, t=15):
    buf = PEND.get(fd, b"")
    end = time.time() + t
    while True:
        i = buf.find(pat.encode())
        if i >= 0:
            PEND[fd] = buf[i + len(pat.encode()):]
            log.append(buf[:i + len(pat.encode())].decode(errors="replace"))
            return True
        if time.time() >= end:
            break
        r, _, _ = select.select([fd], [], [], 0.2)
        if r:
            try:
                d = os.read(fd, 4096)
            except OSError:
                break
            if not d:
                break
            buf += d
    PEND[fd] = b""
    log.append(buf.decode(errors="replace"))
    return False

def send(fd, s):
    os.write(fd, s.encode())

res = {}
# 1. 网元没起来：necli 拒绝
p = subprocess.run([sys.executable, "-m", "ge_ne.cli", "--name", "ne1", "--no-wait", "-c", "display version"],
                   env=env, capture_output=True, text=True)
res["未启动拒绝登录"] = p.returncode != 0 and "Error" in (p.stderr + p.stdout)
log.append(p.stderr + p.stdout)
# 2. 主程序正在启动：necli 等待后自动进入
srv = subprocess.Popen([sys.executable, os.path.join(here, "fake_startup.py"), SRC, base, "3"], env=env)
time.sleep(0.8)
t0 = time.time()
p = subprocess.run([sys.executable, "-m", "ge_ne.cli", "--name", "ne1", "--wait", "30", "-c", "display current-configuration | include sysname"],
                   env=env, capture_output=True, text=True)
res["启动中等待就绪后执行"] = p.returncode == 0 and time.time() - t0 > 1.5 and "sysname" in p.stdout
log.append(p.stderr + p.stdout)
# 3. Console 交互：header、AAA 登录、初始口令提示、配置经管理通道生效
pid, fd = spawn([])
ok = expect(fd, "Authorized users only") and expect(fd, "Username:")
send(fd, "admin\r"); ok = ok and expect(fd, "Password:")
send(fd, "wrong\r"); ok = ok and expect(fd, "rejected") and expect(fd, "Username:")
send(fd, "admin\r"); expect(fd, "Password:"); send(fd, "Init@pass123\r")
ok_init = expect(fd, "initial password")
send(fd, "n\r")
ok_prompt = expect(fd, ">")
send(fd, "system-view\r"); expect(fd, "]")
send(fd, "sysname VIA-CONSOLE\r"); expect(fd, "VIA-CONSOLE]")
send(fd, "return\r"); expect(fd, "<VIA-CONSOLE>")
send(fd, "display users\r"); ok_users = expect(fd, "CON 0")
expect(fd, "<VIA-CONSOLE>")
send(fd, "save\r"); ok_save = expect(fd, "[Y/N]")
send(fd, "y\r"); expect(fd, "<VIA-CONSOLE>")
# 第二个 Console 会话：配置锁跨进程生效，free user-interface 让对方进程立即退出
pid2, fd2 = spawn([])
expect(fd2, "Username:"); send(fd2, "admin\r"); expect(fd2, "Password:"); send(fd2, "Init@pass123\r")
expect(fd2, "initial password"); send(fd2, "n\r"); expect(fd2, "<VIA-CONSOLE>")
send(fd, "configuration exclusive\r"); expect(fd, "<VIA-CONSOLE>")
send(fd2, "system-view\r"); ok_lock = expect(fd2, "locked by other user"); expect(fd2, "<VIA-CONSOLE>")
send(fd, "undo configuration exclusive\r"); expect(fd, "<VIA-CONSOLE>")
send(fd, "free user-interface console 1\r"); expect(fd, "[Y/N]")
send(fd, "y\r"); ok_free = expect(fd, "强制下线") and expect(fd2, "本会话已被结束", 10)
gone = False
for _ in range(50):
    if os.waitpid(pid2, os.WNOHANG)[0]:
        gone = True
        break
    time.sleep(0.1)
expect(fd, "<VIA-CONSOLE>")
res["配置锁跨进程生效"] = ok_lock
res["free user-interface 让对方立即退出"] = ok_free and gone
send(fd, "quit\r"); time.sleep(0.5)
res["Console 登录前提示与AAA认证"] = ok
res["初始口令提示修改"] = ok_init
res["进入命令行"] = ok_prompt
res["display users 显示 Console 会话"] = ok_users
res["save 确认"] = ok_save
# 另一个会话看到 Console 会话的改动
p = subprocess.run([sys.executable, "-m", "ge_ne.cli", "--name", "ne1", "-c", "display current-configuration | include sysname"],
                   env=env, capture_output=True, text=True)
res["Console 改动对其他会话立即可见"] = "VIA-CONSOLE" in p.stdout and "Warning" not in p.stderr
log.append(p.stderr + p.stdout)
srv.terminate(); srv.wait()
for k, v in res.items():
    print("PASS" if v else "FAIL", k)
if os.environ.get("E2E_LOG"):
    open(os.environ["E2E_LOG"], "w").write("\n=====\n".join(log))
