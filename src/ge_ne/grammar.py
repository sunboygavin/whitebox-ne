"""华为 VRP 风格命令表。解析、`?` 和 Tab 补全都读这一份。"""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field


TOKEN_HELP = {
    "quit": "返回上一视图；在用户视图退出",
    "exit": "返回上一视图；在用户视图退出",
    "return": "直接回到用户视图",
    "end": "直接回到用户视图",
    "system-view": "从用户视图进入系统视图",
    "save": "把当前配置写入启动配置",
    "screen-length": "关闭分屏",
    "0": "不分屏",
    "temporary": "仅本次会话",
    "display": "查看运行信息",
    "diagnose": "诊断扩展数据面",
    "sysname": "设置设备名",
    "interface": "接口",
    "ip": "IPv4",
    "ipv6": "IPv6",
    "route-static": "静态路由",
    "vpn-instance": "VPN 实例（VRF）",
    "preference": "路由优先级",
    "undo": "删除配置",
    "ospf": "OSPF",
    "ospfv3": "OSPFv3（数联CPE D 列默认关闭）",
    "router-id": "路由器 ID",
    "area": "OSPF 区域",
    "network": "宣告网段或地址池网段",
    "stub": "将区域设为 stub",
    "import-route": "引入其他协议路由",
    "silent-interface": "被动接口",
    "bgp": "BGP",
    "peer": "BGP 邻居",
    "as-number": "邻居 AS 号",
    "ebgp-max-hop": "EBGP 最大跳数",
    "connect-interface": "指定更新源接口",
    "enable": "在当前地址族激活",
    "ipv4-family": "进入 IPv4 地址族",
    "ipv6-family": "进入 IPv6 地址族（BGP4+ 默认关闭）",
    "unicast": "单播地址族",
    "vpnv4": "VPNv4 地址族",
    "l2vpn-family": "进入 L2VPN 地址族",
    "evpn": "EVPN",
    "advertise": "向邻居发布",
    "l2vpn": "L2VPN",
    "segment-routing": "Segment Routing",
    "locator": "SRv6 locator",
    "isis": "IS-IS",
    "network-entity": "IS-IS NET",
    "is-level": "IS-IS 层级",
    "cost-style": "开销类型",
    "is-name": "动态主机名",
    "circuit-type": "接口电路类型",
    "cost": "接口开销",
    "rip": "RIP",
    "vlan": "VLAN",
    "description": "描述",
    "route-distinguisher": "路由标识 RD",
    "vpn-target": "VPN Target（RT）",
    "both": "双向 RT",
    "export": "出方向",
    "import": "入方向",
    "acl": "ACL",
    "number": "编号",
    "rule": "规则",
    "name": "名称",
    "bfd": "BFD",
    "session": "BFD 会话",
    "min-tx-interval": "最小发送间隔（毫秒）",
    "min-rx-interval": "最小接收间隔（毫秒）",
    "detect-multiplier": "检测倍数",
    "binding": "把接口绑进 VPN",
    "shutdown": "关闭接口",
    "address": "接口地址",
    "dhcp-alloc": "DHCP 客户端",
    "mtu": "MTU",
    "speed": "速率",
    "duplex": "双工",
    "dot1q": "802.1Q",
    "termination": "终结",
    "vid": "VLAN ID",
    "qos": "QoS",
    "car": "承诺速率",
    "cir": "CIR（kbps）",
    "pir": "PIR（kbps）",
    "bandwidth": "接口带宽（kbps）",
    "ipsec": "IPsec（安全版）",
    "policy": "策略",
    "proposal": "提议",
    "dhcp": "DHCP",
    "select": "选择 DHCP 模式",
    "vrrp": "VRRP",
    "vrid": "VRRP 组",
    "virtual-ip": "虚拟 IP",
    "opcode": "SRv6 opcode",
    "prefix": "前缀",
    "endpoint": "头端地址",
    "color": "颜色",
    "next": "下一跳 SID",
    "steer": "引流",
    "l3": "三层引流",
    "apn": "APN 实例",
    "instance": "实例",
    "id": "标识",
    "match": "匹配条件",
    "ifit": "IFIT 随流检测",
    "period": "检测周期",
    "flow": "五元组",
    "telemetry": "Telemetry",
    "sample-interval": "采样周期（毫秒）",
    "snmp-agent": "SNMP",
    "community": "团体字",
    "info-center": "日志主机",
    "loghost": "日志服务器",
    "ntp-service": "NTP",
    "unicast-server": "NTP 服务器",
    "netconf": "打开 NETCONF",
    "dns": "DNS",
    "resolve": "启用解析",
    "server": "服务器地址",
    "pool": "地址池",
    "mask": "掩码",
    "gateway-list": "网关",
    "ike": "IKE（安全版）",
    "encapsulation-mode": "封装模式",
    "tunnel": "隧道模式或隧道端点",
    "transport": "传输模式",
    "esp": "ESP",
    "encryption-algorithm": "加密算法",
    "authentication-algorithm": "认证算法",
    "transform": "变换集",
    "local": "本端",
    "remote": "对端",
    "nat66": "NAT66（安全版）",
    "static": "静态映射",
    "external": "外部地址",
    "nat64": "NAT64（安全版）",
    "firewall": "安全域（安全版）",
    "zone": "安全域",
    "add": "把接口加入安全域",
    "time-range": "时间段",
    "from": "开始时间",
    "to": "结束时间",
    "security-policy": "安全策略（安全版）",
    "source-zone": "源安全域",
    "destination-zone": "目的安全域",
    "source-address": "源 IPv4",
    "destination-address": "目的 IPv4",
    "source-ipv6": "源 IPv6",
    "destination-ipv6": "目的 IPv6",
    "service": "服务",
    "application": "应用",
    "mac-address": "MAC",
    "action": "动作",
    "ztna": "零信任（安全版）",
    "user": "用户",
    "min-score": "最低信任分",
    "ips": "入侵防御（安全版）",
    "alg": "ALG（安全版）",
    "tilfa": "TI-LFA（数联CPE D 列默认关闭）",
    "ti-lfa": "TI-LFA（数联CPE D 列默认关闭）",
    "vpn-frr": "VPN FRR（数联CPE D 列默认关闭）",
    "srv6": "SRv6",
    "route-policy": "路由策略（route-map）",
    "node": "节点序号",
    "if-match": "匹配项",
    "ip-prefix": "前缀列表",
    "next-hop": "下一跳",
    "apply": "设置属性",
    "local-preference": "本地优先级",
    "ip-address": "IP 地址",
    "index": "序号",
    "greater-equal": "最小前缀长度",
    "less-equal": "最大前缀长度",
    "version": "版本",
    "current-configuration": "当前配置",
    "this": "当前配置",
    "saved-configuration": "启动配置",
    "device": "设备规格",
    "clock": "时间",
    "routing-table": "路由表",
    "fib": "转发信息库",
    "brief": "摘要",
    "verbose": "详细信息",
    "all": "全部实例",
    "routing": "OSPF 路由",
    "lsdb": "链路状态数据库",
    "route": "路由",
    "modules": "已启用模块",
    "module": "已启用模块",
    "logbuffer": "审计日志",
    "logfile": "审计日志",
    "audit": "审计日志",
    "alarm": "活动告警",
    "active": "活动告警",
    "trapbuffer": "活动告警",
    "cpu": "CPU",
    "memory": "内存",
    "users": "在线用户",
    "security": "安全引擎",
    "engine": "引擎能力",
    "sa": "安全联盟",
    "nat": "NAT",
    "inject": "注入测试报文",
    "src": "源地址",
    "dst": "目的地址",
    "permit": "允许",
    "deny": "拒绝",
    "direct": "直连路由",
    "wide": "wide 度量",
    "narrow": "narrow 度量",
    "wide-compatible": "兼容度量",
    "level-1": "Level-1",
    "level-2": "Level-2",
    "level-1-2": "Level-1-2",
}

