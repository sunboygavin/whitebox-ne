"""命令行参数的可选取值：? 帮助与 Tab 补全把设备上已有的对象列出来供选择。

引用型参数（<VPN>、<ACL-NAME>、<ZONE>……，见 cmdtree.REFS）取当前配置里的对象名；
<IFNAME> 取设备接口，<PORT> 取常用端口名。只用于提示，不做存在性校验
（新建对象、启动配置按顺序回放时对象还没建好，都不能因为“不在列表里”被拦）。
"""

from __future__ import annotations

import re
from pathlib import Path


def _d(obj) -> dict:
    return obj if isinstance(obj, dict) else {}


def _names(d, desc: str) -> list[tuple[str, str]]:
    return [(k, desc) for k in sorted(_d(d))]


def _aaa(node) -> dict:
    return _d(getattr(node, "aaa", None))


def _vpn(node):
    out = []
    for name in sorted(_d(getattr(node, "vrfs", None))):
        rd = ""
        try:
            rd = node.vpn_af_eff(name, "ipv4").get("rd") or ""
        except Exception:  # noqa: BLE001
            pass
        out.append((name, f"已有 VPN 实例{'，RD ' + rd if rd else ''}"))
    return out


def _acl_named(node, fam: str):
    out = []
    for num, a in sorted(_d(_d(getattr(node, "acl", None)).get(fam)).items()):
        if isinstance(a, dict) and a.get("name"):
            kind = "基本" if int(num) < 3000 else "高级"
            out.append((a["name"], f"已有{kind} ACL（{num}），{len(a.get('rules') or [])} 条规则"))
    return sorted(out)


def _ifname(node):
    ifs = _d(getattr(node, "ifs", None))
    names = set(ifs) | set(getattr(node, "phys_ports", None) or [])

    def key(name: str):
        return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", name)]

    return [(name, _d(ifs.get(name)).get("description") or "接口") for name in sorted(names, key=key)]


def _schemes(node, key: str, what: str):
    names = set(_d(_aaa(node).get(key))) | {"default"}
    return [(n, f"已有{what}" if n != "default" else f"缺省{what}") for n in sorted(names)]


def _domains(node):
    names = set(_d(_aaa(node).get("domains"))) | {"default", "default_admin"}
    return [(n, "已有 AAA 域") for n in sorted(names)]


def _zones(node):
    fw = _d(getattr(node, "firewall", None))
    zones = dict(_d(fw.get("zones")))
    if not zones:
        from .firewall import PREDEF

        zones = {z: {"priority": p} for z, p in PREDEF.items()}
    return [(z, f"安全区域，优先级 {(_d(r)).get('priority', '')}") for z, r in sorted(zones.items())]


def _sec_rules(node):
    rules = _d(getattr(node, "firewall", None)).get("rules") or []
    return [(r["name"], f"安全策略规则（{r.get('action', 'permit')}）") for r in rules if isinstance(r, dict)
            and r.get("name")]


def _tm(node, key: str, desc: str):
    return _names(_d(getattr(node, "telemetry", None)).get(key), desc)


def _srv6(node, key: str, desc: str):
    return _names(_d(getattr(node, "srv6", None)).get(key), desc)


def _ipsec(node, key: str, desc: str):
    return _names(_d(getattr(node, "ipsec", None)).get(key), desc)


def _snmp(node, key: str, desc: str):
    return _names(_d(_d(getattr(node, "oam", None)).get("snmp")).get(key), desc)


def _bfd(node):
    return [(b["name"], f"BFD 会话，对端 {b['peer']}" if b.get("peer") else "BFD 会话")
            for b in getattr(node, "bfd", None) or [] if isinstance(b, dict) and b.get("name")]


def _lic_files(node):
    root = Path(getattr(node, "root", "") or ".")
    try:
        files = sorted(p.name for p in root.iterdir() if p.is_file() and p.suffix.lower() in (".lic", ".dat", ".xml"))
    except OSError:
        files = []
    return [(f, "设备上的 License 文件") for f in files]


