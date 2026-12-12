"""一个版本：基础能力始终打开，安全能力由 License 打开（见 license.py）。

Profile.name 是当前生效的版本：routing（基础款）或 security（安全款，有安全 License）。
NE_PROFILE 不再决定版本；NE_ENABLE / NE_DISABLE 仍可细调模块，但安全模块不能靠 NE_ENABLE 打开。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

# 数联 CPE D 列数字（两张表一致的部分，以及安全表增量）
SID_CAPACITY = 128
APN_CAPACITY = 1024
IFIT_HEAD_CAPACITY = 128
TELEMETRY_MIN_MS = 50
BFD_MIN_TX_MS = 100
BFD_MAX_DETECT_MS = 500
IFIT_PERIODS = (10, 30, 60, 300)
FORWARDING_MBPS = 1000
IPSEC_POLICY_CAPACITY = 512
IPSEC_TUNNEL_CAPACITY = 512
IPS_SIGNATURE_TARGET = 15000
APP_PROTOCOL_TARGET = 4000
CVE_SIGNATURE_TARGET = 12000
URL_CLOUD_TARGET = 500_000_000
ARCHIVE_DEPTH = 100

HARDWARE = {
    "weight": "3 kg",
    "memory": "4GB",
    "cpu": "4核",
    "interfaces": "10*GE/FE(光口)+8*GE/FE(电口)",
    "dimensions": "400mm（宽）x220mm(深)x47mm(高)",
    "power": "AC+DC双电源保护（可外置）",
}

# 路由版默认打开的模块。D 列明确为「否」的不在这里。
ROUTING_MODULES = {
    "static",
    "ospf",
    "isis",
    "isisv6",
    "bgp",
    "rip",
    "vlan",
    "ipv6",
    "ipv6_static",
    "icmpv6",
    "srv6",
    "sid_isis",
    "vrf",
    "evpn",
    "qos",
    "snmp",
    "syslog",
    "netconf",
    "telemetry",
    "bfd",
    "apn",
    "ifit",
    "acl",
    "dhcp",
    "dns",
    "aaa",
    "vrrp",
    "gre",
    "nqa",
    "mirror",
}

# D 列「否」：命令保留，默认关闭。
SPEC_OFF = {"ospfv3", "bgp4plus", "tilfa", "vpn_frr"}

SECURITY_MODULES = {
    "ipsec",
    "gm",
    "nat66",
    "nat64",
    "nat44",
    "alg",
    "ztna",
    "ips",
    "urlfilter",
    "av",
    "secpolicy",
}


class FeatureDisabled(Exception):
    def __init__(self, module: str, detail: str):
        super().__init__(detail)
        self.module = module
        self.detail = detail


def _split_mods(raw: str | None) -> set[str]:
    if not raw:
        return set()
    return {p.strip().lower() for p in raw.replace(";", ",").split(",") if p.strip()}


@dataclass
class Profile:
    name: str
    enabled: set[str] = field(default_factory=set)
    license: object | None = None  # 启动时的 LicenseState

    @property
    def is_security(self) -> bool:
        return self.name == "security"

    def on(self, module: str) -> bool:
        return module in self.enabled

    def require(self, module: str) -> None:
        if module in self.enabled:
            return
        if module in SPEC_OFF:
            raise FeatureDisabled(
                module,
                f"模块 {module} 未启用。数联CPE 规格（Excel D 列）该项为「否」。"
                f"若要打开：启动参数 NE_ENABLE={module}",
            )
        if module in SECURITY_MODULES:
            raise FeatureDisabled(
                module,
                f"模块 {module} 未启用：安全能力需要安全 License。"
                f"用 display license 查看，license active <文件> 激活后重启生效",
            )
        raise FeatureDisabled(module, f"模块 {module} 未启用。")


def load_profile(name: str | None = None) -> Profile:
    """按版本名建 Profile。版本名由 License 决定（startup 里调 license.evaluate），这里不读 NE_PROFILE。"""
    name = (name or "routing").strip().lower()
    if name not in ("routing", "security"):
        raise SystemExit("版本只能是 routing（基础款）或 security（安全款）")
    enabled = set(ROUTING_MODULES)
    if name == "security":
        enabled |= SECURITY_MODULES
    # NE_ENABLE 只能打开规格关闭项（SPEC_OFF 等），安全模块只认 License
    enabled |= _split_mods(os.environ.get("NE_ENABLE")) - (SECURITY_MODULES if name != "security" else set())
    enabled -= _split_mods(os.environ.get("NE_DISABLE"))
    return Profile(name=name, enabled=enabled)


def profile_for(root, requested: str | None = None) -> tuple[Profile, str]:
    """启动用：按网元目录里的 License 定版本。返回 (Profile, 提示)；提示非空时要记日志。"""
    from .license import evaluate

    st = evaluate(root)
    prof = load_profile(st.edition)
    prof.license = st
    notes = []
    req = (requested or "").strip().lower()
    if req == "security" and st.edition != "security":
        notes.append("NE_PROFILE=security 已不再决定版本，安全能力需要激活安全 License；本次按基础款启动")
    if st.status == "invalid":
        notes.append(f"License 无效：{st.reason}；本次按基础款启动")
    elif st.status == "grace":
        notes.append(st.reason)
    return prof, "；".join(notes)
