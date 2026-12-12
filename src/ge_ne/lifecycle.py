"""网元运行阶段：与真实路由器一样，系统起来、配置恢复完成之后才允许登录。

阶段写在 /var/lib/whitebox/<网元>/lifecycle.json（原子替换），由主程序维护：

  starting    主程序已起，正在拉起 VPP / FRR
  restoring   正在回放启动配置（detail 给出进度 n/总数）
  ready       配置恢复完成、管理服务已起，可以登录
  rebooting   执行 reboot，正在按启动配置重启
  restarting  数据面异常，正在热重启（按运行配置恢复）
  stopping    正在停止
  stopped     已停止

读的一方（necli、SSH、Web）只认 state()：阶段不是 stopped、但主程序进程已经不在了，按“已停止（异常退出）”处理；
旧版本没有 lifecycle.json 时按主程序是否在运行判断，保持兼容。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

BASE = Path(os.environ.get("NE_STATE_BASE", "/var/lib/whitebox"))

# reboot 命令经 SIGUSR1 通知主程序；信号处理只置这个标志，主循环看到后执行（见 supervisor.cold_restart）
REBOOT_REQUEST = {"pending": False, "why": ""}

BOOTING = ("starting", "restoring", "rebooting", "restarting")
TEXT = {
    "starting": "正在启动（拉起转发面与路由协议进程）",
    "restoring": "正在恢复配置",
    "ready": "运行中",
    "rebooting": "正在重启",
    "restarting": "正在热重启（转发面异常，按运行配置恢复）",
    "stopping": "正在停止",
    "stopped": "已停止",
    "absent": "不存在（从未启动过）",
}


def root_of(name: str) -> Path:
    return BASE / name


def _path(root: Path) -> Path:
    return Path(root) / "lifecycle.json"


def read(root: Path) -> dict:
    try:
        return json.loads(_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def mark(root: Path, phase: str, detail: str = "", pid: int | None = None) -> None:
    """主程序记录阶段。started（本次启动时刻）在 starting/rebooting/restarting 时重置，其余阶段沿用。"""
    root = Path(root)
    cur = read(root)
    now = time.time()
    data = {
        "phase": phase,
        "detail": detail,
        "pid": pid if pid is not None else (cur.get("pid") if phase in ("stopped",) else os.getpid()),
        "since": now,
        "started": cur.get("started", now),
        "ready_at": cur.get("ready_at"),
    }
    if phase == "starting" and cur.get("phase") not in ("rebooting", "restarting"):
        data["started"] = now
    if phase in ("rebooting",):
        data["started"] = now
    if phase == "ready":
        data["ready_at"] = now
    try:
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / f".lifecycle.json.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, _path(root))
    except OSError:
        pass


def pid_alive(pid) -> bool:
    """进程在、且是网元主程序（避免 PID 被别的进程复用时误判）"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ")
    except OSError:
        return True
    return b"ge_ne" in cmd or b"startup" in cmd


def sock_reachable(path: str | None, timeout: float = 0.5) -> bool:
    if not path:
        return False
    import socket

    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sk:
            sk.settimeout(timeout)
            sk.connect(path)
        return True
    except OSError:
        return False


def runtime_sockets_alive(runtime: dict) -> bool:
    """转发面控制 socket 或路由协议 vty 任一可连 => 网元在跑"""
    import glob

    if sock_reachable(runtime.get("vpp_sock")):
        return True
    inst = runtime.get("frr") or ""
    return bool(inst) and any(sock_reachable(p) for p in glob.glob(f"/var/run/frr/{inst}/*.vty"))


def _container_alive(root: Path) -> bool:
    """容器网元从宿主机看：记录的 PID 是容器内编号（主程序常为 1），在宿主机上对应无关进程，
    不能用来判活；改看网元的 socket 是否可连。只对容器网元（runtime.json 里 netns 为空）这样判断。"""
    try:
        rt = json.loads((Path(root) / "runtime.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if rt.get("netns") or os.environ.get("NE_IN_CONTAINER") == "1":
        return False
    return runtime_sockets_alive(rt)


def state(root: Path) -> dict:
    """返回 {"phase", "detail", "text", "pid", "since", "started"}。phase 为上面列出的值之一或 absent。"""
    root = Path(root)
    cur = read(root)
    if not cur:
        # 旧版本主程序：没有阶段文件，按 runtime.json 里的主程序进程判断
        try:
            rt = json.loads((root / "runtime.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rt = {}
        if not rt:
            phase = "absent"
        elif rt.get("supervisor_pid") and not rt.get("clean_stop") and (
                pid_alive(rt.get("supervisor_pid")) or _container_alive(root)):
            phase = "ready"
        else:
            phase = "stopped"
        return {"phase": phase, "detail": "", "text": TEXT[phase], "pid": rt.get("supervisor_pid"),
                "since": None, "started": None}
    phase = cur.get("phase") or "stopped"
    detail = cur.get("detail") or ""
    if phase != "stopped" and not pid_alive(cur.get("pid")) and not _container_alive(root):
        detail = f"主程序已退出（最后阶段：{TEXT.get(phase, phase)}）"
        phase = "stopped"
    return {"phase": phase, "detail": detail, "text": TEXT.get(phase, phase), "pid": cur.get("pid"),
            "since": cur.get("since"), "started": cur.get("started"), "ready_at": cur.get("ready_at")}


def is_ready(root: Path) -> bool:
    return state(root)["phase"] == "ready"


def not_ready_message(name: str, st: dict) -> str:
    """登录被拒时给人看的话：说清楚现在是什么状态、怎么办"""
    phase = st["phase"]
    if phase == "absent":
        return (f"Error: 网元 {name} 不存在或从未启动过。"
                f"启动：systemctl enable --now whitebox-ne@{name}（或 scripts/start-ne.sh <routing|security> {name}）")
    if phase in ("stopped", "stopping"):
        why = f"（{st['detail']}）" if st.get("detail") else ""
        return (f"Error: 网元 {name} 未运行{why}，不能登录。"
                f"启动：systemctl start whitebox-ne@{name}；查看原因：journalctl -u whitebox-ne@{name} -n 50")
    detail = f"，{st['detail']}" if st.get("detail") else ""
    return f"Info: 网元 {name} {st['text']}{detail}，请稍候再登录。"


def wait_ready(root: Path, timeout: float, on_progress=None, interval: float = 1.0) -> dict:
    """等网元进入 ready；已停止/不存在立即返回。on_progress(st) 在阶段或进度变化时调用。"""
    end = time.time() + max(0.0, timeout)
    last = None
    while True:
        st = state(root)
        if st["phase"] in ("ready", "stopped", "absent", "stopping"):
            return st
        key = (st["phase"], st.get("detail"))
        if on_progress and key != last:
            on_progress(st)
        last = key
        if time.time() >= end:
            return st
        time.sleep(interval)


def request_reboot(root: Path) -> str:
    """necli / SSH / NETCONF 会话调用：通知本网元主程序冷重启（SIGUSR1，由 Supervisor 执行）。
    返回空串表示已通知，否则返回不能重启的原因。只给登记在 lifecycle.json 里、确认是网元主程序的进程发信号。"""
    import signal

    st = state(Path(root))
    if st["phase"] != "ready":
        return f"网元当前{st['text']}，不能重启"
    try:
        os.kill(int(st.get("pid")), signal.SIGUSR1)
    except (OSError, TypeError, ValueError) as exc:
        return f"通知主程序失败：{exc}"
    return ""
