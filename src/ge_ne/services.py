"""随网元进程常驻的管理服务：Web、告警巡检、SSH/NETCONF、SNMP/Syslog/NTP、IPsec 协商、一致性巡检、Telemetry。"""

from __future__ import annotations

import threading
from pathlib import Path


def start_background(name: str, root: Path, profile: str, security: bool) -> list[threading.Thread]:
    from .mgmt import start_alarm_poller, start_web

    start_web(name, root)
    start_alarm_poller(name, root)
    from . import sshd

    # SSH 命令行（STelnet）与 NETCONF：标准 SSH 传输，监听在管理命名空间，端口按配置
    sshd.start(name, root)
    from . import oam

    # SNMP / Syslog / NTP：按配置对账（取代原来写死 public 团体名的 snmpd）
    oam.start(name, root)
    from . import ipsec

    # IPsec：隧道协商发起、断线重协商、up/down 告警
    ipsec.start(name, root)
    from . import consistency

    # 配置与 FRR/VPP 实际状态周期比对，不一致报告警
    consistency.start(name, root)
    from . import telemetry

    # Telemetry：按订阅现采、gRPC dial-out 上报；管理网 9095 提供 Prometheus /metrics
    telemetry.start(name, root)
    return []
