"""华为 VRP 风格命令树：? 在线帮助、Tab 补全、关键字缩写。

每个视图一组命令模式，模式是空格分隔的词：
  关键字        display
  参数          <A.B.C.D>  <X:X::X:X>  <1-65535>  <STRING>  <IFNAME>  <TEXT>（吃掉剩余全部）
  可选段        [ peer <A.B.C.D> ]       （不嵌套）
  多选一        { ospf | bgp | isis }    （只放关键字）

与 VRP 一致的行为：
  dis?            列出以 dis 开头的关键字
  display ?       列出下一个可输入的关键字/参数及说明，可直接回车时给出 <cr>
  dis ip rou      关键字可缩写，唯一前缀即可，执行前展开成全称
  无法识别        Error: Unrecognized command found at '^' position.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field

# ----------------------------------------------------------------------
# 关键字说明（与华为帮助的语义对齐，中文描述）

KW_HELP = {
    "process": "进程状态（主程序守护）", "nat": "NAT 地址转换", "diagnostic-information": "诊断信息汇总",
    "history-command": "历史命令", "license": "License", "esn": "设备序列号",
    "ssh": "SSH", "startup": "启动文件",
    "binding": "绑定",
    "l2vpn-family": "L2VPN 地址族视图",
    "advertise": "发布",
    "ipv6-prefix": "Locator 前缀",
    "best-effort": "SRv6 BE（尽力而为，直接封装 VPN SID）",
    "traffic-engineer": "SRv6 TE Policy（按颜色+端点选路）",
    "encapsulation": "封装",
    "segment-list": "段列表",
    "index": "段序号",
    "sid": "段标识",
    "srv6-te": "SRv6 TE",
    "candidate-path": "候选路径",
    "weight": "权重",
    "route-policy": "路由策略",
    "node": "节点",
    "apply": "设置动作",
    "extcommunity": "扩展团体属性",
    "import": "引入",
    "psp": "倒数第二段弹出 SRH",
    "encap-type": "封装类型",
    "steering": "引流",
    "prefix-route": "IP 前缀路由（Type-5）",
    "topology": "拓扑",

    "display": "显示信息",
    "system-view": "进入系统视图",
    "save": "保存当前配置为启动配置",
    "reboot": "重启网元（按启动配置恢复，未保存的配置丢失）",
    "quit": "退出当前视图",
    "return": "返回用户视图",
    "undo": "取消当前配置",
    "ping": "检查网络连通性",
    "tracert": "跟踪到目的地址的路径",
    "screen-length": "设置分屏显示行数",
    "temporary": "仅当前会话生效",
    "diagnose": "诊断命令",
    "help": "帮助",
    "sysname": "设置设备名称",
    "interface": "接口",
    "ip": "IP 相关配置",
    "ipv6": "IPv6 相关配置",
    "route-static": "静态路由",
    "preference": "路由优先级",
    "ospf": "OSPF 协议",
    "ospfv3": "OSPFv3 协议",
    "router-id": "路由器 ID",
    "area": "OSPF 区域",
    "network": "发布网段",
    "import-route": "引入外部路由",
    "silent-interface": "抑制接口发送协议报文",
    "bgp": "BGP 协议",
    "peer": "对等体",
    "as-number": "对等体 AS 号",
    "description": "描述信息",
    "connect-interface": "建立会话使用的源接口",
    "ebgp-max-hop": "EBGP 多跳",
    "password": "MD5 认证口令",
    "cipher": "密文口令",
    "enable": "使能",
    "timer": "定时器",
    "keepalive": "保活时间",
    "hold": "保持时间",
    "ipv4-family": "IPv4 地址族视图",
    "ipv6-family": "IPv6 地址族视图",
    "unicast": "单播",
    "isis": "IS-IS 协议",
    "network-entity": "网络实体名称",
    "is-level": "IS-IS 级别",
    "level-1": "Level-1",
    "level-2": "Level-2",
    "level-1-2": "Level-1-2",
    "cost": "开销",
    "cost-style": "开销类型",
    "wide": "宽度量",
    "circuit-type": "链路类型",
    "p2p": "点到点",
    "rip": "RIP 协议",
    "vlan": "VLAN",
    "vpn-instance": "VPN 实例",
    "route-distinguisher": "路由标识 RD",
    "vpn-target": "VPN Target",
    "acl": "访问控制列表",
    "number": "ACL 编号",
    "rule": "规则",
    "permit": "允许",
    "deny": "拒绝",
    "source": "源",
    "destination": "目的",
    "destination-port": "目的端口",
    "eq": "等于",
    "tcp": "TCP",
    "udp": "UDP",
    "icmp": "ICMP",
    "evpn": "EVPN",
    "vni": "VXLAN 网络标识",
    "segment-routing": "段路由",
    "locator": "SRv6 Locator",
    "prefix": "前缀",
    "opcode": "SID 操作码",
    "end-dt4": "End.DT4",
    "end-dt6": "End.DT6",
    "end": "End",
    "end-x": "End.X",
    "policy": "策略",
    "endpoint": "尾端",
    "color": "颜色",
    "binding-sid": "绑定 SID",
    "next": "下一跳 SID",
    "steer": "引流",
    "l3": "三层",
    "bfd": "BFD",
    "session": "会话",
    "min-tx-interval": "最小发送间隔(ms)",
    "min-rx-interval": "最小接收间隔(ms)",
    "detect-multiplier": "检测倍数",
    "address": "地址",
    "shutdown": "关闭接口",
    "mtu": "最大传输单元",
    "speed": "速率",
    "duplex": "双工模式",
    "full": "全双工",
    "half": "半双工",
    "auto": "自协商",
    "dot1q": "802.1Q",
    "termination": "终结",
    "vid": "VLAN ID",
    "qos": "QoS",
    "car": "流量监管",
    "cir": "承诺信息速率(kbit/s)",
    "pir": "峰值信息速率(kbit/s)",
    "bandwidth": "接口带宽(kbit/s)",
    "ipsec": "IPsec",
    "proposal": "安全提议",
    "select": "选择",
    "global": "全局地址池",
    "network-type": "网络类型",
    "broadcast": "广播",
    "hello": "Hello 间隔",
    "dead": "失效时间",
    "instance": "实例",
    "id": "标识",
    "match": "匹配",
    "protocol": "协议",
    "dest-port": "目的端口",
    "period": "周期",
    "flow": "流",
    "telemetry": "遥测",
    "sample-interval": "采样间隔(ms)",
    "snmp-agent": "SNMP 代理",
    "community": "团体名",
    "read": "只读",
    "write": "读写",
    "info-center": "信息中心",
    "loghost": "日志主机",
    "ntp-service": "NTP 服务",
    "unicast-server": "单播服务器",
    "netconf": "NETCONF",
    "resolve": "动态解析",
    "server": "服务器",
    "mask": "掩码",
    "gateway-list": "网关",
    "transform": "安全协议",
    "esp": "ESP",
    "ah": "AH",
    "encapsulation-mode": "封装模式",
    "tunnel": "隧道",
    "transport": "传输",
    "encryption-algorithm": "加密算法",
    "authentication-algorithm": "认证算法",
    "local": "本端",
    "remote": "对端",
    "ike": "IKE",
    "isakmp": "IKE 协商",
    "nat66": "NAT66",
    "nat64": "NAT64",
    "static": "静态",
    "external": "外部",
    "firewall": "防火墙",
    "zone": "安全域",
    "add": "添加",
    "time-range": "时间段",
    "from": "开始",
    "to": "结束",
    "security-policy": "安全策略",
    "name": "名称",
    "source-zone": "源安全域",
    "destination-zone": "目的安全域",
    "source-address": "源地址",
    "destination-address": "目的地址",
    "source-ipv6": "源 IPv6",
    "destination-ipv6": "目的 IPv6",
    "service": "服务",
    "application": "应用",
    "mac-address": "MAC 地址",
    "action": "动作",
    "user": "用户",
    "min-score": "最低信任分",
    "version": "版本",
    "current-configuration": "当前配置",
    "saved-configuration": "启动配置",
    "this": "当前视图配置",
    "device": "设备信息",
    "clock": "系统时间",
    "routing-table": "路由表",
    "fib": "转发表",
    "brief": "简要信息",
    "peer-brief": "对等体简要信息",
    "lsdb": "链路状态数据库",
    "routing": "路由",
    "verbose": "详细信息",
    "all": "全部",
    "alarm": "告警",
    "active": "活动",
    "audit": "审计日志",
    "logbuffer": "日志缓冲区",
    "trapbuffer": "告警缓冲区",
    "cpu-usage": "CPU 占用",
    "memory-usage": "内存占用",
    "memory": "内存",
    "cpu": "CPU",
    "users": "在线用户",
    "module": "已启用模块",
    "security": "安全",
    "modules": "模块",
    "arp": "ARP 表",
    "neighbors": "邻居表",
    "statistics": "统计",
    "local-sid": "本地 SID",
    "srv6": "SRv6",
    "l2vpn": "二层 VPN",
    "direct": "直连路由",
    "cpbridge": "FRR 与 VPP 合一通道",
    "dataplane": "数据面",
    "engine": "引擎",
    "-a": "指定源地址",
    "-c": "报文个数",
    "inject": "注入",
    "count": "次数",
    "src": "源",
    "dst": "目的",
    "level": "级别",
    "unicast-route": "单播路由",
}

PARAM_HELP = {
    "<A.B.C.D>": "IPv4 地址",
    "<X:X::X:X>": "IPv6 地址",
    "<IPADDR>": "IPv4/IPv6 地址",
    "<PREFIX>": "IPv4/IPv6 前缀，如 10.1.1.0/24",
    "<MASK>": "掩码，点分或长度",
    "<WILDCARD>": "反掩码，如 0.0.0.255",
    "<IFNAME>": "接口名，如 GE0/0/0、GE0/0/0.100、LoopBack0",
    "<STRING>": "字符串",
    "<TEXT>": "任意文本（到行尾）",
    "<AS>": "AS 号 <1-4294967295>",
    "<RD>": "RD，如 65001:1",
    "<AREA>": "区域号，整数或点分",
    "<NET>": "网络实体名称，如 49.0001.0000.0000.0001.00",
    "<SID>": "IPv6 SID 或操作码",
    "<COLOR>": "颜色扩展团体属性，如 0:101",
    "<PREFIX4>": "IPv4 前缀，如 10.1.1.0/24",
    "<PREFIX6>": "IPv6 前缀，如 2001:db8::/64",
    "<PORT>": "端口号 0-65535 或端口名",
}

# 引用型参数：取值是设备上已配置对象的名字（VPN 实例、ACL、路由策略……）。
# 与 <STRING> 一样接受任意名字（新建对象、启动配置回放时对象还没建好都不能拦），
# 区别是 ? 帮助与 Tab 补全会把设备上已有的对象逐个列出来供选择（取值见 cmdref.values）。
REFS = {
    "<VPN>": "VPN 实例名",
    "<ACL-NAME>": "命名 ACL 名称",
    "<ACL6-NAME>": "命名 IPv6 ACL 名称",
    "<ROUTE-POLICY>": "路由策略名",
    "<LOCATOR>": "SRv6 Locator 名称",
    "<SEG-LIST>": "SRv6 Segment List 名称",
    "<TE-POLICY>": "SRv6 TE Policy 名称",
    "<IKE-PEER>": "IKE 对等体名",
    "<IPSEC-PROPOSAL>": "IPsec 安全提议名",
    "<IPSEC-PROFILE>": "IPsec 安全框架名",
    "<ZONE>": "安全区域名",
    "<SEC-RULE>": "安全策略规则名",
    "<SENSOR-GROUP>": "Telemetry 采样组名",
    "<DEST-GROUP>": "Telemetry 目标组名",
    "<SUBSCRIPTION>": "Telemetry 订阅名",
    "<LOCAL-USER>": "本地用户名",
    "<SSH-USER>": "SSH 用户名",
    "<AUTHEN-SCHEME>": "认证方案名",
    "<AUTHOR-SCHEME>": "授权方案名",
    "<ACCT-SCHEME>": "计费方案名",
    "<DOMAIN>": "AAA 域名",
    "<RADIUS-TMPL>": "RADIUS 服务器模板名",
    "<HWTACACS-TMPL>": "HWTACACS 服务器模板名",
    "<PEER-KEY>": "对端公钥名",
    "<SNMP-GROUP>": "SNMPv3 组名",
    "<SNMP-USER>": "SNMPv3 用户名",
    "<BFD-NAME>": "BFD 会话名",
    "<LIC-FILE>": "License 文件名（设备上的文件）",
    "<CFG-SECTION>": "配置段（取当前配置里的段首关键字）",
}
PARAM_HELP.update(REFS)
PARAM_HELP["<ACL-WC>"] = "反掩码，如 0.0.0.255（0 表示单个主机）"

# 只在某个词后面才有的关键字说明：(前一个词, 关键字) -> 说明。
# 同一个词在不同位置含义不同时用它（service 后的 bgp 是预定义服务，sensor-path 后是采样路径的说明）
SCOPED_HELP: dict[tuple[str, str], str] = {}

RANGE_RE = re.compile(r"^<(\d+)-(\d+)>$")


def _contiguous(tok: str, wildcard: bool) -> bool:
    v = int(ipaddress.IPv4Address(tok))
    if wildcard:
        v = ~v & 0xFFFFFFFF
    plen = bin(v).count("1")
    return v == (0xFFFFFFFF << (32 - plen)) & 0xFFFFFFFF


def is_rd(tok: str) -> bool:
    """RD / VPN Target（RFC 4364 三种格式，与 GoBGP ParseRouteDistinguisher 一致）：
    2 字节 AS:4 字节编号、IPv4:2 字节编号、4 字节 AS（或 x.y 点分）:2 字节编号"""
    m = re.fullmatch(r"(.+):(\d+)", tok)
    if not m:
        return False
    a, nn = m.group(1), int(m.group(2))
    if a.isdigit():
        asn = int(a)
        if asn <= 0xFFFF:
            return nn <= 0xFFFFFFFF
        return asn <= 0xFFFFFFFF and nn <= 0xFFFF
    if re.fullmatch(r"\d+\.\d+", a):  # 4 字节 AS 点分写法
        hi, lo = (int(x) for x in a.split("."))
        return hi <= 0xFFFF and lo <= 0xFFFF and nn <= 0xFFFF
    return _is_ipv4(a) and nn <= 0xFFFF


def _is_ipv4(tok: str) -> bool:
    try:
        ipaddress.IPv4Address(tok)
        return True
    except ValueError:
        return False


def _is_ipv6(tok: str) -> bool:
    try:
        ipaddress.IPv6Address(tok.split("%")[0])
        return True
    except ValueError:
        return False


def param_ok(param: str, tok: str) -> bool:
    m = RANGE_RE.match(param)
    if m:
        return tok.isdigit() and int(m.group(1)) <= int(tok) <= int(m.group(2))
    if param == "<A.B.C.D>":
        return _is_ipv4(tok)
    if param == "<X:X::X:X>":
        return _is_ipv6(tok)
    if param == "<IPADDR>":
        return _is_ipv4(tok) or _is_ipv6(tok)
    if param == "<PREFIX>":
        try:
            ipaddress.ip_network(tok, strict=False)
            return "/" in tok or ":" in tok
        except ValueError:
            return False
    if param == "<MASK>":
        # IPv4 掩码：点分必须连续（255.255.0.255 不行），长度 0-32
        return (tok.isdigit() and 0 <= int(tok) <= 32) or (_is_ipv4(tok) and _contiguous(tok, False))
    if param == "<WILDCARD>":
        # 反掩码：0.0.0.255 这类连续通配符，或长度 0-32
        return (tok.isdigit() and 0 <= int(tok) <= 32) or (_is_ipv4(tok) and _contiguous(tok, True))
    if param == "<RD>":
        return is_rd(tok)
    if param in ("<PREFIX4>", "<PREFIX6>"):
        try:
            net = ipaddress.ip_network(tok, strict=False)
            return "/" in tok and (net.version == 4) == (param == "<PREFIX4>")
        except ValueError:
            return False
    if param == "<COLOR>":
        return bool(re.match(r"^(\d+:)?\d+$", tok))
    if param == "<AS>":
        return tok.isdigit() and 1 <= int(tok) <= 4294967295
    if param == "<AREA>":
        return tok.isdigit() or _is_ipv4(tok)
    if param == "<ACL-WC>":
        return tok == "0" or _is_ipv4(tok)
    if param == "<PORT>":
        from .acl import PORT_NAMES

        return (tok.isdigit() and int(tok) <= 65535) or tok in PORT_NAMES
    if param == "<IFNAME>":
        return bool(re.match(r"^(GE|GigabitEthernet|LoopBack|Vlanif|Tunnel|ge)[0-9/.]*$", tok, re.I))
    return bool(tok)


def param_help(param: str) -> str:
    m = RANGE_RE.match(param)
    if m:
        return f"整数 {m.group(1)}-{m.group(2)}"
    return PARAM_HELP.get(param, "参数")


# ----------------------------------------------------------------------
# 命令模式 -> 前缀树


def _expand(pattern: str) -> list[list[str]]:
    """展开 [ ... ] 可选段与 { a | b } 多选一（可嵌套）为多条线性模式"""
    toks = (pattern.replace("[", " [ ").replace("]", " ] ")
            .replace("{", " { ").replace("}", " } ").replace("|", " | ").split())

    def seq(i: int, stop: set[str]) -> tuple[list[list[str]], int]:
        # 解析到 stop 中任一符号为止，返回所有展开结果
        results: list[list[str]] = [[]]
        while i < len(toks) and toks[i] not in stop:
            t = toks[i]
            if t == "[":
                inner, i = seq(i + 1, {"]"})
                results = [r + e for r in results for e in ([],) + tuple(inner)]
                i += 1
            elif t == "{":
                alts: list[list[str]] = []
                i += 1
                while True:
                    part, i = seq(i, {"|", "}"})
                    alts.extend(part)
                    if toks[i] == "}":
                        break
                    i += 1
                results = [r + a for r in results for a in alts]
                i += 1
            else:
                results = [r + [t] for r in results]
                i += 1
        return results, i

    out, _ = seq(0, set())
    return out


@dataclass
class Node:
    children: dict[str, "Node"] = field(default_factory=dict)
    terminal: bool = False
    native: bool = False  # 手写的华为命令在此结束
    on_native: bool = False  # 位于某条手写命令的路径上
    gen: list = field(default_factory=list)  # 由 FRR 命令生成的华为命令 [(序号, 模式)]
    kwhelp: dict = field(default_factory=dict)  # 本节点关键字的专用说明（选项集合用）


# 任意顺序、可重复出现的选项集合。模式里写 @名字：当前节点成为“选项枢纽”，
# 每个选项（带参数的走完参数）都回到枢纽，枢纽之后接模式里剩下的词。
OPTSETS: dict[str, list[tuple[str, str | None, str]]] = {
    "PING": [
        ("-a", "<IPADDR>", "指定源 IP 地址"),
        ("-c", "<1-4294967295>", "发送的报文个数，缺省 5"),
        ("-d", None, "调试模式（兼容，无效果）"),
        ("-f", None, "设置不分片（DF）"),
        ("-h", "<1-255>", "TTL / hop-limit，缺省 255"),
        ("-i", "<IFNAME>", "指定出接口（用其地址作源）"),
        ("-m", "<1-10000>", "发送间隔（毫秒），缺省 500"),
        ("-n", None, "数字形式显示（兼容）"),
        ("-p", "<STRING>", "填充字节（兼容，固定递增填充）"),
        ("-q", None, "只显示统计结果"),
        ("-r", None, "记录路由（兼容，无效果）"),
        ("-s", "<20-8100>", "ICMP 数据长度（字节），缺省 56"),
        ("-t", "<0-65535>", "超时时间（毫秒），缺省 2000"),
        ("-tos", "<0-255>", "IP TOS / Traffic Class"),
        ("-v", None, "显示非本会话的 ICMP 报文（兼容）"),
        ("-vpn-instance", "<VPN>", "在指定 VPN 实例里探测"),
    ],
    "ROUTE": [
        ("preference", "<1-255>", "路由优先级，缺省 60"),
        ("tag", "<1-4294967295>", "路由标记"),
        ("description", "<TEXT>", "路由描述（必须放在最后）"),
    ],
    "TRACERT": [
        ("-a", "<IPADDR>", "指定源 IP 地址"),
        ("-f", "<1-255>", "起始 TTL，缺省 1"),
        ("-i", "<IFNAME>", "指定出接口"),
        ("-m", "<1-255>", "最大 TTL，缺省 30"),
        ("-p", "<1-65535>", "UDP 目的端口起始值，缺省 33434"),
        ("-q", "<1-65535>", "每跳探测次数，缺省 3"),
        ("-tos", "<0-255>", "IP TOS / Traffic Class"),
        ("-vpn-instance", "<VPN>", "在指定 VPN 实例里探测"),
        ("-w", "<0-65535>", "等待回应的超时时间（毫秒），缺省 5000"),
    ],
}


def _subpattern(kw: Node, param: str, loop: Node) -> None:
    """选项的参数是一段子模式（如 { <A.B.C.D> [ <WILDCARD> ] | any }）：在 kw 下按子模式建路径，
    每条路径的末端回到选项环。末端节点后面还有可选词时（地址后面可跟反掩码），先记下，
    _build 结束时把选项环的关键字并进去（选项环此时才完整）。"""
    ends: list[Node] = []
    for seq in _expand(param):
        n = kw
        for tok in seq:
            n = n.children.setdefault(tok, Node(on_native=True))
        if not any(e is n for e in ends):
            ends.append(n)
    for n in ends:
        loop.rets.append(n)
        if n.children:
            loop.mixed.append(n)
        else:
            n.children = loop.children
        n.kwhelp = loop.kwhelp


def _optset(hub: Node, name: str) -> Node:
    """返回选项环节点 loop：选项及其参数都回到 loop；hub 上挂同一组选项入口。
    模式里 @ 之后的词挂在 loop 下，再由 _build 同步到 hub（不带选项也能直接接目的地址）。
    loop 只含选项，hub 上原有的其它关键字（如 ping 的 ip/ipv6）不会在选项之后出现。"""
    loop = Node(on_native=True)
    loop.rets = []  # 选项走完后回到 loop 的节点；模式以选项集合结尾时它们都可结束命令
    loop.mixed = []  # 既回到 loop、自己又有后续词的节点（见 _subpattern）
    for flag, param, text in OPTSETS[name]:
        loop.kwhelp[flag] = text
        hub.kwhelp[flag] = text
        kw = Node(on_native=True)
        if param and (" " in param.strip() or param.startswith("{")):
            _subpattern(kw, param, loop)
        elif param == "<TEXT>":
            pn = Node(on_native=True, terminal=True, native=True)
            kw.children[param] = pn
        elif param:
            pn = Node(on_native=True, kwhelp=loop.kwhelp)
            pn.children = loop.children
            kw.children[param] = pn
            loop.rets.append(pn)
        else:
            kw.children = loop.children
            kw.kwhelp = loop.kwhelp
            loop.rets.append(kw)
        loop.children[flag] = kw
        hub.children.setdefault(flag, kw)
    return loop


def _build(patterns: list[str]) -> Node:
    root = Node()
    all_loops: list[Node] = []
    for pat in patterns:
        for seq in _expand(pat):
            node = root
            hubs: list[tuple[Node, Node]] = []
            for tok in seq:
                if tok.startswith("@"):
                    # 同一枢纽、同一选项集合只建一个选项环：[ ] 展开出的几条序列共用它，
                    # 否则后面的可选段（端口、-vpn-instance 等）挂在别的环上，带了选项就接不上
                    loops = node.__dict__.setdefault("_loops", {})
                    loop = loops.get(tok[1:])
                    if loop is None:
                        loop = loops[tok[1:]] = _optset(node, tok[1:])
                        all_loops.append(loop)
                    hubs.append((node, loop))
                    node = loop
                    continue
                node = node.children.setdefault(tok, Node())
                node.on_native = True
            node.terminal = True
            node.native = True
            if seq and seq[-1].startswith("@") and hubs:
                for n_ in [hubs[-1][0]] + hubs[-1][1].rets:
                    n_.terminal = True
                    n_.native = True
            for hub, loop in hubs:
                for k, v in loop.children.items():
                    if not k.startswith("-"):
                        hub.children.setdefault(k, v)
    for loop in all_loops:
        for n in loop.mixed:
            for k, v in loop.children.items():
                n.children.setdefault(k, v)
    return root


# 各视图都能用的命令
COMMON = [
    "quit",
    "return",
    "ping [ ip ] @PING <A.B.C.D>",
    "ping ipv6 @PING <X:X::X:X>",
    "tracert [ ip ] @TRACERT <A.B.C.D>",
    "tracert ipv6 @TRACERT <X:X::X:X>",
    "display version",
    "display current-configuration [ interface [ <IFNAME> ] ]",
    "display current-configuration configuration <CFG-SECTION> [ <TEXT> ]",
    "display saved-configuration",
    "display this",
    "display device",
    "display clock",
    "display ip routing-table [ protocol { ospf | bgp | isis | static | direct | rip } ]",
    "display ip routing-table <A.B.C.D>",
    "display ip routing-table statistics",
    "display ipv6 routing-table [ protocol { ospf | ospfv3 | bgp | isis | static | direct } ]",
    "display ipv6 routing-table <X:X::X:X> [ <0-128> ] [ verbose ]",
    "display ipv6 routing-table statistics",
    "display ip fib",
    "display ip interface brief",
    "display ip interface <IFNAME>",
    "display ipv6 interface brief",
    "display ipv6 interface <IFNAME>",
    "display interface [ brief ]",
    "display interface <IFNAME>",
    "display ospf peer [ brief ]",
    "display ospfv3 [ peer | interface | lsdb | routing ]",
    "display ospf lsdb",
    "display ospf interface",
    "display ospf routing",
    "display bgp peer",
    "display bgp routing-table",
    "display bgp ipv6 peer",
    "display bgp ipv6 routing-table",
    "display isis peer",
    "display isis lsdb",
    "display isis route",
    "display bfd session [ all ]",
    "display arp [ all ]",
    "display ipv6 neighbors",
    "display srv6 local-sid",
    "display segment-routing ipv6 local-sid",
    "display srv6-te policy [ <TE-POLICY> ]",
    "display srv6-te steering",
    "display bgp evpn peer",
    "display bgp vpnv4 all peer",
    "display bgp vpnv4 vpn-instance <VPN> peer",
    "display bgp vpnv4 all routing-table",
    "display bgp vpnv4 vpn-instance <VPN> routing-table",
    "display bgp vpnv6 all peer",
    "display bgp vpnv6 vpn-instance <VPN> peer",
    "display bgp vpnv6 all routing-table",
    "display bgp vpnv6 vpn-instance <VPN> routing-table",
    "display bgp evpn all routing-table [ prefix-route ]",
    "display ip routing-table vpn-instance <VPN> [ <A.B.C.D> [ <MASK> ] ] [ verbose ]",
    "display ipv6 routing-table vpn-instance <VPN> [ <X:X::X:X> [ <0-128> ] ] [ verbose ]",
    "display ip routing-table vpn-instance <VPN> statistics",
    "display ipv6 routing-table vpn-instance <VPN> statistics",
    "display ip vpn-instance [ verbose ]",
    "display vlan",
    "display evpn",
    "display l2vpn",
    "display qos [ car ] [ interface <IFNAME> ]",
    "display security modules",
    "display module",
    "display audit",
    "display alarm [ active ]",
    "display alarm history",
    "display trapbuffer",
    "display cpu-usage",
    "display memory-usage",
    "display cpbridge",
    "display dataplane",
]

USER = [
    "system-view",
    "save",
    "reboot",
    "screen-length 0 [ temporary ]",
]

SYSTEM = [
    "sysname <STRING>",
    "diagnose",
    "interface <IFNAME>",
    "undo interface <IFNAME>",
    "ip route-static [ vpn-instance <VPN> ] <A.B.C.D> <MASK> { <A.B.C.D> | <IFNAME> [ <A.B.C.D> ] | NULL0 "
    "| vpn-instance <VPN> <A.B.C.D> | public <A.B.C.D> } @ROUTE",
    "ipv6 route-static [ vpn-instance <VPN> ] <X:X::X:X> <0-128> { <X:X::X:X> | <IFNAME> [ <X:X::X:X> ] | NULL0 "
    "| vpn-instance <VPN> <X:X::X:X> | public <X:X::X:X> } @ROUTE",
    "undo ip route-static [ vpn-instance <VPN> ] <A.B.C.D> <MASK> [ { <A.B.C.D> | <IFNAME> [ <A.B.C.D> ] | NULL0 } ]",
    "undo ipv6 route-static [ vpn-instance <VPN> ] <X:X::X:X> <0-128> [ { <X:X::X:X> | <IFNAME> [ <X:X::X:X> ] | NULL0 } ]",
    "ospf <1-65535> router-id <A.B.C.D>",
    "ospf <1-65535>",
    "undo ospf <1-65535>",
    "ospfv3 <1-65535>",
    "undo ospfv3 <1-65535>",
    "bgp <AS>",
    "undo bgp <AS>",
    "isis <1-65535>",
    "undo isis <1-65535>",
    "rip [ <1-65535> ]",
    "vlan <1-4094>",
    "ip vpn-instance <VPN>",
    "undo ip vpn-instance <VPN>",
    "route-policy <ROUTE-POLICY> { permit | deny } node <0-65535>",
    "undo route-policy <ROUTE-POLICY>",
    "evpn vni <1-16777215> rd <RD> rt <RD> mac <STRING> interface <IFNAME>",
    "segment-routing ipv6",
    "segment-routing",
    "bfd",
    "bfd <BFD-NAME> bind peer-ip <A.B.C.D> [ interface <IFNAME> ]",
    "undo bfd <BFD-NAME>",
]

INTERFACE = [
    "description <TEXT>",
    "undo description",
    "ip address <A.B.C.D> <MASK> [ sub ]",
    "undo ip address [ <A.B.C.D> <MASK> [ sub ] ]",
    "undo ipv6 address [ <X:X::X:X> [ <0-128> ] ]",
    "undo ipv6 address <PREFIX6>",
    "undo mtu",
    "ipv6 enable",
    "undo ipv6 enable",
    "ipv6 nd ra halt",
    "undo ipv6 nd ra halt",
    "ipv6 nd ra max-interval <4-1800>",
    "undo ipv6 nd ra max-interval",
    "ipv6 nd ra min-interval <3-1350>",
    "undo ipv6 nd ra min-interval",
    "ipv6 nd autoconfig managed-address-flag",
    "undo ipv6 nd autoconfig managed-address-flag",
    "ipv6 nd autoconfig other-flag",
    "undo ipv6 nd autoconfig other-flag",
    "ipv6 nd ra prefix <X:X::X:X> <0-128> <0-4294967295> <0-4294967295> [ no-autoconfig ] [ off-link ]",
    "undo ipv6 nd ra prefix <X:X::X:X> <0-128>",
    "ipv6 address <PREFIX>",
    "ipv6 address <X:X::X:X> <0-128>",
    "shutdown",
    "undo shutdown",
    "mtu <46-9600>",
    "speed { 10 | 100 | 1000 | 10000 | auto }",
    "duplex { full | half | auto }",
    "dot1q termination vid <1-4094>",
    "qos car { inbound | outbound } cir <8-100000000> [ pir <8-100000000> ] [ cbs <1000-1000000000> ] [ pbs <1000-1000000000> ]",
    "undo qos car { inbound | outbound }",
    "bandwidth <1-100000000>",
    "undo bandwidth",
    "isis enable <1-65535>",
    "undo isis enable [ <1-65535> ]",
    "undo isis ipv6 enable [ <1-65535> ]",
    "isis ipv6 enable [ <1-65535> ]",
    "ip binding vpn-instance <VPN>",
    "isis cost <1-16777215>",
    "isis circuit-type p2p",
    "ospf cost <1-65535>",
    "ospf network-type { p2p | broadcast }",
    "ospf timer hello <1-65535>",
    "ospf timer dead <1-235926000>",
]

OSPF = [
    "area <AREA>",
    "router-id <A.B.C.D>",
    "import-route { direct | static | bgp | isis | rip }",
    "undo import-route { direct | static | bgp | isis | rip }",
    "silent-interface <IFNAME>",
]

OSPF_AREA = [
    "network <A.B.C.D> <WILDCARD>",
    "undo network <A.B.C.D> <WILDCARD>",
]

BGP = [
    "router-id <A.B.C.D>",
    "peer <IPADDR> as-number <AS>",
    "undo peer <IPADDR>",
    "peer <IPADDR> description <TEXT>",
    "peer <IPADDR> connect-interface <IFNAME>",
    "peer <IPADDR> ebgp-max-hop [ <1-255> ]",
    "peer <IPADDR> timer keepalive <0-21845> hold <0-65535>",
    "peer <IPADDR> password cipher <STRING>",
    "undo peer <IPADDR> description",
    "undo peer <IPADDR> connect-interface",
    "undo peer <IPADDR> ebgp-max-hop",
    "undo peer <IPADDR> timer keepalive [ hold ]",
    "undo peer <IPADDR> password",
    "ipv4-family unicast",
    "ipv6-family unicast",
    "ipv4-family vpn-instance <VPN>",
    "ipv6-family vpn-instance <VPN>",
    "undo ipv4-family vpn-instance <VPN>",
    "undo ipv6-family vpn-instance <VPN>",
    "l2vpn-family evpn",
    # BGP 视图下的 network 作用于 IPv4 单播地址族（VRP 行为）
    "network <A.B.C.D> [ <MASK> ]",
    "undo network <A.B.C.D> [ <MASK> ]",
]

BGP_AF = [
    "network <A.B.C.D> [ <MASK> ]",
    "network <X:X::X:X> <0-128>",
    "undo network <A.B.C.D> [ <MASK> ]",
    "undo network <X:X::X:X> <0-128>",
    "import-route { direct | static | ospf | ospfv3 | isis | rip } [ <1-65535> ]",
    "undo import-route { direct | static | ospf | ospfv3 | isis | rip } [ <1-65535> ]",
    "peer <IPADDR> enable",
    "undo peer <IPADDR> enable",
]

# BGP 视图下 ipv4-family / ipv6-family vpn-instance <名>：VPN 实例地址族（PE-CE 邻居、发布 VPN 路由）
BGP_VPN_AF = [
    "peer <IPADDR> as-number <AS>",
    "undo peer <IPADDR>",
    "peer <IPADDR> enable",
    "undo peer <IPADDR> enable",
    "peer <IPADDR> description <TEXT>",
    "undo peer <IPADDR> description",
    "network <A.B.C.D> [ <MASK> ]",
    "network <X:X::X:X> <0-128>",
    "undo network <A.B.C.D> [ <MASK> ]",
    "undo network <X:X::X:X> <0-128>",
    "import-route { direct | static | ospf | ospfv3 | isis | rip } [ <1-65535> ]",
    "undo import-route { direct | static | ospf | ospfv3 | isis | rip } [ <1-65535> ]",
    "advertise l2vpn evpn",
    "undo advertise l2vpn evpn",
    "segment-routing ipv6 locator <LOCATOR> evpn",
    "segment-routing ipv6 best-effort evpn",
    "segment-routing ipv6 traffic-engineer evpn",
    "undo segment-routing ipv6 { best-effort | traffic-engineer } evpn",
    "undo segment-routing ipv6 locator <LOCATOR> evpn",
]

ISIS = [
    "network-entity <NET>",
    "is-level { level-1 | level-2 | level-1-2 }",
    "cost-style wide",
    "import-route { direct | static | ospf | bgp | rip }",
    "undo import-route { direct | static | ospf | bgp | rip }",
    "segment-routing ipv6 locator <LOCATOR>",
    "undo segment-routing ipv6 locator <LOCATOR>",
    "ipv6 enable [ topology { standard | ipv6 } ]",
    "undo ipv6 enable",
]

from . import mgmtcli as _mgmtcli  # noqa: E402

KW_HELP.update({k: v for k, v in _mgmtcli.KW_HELP.items() if k not in KW_HELP})
SYSTEM += _mgmtcli.SYSTEM_PATTERNS
COMMON += _mgmtcli.DISPLAY_PATTERNS
from . import oam as _oam  # noqa: E402
from . import ops as _ops  # noqa: E402

USER += _ops.USER_PATTERNS
COMMON += _ops.DISPLAY_PATTERNS

KW_HELP.update({k: v for k, v in _oam.KW_HELP.items() if k not in KW_HELP})
from . import ipsec as _ipsec  # noqa: E402

KW_HELP.update({k: v for k, v in _ipsec.KW_HELP.items() if k not in KW_HELP})
SYSTEM += _ipsec.SYSTEM_PATTERNS
INTERFACE += _ipsec.INTERFACE_PATTERNS
COMMON += _ipsec.DISPLAY_PATTERNS
USER += _ipsec.USER_PATTERNS
from . import firewall as _fw  # noqa: E402
from . import acl as _acl  # noqa: E402

KW_HELP.update({k: v for k, v in _acl.KW_HELP.items() if k not in KW_HELP})
OPTSETS.update(_acl.OPTSETS)
SCOPED_HELP.update(_acl.SCOPED_HELP)
SYSTEM += _acl.SYSTEM_PATTERNS
INTERFACE += _acl.INTERFACE_PATTERNS
COMMON += _acl.DISPLAY_PATTERNS

KW_HELP.update({k: v for k, v in _fw.KW_HELP.items() if k not in KW_HELP})
SCOPED_HELP.update(_fw.SCOPED_HELP)
SYSTEM += _fw.SYSTEM_PATTERNS
INTERFACE += _fw.INTERFACE_PATTERNS
COMMON += _fw.DISPLAY_PATTERNS
USER += _fw.USER_PATTERNS
from . import nat6 as _nat6  # noqa: E402

KW_HELP.update({k: v for k, v in _nat6.KW_HELP.items() if k not in KW_HELP})
SYSTEM += _nat6.SYSTEM_PATTERNS
INTERFACE += _nat6.INTERFACE_PATTERNS
COMMON += _nat6.DISPLAY_PATTERNS
from . import telemetry as _tmy  # noqa: E402

KW_HELP.update({k: v for k, v in _tmy.KW_HELP.items() if k not in KW_HELP})
SCOPED_HELP.update(_tmy.SCOPED_HELP)
SYSTEM += _tmy.SYSTEM_PATTERNS + ["undo telemetry"]
COMMON += _tmy.DISPLAY_PATTERNS
from . import l2ext as _l2  # noqa: E402

KW_HELP.update({k: v for k, v in _l2.KW_HELP.items() if k not in KW_HELP})
SYSTEM += _l2.SYSTEM_PATTERNS
INTERFACE += _l2.INTERFACE_PATTERNS
COMMON += _l2.DISPLAY_PATTERNS
SYSTEM += _oam.SYSTEM_PATTERNS
COMMON += _oam.DISPLAY_PATTERNS
from . import sessions as _sess  # noqa: E402

KW_HELP.update({k: v for k, v in _sess.KW_HELP.items() if k not in KW_HELP})
USER += _sess.USER_PATTERNS
COMMON += _sess.DISPLAY_PATTERNS
from . import consistency as _cons  # noqa: E402

KW_HELP.update({k: v for k, v in _cons.KW_HELP.items() if k not in KW_HELP})
COMMON += _cons.DISPLAY_PATTERNS

from . import license as _lic  # noqa: E402
from . import remoteauth as _ra  # noqa: E402
from . import sshkey as _sk  # noqa: E402

KW_HELP.update({k: v for k, v in _ra.KW_HELP.items() if k not in KW_HELP})
KW_HELP.update({k: v for k, v in _sk.KW_HELP.items() if k not in KW_HELP})
SYSTEM += _ra.SYSTEM_PATTERNS + _sk.SYSTEM_PATTERNS
COMMON += _ra.DISPLAY_PATTERNS + _ra.USER_PATTERNS + _sk.DISPLAY_PATTERNS

KW_HELP.update({k: v for k, v in _lic.KW_HELP.items() if k not in KW_HELP})
USER += _lic.USER_PATTERNS
COMMON += _lic.DISPLAY_PATTERNS

from . import sshclient as _sc  # noqa: E402

OPTSETS["STELNET"] = list(_sc.OPTSET)
KW_HELP.update({k: v for k, v in _sc.KW_HELP.items() if k not in KW_HELP})
USER += _sc.USER_PATTERNS
SYSTEM += _sc.SYSTEM_PATTERNS
COMMON += _sc.DISPLAY_PATTERNS

# diagnose 视图：维护人员排障用（3 级以上），只读看内部组件的原始状态
DIAGNOSE = [
    "display component status",
    "display component control-plane <TEXT>",
    "display component forwarding-plane <TEXT>",
]
KW_HELP.update({k: v for k, v in {
    "component": "内部组件原始状态（排障用，只读）",
    "control-plane": "路由协议模块（控制面）",
    "forwarding-plane": "转发模块（转发面）",
}.items() if k not in KW_HELP})
from . import ospfv3 as _o3  # noqa: E402

INTERFACE += [p for p in _o3.INTERFACE_PATTERNS if p not in INTERFACE]
KW_HELP.update({k: v for k, v in {
    "nd": "IPv6 邻居发现（ND）",
    "ra": "路由器通告（RA）",
    "halt": "停止发送 RA（缺省）",
    "max-interval": "RA 最大发送间隔（秒）",
    "min-interval": "RA 最小发送间隔（秒）",
    "autoconfig": "主机地址自动配置方式（RA 里的 M/O 位）",
    "managed-address-flag": "M 位：主机用 DHCPv6 获取地址",
    "other-flag": "O 位：主机用 DHCPv6 获取其他配置",
    "no-autoconfig": "不允许主机用此前缀无状态自动配置",
    "off-link": "前缀不在本链路上",
}.items() if k not in KW_HELP})

VIEWS: dict[str, list[str]] = {
    "user": USER,
    "diagnose": DIAGNOSE,
    "system": SYSTEM,
    "aaa": _mgmtcli.AAA_PATTERNS + _ra.AAA_PATTERNS,
    "ui-vty": _mgmtcli.VTY_PATTERNS,
    "ui-con": _mgmtcli.CONSOLE_PATTERNS,
    "netconf": _mgmtcli.NETCONF_PATTERNS,
    **_ra.VIEWS,
    "pubkey": _sk.PUBKEY_PATTERNS,
    "pubkey-code": _sk.CODE_PATTERNS,
    "interface": INTERFACE,
    "ospf": OSPF,
    "ospf-area": OSPF_AREA,
    "ospfv3": _o3.OSPFV3_PATTERNS,
    "ospfv3-area": _o3.OSPFV3_AREA_PATTERNS,
    "bgp": BGP,
    "bgp-af": BGP_AF,
    "bgp-vpn-af": BGP_VPN_AF,
    "isis": ISIS,
    "vlan": ["description <TEXT>"],
    # 实例视图下的 RD / VPN Target 两个地址族共用；地址族视图下的只给本地址族
    "vpn": ["route-distinguisher <RD>", "undo route-distinguisher [ <RD> ]", "ipv4-family", "ipv6-family",
            "undo ipv6-family",
            "vpn-target <RD> [ { import-extcommunity | export-extcommunity | both } ] [ evpn ]",
            "undo vpn-target <RD> [ { import-extcommunity | export-extcommunity | both } ] [ evpn ]"],
    "vpn-af": [
        "route-distinguisher <RD>",
        "undo route-distinguisher [ <RD> ]",
        "ipv4-family",
        "ipv6-family",
        "vpn-target <RD> [ { import-extcommunity | export-extcommunity | both } ] [ evpn ]",
        "undo vpn-target <RD> [ { import-extcommunity | export-extcommunity | both } ] [ evpn ]",
        "import route-policy <ROUTE-POLICY> [ evpn ]",
        "undo import route-policy <ROUTE-POLICY> [ evpn ]",
    ],
    "bgp-evpn": [
        "peer <IPADDR> enable",
        "undo peer <IPADDR> enable",
        "peer <IPADDR> advertise encap-type srv6",
    ],
    "route-policy": [
        "apply extcommunity color <COLOR>",
        "undo apply extcommunity color <COLOR>",
    ],
    "sr-sl": ["index <1-65535> sid ipv6 <X:X::X:X>", "undo index <1-65535>"],
    "te-policy": [
        "binding-sid <X:X::X:X>",
        "candidate-path preference <1-65535>",
        "undo candidate-path preference <1-65535>",
    ],
    "te-cp": ["segment-list <SEG-LIST> [ weight <1-4294967295> ]", "undo segment-list <SEG-LIST>"],
    "acl": _acl.ACL_VIEW_PATTERNS,
    **_acl.RULE_VIEWS,
    "srv6": [
        "encapsulation source-address <X:X::X:X>",
        "locator <LOCATOR> ipv6-prefix <X:X::X:X> <32-120> [ static <0-64> ]",
        "segment-list <SEG-LIST>",
        "srv6-te policy <TE-POLICY> endpoint <X:X::X:X> color <0-4294967295>",
        "undo srv6-te policy <TE-POLICY>",
        "locator <LOCATOR>",
        "policy <STRING> endpoint <X:X::X:X> color <0-4294967295> binding-sid <X:X::X:X> next <X:X::X:X>",
        "steer l3 <PREFIX> policy <STRING>",
    ],
    "locator": [
        "prefix <X:X::X:X> [ <0-128> ]",
        "opcode <SID> { end | end-dt4 | end-dt6 } [ vpn-instance <VPN> ] [ psp ]",
    ],
    "bfd": ["session <STRING> peer <IPADDR> interface <IFNAME>"],
    "bfd-sess": [
        "commit",
        "min-tx-interval <3-1000>",
        "min-rx-interval <3-1000>",
        "detect-multiplier <3-50>",
    ],
    **_ipsec.VIEW_PATTERNS,
    **_fw.VIEW_PATTERNS,
    **_tmy.VIEW_PATTERNS,
}

_TREES: dict[tuple, Node] = {}

# 生成命令的参数与已有手写参数等价时挂到同一个子节点上（? 与补全才能合并显示）
_PARAM_SAME = {
    "<A.B.C.D>": ("<IPADDR>",),
    "<X:X::X:X>": ("<IPADDR>", "<SID>"),
    "<PREFIX4>": ("<PREFIX>",),
    "<PREFIX6>": ("<PREFIX>",),
    "<1-4294967295>": ("<AS>",),
    "<1-65535>": ("<AREA>",),
    "<STRING>": tuple(REFS),
}


# 生成命令（FRR 命令翻译来的）里 <STRING> 前一个词是这些时，按引用型参数处理
_GEN_REF = {"vpn-instance": "<VPN>", "route-policy": "<ROUTE-POLICY>", "locator": "<LOCATOR>"}


def _merge_param(node: "Node", tok: str) -> str:
    if not tok.startswith("<") or tok in node.children:
        return tok
    for alt in _PARAM_SAME.get(tok, ()):
        if alt in node.children:
            return alt
    return tok


def tree(view: str, gview: str | None = "") -> Node:
    """gview：生成表里的视图名（缺省同 view）；None 表示该视图不挂生成命令"""
    if gview == "":
        gview = view
    key = (view, gview)
    if key not in _TREES:
        root = _build(VIEWS.get(view, []) + COMMON)
        if gview:
            from . import frrmap

            for idx, hw in frrmap.entries_for(gview):
                node = root
                prev = ""
                for tok in hw.split():
                    if tok == "<STRING>" and prev in _GEN_REF:
                        tok = _GEN_REF[prev]  # 生成命令里的对象名也列出设备上已有的对象
                    node = node.children.setdefault(_merge_param(node, tok), Node())
                    prev = tok
                node.terminal = True
                node.gen.append((idx, hw))
        _TREES[key] = root
    return _TREES[key]


# ----------------------------------------------------------------------
# 匹配


@dataclass
class Match:
    ok: bool
    expanded: list[str]
    node: Node | None
    error_pos: int = -1  # 出错的词序号
    ambiguous: bool = False


def _kw_children(node: Node) -> list[str]:
    return [k for k in node.children if not k.startswith("<")]


def _param_children(node: Node) -> list[str]:
    return [k for k in node.children if k.startswith("<")]


GENERIC = ("<STRING>", "<TEXT>", *REFS)


def walk(view: str, tokens: list[str], gview: str | None = "") -> Match:
    """沿命令树匹配，关键字按唯一前缀展开；<TEXT> 吃掉剩余全部。

    同一位置可能有多个候选（例如 ipv6 address 后面既可以是 <PREFIX> 也可以是 <X:X::X:X> <0-128>），
    按优先级逐个试，走不通就回溯换下一个；都走不通时，报错位置取走得最远的那条。
    """
    return _walk(tree(view, gview), tokens, 0, [])


def _candidates(node: Node, tok: str) -> tuple[list[tuple[str, str]], bool]:
    """返回 [(展开后的词, 子节点键)]，以及是否为关键字前缀二义"""
    kws = _kw_children(node)
    low = tok.lower()
    # 关键字不区分大小写（与 VRP 一致；Telemetry 路径里有 cpuInfos 这类大小写混写的词），展开成规范写法
    exact = [k for k in kws if k == tok] or [k for k in kws if k.lower() == low]
    pref = [k for k in kws if k.lower().startswith(low)]
    if len(pref) > 1:
        # 手写（华为）关键字只有一个以它开头时，优先于 FRR 全量生成的关键字（dis ip rou → routing-table）
        native = [k for k in pref if node.children[k].on_native]
        if len(native) == 1:
            pref = native
    params = [p for p in _param_children(node) if p != "<TEXT>" and param_ok(p, tok)]
    typed = [p for p in params if p not in GENERIC]
    generic = [p for p in params if p in GENERIC]
    order = lambda ps: sorted(ps, key=lambda p: not node.children[p].on_native)  # noqa: E731
    cands: list[tuple[str, str]] = []
    if exact:
        cands.append((exact[0], exact[0]))
    if len(pref) == 1 and not typed:
        # 唯一的关键字前缀优先于任意字符串参数（dis ip rou 不被当成名字）
        if not exact:
            cands.append((pref[0], pref[0]))
        cands += [(tok, p) for p in order(generic)]
    elif not exact and not typed and len(pref) > 1:
        # 同时是多个关键字的前缀（dis ip rou → routing-table / route-static ...）：与 VRP 一致报二义，
        # 不把它当成任意字符串参数吞掉
        return [], True
    else:
        # 手写命令的参数优先（同一位置生成命令也有参数时）。关键字完全匹配时不再回退成任意字符串参数
        # （否则后面任何错误都会被"任意字符串"吞掉，变成把整行原样透传）
        cands += [(tok, p) for p in order(typed or ([] if exact else generic))]
        if typed and not exact:
            cands += [(tok, p) for p in order(generic)]
        if len(pref) == 1 and not exact:
            cands.append((pref[0], pref[0]))
    ambiguous = not cands and len(pref) > 1
    return cands, ambiguous


def _walk(node: Node, tokens: list[str], i: int, out: list[str]) -> Match:
    if i >= len(tokens):
        return Match(True, out, node)
    tok = tokens[i]
    if "<TEXT>" in node.children:
        kws = _kw_children(node)
        others = [k for k in kws if k.lower().startswith(tok.lower())] + [
            p for p in _param_children(node) if p != "<TEXT>" and param_ok(p, tok)]
        if not others:
            return Match(True, out + tokens[i:], node.children["<TEXT>"])
    cands, ambiguous = _candidates(node, tok)
    if "<TEXT>" in node.children and cands and not any(w == k and w.lower() == tok.lower() for w, k in cands):
        cands.append(("\x00TEXT", "<TEXT>"))
    if not cands:
        return Match(False, out, node, i, ambiguous=ambiguous)
    fail: Match | None = None
    for word, key in cands:
        if word == "\x00TEXT":
            return Match(True, out + tokens[i:], node.children["<TEXT>"])
        m = _walk(node.children[key], tokens, i + 1, out + [word])
        if m.ok:
            # 按优先级取第一条走得通的（? 帮助、Tab 补全靠这个顺序）；走不通才回溯换候选
            return m
        if fail is None or m.error_pos > fail.error_pos:
            fail = m
    return fail  # type: ignore[return-value]


def _kwh(k: str) -> str:
    if k in KW_HELP:
        return KW_HELP[k]
    from . import frrmap

    return frrmap.kw_help(k)


def _values(values, param: str) -> list[tuple[str, str]]:
    """参数的可选取值 [(值, 说明)]：引用型参数取设备上已有的对象，<PORT> 等给出常用名字"""
    if values is None:
        return []
    try:
        return list(values(param) or [])
    except Exception:  # noqa: BLE001  取值失败不影响帮助本身
        return []


def help_lines(view: str, line: str, gview: str | None = "", values=None) -> list[tuple[str, str]]:
    """line 以 ? 结尾。返回 (词, 说明) 列表。

    values(param) -> [(值, 说明)]：参数的可选取值（由 Shell 按设备当前配置提供），
    列在参数行下面，前面缩进两格，可直接照着输入或 Tab 补全。"""
    body = line[:-1] if line.endswith("?") else line
    tokens = body.split()
    partial = bool(tokens) and not body[-1:].isspace()
    if partial:
        head, frag = tokens[:-1], tokens[-1]
    else:
        head, frag = tokens, ""
    m = walk(view, head, gview)
    if not m.ok or m.node is None:
        return []
    node = m.node
    last = m.expanded[-1] if m.expanded else ""
    out: list[tuple[str, str]] = []

    def kwh(k: str) -> str:
        return SCOPED_HELP.get((last, k)) or node.kwhelp.get(k) or _kwh(k)

    if partial:
        low = frag.lower()
        for k in sorted(_kw_children(node)):
            if k.lower().startswith(low):
                out.append((k, kwh(k)))
        seen = {w for w, _ in out}
        for p in sorted(_param_children(node)):
            for val, desc in _values(values, p):
                if val.lower().startswith(low) and val not in seen:
                    seen.add(val)
                    out.append((val, desc))
        return out
    for k in sorted(_kw_children(node)):
        out.append((k, kwh(k)))
    for p in sorted(_param_children(node)):
        out.append((p, param_help(p)))
        for val, desc in _values(values, p):
            out.append(("  " + val, desc))
    if node.terminal:
        out.append(("<cr>", ""))
    return out


def complete(view: str, line: str, gview: str | None = "", values=None) -> list[str]:
    """Tab：返回可补全的候选整行（关键字，以及参数的可选取值）"""
    tokens = line.split()
    if not tokens:
        return [k + " " for k in sorted(_kw_children(tree(view, gview)))]
    if line.endswith(" "):
        m = walk(view, tokens, gview)
        if not m.ok or m.node is None:
            return []
        words = sorted(_kw_children(m.node))
        for p in sorted(_param_children(m.node)):
            words += [v for v, _ in _values(values, p) if v not in words]
        return [" ".join(m.expanded) + " " + k + " " for k in words]
    m = walk(view, tokens[:-1], gview)
    if not m.ok or m.node is None:
        return []
    frag = tokens[-1].lower()
    cands = sorted(k for k in _kw_children(m.node) if k.lower().startswith(frag))
    for p in sorted(_param_children(m.node)):
        cands += [v for v, _ in _values(values, p) if v.lower().startswith(frag) and v not in cands]
    prefix = " ".join(m.expanded)
    return [(prefix + " " if prefix else "") + k + " " for k in cands]


def expand(view: str, line: str, gview: str | None = "") -> tuple[str, str]:
    """把缩写展开成全称。返回 (展开后的行, 错误信息)；未定义到命令树的命令原样返回"""
    tokens = line.split()
    if not tokens:
        return line, ""
    m = walk(view, tokens, gview)
    if m.ok:
        if m.node is not None and not m.node.terminal and not tokens[-1].endswith("?"):
            # 命令没输完：与 VRP 一致报 Incomplete，不让半截命令进到处理函数
            return line, _caret(line, tokens, len(tokens), "Error: Incomplete command found at '^' position.")
        return " ".join(m.expanded), ""
    if m.ambiguous:
        return line, _caret(line, tokens, m.error_pos, "Error: Ambiguous command found at '^' position.")
    if m.error_pos == 0:
        return line, _caret(line, tokens, 0, "Error: Unrecognized command found at '^' position.")
    # 首词可识别、后面某个词不在命令树里：报错并指出位置（与 VRP 一致），不再放行到处理函数
    if m.error_pos >= len(tokens):
        return line, _caret(line, tokens, len(tokens), "Error: Incomplete command found at '^' position.")
    return line, _caret(line, tokens, m.error_pos, "Error: Wrong parameter found at '^' position.")


def _caret(line: str, tokens: list[str], pos: int, msg: str) -> str:
    if pos >= len(tokens):
        return " " * len(line.rstrip()) + "^\n" + msg
    col = 0
    idx = 0
    for i, t in enumerate(tokens):
        idx = line.find(t, col)
        if i == pos:
            break
        col = idx + len(t)
    return " " * idx + "^\n" + msg


def format_help(items: list[tuple[str, str]]) -> str:
    if not items:
        return "Error: Unrecognized command found at '^' position."
    width = max(len(w) for w, _ in items)
    width = max(width, 16)
    return "\n".join(f"  {w:<{width}}  {h}".rstrip() for w, h in items)
