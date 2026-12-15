"""Excel 两个工作表逐行，验收列是 D「数联CPE」，不是 E/F 智享 SDWAN。"""

from __future__ import annotations

ROWS: list[dict] = []


def _add(sheet, row, category, module, item, cpe, kind, module_id, plane, evidence, note=""):
    ROWS.append(
        {
            "sheet": sheet,
            "row": row,
            "category": category,
            "module": module,
            "item": item,
            "cpe": cpe,
            "kind": kind,
            "module_id": module_id,
            "plane": plane,
            "evidence": evidence,
            "note": note,
        }
    )


def _hw(sheet, row, item, cpe):
    _add(sheet, row, "硬件规格", item, item, cpe, "declared", "hardware", "规格声明",
         "虚拟化网元没有重量、尺寸、电源，不在设备上显示", "规格声明，见 profile.HARDWARE")


# ----- GE基础款 -----
S = "GE基础款"
_hw(S, 3, "重量", "3 kg")
_hw(S, 4, "内存", "4GB")
_hw(S, 5, "CPU 核心数量", "4核")
_hw(S, 6, "接口类型", "10*GE/FE(光口)+8*GE/FE(电口)")
_hw(S, 7, "外形尺寸", "400mm（宽）x220mm(深)x47mm(高)")
_hw(S, 8, "电源输入", "AC+DC双电源保护（可外置）")
_add(S, 9, "基础软件规格", "域内协议支持要求", "LAN侧 路由方式", "路由方式：", "feature_on", "static",
     "FRR", "ip route-static / vtysh show ip route", "D 列原文是空表头；落地为静态+OSPF+ISIS+BGP IPv4")
_add(S, 10, "基础软件规格", "域内协议支持要求", "WAN侧 路由/动态协议/可靠性", "路由方式： / 动态路由协议： / 可靠性：",
     "feature_on", "ospf", "FRR", "ospf/isis/bgp/bfd 命令与 vtysh", "D 列原文为空表头；可靠性用 BFD 与静态优先级，不含 D 列为否的 TI-LFA")
_add(S, 11, "基础软件规格", "VLAN支持要求", "802.1Q VLAN", "设备支持802.1Q VLAN功能。", "feature_on", "vlan",
     "VPP", "interface GE0/0/0.100 + dot1q termination vid；vpp sub-interface 与 l2 bridge。scripts/vlan-vpp-lab.sh")
