# 安全能力：IPsec VPN、安全区域/安全策略、NAT、防 IP 欺骗

> 2026-12-12。需要安全 License（`license active <文件>` 后重启生效，见使用手册 2.10）。`NE_PROFILE`、`NE_ENABLE` 不能打开安全模块。
> 全部能力都在 VPP 数据面实现（加解密、会话、地址转换都不经过控制面），用华为命令配置、华为格式显示。
> 以前版本里的 IPsec/防火墙是 Python 引擎里的模拟（`diagnose ipsec` 之类），本轮已整体替换。

## 一、IPsec VPN（IKEv2，站点到站点，基于隧道接口）

### 配置（与华为 AR 写法一致）

```
ike proposal 10
 encryption-algorithm aes-256            # aes-128/aes-192/aes-256/aes-gcm-128/aes-gcm-256
 authentication-algorithm sha2-256       # sha1/sha2-256/sha2-384/sha2-512（IKEv2 的完整性与 PRF 随之）
 dh group14                              # group2/5/14/15/16/19/20/21
 sa duration 86400
ike peer HQ
 undo version 1                          # 只支持 IKEv2
 pre-shared-key cipher Huawei@2026       # 显示、回放、审计里只有密文
 ike-proposal 10
 remote-address 192.0.2.12
 dpd type periodic                       # DPD（VPP liveness）
 dpd idle-time 10
 dpd retry-limit 3
ipsec proposal P1
 transform esp
 esp authentication-algorithm sha2-256
 esp encryption-algorithm aes-256
ipsec profile PF1
 ike-peer HQ
 proposal P1
 sa duration time-based 3600             # 子 SA 生存期，到期自动重协商
interface Tunnel1
 ip address 172.16.0.1 255.255.255.252
 tunnel-protocol ipsec
 source GE0/0/0                          # 或源 IP
 destination 192.0.2.12
 ipsec profile PF1
ip route-static 10.2.0.0 255.255.255.0 Tunnel1   # 也可以在隧道上跑 OSPF/IS-IS/BGP
```

### 显示与维护

`display ike sa [verbose]`、`display ipsec sa [brief]`、`display ike peer [verbose]`、`display ike proposal`、
`display ipsec proposal`、`display ipsec profile`、`display ipsec statistics`、`display interface tunnel`、
`reset ike sa [peer X]`、`reset ipsec sa`、`reset ipsec statistics`。隧道中断/建立产生告警
`ipsec-down-<接口>`（`display alarm active`）与 Syslog `IPSEC/4/TUNNEL_DOWN`。

### 实现

| 环节 | 实现 |
| --- | --- |
| 隧道接口 | VPP ipip 接口（tag = 控制面接口名 tunN，cpbridge 上报 zebra），地址/路由经 FRR 下发 |
| 协商 | VPP ikev2 插件；一条隧道一个 ikev2 profile；流量选择器 0.0.0.0/0（基于路由） |
| 加解密 | VPP ESP（tunnel protect），加密引擎 ipsecmb / native / openssl（AES-NI 硬件加速） |
| 发起 | 常驻 IpsecService：没有 SA 的隧道，地址小的一端立即发起，另一端 15 秒后兜底（避免两端同时发起产生重复 SA）；未建立时按 10、20、40…120 秒退避重发 |
| DPD | VPP liveness（全局参数，取各对等体最小值） |
| NAT 穿越 | 支持（对端在 NAT 后时 UDP 4500 封装） |
| 自愈 | VPP 重启后按运行配置重建；profile 丢失会自动重下 |

### 约束（与华为的差异）

- 只支持 IKEv2 + 预共享密钥；IKEv1、证书认证、国密 SM1/SM4 不支持（VPP ikev2 插件无实现）。
- 一个 IKE 对等体一个 IKE 提议（华为可配多个按序匹配）；不支持 PFS（配置时报错）。
- 只做基于隧道接口的 IPsec；基于 ACL 的 `ipsec policy`（策略模式）未实现。
- DES/3DES/MD5/DH group1 等弱算法拒绝配置。

## 二、安全区域与安全策略（有状态防火墙）

```
firewall zone trust                       # 预定义 local 100 / trust 85 / dmz 50 / untrust 5；自建区域要 set priority
 add interface GE0/0/1
firewall zone untrust
 add interface GE0/0/0
security-policy
 default action deny                      # 缺省（未命中任何规则的跨区流量）
 rule name lan-out
  source-zone trust
  destination-zone untrust
  source-address 10.1.0.0 24              # 或 mask 255.255.255.0 / any
  service http                            # 预定义：icmp http https dns ssh telnet ftp smtp pop3 imap ntp snmp syslog rdp ike bgp netconf ...
  service protocol tcp destination-port 8080 to 8090
  action permit
 rule name web-in
  source-zone untrust
  destination-zone trust
  destination-address 10.1.0.10 32        # NAT Server 的内网地址（与华为一致按转换后地址匹配）
  service http
  action permit
 rule move web-in before lan-out
firewall session aging-time tcp 1200
display firewall zone / display security-policy rule all / display firewall session table [verbose]
display firewall statistics / reset firewall session table
```

实现：VPP acl-plugin 的 `permit+reflect`（放行首包时建会话，回程按会话放行）。跨区流量在**优先级较高一侧**的区域接口上执行：
高→低在该接口入方向，低→高在该接口出方向（此时 NAT Server 已把目的换成内网地址）。区域网段 = 区域内接口的直连网段 +
出接口在该区域的静态路由；最低优先级区域视为任意地址。同区域互访放行。

约束：不做应用识别（application）、用户（user）、时间段（time-range）匹配，配置时报错；只做 IPv4；发往设备自身的流量
（local 区域）不受区域策略控制（由管理 ACL/CPCAR 保护）。

## 三、NAT44

```
nat address-group 1 192.0.2.100 192.0.2.110
acl number 2000
 rule 5 permit source 10.1.0.0 0.0.0.255
interface GE0/0/0
 nat outbound 2000                        # Easy-IP（用接口地址）；加 address-group 1 用地址池
 nat server protocol tcp global current-interface 8080 inside 10.1.0.10 80
display nat session all / display nat server / display nat outbound / display nat address-group / reset nat session all
```

实现：VPP NAT44-ED，WAN 口 output-feature，会话表在数据面（缺省 64000 会话）。`nat outbound` 的 ACL 目前只作说明：
经该口发出的流量都转换。

## 四、防 IP 欺骗

`firewall defend ip-spoofing enable`：所有区域接口开严格 uRPF（VPP urpf 插件），源地址的回程路由不从入接口走的报文丢弃
（`display firewall statistics`、VPP `show errors` 的 `uRPF Drop`）。

## 五、验收

| 脚本 | 内容 | 结果 |
| --- | --- | --- |
| `scripts/ipsec-lab.sh` | 两台安全版网元 + strongSwan：协商、CE 互通、公网只见 ESP、SA 计数、60 秒生存期重协商不断流、reset 重建、对端 VPP 崩溃告警与恢复、密钥不一致告警、strongSwan 互通 | 见测试报告 |
| `scripts/fw-lab.sh` | 出方向放行 + Easy-IP、策略拒绝、缺省拒绝、入方向缺省拒绝、NAT Server + 策略、无策略的 NAT Server 被拒、uRPF 防欺骗、会话/NAT 显示 | 见测试报告 |
| `tests/test_unit.py`（IpsecCliTest / FirewallTest） | 命令 → VPP 下发、运行配置、密钥不落明文、引用保护、回放 | 通过 |