PARAM_HELP = {
    "ifname": "接口，如 GE0/0/0、LoopBack0",
    "dest": "目的地址",
    "mask": "掩码或前缀长度",
    "nh": "下一跳",
    "pref": "优先级，默认 60",
    "pid": "进程号",
    "rid": "路由器 ID",
    "area": "区域 ID，如 0.0.0.0",
    "net": "网络地址或 NET",
    "wild": "反掩码",
    "asn": "AS 号",
    "ip": "IP 地址",
    "hops": "跳数",
    "level": "level-1 或 level-2",
    "name": "名称",
    "rd": "RD，如 65001:1",
    "rt": "RT，如 65001:1",
    "vpn": "VPN 实例名",
    "id": "编号",
    "action": "permit 或 deny",
    "rest": "后续参数",
    "peer": "邻居地址",
    "tx": "毫秒",
    "rx": "毫秒",
    "mult": "倍数",
    "addr": "地址",
    "plen": "前缀长度",
    "mtu": "MTU",
    "speed": "速率",
    "duplex": "full 或 half",
    "vid": "VLAN ID",
    "cir": "CIR，kbps",
    "pir": "PIR，kbps",
    "kbps": "kbps",
    "vrid": "VRID",
    "vip": "虚拟 IP",
    "opcode": "opcode，如 ::d4",
    "behavior": "end、end-dt4 或 end-dt6",
    "prefix": "前缀",
    "endpoint": "IPv6 端点",
    "color": "color",
    "bsid": "Binding SID",
    "nxt": "下一跳 SID",
    "alg": "算法名",
    "start": "起始地址或起始时间",
    "end": "结束地址或结束时间",
    "local": "内部地址",
    "external": "外部地址",
    "seq": "序号",
    "ge": "greater-equal",
    "le": "less-equal",
    "ms": "毫秒，不小于 50",
    "host": "主机地址",
    "user": "用户名",
    "score": "分数",
    "destz": "目的",
    "text": "文本",
    "vni": "VNI",
    "mac": "MAC 地址",
    "mode": "模式",
    "proto": "协议",
    "src": "源地址",
    "dst": "目的地址",
}