_add(S, 12, "基础软件规格", "IPv6支持要求", "IPv4/IPv6 双栈", "是", "feature_on", "ipv6", "FRR+VPP", "interface ipv6 address 与 vpp set interface ip address")
_add(S, 13, "基础软件规格", "IPv6支持要求", "IPv6 静态路由", "是", "feature_on", "ipv6_static", "FRR+VPP", "ipv6 route-static / vtysh show ipv6 route")
_add(S, 14, "基础软件规格", "IPv6支持要求", "ICMPv6", "是", "feature_on", "icmpv6", "VPP", "vpp ping / 接口 IPv6 启用即响应 ND/ICMPv6")
_add(S, 15, "基础软件规格", "IPv6支持要求", "ISISv6", "是", "feature_on", "isisv6", "FRR", "isis + topology ipv6-unicast + ipv6 router isis")
_add(S, 16, "基础软件规格", "IPv6支持要求", "OSPFv3", "否", "feature_off", "ospfv3", "FRR", "命令存在但默认拒绝；NE_ENABLE=ospfv3 才下发")
_add(S, 17, "基础软件规格", "IPv6支持要求", "BGP4+", "否", "feature_off", "bgp4plus", "FRR", "ipv4 BGP 可用；ipv6 address-family 默认拒绝")
_add(S, 18, "基础软件规格", "SRv6支持要求", "SRv6 BE 与 ISISv6 扩展", "是", "feature_on", "srv6", "FRR+VPP", "segment-routing ipv6 + vpp sr localsid")
_add(S, 19, "基础软件规格", "SRv6支持要求", "ISISv6 SID 分发", "是", "feature_on", "sid_isis", "FRR+VPP", "locator 前缀与 ISIS IPv6 拓扑；SID 安装在 VPP")
_add(S, 20, "基础软件规格", "SRv6支持要求", "SRv6 BE TI-LFA", "否", "feature_off", "tilfa", "FRR", "命令默认拒绝")
_add(S, 21, "基础软件规格", "SRv6支持要求", "VPN FRR over SRv6 BE", "否", "feature_off", "vpn_frr", "FRR", "命令默认拒绝")
_add(S, 22, "基础软件规格", "SRv6规格要求", "End.DT4/DT6 SID 个数", "128个", "capacity", "srv6", "VPP", "分配器上限 128，live 安装 DT4/DT6")
_add(S, 23, "基础软件规格", "VPN支持要求", "本地 VRF 与 EVPN L3VPN over SRv6", "是", "feature_on", "vrf", "FRR+VPP", "ipv4 vpn + sid=；evpn vni Type-2（l2vpn.py）；SRv6-TE policy 见 srv6-evpn-lab.sh")
_add(S, 24, "基础软件规格", "QoS支持要求", "带宽与 CIR/PIR", "是", "feature_on", "qos", "VPP", "qos car cir/pir 与 interface bandwidth；vpp policer")
_add(S, 25, "基础软件规格", "OAM支持要求", "SNMP、Syslog、Netconf", "是", "feature_on", "snmp", "管理", "snmpd + 日志文件 + TCP/830 NETCONF get-config")
_add(S, 26, "基础软件规格", "OAM支持要求", "Telemetry", "是", "feature_on", "telemetry", "管理", "50ms 采样写 telemetry.jsonl 与 :9095/metrics")
_add(S, 27, "基础软件规格", "OAM支持要求", "Telemetry 最小采样周期", "50ms", "capacity", "telemetry", "管理", "小于 50ms 的配置被拒绝")
_add(S, 28, "基础软件规格", "OAM支持要求", "BFD 100ms / 500ms 内检出并联动接口", "是", "feature_on", "bfd", "FRR+VPP", "bfd peer transmit 100；detect-multiplier 3 → 300ms")
_add(S, 29, "基础软件规格", "数网协同", "五元组封装 APN 到 IPv6 DOH", "是", "feature_on", "apn", "扩展数据面", "diagnose apn inject 产出 DOH，内含 APN ID")
_add(S, 30, "基础软件规格", "数网协同", "APN 实例数量", "1K及以上", "capacity", "apn", "扩展数据面", "分配器上限 1024")
_add(S, 31, "基础软件规格", "IFIT检测", "RFC8321 染色、随流与丢包", "是", "feature_on", "ifit", "扩展数据面", "diagnose ifit inject 交替染色并计算丢包")
_add(S, 32, "基础软件规格", "IFIT检测", "Telemetry 上报流与测量结果", "是", "feature_on", "ifit", "管理", "telemetry 记录含 ifit loss")
_add(S, 33, "基础软件规格", "IFIT检测", "周期 10/30/60/300s", "是", "capacity", "ifit", "扩展数据面", "其他周期拒绝")
_add(S, 34, "基础软件规格", "IFIT检测", "L3VPN over SRv6 端到端与逐跳", "是", "feature_on", "ifit", "扩展数据面", "实例同时标记 e2e 与 hop")
_add(S, 35, "基础软件规格", "IFIT检测", "VPN+接口+五元组", "是", "feature_on", "ifit", "扩展数据面", "实例键 vpn/interface/五元组")
_add(S, 36, "基础软件规格", "IFIT检测规格", "头节点实例数", "128个", "capacity", "ifit", "扩展数据面", "第 129 个被拒绝")
_add(S, 37, "性能规格", "可信接入能力", "同时部署 SRv6 和 APN", "是", "feature_on", "srv6", "FRR+VPP+扩展", "同一配置里 locator 与 apn 同时存在")
_add(S, 38, "性能规格", "转发性能", "1Gbps", "1Gbps", "declared", "perf", "规格声明",
     "实测见测试报告（perf_pg.py），不在设备上打印规格数字", "无 CPE ASIC，性能为规格声明")