def _cfg_sections(node):
    from .cli import _config_blocks

    seen: dict[str, str] = {}
    try:
        blocks = _config_blocks(node.running_config())
    except Exception:  # noqa: BLE001
        return []
    for b in blocks:
        head = b[0].split()
        if head and head[0] not in seen and head[0] not in ("#", "return"):
            seen[head[0]] = "配置段：" + b[0]
    return sorted(seen.items())


def _ports():
    from .acl import PORT_NAMES

    return [(k, f"端口 {v}") for k, v in sorted(PORT_NAMES.items(), key=lambda x: (x[1], x[0]))]


_PROVIDERS = {
    "<VPN>": _vpn,
    "<ACL-NAME>": lambda n: _acl_named(n, "ipv4"),
    "<ACL6-NAME>": lambda n: _acl_named(n, "ipv6"),
    "<ROUTE-POLICY>": lambda n: _names(getattr(n, "route_policies", None), "已有路由策略"),
    "<LOCATOR>": lambda n: _srv6(n, "locators", "已有 SRv6 Locator"),
    "<SEG-LIST>": lambda n: _srv6(n, "segment_lists", "已有 Segment List"),
    "<TE-POLICY>": lambda n: _srv6(n, "te_policies", "已有 SRv6 TE Policy"),
    "<IKE-PEER>": lambda n: _ipsec(n, "ike_peers", "已有 IKE 对等体"),
    "<IPSEC-PROPOSAL>": lambda n: _ipsec(n, "proposals", "已有 IPsec 安全提议"),
    "<IPSEC-PROFILE>": lambda n: _ipsec(n, "profiles", "已有 IPsec 安全框架"),
    "<ZONE>": _zones,
    "<SEC-RULE>": _sec_rules,
    "<SENSOR-GROUP>": lambda n: _tm(n, "sensor_groups", "已有采样组"),
    "<DEST-GROUP>": lambda n: _tm(n, "dest_groups", "已有目标组"),
    "<SUBSCRIPTION>": lambda n: _tm(n, "subs", "已有订阅"),
    "<LOCAL-USER>": lambda n: _names(_aaa(n).get("users"), "已有本地用户"),
    "<SSH-USER>": lambda n: _names(_aaa(n).get("ssh_users"), "已有 SSH 用户"),
    "<AUTHEN-SCHEME>": lambda n: _schemes(n, "authen_schemes", "认证方案"),
    "<AUTHOR-SCHEME>": lambda n: _schemes(n, "author_schemes", "授权方案"),
    "<ACCT-SCHEME>": lambda n: _schemes(n, "acct_schemes", "计费方案"),
    "<DOMAIN>": _domains,
    "<RADIUS-TMPL>": lambda n: _names(_aaa(n).get("radius"), "已有 RADIUS 模板"),
    "<HWTACACS-TMPL>": lambda n: _names(_aaa(n).get("hwtacacs"), "已有 HWTACACS 模板"),
    "<PEER-KEY>": lambda n: _names(_aaa(n).get("peer_keys"), "已有对端公钥"),
    "<SNMP-GROUP>": lambda n: _snmp(n, "groups", "已有 SNMPv3 组"),
    "<SNMP-USER>": lambda n: _snmp(n, "users", "已有 SNMPv3 用户"),
    "<BFD-NAME>": _bfd,
    "<LIC-FILE>": _lic_files,
    "<CFG-SECTION>": _cfg_sections,
    "<IFNAME>": _ifname,
}
_STATIC = {"<PORT>": _ports}


def values(node, param: str) -> list[tuple[str, str]]:
    """参数 param 的可选取值 [(值, 说明)]；没有可列的返回空表"""
    if param in _STATIC:
        return _STATIC[param]()
    fn = _PROVIDERS.get(param)
    if fn is None or node is None:
        return []
    try:
        return fn(node)
    except Exception:  # noqa: BLE001  提示取值失败不影响命令本身
        return []


def provider(node):
    """给 cmdtree.help_lines / complete 用的 values 回调"""
    return lambda param: values(node, param)
