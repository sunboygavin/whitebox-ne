# 数联 CPE 规格对标矩阵

验收列是 Excel **D 列「数联CPE」**。E/F 列智享 SDWAN 不作为目标。

同一镜像用 `NE_PROFILE=routing`（表 GE基础款，路由版）或 `NE_PROFILE=security`（表 GE安全款，路由能力 + 安全模块）。

平面：FRR 控制面，VPP 数据面，扩展数据面为本仓库可执行引擎（APN/IFIT/国密/ALG/IPS/零信任）。

| 表 | 行 | 模块 | 功能 | D列 数联CPE | 路由版 | 安全版 | 平面 | 实现与验证 | 边界 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GE基础款 | 3 | 重量 | 重量 | 3 kg | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE基础款 | 4 | 内存 | 内存 | 4GB | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE基础款 | 5 | CPU 核心数量 | CPU 核心数量 | 4核 | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE基础款 | 6 | 接口类型 | 接口类型 | 10*GE/FE(光口)+8*GE/FE(电口) | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE基础款 | 7 | 外形尺寸 | 外形尺寸 | 400mm（宽）x220mm(深)x47mm(高) | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE基础款 | 8 | 电源输入 | 电源输入 | AC+DC双电源保护（可外置） | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE基础款 | 9 | 域内协议支持要求 | LAN侧 路由方式 | 路由方式： | 启用 | 启用（继承） | FRR | ip route-static / vtysh show ip route | D 列原文是空表头；落地为静态+OSPF+ISIS+BGP IPv4 |
| GE基础款 | 10 | 域内协议支持要求 | WAN侧 路由/动态协议/可靠性 | 路由方式： / 动态路由协议： / 可靠性： | 启用 | 启用（继承） | FRR | ospf/isis/bgp/bfd 命令与 vtysh | D 列原文为空表头；可靠性用 BFD 与静态优先级，不含 D 列为否的 TI-LFA |
| GE基础款 | 11 | VLAN支持要求 | 802.1Q VLAN | 设备支持802.1Q VLAN功能。 | 启用 | 启用（继承） | VPP | interface GE0/0/0.100 + dot1q termination vid；vpp sub-interface 与 l2 bridge。scripts/vlan-vpp-lab.sh |  |
| GE基础款 | 12 | IPv6支持要求 | IPv4/IPv6 双栈 | 是 | 启用 | 启用（继承） | FRR+VPP | interface ipv6 address 与 vpp set interface ip address |  |
| GE基础款 | 13 | IPv6支持要求 | IPv6 静态路由 | 是 | 启用 | 启用（继承） | FRR+VPP | ipv6 route-static / vtysh show ipv6 route |  |
| GE基础款 | 14 | IPv6支持要求 | ICMPv6 | 是 | 启用 | 启用（继承） | VPP | vpp ping / 接口 IPv6 启用即响应 ND/ICMPv6 |  |
| GE基础款 | 15 | IPv6支持要求 | ISISv6 | 是 | 启用 | 启用（继承） | FRR | isis + topology ipv6-unicast + ipv6 router isis |  |
| GE基础款 | 16 | IPv6支持要求 | OSPFv3 | 否 | 关闭（D列否） | 关闭（D列否） | FRR | 命令存在但默认拒绝；NE_ENABLE=ospfv3 才下发 |  |
| GE基础款 | 17 | IPv6支持要求 | BGP4+ | 否 | 关闭（D列否） | 关闭（D列否） | FRR | ipv4 BGP 可用；ipv6 address-family 默认拒绝 |  |
| GE基础款 | 18 | SRv6支持要求 | SRv6 BE 与 ISISv6 扩展 | 是 | 启用 | 启用（继承） | FRR+VPP | segment-routing ipv6 + vpp sr localsid |  |
| GE基础款 | 19 | SRv6支持要求 | ISISv6 SID 分发 | 是 | 启用 | 启用（继承） | FRR+VPP | locator 前缀与 ISIS IPv6 拓扑；SID 安装在 VPP |  |
| GE基础款 | 20 | SRv6支持要求 | SRv6 BE TI-LFA | 否 | 关闭（D列否） | 关闭（D列否） | FRR | 命令默认拒绝 |  |
| GE基础款 | 21 | SRv6支持要求 | VPN FRR over SRv6 BE | 否 | 关闭（D列否） | 关闭（D列否） | FRR | 命令默认拒绝 |  |
| GE基础款 | 22 | SRv6规格要求 | End.DT4/DT6 SID 个数 | 128个 | 按 D 列容量 | 按 D 列容量 | VPP | 分配器上限 128，live 安装 DT4/DT6 |  |
| GE基础款 | 23 | VPN支持要求 | 本地 VRF 与 EVPN L3VPN over SRv6 | 是 | 启用 | 启用（继承） | FRR+VPP | ipv4 vpn + sid=；evpn vni Type-2（l2vpn.py）；sr policy 见 srv6-policy-check.sh；l3vpn apply 把 VPP localsid 对齐到 locator |  |
| GE基础款 | 24 | QoS支持要求 | 带宽与 CIR/PIR | 是 | 启用 | 启用（继承） | VPP | qos car cir/pir 与 interface bandwidth；vpp policer |  |
| GE基础款 | 25 | OAM支持要求 | SNMP、Syslog、Netconf | 是 | 启用 | 启用（继承） | 管理 | snmpd + 日志文件 + TCP/830 NETCONF get-config |  |
| GE基础款 | 26 | OAM支持要求 | Telemetry | 是 | 启用 | 启用（继承） | 管理 | 50ms 采样写 telemetry.jsonl 与 :9095/metrics |  |
| GE基础款 | 27 | OAM支持要求 | Telemetry 最小采样周期 | 50ms | 按 D 列容量 | 按 D 列容量 | 管理 | 小于 50ms 的配置被拒绝 |  |
| GE基础款 | 28 | OAM支持要求 | BFD 100ms / 500ms 内检出并联动接口 | 是 | 启用 | 启用（继承） | FRR+VPP | bfd peer transmit 100；detect-multiplier 3 → 300ms |  |
| GE基础款 | 29 | 数网协同 | 五元组封装 APN 到 IPv6 DOH | 是 | 启用 | 启用（继承） | 扩展数据面 | diagnose apn inject 产出 DOH，内含 APN ID |  |
| GE基础款 | 30 | 数网协同 | APN 实例数量 | 1K及以上 | 按 D 列容量 | 按 D 列容量 | 扩展数据面 | 分配器上限 1024 |  |
| GE基础款 | 31 | IFIT检测 | RFC8321 染色、随流与丢包 | 是 | 启用 | 启用（继承） | 扩展数据面 | diagnose ifit inject 交替染色并计算丢包 |  |
| GE基础款 | 32 | IFIT检测 | Telemetry 上报流与测量结果 | 是 | 启用 | 启用（继承） | 管理 | telemetry 记录含 ifit loss |  |
| GE基础款 | 33 | IFIT检测 | 周期 10/30/60/300s | 是 | 按 D 列容量 | 按 D 列容量 | 扩展数据面 | 其他周期拒绝 |  |
| GE基础款 | 34 | IFIT检测 | L3VPN over SRv6 端到端与逐跳 | 是 | 启用 | 启用（继承） | 扩展数据面 | 实例同时标记 e2e 与 hop |  |
| GE基础款 | 35 | IFIT检测 | VPN+接口+五元组 | 是 | 启用 | 启用（继承） | 扩展数据面 | 实例键 vpn/interface/五元组 |  |
| GE基础款 | 36 | IFIT检测规格 | 头节点实例数 | 128个 | 按 D 列容量 | 按 D 列容量 | 扩展数据面 | 第 129 个被拒绝 |  |
| GE基础款 | 37 | 可信接入能力 | 同时部署 SRv6 和 APN | 是 | 启用 | 启用（继承） | FRR+VPP+扩展 | 同一配置里 locator 与 apn 同时存在 |  |
| GE基础款 | 38 | 转发性能 | 1Gbps | 1Gbps | 规格声明 | 规格声明 | 规格声明 | display device；虚拟机不把该数字当成实测线速 | 无 CPE ASIC，性能为规格声明 |
| GE安全款 | 3 | 重量 | 重量 | 3 kg | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE安全款 | 4 | 内存 | 内存 | 4GB | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE安全款 | 5 | CPU 核心数量 | CPU 核心数量 | 4核 | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE安全款 | 6 | 接口类型 | 接口类型 | 10*GE/FE(光口)+8*GE/FE(电口) | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE安全款 | 7 | 外形尺寸 | 外形尺寸 | 400mm（宽）x220mm(深)x47mm(高) | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE安全款 | 8 | 电源输入 | 电源输入 | AC+DC双电源保护（可外置） | 规格声明 | 规格声明 | 规格声明 | display device；虚拟化网元不仿真重量/电源 | 规格声明，见 profile.HARDWARE |
| GE安全款 | 9 | 域内协议支持要求 | LAN侧 路由方式 | 路由方式： | 启用 | 启用（继承） | FRR | 与路由版相同命令，NE_PROFILE=security 继承 |  |
| GE安全款 | 10 | 域内协议支持要求 | WAN侧 | 路由方式： / 动态路由协议： / 可靠性： | 启用 | 启用（继承） | FRR | 继承路由版 |  |
| GE安全款 | 11 | VLAN支持要求 | 802.1Q | 是 | 启用 | 启用（继承） | VPP | 继承路由版 |  |
| GE安全款 | 12 | IPv6支持要求 | 双栈 | 是 | 启用 | 启用（继承） | FRR+VPP | 继承路由版 |  |
| GE安全款 | 13 | IPv6支持要求 | IPv6 静态路由 | 是 | 启用 | 启用（继承） | FRR+VPP | 继承路由版 |  |
| GE安全款 | 14 | IPv6支持要求 | ICMPv6 | 是 | 启用 | 启用（继承） | VPP | 继承路由版 |  |
| GE安全款 | 15 | IPv6支持要求 | ISISv6 | 是 | 启用 | 启用（继承） | FRR | 继承路由版 |  |
| GE安全款 | 16 | IPv6支持要求 | OSPFv3 | 否 | 关闭（D列否） | 关闭（D列否） | FRR | 默认关闭 |  |
| GE安全款 | 17 | IPv6支持要求 | BGP4+ | 否 | 关闭（D列否） | 关闭（D列否） | FRR | 默认关闭 |  |
| GE安全款 | 18 | SRv6支持要求 | SRv6 BE + ISISv6 扩展 | 是 | 启用 | 启用（继承） | FRR+VPP | 继承路由版 |  |
| GE安全款 | 19 | SRv6支持要求 | ISISv6 SID 分发 | 是 | 启用 | 启用（继承） | FRR+VPP | 继承路由版 |  |
| GE安全款 | 20 | SRv6支持要求 | TI-LFA | 否 | 关闭（D列否） | 关闭（D列否） | FRR | 默认关闭 |  |
| GE安全款 | 21 | SRv6支持要求 | VPN FRR over SRv6 | 否 | 关闭（D列否） | 关闭（D列否） | FRR | 默认关闭 |  |
| GE安全款 | 22 | SRv6规格要求 | End.DT4/DT6 个数 | 128个 | 按 D 列容量 | 按 D 列容量 | VPP | 上限 128 |  |
| GE安全款 | 23 | VPN支持要求 | 本地 VRF | 是 | 启用 | 启用（继承） | FRR+VPP | ip vpn-instance；安全版同时继承路由版 EVPN/SRv6 VPN |  |
| GE安全款 | 24 | QoS支持要求 | 接口带宽限速 | 是 | 启用 | 启用（继承） | VPP | qos car；同时保留 CIR/PIR |  |
| GE安全款 | 25 | OAM支持要求 | SNMP、Syslog、Netconf | 是 | 启用 | 启用（继承） | 管理 | 与路由版相同 |  |
| GE安全款 | 26 | OAM支持要求 | Telemetry | 是 | 启用 | 启用（继承） | 管理 | 与路由版相同 |  |
| GE安全款 | 27 | OAM支持要求 | Telemetry 最小采样周期 | 50ms | 按 D 列容量 | 按 D 列容量 | 管理 | 拒绝 <50ms |  |
| GE安全款 | 28 | OAM支持要求 | BFD | 是 | 启用 | 启用（继承） | FRR+VPP | 100ms/检测 300ms |  |
| GE安全款 | 29 | 数网协同 | APN DOH | 是 | 启用 | 启用（继承） | 扩展数据面 | 继承 |  |
| GE安全款 | 30 | 数网协同 | APN 实例 | 1K及以上 | 按 D 列容量 | 按 D 列容量 | 扩展数据面 | 1024 |  |
| GE安全款 | 31 | IFIT检测 | RFC8321 | 是 | 启用 | 启用（继承） | 扩展数据面 | 继承 |  |
| GE安全款 | 32 | IFIT检测 | Telemetry 上报 | 是 | 启用 | 启用（继承） | 管理 | 继承 |  |
| GE安全款 | 33 | IFIT检测 | 周期 10/30/60/300 | 是 | 按 D 列容量 | 按 D 列容量 | 扩展数据面 | 继承 |  |
| GE安全款 | 34 | IFIT检测 | L3VPN over SRv6 端到端和逐跳 | 是 | 启用 | 启用（继承） | 扩展数据面 | 继承 |  |
| GE安全款 | 35 | IFIT检测 | VPN+接口+五元组 | 是 | 启用 | 启用（继承） | 扩展数据面 | 继承 |  |
| GE安全款 | 36 | IFIT检测规格 | 头节点实例 | 128个 | 按 D 列容量 | 按 D 列容量 | 扩展数据面 | 128 |  |
| GE安全款 | 37 | 零信任接入控制 | 零信任接入代理 | 是 | 关闭 | 启用 | 安全模块 | ztna policy + TCP :18443 代理判定 |  |
| GE安全款 | 38 | IPsec加密 | IPsec6 传输模式和隧道模式 | 是 | 关闭 | 启用 | VPP+扩展 | encapsulation-mode tunnel/transport；VPP SA + ESP 往返 |  |
| GE安全款 | 39 | IPsec加密 | DES/3DES/AES-CBC-128/192/256 与 AES-GCM-128/192/256 | 是 | 关闭 | 启用 | VPP+cryptography | 单测覆盖全部算法往返；VPP 下发 aes-gcm/aes-cbc/3des/des |  |
| GE安全款 | 40 | IPsec加密 | 国密 SM2/SM3/SM4 | 是 | 关闭 | 启用 | 扩展加密引擎 | SM3/SM4 标准向量与 SM2 签名往返；VPP 无 SM4，不伪装成 VPP 原生 |  |
| GE安全款 | 41 | NAT功能 | NAT66 与 NAT64 | 是 | 关闭 | 启用 | VPP | nat66 static / nat64 prefix；vpp show nat66/nat64 |  |
| GE安全款 | 42 | NAT功能 | ALG（DNS/FTP/H.323/MSN/NetBIOS/PPTP/RSH/RTSP/SIP/SQL*Net） | 是 | 关闭 | 启用 | 扩展数据面 | diagnose alg 识别上述协议；FTP PORT 改写 |  |
| GE安全款 | 43 | 基础内容安全功能 | ACL：源/目的 IP、MAC、服务、应用、安全域、时间；一条规则可同时含 IPv4 与 IPv6 | 是 | 启用 | 启用（继承） | VPP+引擎 | acl 3000 rule … 与 vpp acl-plugin；安全域规则在安全版 | 基础 ACL 两版都有；带安全域/应用的规则需要 NE_PROFILE=security |
| GE安全款 | 44 | 高级应用安全 | 应用≥4000、IPS≥15000、CVE≥1.2万、100 层压缩、URL 云库≥5亿 | 是 | 关闭 | 引擎启用 / 特征库为集成点 | 扩展数据面 | 内置规则可命中并阻断；目标库容为集成点，不把示例规则数量说成 15000 | 商用特征库与 5 亿 URL 云端不随镜像分发。引擎、命令、计数器、阻断动作可用，feed 路径 NE_IPS_RULES |
| GE安全款 | 45 | 可信接入能力 | SRv6+APN+IPsec6 叠加转发 ≥1Gbps（包长<1460） | 是 | 规格声明 | 规格声明 | 规格声明 | display device 打印 1Gbps 规格声明，不伪称已测得线速 |  |
| GE安全款 | 46 | APNID规格 | APNID ≥1K | 是 | 按 D 列容量 | 按 D 列容量 | 扩展数据面 | 上限 1024 |  |
| GE安全款 | 47 | IPSEC隧道数 | 策略≥512 且并发隧道≥512 | 是 | 按 D 列容量 | 按 D 列容量 | VPP+引擎 | 分配器接受 512、拒绝 513；live 在 VPP 安装实际 SA |  |

共 81 行（GE基础款 36，GE安全款 45）。