# ----- GE安全款 -----
Z = "GE安全款"
_hw(Z, 3, "重量", "3 kg")
_hw(Z, 4, "内存", "4GB")
_hw(Z, 5, "CPU 核心数量", "4核")
_hw(Z, 6, "接口类型", "10*GE/FE(光口)+8*GE/FE(电口)")
_hw(Z, 7, "外形尺寸", "400mm（宽）x220mm(深)x47mm(高)")
_hw(Z, 8, "电源输入", "AC+DC双电源保护（可外置）")
_add(Z, 9, "基础软件规格", "域内协议支持要求", "LAN侧 路由方式", "路由方式：", "feature_on", "static", "FRR", "与路由版相同命令，NE_PROFILE=security 继承")
_add(Z, 10, "基础软件规格", "域内协议支持要求", "WAN侧", "路由方式： / 动态路由协议： / 可靠性：", "feature_on", "ospf", "FRR", "继承路由版")
_add(Z, 11, "基础软件规格", "VLAN支持要求", "802.1Q", "是", "feature_on", "vlan", "VPP", "继承路由版")
_add(Z, 12, "基础软件规格", "IPv6支持要求", "双栈", "是", "feature_on", "ipv6", "FRR+VPP", "继承路由版")
_add(Z, 13, "基础软件规格", "IPv6支持要求", "IPv6 静态路由", "是", "feature_on", "ipv6_static", "FRR+VPP", "继承路由版")
_add(Z, 14, "基础软件规格", "IPv6支持要求", "ICMPv6", "是", "feature_on", "icmpv6", "VPP", "继承路由版")
_add(Z, 15, "基础软件规格", "IPv6支持要求", "ISISv6", "是", "feature_on", "isisv6", "FRR", "继承路由版")
_add(Z, 16, "基础软件规格", "IPv6支持要求", "OSPFv3", "否", "feature_off", "ospfv3", "FRR", "默认关闭")
_add(Z, 17, "基础软件规格", "IPv6支持要求", "BGP4+", "否", "feature_off", "bgp4plus", "FRR", "默认关闭")
_add(Z, 18, "基础软件规格", "SRv6支持要求", "SRv6 BE + ISISv6 扩展", "是", "feature_on", "srv6", "FRR+VPP", "继承路由版")
_add(Z, 19, "基础软件规格", "SRv6支持要求", "ISISv6 SID 分发", "是", "feature_on", "sid_isis", "FRR+VPP", "继承路由版")
_add(Z, 20, "基础软件规格", "SRv6支持要求", "TI-LFA", "否", "feature_off", "tilfa", "FRR", "默认关闭")
_add(Z, 21, "基础软件规格", "SRv6支持要求", "VPN FRR over SRv6", "否", "feature_off", "vpn_frr", "FRR", "默认关闭")
_add(Z, 22, "基础软件规格", "SRv6规格要求", "End.DT4/DT6 个数", "128个", "capacity", "srv6", "VPP", "上限 128")
_add(Z, 23, "基础软件规格", "VPN支持要求", "本地 VRF", "是", "feature_on", "vrf", "FRR+VPP",
     "ip vpn-instance；安全版同时继承路由版 EVPN/SRv6 VPN")
_add(Z, 24, "基础软件规格", "QoS支持要求", "接口带宽限速", "是", "feature_on", "qos", "VPP", "qos car；同时保留 CIR/PIR")
_add(Z, 25, "基础软件规格", "OAM支持要求", "SNMP、Syslog、Netconf", "是", "feature_on", "snmp", "管理", "与路由版相同")
_add(Z, 26, "基础软件规格", "OAM支持要求", "Telemetry", "是", "feature_on", "telemetry", "管理", "与路由版相同")
_add(Z, 27, "基础软件规格", "OAM支持要求", "Telemetry 最小采样周期", "50ms", "capacity", "telemetry", "管理", "拒绝 <50ms")
_add(Z, 28, "基础软件规格", "OAM支持要求", "BFD", "是", "feature_on", "bfd", "FRR+VPP", "100ms/检测 300ms")
_add(Z, 29, "基础软件规格", "数网协同", "APN DOH", "是", "feature_on", "apn", "扩展数据面", "继承")
_add(Z, 30, "基础软件规格", "数网协同", "APN 实例", "1K及以上", "capacity", "apn", "扩展数据面", "1024")
_add(Z, 31, "基础软件规格", "IFIT检测", "RFC8321", "是", "feature_on", "ifit", "扩展数据面", "继承")
_add(Z, 32, "基础软件规格", "IFIT检测", "Telemetry 上报", "是", "feature_on", "ifit", "管理", "继承")
_add(Z, 33, "基础软件规格", "IFIT检测", "周期 10/30/60/300", "是", "capacity", "ifit", "扩展数据面", "继承")
_add(Z, 34, "基础软件规格", "IFIT检测", "L3VPN over SRv6 端到端和逐跳", "是", "feature_on", "ifit", "扩展数据面", "继承")
_add(Z, 35, "基础软件规格", "IFIT检测", "VPN+接口+五元组", "是", "feature_on", "ifit", "扩展数据面", "继承")
_add(Z, 36, "基础软件规格", "IFIT检测规格", "头节点实例", "128个", "capacity", "ifit", "扩展数据面", "128")
_add(Z, 37, "安全", "零信任接入控制", "零信任接入代理", "是", "security_on", "ztna", "安全模块",
     "ztna policy + TCP :18443 代理判定")
