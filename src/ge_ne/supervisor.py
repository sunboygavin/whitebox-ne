"""网元主程序的守护部分：盯住 VPP、FRR 各守护进程，挂了就拉起并恢复配置。

层次：
  systemd（whitebox-ne@<网元>.service，Type=notify + WatchdogSec）
    └─ 主程序 python -m ge_ne.startup start --foreground（本模块的 Supervisor.run 循环）
         ├─ VPP（数据面）
         ├─ zebra / bgpd / isisd / ospfd / bfdd / staticd ...（控制面，控制面 netns 里）
         └─ 线程：SSH/NETCONF、SNMP/Syslog/NTP、Web、遥测

恢复策略：
- FRR 某个守护进程退出：单独拉起它，然后 `vtysh -b` 把最近一次落盘的 FRR 配置重新下发
  （配置每次变更后 2 秒内由本模块 `write memory` 落盘到 /etc/frr/<网元>/frr.conf）。
  zebra 重启后其它进程自动重连、重新上报路由；zebra_vpp 重连 VPP 后自行全量同步。
- VPP 退出或连续 3 次健康检查无响应：数据面状态全部丢失，走“热重启”——停掉全部 FRR，
  把当前运行配置（不是启动配置）写成 recover-config.json，主程序原地 exec 自己，按运行配置
  重新拉起整套网元。PID 不变，systemd 看到的仍是同一个服务。
- 主程序自己退出：systemd 重启服务。同一次开机内、且上次不是正常停止时，按运行配置恢复；
  正常停止（stop-ne.sh / systemctl stop）或重启主机后，按启动配置启动（与华为设备一致）。
- 同一组件 5 分钟内重启超过 5 次：退避到 60 秒一次并产生告警 process-flapping。

状态写在 /var/lib/whitebox/<网元>/process.json，`display process` 读取。
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

HEALTH_EVERY = 10.0
HOUSEKEEP_EVERY = 300.0
HEALTH_FAILS = 3
FLAP_WINDOW = 300.0
FLAP_LIMIT = 5


def boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def sd_notify(msg: str) -> None:
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect(addr)
            s.sendall(msg.encode())
    except OSError:
        pass


@dataclass
class Child:
    name: str
    argv: list[str]
    env: dict
    log: Path
    critical: bool = False  # True：挂了要整套热重启（VPP）
    proc: subprocess.Popen | None = None
    started: float = 0.0
    restarts: list[float] = field(default_factory=list)
    last_exit: str = ""
    next_try: float = 0.0
    health_fail: int = 0
    state: str = "init"

    def spawn(self) -> None:
        out = open(self.log, "a", encoding="utf-8")
        out.write(f"\n==== start {time.strftime('%F %T')} ====\n")
        out.flush()
        self.proc = subprocess.Popen(self.argv, stdout=out, stderr=subprocess.STDOUT, env=self.env,
                                     start_new_session=True)
        out.close()
        self.started = time.time()
        self.state = "running"
        self.health_fail = 0

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def exit_text(self) -> str:
        if self.proc is None:
            return ""
        rc = self.proc.returncode
        if rc is None:
            return ""
        if rc < 0:
            try:
                return f"signal {signal.Signals(-rc).name}"
            except ValueError:
                return f"signal {-rc}"
        return f"exit {rc}"


class Supervisor:
    def __init__(self, name: str, root: Path, log_dir: Path, profile: str, vpp: Child, frr: list[Child],
                 vpp_sock: str, recover_argv: list[str]):
        self.name = name
        self.root = root
        self.log_dir = log_dir
        self.profile = profile
        self.vpp = vpp
        self.frr = frr
        self.vpp_sock = vpp_sock
        self.recover_argv = recover_argv
        self.children = [vpp] + frr
        self.last_health = 0.0
        self.dirty_seen = 0.0
        self.events: list[str] = []
        self.stopping = False
        self._carry_over()

    def _carry_over(self) -> None:
        """热重启（VPP 挂掉后整机重起）或启动重试是 exec 新进程：把同一次开机里的事件、
        各进程重启次数接上，display process 才看得到发生过什么"""
        if os.environ.get("NE_RECOVER") != "1":
            return
        try:
            old = json.loads((self.root / "process.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if old.get("boot_id") != boot_id():
            return
        self.events = list(old.get("events") or [])[-50:]
        prev = {r.get("name"): r for r in old.get("children") or []}
        now = time.time()
        for c in self.children:
            r = prev.get(c.name) or {}
            n = int(r.get("restarts") or 0)
            c.restarts = [now - 600] * max(0, n - int(r.get("restarts_5min") or 0)) + \
                [now] * int(r.get("restarts_5min") or 0)
            if r.get("last_exit"):
                c.last_exit = r["last_exit"]
    # ------------------------------------------------------------ 工具
    def _now(self) -> str:
        """本地时间（按 clock timezone），10 秒缓存一次时区"""
        if time.time() - getattr(self, "_tz_at", 0) > 10:
            from .oam import local_now_root

            self._tz = local_now_root(self.root).utcoffset()
            self._tz_at = time.time()
        import datetime as _dt

        return _dt.datetime.now(_dt.timezone(self._tz)).strftime("%F %T")

    def note(self, text: str) -> None:
        line = f"{self._now()} {text}"
        self.events = (self.events + [line])[-50:]
        try:
            with (self.log_dir / "supervisor.log").open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass
        try:
            from .facade import plane_words
            from .oam import syslog

            # 日志缓冲区按网元模块名记（RM、FWD…）；supervisor.log 保留组件原名，排障用
            syslog(self.root, "warning", "SYSTEM", plane_words(text))
        except Exception:
            pass

    def alarm(self, key: str, text: str) -> None:
        from . import alarms

        try:
            from .facade import plane_words

            text = plane_words(text)
        except Exception:  # noqa: BLE001
            pass
        alarms.raise_(self.root, key, text, "major")

    def clear_alarm(self, key: str) -> None:
        from . import alarms

        alarms.clear(self.root, key)

    def _run(self, argv: list[str], timeout: float = 10) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(argv, 124, "", "timeout")

    def dump(self) -> None:
        rows = []
        now = time.time()
        for c in self.children:
            rows.append({"name": c.name, "pid": c.proc.pid if c.alive() else None, "state": c.state,
                         "uptime": int(now - c.started) if c.alive() else 0,
                         "restarts": len(c.restarts), "restarts_5min": len([t for t in c.restarts if now - t < FLAP_WINDOW]),
                         "last_exit": c.last_exit, "critical": c.critical})
        data = {"supervisor_pid": os.getpid(), "since": self.since, "boot_id": boot_id(), "children": rows,
                "threads": self._threads(), "events": self.events[-20:], "updated": self._now()}
        tmp = self.root / "process.json.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.root / "process.json")

    def _threads(self) -> list[dict]:
        import threading

        names = {t.name for t in threading.enumerate()}
        out = []
        for want, label in (("sshd", "SSH/NETCONF"), ("oam", "SNMP/Syslog/NTP"), ("telemetry", "遥测")):
            out.append({"name": label, "state": "running" if want in names else "stopped"})
        # Web 管理：线程在、且已在管理命名空间监听才算 running（端口占用等会在线程里重试）
        state = "stopped"
        if "mgmt-web" in names:
            from . import mgmt
            state = mgmt.WEB_STATE
        out.append({"name": "Web(HTTPS)", "state": state})
        return out

    # ------------------------------------------------------------ 主循环
    def run(self) -> None:
        self.since = self._now()
        for c in self.children:
            c.state = "running" if c.alive() else "stopped"
        self.mark_running()
        sd_notify("READY=1\nSTATUS=running")
        self.note(f"supervisor started pid {os.getpid()}")
        signal.signal(signal.SIGTERM, self._sigterm)
        signal.signal(signal.SIGINT, self._sigterm)
        while not self.stopping:
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001  守护循环本身不能死
                self.note(f"supervisor tick error: {exc!r}")
            sd_notify("WATCHDOG=1")
            time.sleep(1)

    def _sigterm(self, signum, frame) -> None:
        self.stopping = True
        raise SystemExit(0)

    def mark_running(self) -> None:
        rt = self.root / "runtime.json"
        try:
            data = json.loads(rt.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data.update({"boot_id": boot_id(), "clean_stop": False, "supervisor_pid": os.getpid()})
        rt.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def tick(self) -> None:
        now = time.time()
        # 0. reboot 命令（necli/SSH 经 SIGUSR1 通知）：按启动配置整套重启
        from .lifecycle import REBOOT_REQUEST

        if REBOOT_REQUEST.get("pending"):
            REBOOT_REQUEST["pending"] = False
            self.cold_restart(REBOOT_REQUEST.get("why") or "reboot")
            return
        if REBOOT_REQUEST.get("hot"):
            REBOOT_REQUEST["hot"] = False
            self.hot_restart("software upgrade", alarm=False)
            return
        # 1. VPP
        if not self.vpp.alive():
            self.vpp.last_exit = self.vpp.exit_text() or "gone"
            self.note(f"VPP exited ({self.vpp.last_exit}); hot restart of the whole NE")
            self.hot_restart(f"VPP {self.vpp.last_exit}")
            return
        # 2. FRR 守护进程。zebra 挂了其它守护进程与 RIB 的连接全部失效（重连后不会重新下发路由），
        #    与 watchfrr 一致：整组 FRR 按顺序重启
        zebra = next((c for c in self.frr if c.name == "zebra"), None)
        if zebra is not None and not zebra.alive() and now >= zebra.next_try:
            if zebra.state == "running":
                zebra.last_exit = zebra.exit_text() or "gone"
                self.note(f"zebra exited ({zebra.last_exit}); restarting all FRR daemons")
            self.restart_frr_all()
            return
        for c in self.frr:
            if c.alive():
                if c.state == "backoff":
                    c.state = "running"
                continue
            if c.state == "running":
                c.last_exit = c.exit_text() or "gone"
                c.state = "restarting"
                self.note(f"{c.name} exited ({c.last_exit})")
            if now < c.next_try:
                continue
            self.restart_frr(c)
        # 3. 健康检查
        if now - self.last_health >= HEALTH_EVERY:
            self.last_health = now
            self.health()
        # 4. FRR 配置落盘
        self.persist_frr()
        # 5. 告警历史：各模块只维护活动告警表 alarms.json，这里统一比对出产生/恢复事件
        self.track_alarms()
        # 6. 日志轮转与磁盘（每 5 分钟）
        if now - getattr(self, "last_housekeep", 0) >= HOUSEKEEP_EVERY:
            self.last_housekeep = now
            self.housekeep()
        self.dump()

    def housekeep(self) -> None:
        from . import housekeeping

        done = housekeeping.run(self.root, self.log_dir)
        if done:
            self.note("log rotated: " + ", ".join(done))
        pct, free = housekeeping.disk_usage(self.root)
        if pct >= 95 or (free and free < 200 * 1024 * 1024):
            self.alarm("disk-full", f"网元数据分区已用 {pct}%，剩 {free // (1024 * 1024)} MB；"
                                    "配置保存、日志与告警记录可能失败，请清理磁盘")
        elif pct < 90:
            self.clear_alarm("disk-full")

    def track_alarms(self) -> None:
        from . import alarms

        cur = alarms.read(self.root)
        prev = getattr(self, "_alarm_prev", None)
        hist = self.root / "alarm-history.jsonl"
        if prev is None:
            # 主程序刚起：上次退出前的活动告警不重复记“产生”，只记本次新出现的
            prev = {}
            if hist.exists():
                try:
                    for ln in hist.read_text(encoding="utf-8").splitlines()[-500:]:
                        e = json.loads(ln)
                        if e.get("event") == "raise":
                            prev[e["key"]] = e
                        else:
                            prev.pop(e.get("key"), None)
                    self._alarm_seq = max([json.loads(x).get("seq", 0) for x in
                                           hist.read_text(encoding="utf-8").splitlines()[-1:]] + [0])
                except (OSError, ValueError, KeyError):
                    prev = {}
        events = []
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        for k, v in cur.items():
            if k not in prev:
                events.append({"event": "raise", "key": k, "severity": v.get("severity"), "text": v.get("text"),
                               "ts": v.get("ts") or now})
        for k, v in prev.items():
            if k not in cur:
                events.append({"event": "clear", "key": k, "severity": v.get("severity"), "text": v.get("text"),
                               "ts": now})
        self._alarm_prev = {k: dict(v, key=k) for k, v in cur.items()}
        if not events:
            return
        seq = getattr(self, "_alarm_seq", 0)
        lines = []
        for e in events:
            seq += 1
            e["seq"] = seq
            lines.append(json.dumps(e, ensure_ascii=False))
        self._alarm_seq = seq
        for e in events:  # NETCONF 通知等订阅者
            alarms.publish("alarm", dict(e))
        try:
            old = hist.read_text(encoding="utf-8").splitlines() if hist.exists() else []
            keep = (old + lines)[-1000:]
            if len(old) + len(lines) > 1000:
                hist.write_text("\n".join(keep) + "\n", encoding="utf-8")
            else:
                with hist.open("a", encoding="utf-8") as fh:
                    fh.write("\n".join(lines) + "\n")
        except OSError:
            pass

    def _flap(self, c: Child) -> bool:
        now = time.time()
        c.restarts.append(now)
        recent = [t for t in c.restarts if now - t < FLAP_WINDOW]
        c.restarts = c.restarts[-100:]
        if len(recent) > FLAP_LIMIT:
            self.alarm("process-flapping", f"{c.name} 5 分钟内重启 {len(recent)} 次")
            return True
        return False

    def restart_frr(self, c: Child) -> None:
        flapping = self._flap(c)
        c.spawn()
        ok = self._wait_frr(c.name)
        if not ok:
            c.state = "backoff"
            c.next_try = time.time() + (60 if flapping else min(30, 2 ** min(5, len(c.restarts))))
            self.note(f"{c.name} restart failed, retry later")
            return
        # 进程新起来时没有配置：把落盘的 FRR 配置整体再下发一遍
        # 只给新起来的这个守护进程回放（其余守护进程配置没丢，重复下发会引起抖动）
        r = self._run(["vtysh", "-N", self.name, "-b", "-d", c.name], timeout=60)
        self._push_hostname()
        kicked = self._rekick_redistribute(c.name)
        self.note(f"{c.name} restarted pid {c.proc.pid}; config replay rc={r.returncode}"
                  + (f"; redistribute re-armed x{kicked}" if kicked else ""))
        if not flapping:
            self.clear_alarm("process-flapping")

    def restart_frr_all(self) -> None:
        zebra = next(c for c in self.frr if c.name == "zebra")
        flapping = self._flap(zebra)
        for c in self.frr:
            if c is not zebra and c.alive():
                c.proc.terminate()
        deadline = time.time() + 5
        for c in self.frr:
            if c is zebra:
                continue
            while c.alive() and time.time() < deadline:
                time.sleep(0.1)
            if c.alive():
                c.proc.kill()
                c.proc.wait(timeout=5)
            if c.proc is not None:
                c.last_exit = "restarted with zebra"
        ok = True
        for c in self.frr:  # 启动顺序与开机一致：zebra 在最前
            c.spawn()
            if not self._wait_frr(c.name):
                ok = False
                self.note(f"{c.name} did not come up after group restart")
        if not ok:
            zebra.next_try = time.time() + (60 if flapping else 10)
            for c in self.frr:
                if c.alive():
                    c.proc.kill()
            return
        r = self._run(["vtysh", "-N", self.name, "-b"], timeout=90)
        self._push_hostname()
        for c in self.frr:
            self._rekick_redistribute(c.name)
        self.note(f"FRR group restarted (zebra pid {zebra.proc.pid}); config replay rc={r.returncode}")
        self.alarm("rm-restart", f"zebra {zebra.last_exit}，路由协议模块整组重启")

    def _push_hostname(self) -> None:
        try:
            sysname = json.loads((self.root / "state.json").read_text(encoding="utf-8")).get("sysname") or ""
        except (OSError, ValueError):
            return
        if sysname:
            from .backend import LiveBackend

            LiveBackend(None, self.name, self.vpp_sock).frr_hostname(sysname)

    ZCLIENT = {"isisd": "isis", "ospfd": "ospf", "ospf6d": "ospf6", "ripd": "rip", "ripngd": "ripng"}

    def _rekick_redistribute(self, daemon: str) -> int:
        """FRR 8.4 的 isisd/ospfd 等：配置回放时如果与 zebra 的连接还没建好，redistribute
        向 zebra 的订阅会丢（路由策略 Invoked 0，SRv6 locator 等不再发布）。等连接建好后
        把本守护进程里的 redistribute 逐条撤销再下发一次。返回重下发的条数。"""
        client = self.ZCLIENT.get(daemon)
        if not client:
            return 0
        end = time.time() + 15
        while time.time() < end:
            r = self._run(["vtysh", "-N", self.name, "-c", "show zebra client summary"], timeout=5)
            if any(line.split()[:1] == [client] for line in (r.stdout or "").splitlines()):
                break
            time.sleep(0.5)
        r = self._run(["vtysh", "-N", self.name, "-d", daemon, "-c", "show running-config"], timeout=10)
        block = ""
        cmds: list[str] = []
        n = 0
        for line in (r.stdout or "").splitlines():
            if line.startswith("router "):
                block = line.strip()
            elif not line.startswith(" "):
                block = ""
            elif block and line.strip().startswith("redistribute "):
                cmds += ["-c", block, "-c", "no " + line.strip(), "-c", line.strip(), "-c", "exit"]
                n += 1
        if cmds:
            self._run(["vtysh", "-N", self.name, "-d", daemon, "-c", "configure terminal", *cmds, "-c", "end"],
                      timeout=15)
        return n

    def _wait_frr(self, daemon: str, timeout: float = 20) -> bool:
        sock = Path(f"/var/run/frr/{self.name}/{daemon}.vty")
        end = time.time() + timeout
        while time.time() < end:
            if sock.exists():
                r = self._run(["vtysh", "-N", self.name, "-d", daemon, "-c", "show version"], timeout=5)
                if r.returncode == 0:
                    return True
            time.sleep(0.5)
        return False

    def health(self) -> None:
        r = self._run(["vppctl", "-s", self.vpp_sock, "show", "version"], timeout=5)
        if r.returncode != 0 or "vpp" not in (r.stdout or "").lower():
            self.vpp.health_fail += 1
            self.note(f"VPP health check failed ({self.vpp.health_fail}/{HEALTH_FAILS})")
            if self.vpp.health_fail >= HEALTH_FAILS:
                self.vpp.proc.kill()
                self.vpp.last_exit = "hung (killed by supervisor)"
        else:
            self.vpp.health_fail = 0
        for c in self.frr:
            if not c.alive() or c.state != "running":
                continue
            r = self._run(["vtysh", "-N", self.name, "-d", c.name, "-c", "show version"], timeout=8)
            if r.returncode != 0:
                c.health_fail += 1
                self.note(f"{c.name} health check failed ({c.health_fail}/{HEALTH_FAILS})")
                if c.health_fail >= HEALTH_FAILS:
                    c.proc.kill()
                    c.last_exit = "hung (killed by supervisor)"
            else:
                c.health_fail = 0

    def persist_frr(self) -> None:
        marker = self.root / ".frr-dirty"
        try:
            m = marker.stat().st_mtime
        except OSError:
            return
        if m <= self.dirty_seen or time.time() - m < 1.0:
            return
        if not all(c.alive() for c in self.frr):
            return  # 有进程不在时落盘会丢掉它那部分配置
        r = self._run(["vtysh", "-N", self.name, "-c", "write memory"], timeout=30)
        if r.returncode == 0:
            self.dirty_seen = m

    # ------------------------------------------------------------ 热重启
    def _stop_children(self) -> None:
        for c in self.frr:
            if c.alive():
                c.proc.terminate()
        end = time.time() + 5
        for c in self.frr:
            if c.proc is not None:
                try:
                    c.proc.wait(max(0.1, end - time.time()))
                except subprocess.TimeoutExpired:
                    c.proc.kill()
        if self.vpp.alive():
            self.vpp.proc.kill()

    def cold_restart(self, why: str) -> None:
        """reboot：与设备重启一致，丢弃未保存的配置，按启动配置重新拉起整套网元（主程序原地 exec，PID 不变）"""
        from . import lifecycle

        lifecycle.mark(self.root, "rebooting", why)
        self.note(f"reboot requested ({why}); restarting the whole NE from startup configuration")
        try:
            from .oam import syslog

            syslog(self.root, "warning", "SYSTEM", f"The system is rebooting. (Reason={why})")
        except Exception:  # noqa: BLE001
            pass
        try:
            self.dump()
        except Exception:  # noqa: BLE001
            pass
        rt = self.root / "runtime.json"
        try:
            data = json.loads(rt.read_text(encoding="utf-8"))
            data["clean_stop"] = True  # 下次启动走启动配置（startup-config.json），不是运行配置
            rt.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except (OSError, ValueError):
            pass
        rec = self.root / "recover-config.json"
        if rec.exists():
            rec.unlink()
        self._stop_children()
        sd_notify("STATUS=rebooting")
        env = dict(os.environ)
        for k in ("NE_RECOVER", "NE_RECOVER_TRY", "NE_FACTORY_RESET"):
            env.pop(k, None)
        sys.stdout.flush()
        sys.stderr.flush()
        os.execvpe(self.recover_argv[0], self.recover_argv, env)

    def hot_restart(self, why: str, alarm: bool = True) -> None:
        from . import lifecycle

        lifecycle.mark(self.root, "restarting", why)
        if alarm:  # 升级要求的重启不算异常重启次数（不触发 process-flapping）
            self.vpp.restarts.append(time.time())
        try:
            self.dump()  # 新进程从 process.json 接上重启次数与事件
        except Exception:  # noqa: BLE001
            pass
        state = self.root / "state.json"
        try:
            cur = json.loads(state.read_text(encoding="utf-8"))
            cli = cur.get("applied_cli") or []
            snap_aaa = cur.get("aaa")
        except (OSError, ValueError):
            cli, snap_aaa = [], None
        (self.root / "recover-config.json").write_text(
            json.dumps({"profile": self.profile, "applied_cli": cli, "cli_format": cur.get("cli_format") or 1,
                        "aaa": snap_aaa, "why": why,
                        "time": time.strftime("%F %T")},
                       ensure_ascii=False), encoding="utf-8")
        if alarm:
            self.alarm("ne-hot-restart", f"网元热重启：{why}")
        else:
            self.note(f"hot restart requested: {why}")
        for c in self.frr:
            if c.alive():
                c.proc.terminate()
        end = time.time() + 5
        for c in self.frr:
            if c.proc is not None:
                try:
                    c.proc.wait(max(0.1, end - time.time()))
                except subprocess.TimeoutExpired:
                    c.proc.kill()
        if self.vpp.alive():
            self.vpp.proc.kill()
        sd_notify("STATUS=hot restart")
        env = dict(os.environ, NE_RECOVER="1", NE_RESTART_COUNT=str(int(os.environ.get("NE_RESTART_COUNT", "0")) + 1))
        sys.stdout.flush()
        sys.stderr.flush()
        env.pop("NE_FACTORY_RESET", None)
        os.execvpe(self.recover_argv[0], self.recover_argv, env)