@dataclass(frozen=True)
class Tok:
    kind: str
    name: str
    options: tuple[str, ...] = ()
    help: str = ""


@dataclass(frozen=True)
class Cmd:
    views: frozenset[str]
    tokens: tuple[Tok, ...]
    action: str
    enter: str = ""
    module: str = ""

    def specificity(self) -> int:
        return sum(1 for tok in self.tokens if tok.kind in ("key", "choice"))


@dataclass
class State:
    cmd: Cmd
    pos: int
    args: dict = field(default_factory=dict)


class ResolveError(Exception):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(detail or kind)
        self.kind = kind
        self.detail = detail


def _tok(text: str) -> Tok:
    if text == "<rest>":
        return Tok("rest", "rest", help="后续参数")
    if text.startswith("<") and text.endswith(">"):
        name = text[1:-1]
        return Tok("param", name, help=PARAM_HELP.get(name, name))
    if text.startswith("{") and text.endswith("}"):
        name, opts = text[1:-1].split(":", 1)
        return Tok("choice", name, tuple(opts.split("|")), help=name)
    return Tok("key", text, help=TOKEN_HELP.get(text, text))


def _cmd(views: str, pattern: str, action: str, enter: str = "", module: str = "") -> Cmd:
    viewset = frozenset(v.strip() for v in views.split(",") if v.strip())
    tokens = tuple(_tok(part) for part in pattern.split())
    return Cmd(viewset, tokens, action, enter, module)


def _c(*rows: tuple) -> list[Cmd]:
    out = []
    for row in rows:
        out.append(_cmd(*row))
    return out