_add(Z, 38, "安全", "IPsec加密", "IPsec6 传输模式和隧道模式", "是", "security_on", "ipsec", "VPP+扩展",
     "encapsulation-mode tunnel|transport；VPP SA + ESP 往返")
_add(Z, 39, "安全", "IPsec加密", "DES/3DES/AES-CBC-128/192/256 与 AES-GCM-128/192/256", "是",
     "security_on", "ipsec", "VPP+cryptography", "单测覆盖全部算法往返；VPP 下发 aes-gcm/aes-cbc/3des/des")
_add(Z, 40, "安全", "IPsec加密", "国密 SM2/SM3/SM4", "是", "security_on", "gm", "扩展加密引擎",
     "SM3/SM4 标准向量与 SM2 签名往返；VPP 无 SM4，不伪装成 VPP 原生")
_add(Z, 41, "安全", "NAT功能", "NAT66 与 NAT64", "是", "security_on", "nat66", "VPP",
     "nat66 static / nat64 prefix；vpp show nat66|nat64")
_add(Z, 42, "安全", "NAT功能", "ALG（DNS/FTP/H.323/MSN/NetBIOS/PPTP/RSH/RTSP/SIP/SQL*Net）", "是",
     "security_on", "alg", "扩展数据面", "diagnose alg 识别上述协议；FTP PORT 改写")
_add(Z, 43, "安全", "基础内容安全功能", "ACL：源/目的 IP、MAC、服务、应用、安全域、时间；一条规则可同时含 IPv4 与 IPv6",
     "是", "feature_on", "acl", "VPP+引擎", "acl 3000 rule … 与 vpp acl-plugin；安全域规则在安全版",
     "基础 ACL 两版都有；带安全域/应用的规则需要 NE_PROFILE=security")
_add(Z, 44, "安全", "高级应用安全", "应用≥4000、IPS≥15000、CVE≥1.2万、100 层压缩、URL 云库≥5亿", "是",
     "boundary", "ips", "扩展数据面",
     "内置规则可命中并阻断；目标库容为集成点，不把示例规则数量说成 15000",
     "商用特征库与 5 亿 URL 云端不随镜像分发。引擎、命令、计数器、阻断动作可用，feed 路径 NE_IPS_RULES")
_add(Z, 45, "性能规格", "可信接入能力", "SRv6+APN+IPsec6 叠加转发 ≥1Gbps（包长<1460）", "是", "declared", "perf",
     "规格声明", "实测见测试报告（perf_pg.py），不伪称已测得线速")
_add(Z, 46, "性能规格", "APNID规格", "APNID ≥1K", "是", "capacity", "apn", "扩展数据面", "上限 1024")
_add(Z, 47, "性能规格", "IPSEC隧道数", "策略≥512 且并发隧道≥512", "是", "capacity", "ipsec", "VPP+引擎",
     "分配器接受 512、拒绝 513；live 在 VPP 安装实际 SA")


# ---------------------------------------------------------------- 2026-12-15 复核后的结论
# 以前只在管理面 Python 里模拟（报文不经过转发面）的条目改为“不提供”；Telemetry、QoS、NETCONF、NAT64/66 已做实。
_NS = "本版本不提供：以前只在管理面模拟（报文不经过转发面），已删除；要提供需在转发面（VPP）实现"
_NOT_SUPPORTED = {(S, 29): "apn", (S, 30): "apn", (S, 31): "ifit", (S, 32): "ifit", (S, 33): "ifit", (S, 34): "ifit",
                  (S, 35): "ifit", (S, 36): "ifit", (S, 37): "apn",
                  (Z, 29): "apn", (Z, 30): "apn", (Z, 31): "ifit", (Z, 32): "ifit", (Z, 33): "ifit", (Z, 34): "ifit",
                  (Z, 35): "ifit", (Z, 36): "ifit", (Z, 37): "ztna", (Z, 40): "gm", (Z, 42): "alg", (Z, 44): "ips",
                  (Z, 46): "apn"}
