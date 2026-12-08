"""NE_PROFILE=routing|security，以及更细的 NE_ENABLE / NE_DISABLE。"""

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
                f"模块 {module} 未启用。当前 NE_PROFILE={self.name}（路由版不加载安全模块）。"
                f"请使用 NE_PROFILE=security，或 NE_ENABLE={module}",
            )
        raise FeatureDisabled(module, f"模块 {module} 未启用。")


def load_profile(name: str | None = None) -> Profile:
    name = (name or os.environ.get("NE_PROFILE") or "routing").strip().lower()
    if name not in ("routing", "security"):
        raise SystemExit("NE_PROFILE 只能是 routing 或 security")
    enabled = set(ROUTING_MODULES)
    if name == "security":
        enabled |= SECURITY_MODULES
    enabled |= _split_mods(os.environ.get("NE_ENABLE"))
    enabled -= _split_mods(os.environ.get("NE_DISABLE"))
    # 规格明确关闭的项，只有 NE_ENABLE 显式打开才保留。
    # 上面已经并入 NE_ENABLE，这里不需要再删。
    return Profile(name=name, enabled=enabled)