# 每行：(视图, 模式, 动作, 进入的视图, 模块)。后两项可省略。
_ROWS: list[tuple] = [
    ("*", "quit", "quit"),
    ("*", "exit", "quit"),
    ("*", "return", "goback"),
    ("*", "end", "goback"),
    ("*", "save", "save"),
    ("*", "screen-length 0", "noop"),
    ("*", "screen-length 0 temporary", "noop"),
    ("user", "system-view", "sys", "system"),
    ("*", "display version", "disp_version"),
    ("*", "display current-configuration", "disp_current"),
    ("*", "display this", "disp_current"),
    ("*", "display saved-configuration", "disp_saved"),
    ("*", "display device", "disp_device"),
    ("*", "display clock", "disp_clock"),
    ("*", "display ip routing-table", "disp_ip_route"),
    ("*", "display ip routing-table vpn-instance <vpn>", "disp_ip_route_vpn"),
    ("*", "display ipv6 routing-table", "disp_ip6_route"),
    ("*", "display ipv6 routing-table vpn-instance <vpn>", "disp_ip6_route_vpn"),
    ("*", "display ip fib", "disp_fib"),
    ("*", "display ip interface brief", "disp_if_brief"),
    ("*", "display interface brief", "disp_if_brief"),
    ("*", "display interface", "disp_if"),
    ("*", "display ip vpn-instance", "disp_vpn"),
    ("*", "display ip vpn-instance verbose", "disp_vpn"),
    ("*", "display ip vpn-instance <name>", "disp_vpn_name"),
    ("*", "display vpn-instance", "disp_vpn"),
    ("*", "display ospf", "disp_ospf"),
    ("*", "display ospf peer", "disp_ospf_peer"),
    ("*", "display ospf routing", "disp_ospf_route"),
    ("*", "display ospf brief", "disp_ospf_brief"),
    ("*", "display ospf lsdb", "disp_ospf_lsdb"),
    ("*", "display ospf interface", "disp_ospf_if"),
    ("*", "display bgp", "disp_bgp_sum"),
    ("*", "display bgp peer", "disp_bgp_peer"),
    ("*", "display bgp peer verbose", "disp_bgp_peer_verbose"),
    ("*", "display bgp peer <ip>", "disp_bgp_peer_ip"),
    ("*", "display bgp routing-table", "disp_bgp_rib"),
    ("*", "display bgp vpnv4 all routing-table", "disp_bgp_vpn_all"),
    ("*", "display bgp vpnv4 all peer", "disp_bgp_vpn_peer"),
    ("*", "display bgp vpnv4 vpn-instance <vpn> routing-table", "disp_bgp_vpn_vrf"),
    ("*", "display bgp l2vpn evpn", "disp_bgp_evpn"),
    ("*", "display bgp l2vpn evpn peer", "disp_bgp_evpn_peer"),
    ("*", "display bgp l2vpn evpn routing-table", "disp_bgp_evpn_rib"),
    ("*", "display bgp ipv6 routing-table", "disp_bgp_ipv6", "", "bgp4plus"),
    ("*", "display isis", "disp_isis"),
    ("*", "display isis peer", "disp_isis_peer"),
    ("*", "display isis interface", "disp_isis_if"),
    ("*", "display isis route", "disp_isis_route"),
    ("*", "display isis lsdb", "disp_isis_lsdb"),
    ("*", "display bfd", "disp_bfd"),
    ("*", "display bfd session", "disp_bfd"),
    ("*", "display bfd session <name>", "disp_bfd_name"),
    ("*", "display acl", "disp_acl"),
    ("*", "display srv6", "disp_srv6"),
    ("*", "display srv6 local-sid", "disp_srv6"),
    ("*", "display segment-routing ipv6 locator", "disp_srv6_loc"),
    ("*", "display segment-routing ipv6 locator <name>", "disp_srv6_loc_name"),
    ("*", "display route-policy", "disp_rpol"),
    ("*", "display route-policy <name>", "disp_rpol_name"),
    ("*", "display ip ip-prefix", "disp_plist"),
    ("*", "display ip ip-prefix <name>", "disp_plist_name"),
    ("*", "display ipv6 ip-prefix", "disp_plist6"),
    ("*", "display vlan", "disp_vlan"),
    ("*", "display evpn", "disp_evpn"),
    ("*", "display l2vpn evpn", "disp_evpn"),
    ("*", "display qos", "disp_qos"),
    ("*", "display apn", "disp_apn"),
    ("*", "display ifit", "disp_ifit"),
    ("*", "display ipsec", "disp_ipsec", "", "ipsec"),
    ("*", "display ipsec sa", "disp_ipsec", "", "ipsec"),
    ("*", "display ipsec policy", "disp_ipsec", "", "ipsec"),
    ("*", "display nat", "disp_nat"),
    ("*", "display nat66", "disp_nat"),
    ("*", "display nat all", "disp_nat"),
    ("*", "display nat64", "disp_nat64"),
    ("*", "display ztna", "disp_ztna", "", "ztna"),
    ("*", "display ips", "disp_ips"),
    ("*", "display security engine", "disp_ips"),
    ("*", "display security modules", "disp_modules"),
    ("*", "display module", "disp_modules"),
    ("*", "display logbuffer", "disp_log"),
    ("*", "display logfile", "disp_log"),
    ("*", "display audit", "disp_log"),
    ("*", "display alarm", "disp_alarm"),
    ("*", "display alarm active", "disp_alarm"),
    ("*", "display trapbuffer", "disp_alarm"),
    ("*", "display cpu", "disp_cpu"),
    ("*", "display memory", "disp_mem"),
    ("*", "display users", "disp_users"),
    ("*", "display rip", "disp_rip"),
    ("*", "display vrrp", "disp_vrrp"),
    ("*", "diagnose apn inject <name>", "diagnose"),
    ("*", "diagnose apn <name>", "diagnose"),
    ("*", "diagnose ifit <rest>", "diagnose"),
    ("*", "diagnose ipsec <rest>", "diagnose"),
    ("*", "diagnose acl <rest>", "diagnose"),
    ("*", "diagnose nat66 src <src> dst <dst>", "diagnose"),
    ("*", "diagnose ztna <user> <score>", "diagnose"),
    ("*", "diagnose ztna <user> <score> <dest>", "diagnose"),
    ("*", "diagnose alg <proto>", "diagnose"),
    ("*", "diagnose ips", "diagnose"),
    ("*", "diagnose ips <rest>", "diagnose"),
    ("system", "sysname <name>", "sysname"),
    ("system", "interface <ifname>", "iface", "interface"),
    ("system", "ip route-static <dest> <mask> <nh>", "route4"),
    ("system", "ip route-static <dest> <mask> <nh> preference <pref>", "route4pref"),
    ("system", "ip route-static vpn-instance <vpn> <dest> <mask> <nh>", "route4vpn"),
    ("system", "ip route-static vpn-instance <vpn> <dest> <mask> <nh> preference <pref>", "route4vpnpref"),
    ("system", "ipv6 route-static <dest> <mask> <nh>", "route6"),
    ("system", "ipv6 route-static vpn-instance <vpn> <dest> <mask> <nh>", "route6vpn"),
    ("system", "undo ip route-static <dest> <mask> <nh>", "undo_route4"),
    ("system", "undo ip route-static vpn-instance <vpn> <dest> <mask> <nh>", "undo_route4vpn"),
    ("system", "undo ipv6 route-static <dest> <mask> <nh>", "undo_route6"),
    ("system", "ospf <pid> router-id <rid>", "ospf", "ospf", "ospf"),
    ("system", "ospfv3", "ospfv3", "", "ospfv3"),
    ("system", "ospfv3 <pid>", "ospfv3", "", "ospfv3"),
    ("ospf", "area <area>", "area", "ospf-area"),
    ("ospf", "import-route {proto:direct|static|bgp|isis|rip}", "ospf_import"),
    ("ospf", "silent-interface <ifname>", "ospf_passive"),
    ("ospf-area", "network <net> <wild>", "ospf_net"),
    ("ospf-area", "stub", "ospf_stub"),
    ("system", "bgp <asn>", "bgp", "bgp", "bgp"),
    ("bgp", "router-id <rid>", "bgp_rid"),
    ("bgp", "peer <ip> as-number <asn>", "bgp_peer"),
    ("bgp", "peer <ip> ebgp-max-hop <hops>", "bgp_hop"),
    ("bgp", "peer <ip> connect-interface <ifname>", "bgp_src"),
    ("bgp", "undo peer <ip>", "bgp_no_peer"),
    ("bgp", "ipv4-family unicast", "bgp_af4", "bgp-af"),
    ("bgp", "ipv4-family vpnv4", "bgp_afv4", "bgp-af"),
    ("bgp", "ipv4-family vpn-instance <vpn>", "bgp_afvpn", "bgp-af"),
    ("bgp", "ipv6-family unicast", "bgp_af6", "bgp-af", "bgp4plus"),
    ("bgp", "l2vpn-family evpn", "bgp_afevpn", "bgp-af", "evpn"),
    ("bgp-af", "peer <ip> enable", "bgp_af_peer"),
    ("bgp-af", "undo peer <ip> enable", "bgp_af_no_peer"),
    ("bgp-af", "network <prefix>", "bgp_net1"),
    ("bgp-af", "network <dest> <mask>", "bgp_net2"),
    ("bgp-af", "import-route {proto:direct|static|ospf|isis|bgp|rip}", "bgp_redist"),
    ("bgp-af", "advertise l2vpn evpn", "bgp_adv_evpn"),
    ("bgp-af", "advertise ipv4 unicast", "bgp_adv_evpn"),
    ("bgp-af", "segment-routing ipv6 locator <name>", "bgp_loc"),
    ("system", "isis <pid>", "isis", "isis", "isis"),
    ("isis", "network-entity <net>", "isis_net"),
    ("isis", "is-level <level>", "isis_level"),
    ("isis", "cost-style {style:narrow|wide|wide-compatible}", "isis_style"),
    ("isis", "is-name <name>", "isis_name"),
    ("isis", "ipv6 enable", "isis_v6", "", "isisv6"),
    ("isis", "import-route {proto:direct|static|bgp|ospf}", "isis_import"),
    ("system", "rip", "rip", "", "rip"),
    ("system", "rip <pid>", "rip", "", "rip"),
    ("system", "vlan <id>", "vlan", "vlan", "vlan"),
    ("vlan", "description <rest>", "vlan_desc"),
    ("system", "ip vpn-instance <name>", "vpn", "vpn", "vrf"),
    ("vpn", "route-distinguisher <rd>", "vpn_rd"),
    ("vpn", "ipv4-family", "vpn_af4", "vpn-af"),
    ("vpn", "ipv6-family", "vpn_af6", "vpn-af"),
    ("vpn-af", "vpn-target <rt> {dir:both|export|import}", "vpn_rt"),
    ("vpn-af", "route-distinguisher <rd>", "vpn_rd"),
    ("system", "acl <id>", "acl", "acl", "acl"),
    ("system", "acl number <id>", "acl", "acl", "acl"),
    ("acl", "rule <id> <action> <rest>", "acl_rule"),
    ("system", "evpn vni <vni> rd <rd> rt <rt> mac <mac> interface <ifname>", "evpn", "", "evpn"),
    ("system", "segment-routing ipv6", "srv6", "srv6", "srv6"),
    ("system", "segment-routing", "srv6", "srv6", "srv6"),
    ("srv6", "locator <name>", "locator", "locator"),
    ("srv6", "policy <name> endpoint <endpoint> color <color> binding-sid <bsid> next <nxt>", "policy"),
    ("srv6", "steer l3 <prefix> policy <name>", "steer"),
    ("locator", "prefix <prefix>", "loc_prefix"),
    ("locator", "prefix <prefix> <plen>", "loc_prefix2"),
    ("locator", "opcode <opcode> <behavior>", "opcode"),
    ("locator", "opcode <opcode> <behavior> vpn-instance <vpn>", "opcode_vpn"),
    ("system", "bfd", "bfd", "bfd", "bfd"),
    ("bfd", "session <name> peer <ip> interface <ifname>", "bfd_sess", "bfd-sess"),
    ("bfd", "undo session <name>", "bfd_undo"),
    ("bfd-sess", "min-tx-interval <tx>", "bfd_tx"),
    ("bfd-sess", "min-rx-interval <rx>", "bfd_rx"),
    ("bfd-sess", "detect-multiplier <mult>", "bfd_mult"),
    ("interface", "description <rest>", "if_desc"),
    ("interface", "ip address <addr> <mask>", "if_ip"),
    ("interface", "ip address dhcp-alloc", "if_dhcp", "", "dhcp"),
    ("interface", "ipv6 address <addr>", "if_ip6"),
    ("interface", "ipv6 address <addr> <plen>", "if_ip6b"),
    ("interface", "shutdown", "if_down"),
    ("interface", "undo shutdown", "if_up"),
    ("interface", "mtu <mtu>", "if_mtu"),
    ("interface", "speed <speed>", "if_speed"),
    ("interface", "duplex <duplex>", "if_duplex"),
    ("interface", "dot1q termination vid <vid>", "if_dot1q"),
    ("interface", "qos car cir <cir>", "if_car"),
    ("interface", "qos car cir <cir> pir <pir>", "if_car2"),
    ("interface", "bandwidth <kbps>", "if_bw"),
    ("interface", "isis enable <pid>", "if_isis"),
    ("interface", "isis ipv6 enable <pid>", "if_isis6", "", "isisv6"),
    ("interface", "isis circuit-type {level:level-1|level-2|level-1-2}", "if_isis_circ"),
    ("interface", "isis cost <cost>", "if_isis_cost"),
    ("interface", "ospf enable <pid> area <area>", "if_ospf"),
    ("interface", "ip binding vpn-instance <vpn>", "if_vpn"),
    ("interface", "ipsec policy <name>", "if_ipsec", "", "ipsec"),
    ("interface", "dhcp select <mode>", "if_dhcp_srv", "", "dhcp"),
    ("interface", "vrrp vrid <vrid> virtual-ip <vip>", "if_vrrp", "", "vrrp"),
    ("system", "apn instance <name>", "apn", "apn", "apn"),
    ("system", "apn instance <name> id <id>", "apn_id", "apn", "apn"),
    ("apn", "match <rest>", "apn_match"),
    ("system", "ifit instance <name>", "ifit", "ifit", "ifit"),
    ("ifit", "period <ms>", "ifit_period"),
    ("ifit", "flow <rest>", "ifit_flow"),
    ("system", "telemetry sample-interval <ms>", "telemetry", "", "telemetry"),
    ("system", "snmp-agent community <rest>", "snmp", "", "snmp"),
    ("system", "info-center loghost <host>", "syslog", "", "syslog"),
    ("system", "ntp-service unicast-server <host>", "ntp"),
    ("system", "netconf", "netconf", "", "netconf"),
    ("system", "dns resolve", "dns_on", "", "dns"),
    ("system", "dns server <ip>", "dns_srv", "", "dns"),
    ("system", "dhcp enable", "dhcp_on", "", "dhcp"),
    ("system", "ip pool <name>", "pool", "pool", "dhcp"),
    ("pool", "network <net> mask <mask>", "pool_net"),
    ("pool", "gateway-list <ip>", "pool_gw"),
    ("system", "ipsec proposal <name>", "ipsec_prop", "ipsec-proposal", "ipsec"),
    ("ipsec-proposal", "encapsulation-mode {mode:tunnel|transport}", "ipsec_mode"),
    ("ipsec-proposal", "esp encryption-algorithm <alg>", "ipsec_alg"),
    ("ipsec-proposal", "transform <name>", "ipsec_xfrm"),
    ("ipsec-proposal", "tunnel local <ip>", "ipsec_local"),
    ("ipsec-proposal", "tunnel remote <ip>", "ipsec_remote"),
    ("system", "ike proposal <name>", "ike", "ike", "ipsec"),
    ("ike", "encryption-algorithm <alg>", "ike_note"),
    ("ike", "authentication-algorithm <alg>", "ike_note"),
    ("ike", "dh <name>", "ike_note"),
    ("ike", "<rest>", "ike_note"),
    ("system", "ipsec policy <name>", "ipsec_pol", "ipsec-policy", "ipsec"),
    ("system", "ipsec policy <name> <seq> <mode>", "ipsec_pol", "ipsec-policy", "ipsec"),
    ("ipsec-policy", "proposal <name>", "ipsec_pol_prop"),
    ("system", "nat66 static local <local> external <external>", "nat66", "", "nat66"),
    ("system", "nat64 prefix <prefix>", "nat64_prefix", "", "nat64"),
    ("system", "nat64 prefix <prefix> <plen>", "nat64_prefix2", "", "nat64"),
    ("system", "nat64 pool <start> <end>", "nat64_pool", "", "nat64"),
    ("system", "firewall zone <name>", "zone", "zone", "secpolicy"),
    ("zone", "add interface <ifname>", "zone_if"),
    ("system", "time-range <name> from <start> to <end>", "trange", "", "secpolicy"),
    ("system", "security-policy", "secpol", "secpolicy", "secpolicy"),
    ("secpolicy", "rule name <name>", "secrule", "sec-rule"),
    ("sec-rule", "source-zone <name>", "sec_srcz"),
    ("sec-rule", "destination-zone <name>", "sec_dstz"),
    ("sec-rule", "source-address <prefix>", "sec_src"),
    ("sec-rule", "destination-address <prefix>", "sec_dst"),
    ("sec-rule", "source-ipv6 <prefix>", "sec_src6"),
    ("sec-rule", "destination-ipv6 <prefix>", "sec_dst6"),
    ("sec-rule", "service <name>", "sec_svc"),
    ("sec-rule", "application <name>", "sec_app"),
    ("sec-rule", "time-range <name>", "sec_time"),
    ("sec-rule", "mac-address <mac>", "sec_mac"),
    ("sec-rule", "action {action:permit|deny}", "sec_action"),
    ("system", "ztna policy <name>", "ztna", "ztna", "ztna"),
    ("ztna", "user <user>", "ztna_user"),
    ("ztna", "min-score <score>", "ztna_score"),
    ("ztna", "action {action:permit|deny}", "ztna_action"),
    ("system", "ips enable", "ips", "", "ips"),
    ("system", "alg enable", "alg", "", "alg"),
    ("system", "tilfa", "tilfa", "", "tilfa"),
    ("system", "tilfa enable", "tilfa", "", "tilfa"),
    ("system", "srv6 ti-lfa enable", "tilfa", "", "tilfa"),
    ("system", "vpn-frr", "vpnfrr", "", "vpn_frr"),
    ("system", "vpn-frr enable", "vpnfrr", "", "vpn_frr"),
    ("system", "ip vpn-frr", "vpnfrr", "", "vpn_frr"),
    ("system", "route-policy <name> {action:permit|deny} node <seq>", "rpol", "route-policy"),
    ("route-policy", "if-match ip-prefix <name>", "rpol_plist"),
    ("route-policy", "if-match ip next-hop <ip>", "rpol_nh"),
    ("route-policy", "apply local-preference <pref>", "rpol_lp"),
    ("route-policy", "apply ip-address next-hop <ip>", "rpol_setnh"),
    ("system", "ip ip-prefix <name> index <seq> {action:permit|deny} <prefix> <mask>", "plist"),
    ("system", "ip ip-prefix <name> index <seq> {action:permit|deny} <prefix> <mask> greater-equal <ge> less-equal <le>", "plist_range"),
    ("system", "ipv6 ip-prefix <name> index <seq> {action:permit|deny} <prefix> <mask>", "plist6"),
]