_EVIDENCE = {
    "telemetry": ("管理+转发面", "华为静态订阅（sensor-group / destination-group / subscription），gRPC dial-out 上报现采的"
                  "接口计数、CPU、内存、BGP 邻居；另有 :9095/metrics。实测见 scripts/telemetry-lab.sh"),
    "qos": ("VPP", "qos car inbound|outbound cir/pir/cbs/pbs → VPP policer 绑定接口（单速双色 / 双速三色），"
                   "display qos car 显示转发面计数"),
    "snmp": ("管理", "Net-SNMP（IF-MIB 取转发面计数）、Syslog、NETCONF（RFC 6241/6242，ietf-interfaces/ip/routing/"
                     "system + whitebox-cli，事件通知 RFC 5277/6470）"),
    "nat66": ("VPP", "nat64 prefix / address-group + 接口 nat64 enable|outbound；nat66 static + 接口 inside|outside；"
                     "VPP nat64 / nat66 插件转发"),
    "acl": ("VPP", "acl [ipv6] number 2000-3999（源/目的 IP、协议、端口）+ traffic-filter，VPP acl-plugin；"
                   "按安全域的控制用 security-policy（安全版）。MAC、应用、时间段匹配不提供"),
    "vrf": ("FRR+VPP", "ip vpn-instance（IPv4/IPv6 地址族）+ L3EVPN over SRv6 BE/TE，End.DT4/End.DT6"),
}
for _r in ROWS:
    _key = (_r["sheet"], _r["row"])
    if _key in _NOT_SUPPORTED:
        _r.update(kind="not_supported", module_id=_NOT_SUPPORTED[_key], plane="—", evidence=_NS, note="")
    elif _r["module_id"] in _EVIDENCE and _r["kind"] in ("feature_on", "security_on", "capacity"):
        if _r["module_id"] == "telemetry" and _r["kind"] == "capacity":
            _r["evidence"] = "订阅 sample-interval 小于 50ms 被拒绝"
            continue
        _r["plane"], _r["evidence"] = _EVIDENCE[_r["module_id"]]
        if _r["module_id"] == "acl":
            _r["note"] = "MAC、应用、时间段匹配不提供"


def render_markdown() -> str:
    lines = [
        "# 数联 CPE 规格对标矩阵",
        "",
        "验收列是 Excel **D 列「数联CPE」**。E/F 列智享 SDWAN 不作为目标。",
        "",
        "同一镜像用 `NE_PROFILE=routing`（表 GE基础款，路由版）或 `NE_PROFILE=security`（表 GE安全款，路由能力 + 安全模块）。",
        "",
        "平面：FRR 控制面，VPP 数据面，扩展数据面为本仓库可执行引擎（APN/IFIT/国密/ALG/IPS/零信任）。",
        "",
        "| 表 | 行 | 模块 | 功能 | D列 数联CPE | 路由版 | 安全版 | 平面 | 实现与验证 | 边界 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in ROWS:
        routing, security = _flags(r)
        note = r["note"].replace("|", "/")
        ev = r["evidence"].replace("|", "/")
        item = r["item"].replace("|", "/")
        cpe = r["cpe"].replace("|", "/")
        lines.append(
            f"| {r['sheet']} | {r['row']} | {r['module']} | {item} | {cpe} | {routing} | {security} | {r['plane']} | {ev} | {note} |"
        )
    lines.append("")
    lines.append(f"共 {len(ROWS)} 行（GE基础款 {sum(1 for r in ROWS if r['sheet']=='GE基础款')}，"
                 f"GE安全款 {sum(1 for r in ROWS if r['sheet']=='GE安全款')}）。")
    lines.append("")
    return "\n".join(lines)


def _flags(r: dict) -> tuple[str, str]:
    kind = r["kind"]
    if kind == "declared":
        return "规格声明", "规格声明"
    if kind == "feature_off":
        return "关闭（D列否）", "关闭（D列否）"
    if kind == "security_on":
        return "关闭", "启用"
    if kind == "boundary":
        return "关闭", "引擎启用 / 特征库为集成点"
    if kind == "capacity":
        return "按 D 列容量", "按 D 列容量"
    # feature_on
    return "启用", "启用（继承）"


if __name__ == "__main__":
    print(render_markdown())
