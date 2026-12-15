"""活动告警表（alarms.json）的唯一读写入口，以及进程内事件总线。

以前主程序、配置模块、BFD 巡检、启动流程各自“读-改-写” alarms.json，没有锁、也不是原子写：
两个线程同时改会丢告警；读到写了一半的文件按空表处理，紧接着写回去就把所有活动告警清空了。
现在都走这里：进程内一把锁 + 文件锁（necli 独立运行时也是另一个进程）+ 临时文件原子替换。

事件总线：告警产生/恢复、配置变更在主程序里发布，NETCONF 通知（create-subscription）等订阅。
"""

from __future__ import annotations

import fcntl
import json
import os
import queue
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_LOCK = threading.RLock()


@contextmanager
def _locked(root: Path):
    root = Path(root)
    with _LOCK:
        fd = None
        try:
            fd = os.open(root / ".alarms.lock", os.O_CREAT | os.O_RDWR, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            fd = None
        try:
            yield
        finally:
            if fd is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                finally:
                    os.close(fd)


def read(root: Path) -> dict:
    p = Path(root) / "alarms.json"
    for _ in range(3):
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except ValueError:  # 旧版本非原子写留下的半截文件：稍等重读，读不到按空
            time.sleep(0.01)
        except OSError:
            return {}
    return {}


def _write(root: Path, data: dict) -> None:
    p = Path(root) / "alarms.json"
    tmp = p.with_name(f".alarms.json.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def raise_(root: Path, key: str, text: str, severity: str = "major") -> None:
    with _locked(root):
        data = read(root)
        old = data.get(key)
        if old and old.get("text") == text and old.get("severity") == severity:
            return  # 同一告警重复上报，不改产生时间
        data[key] = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "time": time.strftime("%F %T"),
                     "text": text, "severity": severity}
        _write(root, data)


def clear(root: Path, key: str) -> bool:
    with _locked(root):
        data = read(root)
        if data.pop(key, None) is None:
            return False
        _write(root, data)
        return True


def clear_all(root: Path) -> None:
    with _locked(root):
        _write(root, {})


# ---------------------------------------------------------------- 事件总线（进程内）

_SUBS: list[queue.Queue] = []
_SUBS_LOCK = threading.Lock()


def subscribe(maxsize: int = 1000) -> queue.Queue:
    q: queue.Queue = queue.Queue(maxsize=maxsize)
    with _SUBS_LOCK:
        _SUBS.append(q)
    return q


def unsubscribe(q: queue.Queue) -> None:
    with _SUBS_LOCK:
        if q in _SUBS:
            _SUBS.remove(q)


def publish(kind: str, payload: dict) -> None:
    ev = {"kind": kind, "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **payload}
    with _SUBS_LOCK:
        subs = list(_SUBS)
    for q in subs:
        try:
            q.put_nowait(ev)
        except queue.Full:
            pass


def wait_saved(q: queue.Queue, root: str, timeout: float) -> bool:
    """常驻服务的对账节拍：本网元配置一保存就返回 True，否则最多等 timeout 秒返回 False。

    取代固定 sleep 轮询，配置改动即时生效；其他事件直接丢弃。"""
    end = time.monotonic() + timeout
    while (left := end - time.monotonic()) > 0:
        try:
            ev = q.get(timeout=left)
        except queue.Empty:
            return False
        if ev.get("kind") == "state-saved" and ev.get("root") == root:
            return True
    return False
