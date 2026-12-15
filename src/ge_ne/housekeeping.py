"""日志与状态文件的定期整理：按大小轮转，防止长期运行把磁盘写满。

网元是多个开源组件的集合（VPP、FRR 各守护进程）加管理面，各自往文件里写日志，原来都没有轮转。
这里由主程序每 5 分钟检查一次，超过上限就轮转：

  文件 -> 文件.1 -> 文件.2 ...（保留 keep 份，最老的删掉）

外部进程（VPP、FRR）一直开着日志文件不重开，所以用 copytruncate：先拷出一份，再把原文件截断为 0，
组件继续往同一个文件描述符写，不需要重启组件。管理面自己的日志（审计、登录记录等）同样处理。
"""

from __future__ import annotations

import glob
import os
import shutil
from pathlib import Path

MB = 1024 * 1024

# 网元数据目录 /var/lib/whitebox/<网元>/ 下的文件：(文件名, 上限, 保留份数)
ROOT_FILES = [
    ("audit.log", 50 * MB, 5),          # 审计：留得多一些
    ("ne.log", 10 * MB, 2),
    ("ssh.log", 10 * MB, 3),
    ("component-errors.log", 5 * MB, 2),
    ("ipsec-service.log", 10 * MB, 2),
    ("aaa-remote.log", 10 * MB, 2),
]
# 组件日志目录 /var/log/whitebox/<网元>/ 下的 *.log、*.stdout
LOG_LIMIT = 20 * MB
LOG_KEEP = 3


def rotate(path: Path, max_bytes: int, keep: int) -> bool:
    """超过 max_bytes 就轮转，返回是否轮转了"""
    try:
        if not path.is_file() or path.stat().st_size <= max_bytes:
            return False
        for i in range(keep - 1, 0, -1):
            src = path.with_name(f"{path.name}.{i}")
            if src.exists():
                os.replace(src, path.with_name(f"{path.name}.{i + 1}"))
        if keep >= 1:
            shutil.copyfile(path, path.with_name(f"{path.name}.1"))
        with open(path, "r+b") as fh:  # copytruncate：组件继续写同一个文件描述符
            fh.truncate(0)
        extra = path.with_name(f"{path.name}.{keep + 1}")
        if extra.exists():
            extra.unlink()
        return True
    except OSError:
        return False


def run(root: Path, log_dir: Path) -> list[str]:
    done = []
    for name, limit, keep in ROOT_FILES:
        if rotate(Path(root) / name, limit, keep):
            done.append(name)
    for p in glob.glob(str(Path(log_dir) / "*.log")) + glob.glob(str(Path(log_dir) / "*.stdout")):
        if rotate(Path(p), LOG_LIMIT, LOG_KEEP):
            done.append(os.path.basename(p))
    return done


def disk_usage(path: Path) -> tuple[int, int]:
    """(已用百分比, 剩余字节)"""
    try:
        st = os.statvfs(path)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        return (int(100 * (total - free) / max(1, total)), free)
    except OSError:
        return (0, 0)