COMMANDS: tuple[Cmd, ...] = tuple(_c(*_ROWS))


def _view_ok(cmd: Cmd, view: str) -> bool:
    return "*" in cmd.views or view in cmd.views


def _split(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []
    return shlex.split(text)


def _advance(states: list[State], word: str) -> list[State]:
    keyed: list[tuple[State, str]] = []
    params: list[State] = []
    for state in states:
        if state.pos >= len(state.cmd.tokens):
            continue
        tok = state.cmd.tokens[state.pos]
        if tok.kind == "key":
            if tok.name == word or tok.name.startswith(word):
                keyed.append((state, tok.name))
        elif tok.kind == "choice":
            for opt in tok.options:
                if opt == word or opt.startswith(word):
                    keyed.append((state, opt))
        elif tok.kind == "param":
            params.append(state)
    exact = [item for item in keyed if item[1] == word]
    chosen = exact or None
    if chosen is None and keyed:
        names = {name for _, name in keyed}
        if len(names) == 1:
            chosen = keyed
        else:
            raise ResolveError("ambiguous", " ".join(sorted(names)))
    if chosen is not None:
        out: list[State] = []
        seen: set[int] = set()
        for state, name in chosen:
            if id(state.cmd) in seen and state.cmd.tokens[state.pos].kind == "key":
                continue
            seen.add(id(state.cmd))
            args = dict(state.args)
            tok = state.cmd.tokens[state.pos]
            if tok.kind == "choice":
                args[tok.name] = name
            out.append(State(state.cmd, state.pos + 1, args))
        return out
    if params:
        out = []
        for state in params:
            tok = state.cmd.tokens[state.pos]
            args = dict(state.args)
            args[tok.name] = word
            out.append(State(state.cmd, state.pos + 1, args))
        return out
    raise ResolveError("unknown", word)


def walk(view: str, words: list[str]) -> list[State]:
    states = [State(cmd, 0, {}) for cmd in COMMANDS if _view_ok(cmd, view)]
    index = 0
    while index < len(words):
        try:
            states = _advance(states, words[index])
        except ResolveError as exc:
            if exc.kind != "unknown":
                raise
            rest = [
                state for state in states
                if state.pos < len(state.cmd.tokens) and state.cmd.tokens[state.pos].kind == "rest"
            ]
            if not rest:
                raise ResolveError("unknown", " ".join(words))
            done = []
            for state in rest:
                args = dict(state.args)
                args["rest"] = " ".join(words[index:])
                done.append(State(state.cmd, len(state.cmd.tokens), args))
            return done
        index += 1
    return states


def resolve(view: str, words: list[str]) -> tuple[Cmd, dict]:
    if not words:
        raise ResolveError("incomplete")
    states = walk(view, words)
    done = [state for state in states if state.pos == len(state.cmd.tokens)]
    if not done:
        raise ResolveError("incomplete")
    if len(done) == 1:
        return done[0].cmd, done[0].args
    done.sort(key=lambda state: state.cmd.specificity(), reverse=True)
    if done[0].cmd.specificity() > done[1].cmd.specificity():
        return done[0].cmd, done[0].args
    raise ResolveError("ambiguous", " ".join(sorted({state.cmd.action for state in done})))


def _items(view: str, prior: list[str], partial: str) -> dict[str, str]:
    states = walk(view, prior)
    found: dict[str, str] = {}
    cr = False
    for state in states:
        if state.pos >= len(state.cmd.tokens):
            cr = True
            continue
        tok = state.cmd.tokens[state.pos]
        if tok.kind == "key":
            if not partial or tok.name.startswith(partial):
                found.setdefault(tok.name, tok.help)
        elif tok.kind == "choice":
            for opt in tok.options:
                if not partial or opt.startswith(partial):
                    found.setdefault(opt, TOKEN_HELP.get(opt, tok.help))
        elif tok.kind == "param" and not partial:
            found.setdefault(f"<{tok.name}>", tok.help)
        elif tok.kind == "rest" and not partial:
            found.setdefault("<text>", tok.help)
    if cr and not partial:
        found["<cr>"] = "回车执行当前命令"
    return found


def _format(items: dict[str, str]) -> str:
    if not items:
        return "Error: 无法识别的命令"
    keys = sorted(items, key=lambda key: (key == "<cr>", key.startswith("<"), key))
    width = max(len(key) for key in keys)
    lines = [f"  {key:<{width}}  {items[key]}" for key in keys]
    return "\n".join(lines)


def help_text(view: str, line: str) -> str:
    raw = line.strip()
    if raw in ("?", "help"):
        try:
            return _format(_items(view, [], ""))
        except ResolveError as exc:
            return f"Error: {exc.detail or exc.kind}"
    if not raw.endswith("?"):
        return ""
    body = raw[:-1]
    try:
        if body.endswith(" ") or not body.strip():
            return _format(_items(view, _split(body), ""))
        words = _split(body)
        return _format(_items(view, words[:-1], words[-1] if words else ""))
    except ResolveError as exc:
        if exc.kind == "ambiguous":
            return "Error: 命令不唯一\n" + exc.detail
        return "Error: 无法识别的命令"


def completions(view: str, buf: str) -> list[str]:
    try:
        if buf.endswith(" ") or not buf.strip():
            items = _items(view, _split(buf), "")
        else:
            words = _split(buf)
            items = _items(view, words[:-1], words[-1] if words else "")
    except ResolveError:
        return []
    return sorted(key for key in items if not key.startswith("<"))


def canonical(cmd: Cmd, args: dict) -> str:
    parts: list[str] = []
    for tok in cmd.tokens:
        if tok.kind == "key":
            parts.append(tok.name)
        elif tok.kind in ("param", "choice"):
            parts.append(str(args.get(tok.name, "")))
        elif tok.kind == "rest" and args.get("rest"):
            parts.append(str(args["rest"]))
    return " ".join(part for part in parts if part != "")
