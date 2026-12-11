# CLI 审计 pe1 2026-12-11 13:10:46

{'OK': 107, 'RAW': 0, 'EMPTY': 0, 'ERR': 2}

| 分类 | 命令 | 耗时 | 首行 |
| --- | --- | --- | --- |
| OK | `display version` | 0.3s | WhiteBox Versatile Routing Platform Software |
| OK | `display device` | 0.0s | Device name : PE1 |
| OK | `display clock` | 0.0s | 2026-12-11 13:09:58+00:00 |
| OK | `display cpu-usage` | 0.2s | CPU Usage Stat. Cycle: 60 (Second) |
| OK | `display memory-usage` | 0.1s | System Total Memory Is: 8413458432 bytes |
| OK | `display current-configuration` | 0.0s | sysname PE1 |
| OK | `display current-configuration interface` | 0.0s | interface GE0/0/0 |
| OK | `display current-configuration configuration bgp` | 0.0s | bgp 100 |
| OK | `display current-configuration | include isis` | 0.0s | isis 1 |
| OK | `display saved-configuration` | 0.0s | sysname PE1 |
| OK | `display startup` | 0.0s | MainBoard: |
| OK | `display users` | 0.0s | User-intf Delay Type Network Address AuthenStatus AuthorcmdFlag Userna |
| OK | `display history-command` | 0.0s | display cpu-usage |
| OK | `display interface` | 0.1s | GE0/0/0 current state : UP (ifindex: 1) |
| OK | `display interface brief` | 0.1s | PHY: Physical |
| OK | `display interface GE0/0/0` | 0.0s | GE0/0/0 current state : UP (ifindex: 1) |
| OK | `display interface LoopBack0` | 0.0s | LoopBack0 current state : UP (ifindex: 3) |
| OK | `display ip interface brief` | 0.1s | *down: administratively down |
| OK | `display ipv6 interface brief` | 0.0s | *down: administratively down |
| OK | `display ip interface GE0/0/0` | 0.0s | GE0/0/0 current state : UP |
| OK | `display ip routing-table` | 0.1s | Route Flags: R - relay, D - download to fib, T - to vpn-instance, B -  |
| OK | `display ip routing-table 10.20.1.0` | 0.1s | Route Flags: R - relay, D - download to fib, T - to vpn-instance, B -  |
| OK | `display ip routing-table protocol isis` | 0.1s | Route Flags: R - relay, D - download to fib, T - to vpn-instance, B -  |
| OK | `display ip routing-table statistics` | 0.2s | Summary Prefixes : 6 |
| OK | `display ip routing-table vpn-instance vpn1` | 0.1s | Route Flags: R - relay, D - download to fib, T - to vpn-instance, B -  |
| OK | `display ip routing-table vpn-instance vpn1 10.20.1.10` | 0.1s | Route Flags: R - relay, D - download to fib, T - to vpn-instance, B -  |
| OK | `display ipv6 routing-table` | 0.1s | Route Flags: R - relay, D - download to fib, T - to vpn-instance, B -  |
| OK | `display ipv6 routing-table protocol isis` | 0.1s | Route Flags: R - relay, D - download to fib, T - to vpn-instance, B -  |
| OK | `display fib` | 0.0s | FIB Table: |
| OK | `display arp` | 0.0s | IP ADDRESS MAC ADDRESS EXPIRE(M) TYPE INTERFACE VPN-INSTANCE |
| OK | `display arp all` | 0.0s | IP ADDRESS MAC ADDRESS EXPIRE(M) TYPE INTERFACE VPN-INSTANCE |
| OK | `display arp vpn-instance vpn1` | 0.0s | IP ADDRESS MAC ADDRESS EXPIRE(M) TYPE INTERFACE VPN-INSTANCE |
| OK | `display ipv6 neighbors` | 0.0s | ---------------------------------------------------------------------- |
| OK | `display ip vpn-instance` | 0.0s | VPN-Instance RD Table Mode Color Interfaces |
| OK | `display ip vpn-instance verbose` | 0.1s | VPN-Instance RD Table Mode Color Interfaces |
| OK | `display ip vpn-instance vpn1` | 0.0s | VPN-Instance RD Table Mode Color Interfaces |
| OK | `display bgp peer` | 0.1s | BGP local router ID : 1.1.1.1 |
| OK | `display bgp evpn peer` | 0.1s | BGP local router ID : 1.1.1.1 |
| OK | `display bgp evpn all routing-table` | 0.2s | BGP Local router ID is 1.1.1.1 |
| OK | `display bgp evpn all routing-table prefix-route` | 0.1s | BGP Local router ID is 1.1.1.1 |
| OK | `display bgp routing-table` | 0.1s | BGP Local router ID is 1.1.1.1 |
| OK | `display bgp vpnv4 all routing-table` | 0.0s | Info: 本设备 L3VPN 采用 EVPN 承载（display bgp evpn all routing-table），不使用 VPN |
| OK | `display isis peer` | 0.1s | Peer information for ISIS(1) |
| OK | `display isis interface` | 0.1s | Area 1: |
| OK | `display isis lsdb` | 0.1s | Area 1: |
| OK | `display isis route` | 0.1s | Area 1: |
| OK | `display ospf peer` | 0.0s | Info: OSPF 未配置 |
| OK | `display ospf peer brief` | 0.0s | Info: OSPF 未配置 |
| OK | `display ospf interface` | 0.0s | Info: OSPF 未配置 |
| OK | `display ospf lsdb` | 0.0s | Info: OSPF 未配置 |
| OK | `display segment-routing ipv6 locator` | 0.1s | Locator Configuration Table |
| OK | `display segment-routing ipv6 local-sid` | 0.0s | My Local-SID Table |
| OK | `display segment-routing ipv6 local-sid end-dt4` | 0.0s | My Local-SID Table |
| OK | `display srv6-te policy` | 0.0s | Name : TO-PEER |
| OK | `display srv6-te policy status` | 0.0s | Info: 没有 SRv6-TE policy |
| OK | `display bfd session all` | 0.1s | Session count: 0 |
| OK | `display bfd session` | 0.1s | Session count: 0 |
| OK | `display ip ip-prefix` | 0.1s | Info: 没有配置地址前缀列表 |
| OK | `display route-policy` | 0.1s | Route-policy : C101 |
| OK | `display acl all` | 0.0s | ---- VPP ---- |
| OK | `display vlan` | 0.0s | No VLAN |
| ERR | `display lldp neighbor brief` | 0.0s | Error: 本设备暂不支持 LLDP（见 docs/华为路由器功能对比.md） |
| OK | `display ntp-service status` | 0.0s | clock status: unsynchronized |
| OK | `display ntp-service sessions` | 0.0s | clock source: server |
| OK | `display snmp-agent sys-info` | 0.0s | The contact person for this managed node: |
| OK | `display snmp-agent community` | 0.0s | Community name: %^%#gAAAAABrG_X8M8FXP43YiBHGCkQs50AyTuVtJnnltgNKItw1K9 |
| OK | `display info-center` | 0.0s | Information Center:enabled |
| OK | `display logbuffer` | 0.0s | Logging buffer configuration and contents : enabled |
| OK | `display trapbuffer` | 0.0s | Info: 当前无活动告警 |
| OK | `display alarm active` | 0.0s | Info: 当前无活动告警 |
| OK | `display netconf session` | 0.0s | ---------------------------------------------------------------------- |
| OK | `display netconf capability` | 0.0s | Capabilities: |
| OK | `display ssh server status` | 0.0s | SSH version :2.0 |
| OK | `display ssh user-information` | 0.0s | User Name : ro |
| OK | `display local-user` | 0.0s | ---------------------------------------------------------------- |
| OK | `display aaa configuration` | 0.0s | Domain-name-delimiter : @ |
| OK | `display user-interface` | 0.0s | Idx Type Tx/Rx Modem Privi ActualPrivi Auth Int |
| OK | `display vrrp` | 0.0s | Info: 当前未配置 VRRP（VRRP 暂未实现，见 docs/华为路由器功能对比.md） |
| OK | `display dhcp server statistics` | 0.0s | Info: DHCP 未使能 |
| OK | `display nat session all` | 0.0s | ^ |
| OK | `display qos policy` | 0.0s | Info: 没有配置 QoS（接口限速：qos car cir ... pir ...） |
| ERR | `display traffic policy` | 0.0s | Info: 没有配置流策略（MQC 流策略暂不支持，接口限速请用 qos car） |
| OK | `display mpls ldp session` | 0.0s | Info: 本设备不运行 MPLS LDP（承载网采用 SRv6） |
| OK | `display diagnostic-information` | 1.1s | ===============display version=============== |
| OK | `display license` | 0.0s | Info: 白盒网元不需要 License，全部功能按版本（路由版/安全版）开放。 |
| OK | `display patch-information` | 0.0s | Patch Package Name :- |
| OK | `display startup` | 0.0s | MainBoard: |
| OK | `display ip statistics` | 0.0s | Count Node Reason |
| OK | `display icmp statistics` | 0.0s | Count Node Reason |
| OK | `display tcp statistics` | 0.0s | Count Node Reason |
| OK | `display elabel` | 0.0s | [Board Properties] |
| OK | `display esn` | 0.0s | ESN of master: 86BC6DE5EE66085FD19C8D780EF28D86 |
| OK | `display health` | 0.2s | ------------------------------------------------------------- |
| OK | `display power` | 0.0s | Info: 本主机没有可读的电源信息（虚拟机或容器环境） |
| OK | `display fan` | 0.0s | Info: 本主机没有可读的风扇传感器（虚拟机、容器或无风扇设备） |
| OK | `display temperature all` | 0.0s | Info: 本主机没有可读的温度传感器（虚拟机或容器环境） |
| OK | `ping 10.0.12.2` | 2.1s | PING 10.0.12.2: 56 data bytes, press CTRL_C to break |
| OK | `ping -c 3 -s 200 10.0.12.2` | 1.0s | PING 10.0.12.2: 200 data bytes, press CTRL_C to break |
| OK | `ping -a 1.1.1.1 -c 3 3.3.3.3` | 1.0s | PING 3.3.3.3: 56 data bytes, press CTRL_C to break |
| OK | `ping -vpn-instance vpn1 -c 3 10.20.1.10` | 1.0s | PING 10.20.1.10: 56 data bytes, vpn-instance vpn1, press CTRL_C to bre |
| OK | `ping -vpn-instance vpn1 -a 10.10.1.1 -c 3 10.20.1.10` | 1.0s | PING 10.20.1.10: 56 data bytes, vpn-instance vpn1, press CTRL_C to bre |
| OK | `ping ipv6 2001:db8:12::2` | 5.0s | PING 2001:db8:12::2 : 56 data bytes, press CTRL_C to break |
| OK | `ping ipv6 -c 3 2001:db8:ff::3` | 1.0s | PING 2001:db8:ff::3 : 56 data bytes, press CTRL_C to break |
| OK | `tracert 3.3.3.3` | 0.1s | traceroute to 3.3.3.3(3.3.3.3), max hops: 30 ,packet length: 40,press  |
| OK | `tracert -vpn-instance vpn1 10.20.1.10` | 30.2s | traceroute to 10.20.1.10(10.20.1.10), max hops: 30 ,packet length: 40, |
| OK | `tracert ipv6 2001:db8:ff::3` | 0.1s | traceroute to 2001:db8:ff::3(2001:db8:ff::3), max hops: 30 ,packet len |
| OK | `reset counters interface` | 0.0s | Info: 接口统计已清零 |
| OK | `reset arp dynamic` | 0.1s | Info: 已清除 1 条动态 ARP 表项 |
| OK | `reset bgp all` | 0.1s | Malformed address or name: all |

## 原始输出

### display version

```
WhiteBox Versatile Routing Platform Software
WhiteBox-NE Software, Version 1.0.0 (profile routing)
Copyright (C) Unitechs. All rights reserved.
PE1 uptime is 0 days, 0 hours, 3 minutes
Host uptime is 0 days, 1 hour, 2 minutes

Control plane : FRRouting 8.4.4 (vm) on Linux(6.18.44-fc-v1523).
Data plane    : vpp v26.10-release built by root on 9bf8abc1ada3 at 2026-10-28T14:35:26
Architecture  : x86_64  Kernel: 6.18.44-fc-v1523
Edition       : 路由版
```

### display device

```
Device name          : PE1
Product              : 数联CPE 路由版
NE_PROFILE           : routing
Weight               : 3 kg （规格声明，虚拟化网元）
Memory               : 4GB （规格声明）
CPU                  : 4核 （规格声明）
Interfaces           : 10*GE/FE(光口)+8*GE/FE(电口)
Dimensions           : 400mm（宽）x220mm(深)x47mm(高) （规格声明）
Power                : AC+DC双电源保护（可外置） （规格声明）
Forwarding spec      : 1000 Mbps （规格声明，非本机线速实测）
SRv6 DT SID capacity : 128
APN capacity         : 1024
IFIT head capacity   : 128
IPsec policy/tunnel  : 0
Control plane        : FRR
Data plane           : VPP + extension engine
```

### display clock

```
2026-12-11 13:09:58+00:00
Friday
Time Zone(Default Zone Name) : UTC+00:00
```

### display cpu-usage

```
CPU Usage Stat. Cycle: 60 (Second)
CPU Usage            : 100% Max: 100%
CPU Usage Stat. Time : 2026-12-11  13:09:59
CPU utilization for five seconds: 100%: one minute: 100%: five minutes: 100%
Number of CPUs: 2  (VPP 主线程为轮询模式，占满一个核属正常)
Data plane vector rate: in 1.0295e0, out 9.7639e-1 pkts/s
```

### display memory-usage

```
System Total Memory Is: 8413458432 bytes
Total Memory Used Is: 2004750336 bytes
Memory Using Percentage Is: 23%
Data plane main heap: total 256.00M, used 46.05M
```

### display current-configuration

```
sysname PE1
# NE_PROFILE routing
#
ip vpn-instance vpn1
 ipv4-family
  route-distinguisher 1.1.1.1:1
  vpn-target 100:1 both evpn
  import route-policy C101 evpn
#
segment-routing ipv6
 encapsulation source-address 2001:db8:ff::1
 locator MAIN ipv6-prefix 2001:db8:a:: 64 static 16
 segment-list SL-VIA-P
  index 10 sid ipv6 2001:db8:c::1
 srv6-te policy TO-PEER endpoint 2001:db8:ff::3 color 101
  candidate-path preference 100
   segment-list SL-VIA-P weight 1
#
isis 1
 network-entity 49.0001.0000.0000.0001.00
 is-level level-2
 segment-routing ipv6 locator MAIN
 cost-style wide
#
interface GE0/0/0
 ipv6 enable
 ip address 10.0.12.1 255.255.255.0
 ipv6 address 2001:db8:12::1 64
 isis enable 1
 isis ipv6 enable 1
 isis circuit-type p2p
#
interface GE0/0/1
 ip binding vpn-instance vpn1
 ip address 10.10.1.1 255.255.255.0
#
interface LoopBack0
 ipv6 enable
 ip address 1.1.1.1 255.255.255.255
 ipv6 address 2001:db8:ff::1 128
 isis enable 1
 isis ipv6 enable 1
#
bgp 100
 router-id 1.1.1.1
 peer 3.3.3.3 as-number 100
 peer 3.3.3.3 connect-interface LoopBack0
 l2vpn-family evpn
  peer 3.3.3.3 enable
 ipv4-family vpn-instance vpn1
  import-route direct
  advertise l2vpn evpn
  segment-routing ipv6 locator MAIN evpn
  segment-routing ipv6 traffic-engineer evpn
  segment-routing ipv6 best-effort evpn
#
route-policy C101 permit node 10
 apply extcommunity color 0:101
#
telemetry sample-interval 50
snmp-agent
snmp-agent community read cipher %^%#gAAAAABrG_X8M8FXP43YiBHGCkQs50AyTuVtJnnltgNKItw1K9CyMgEg44rskBfLpap1c06kGDb2xi7KBcYc6iFUW9Rmk3nyPA==%^%#
snmp-agent sys-info version v2c v3
snmp-agent sys-info contact noc@example.com
snmp-agent sys-info location Lab-Rack-1
snmp-agent udp-port 16101
snmp-agent group v3 G1 privacy
snmp-agent usm-user v3 u1 group G1
snmp-agent usm-user v3 u1 authentication-mode sha cipher %^%#gAAAAABrG_X8oV58-pXLdc0CJyGy44MuW7c56ov2j4aXit8lauui4FUJCTjojfrUemfotGjZ5r7h-3oFioRTmbZDKwESESBpfw==%^%#
snmp-agent usm-user v3 u1 privacy-mode aes128 cipher %^%#gAAAAABrG_X8qzFjuIGXaGm92-XQOjmfi9DoOoJkZ36Bi5qGAz-lSXBiE-nxevTG0V5OzI4CnHBOFm71ZdwvUmzxlu7IfUu5Ng==%^%#
snmp-agent target-host trap address udp-domain 127.0.0.1 udp-port 16201 params securityname cipher %^%#gAAAAABrG_X8ADYXkS5wn5TlVdA8ZXDNEm6cBQNK23B-2xAkFr8uHQ2Ca27ICEr5oa_6WGuSzz5rCr3vv71iqmcCKKa3poAELQ==%^%# v2c
snmp-agent trap enable
#
aaa
 local-user admin password irreversible-cipher $1w$100000$JTnev8I3VN5GVQPTn4189Q==$ABwsZM5Z18PVQGLtSPxSRmWzET7UWwyTbu4BAlqhFNE=
 local-user admin privilege level 15
 local-user admin service-type http ssh terminal
 local-user netadmin password irreversible-cipher $1w$100000$3EJe89chxB9w61YAuwSXDA==$XbSiGAapQF2rSgvOtaWkC6zAMnjZfEQ+OOxH+mRUVz8=
 local-user netadmin privilege level 15
 local-user netadmin service-type ssh terminal
 local-user ops password irreversible-cipher $1w$100000$LQo7c9ksxxeqUReV6zPVmw==$8Yb2iJJKTj6MW70G+Kz08vc7cWerHzbVPVnb0Mqdsjw=
 local-user ops privilege level 2
 local-user ops service-type ssh
 local-user ro password irreversib
```

### display current-configuration interface

```
interface GE0/0/0
 ipv6 enable
 ip address 10.0.12.1 255.255.255.0
 ipv6 address 2001:db8:12::1 64
 isis enable 1
 isis ipv6 enable 1
 isis circuit-type p2p
#
interface GE0/0/1
 ip binding vpn-instance vpn1
 ip address 10.10.1.1 255.255.255.0
#
interface LoopBack0
 ipv6 enable
 ip address 1.1.1.1 255.255.255.255
 ipv6 address 2001:db8:ff::1 128
 isis enable 1
 isis ipv6 enable 1
#
```

### display current-configuration configuration bgp

```
bgp 100
 router-id 1.1.1.1
 peer 3.3.3.3 as-number 100
 peer 3.3.3.3 connect-interface LoopBack0
 l2vpn-family evpn
  peer 3.3.3.3 enable
 ipv4-family vpn-instance vpn1
  import-route direct
  advertise l2vpn evpn
  segment-routing ipv6 locator MAIN evpn
  segment-routing ipv6 traffic-engineer evpn
  segment-routing ipv6 best-effort evpn
#
```

### display current-configuration | include isis

```
isis 1
 isis enable 1
 isis ipv6 enable 1
 isis circuit-type p2p
 isis enable 1
 isis ipv6 enable 1
```

### display saved-configuration

```
sysname PE1
# NE_PROFILE routing
#
ip vpn-instance vpn1
 ipv4-family
  route-distinguisher 1.1.1.1:1
  vpn-target 100:1 both evpn
  import route-policy C101 evpn
#
segment-routing ipv6
 encapsulation source-address 2001:db8:ff::1
 locator MAIN ipv6-prefix 2001:db8:a:: 64 static 16
 segment-list SL-VIA-P
  index 10 sid ipv6 2001:db8:c::1
 srv6-te policy TO-PEER endpoint 2001:db8:ff::3 color 101
  candidate-path preference 100
   segment-list SL-VIA-P weight 1
#
isis 1
 network-entity 49.0001.0000.0000.0001.00
 is-level level-2
 segment-routing ipv6 locator MAIN
 cost-style wide
#
interface GE0/0/0
 ipv6 enable
 ip address 10.0.12.1 255.255.255.0
 ipv6 address 2001:db8:12::1 64
 isis enable 1
 isis ipv6 enable 1
 isis circuit-type p2p
#
interface GE0/0/1
 ip binding vpn-instance vpn1
 ip address 10.10.1.1 255.255.255.0
#
interface LoopBack0
 ipv6 enable
 ip address 1.1.1.1 255.255.255.255
 ipv6 address 2001:db8:ff::1 128
 isis enable 1
 isis ipv6 enable 1
#
interface LoopBack9
 description by-ops
#
interface LoopBack10
 description via-cli-config
 ip address 10.255.255.10 255.255.255.255
 description from-netconf
#
bgp 100
 router-id 1.1.1.1
 peer 3.3.3.3 as-number 100
 peer 3.3.3.3 connect-interface LoopBack0
 l2vpn-family evpn
  peer 3.3.3.3 enable
 ipv4-family vpn-instance vpn1
  import-route direct
  advertise l2vpn evpn
  segment-routing ipv6 locator MAIN evpn
  segment-routing ipv6 traffic-engineer evpn
  segment-routing ipv6 best-effort evpn
#
route-policy C101 permit node 10
 apply extcommunity color 0:101
#
telemetry sample-interval 50
aaa
 local-user admin password irreversible-cipher $1w$100000$JTnev8I3VN5GVQPTn4189Q==$ABwsZM5Z18PVQGLtSPxSRmWzET7UWwyTbu4BAlqhFNE=
 local-user admin privilege level 15
 local-user admin service-type http ssh terminal
 local-user netadmin password irreversible-cipher $1w$100000$3EJe89chxB9w61YAuwSXDA==$XbSiGAapQF2rSgvOtaWkC6zAMnjZfEQ+OOxH+mRUVz8=
 local-user netadmin privilege level 15
 local-user netadmin service-type ssh terminal
 local-user ops password irreversible-cipher $1w$100000$LQo7c9ksxxeqUReV6zPVmw==$8Yb2iJJKTj6MW70G+Kz08vc7cWerHzbVPVnb0Mqdsjw=
 local-user ops privilege level 2
 local-user ops service-type ssh
 local-user ro password irreversible-cipher $1w$100000$5WwhXEg9Nw4U4nLBsQj83w==$iINfMDBv2yWTP3vfPizssLwQr5fteyF8iSLQ5wabLwM=
 local-user ro privilege level 1
 local-user ro service-type ssh
#
stelnet server enable
ssh server port 2201
ssh user ro
ssh user ro authentication-type password
ssh user ro service-type stelnet
#
user-interface vty 0 4
 authentication-mode aaa
 protocol inbound ssh
#
netconf
 protocol inbound ssh port 8301
#
return
```

### display startup

```
MainBoard:
  Configured startup system software:        whitebox-ne 1.0.0
  Startup system software:                   whitebox-ne 1.0.0
  Next startup system software:              whitebox-ne 1.0.0
  Startup saved-configuration file:          /var/lib/whitebox/pe1/startup-config.json
  Next startup saved-configuration file:     /var/lib/whitebox/pe1/startup-config.json
  Saved at:                                  2026-12-11 13:09:10
```

### display users

```
  User-intf   Delay   Type     Network Address        AuthenStatus  AuthorcmdFlag  Username
+ CON0        00:00:00 console  -                      pass          no             console
```

### display history-command

```
  display cpu-usage
  display memory-usage
  display current-configuration
  display current-configuration interface
  display current-configuration configuration bgp
  display current-configuration | include isis
  display saved-configuration
  display startup
  display users
  display history-command
```

### display interface

```
GE0/0/0 current state : UP (ifindex: 1)
Line protocol current state : UP
Description: 
Route Port,The Maximum Transmit Unit is 1500
Internet Address is 10.0.12.1/24
IPv6 Address is 2001:db8:12::1/64
IP Sending Frames' Format is PKTFMT_ETHNT_2, Hardware address is 02fe-30b1-c0d3
Port Mode: COMMON FIBER
Speed : 1000,  Loopback: NONE
Duplex: FULL,  Negotiation: ENABLE
Current system time: 2026-12-11 13:09:59
    Input:  162 packets, 121600 bytes
            0 errors, 11 drops, 0 punt
    Output: 163 packets, 117301 bytes
            0 errors

GE0/0/1 current state : UP (ifindex: 2)
Line protocol current state : UP
Description: 
Route Port,The Maximum Transmit Unit is 1500
Binding vpn-instance: vpn1
Internet Address is 10.10.1.1/24
IP Sending Frames' Format is PKTFMT_ETHNT_2, Hardware address is 02fe-8e05-5b02
Port Mode: COMMON FIBER
Speed : 1000,  Loopback: NONE
Duplex: FULL,  Negotiation: ENABLE
Current system time: 2026-12-11 13:09:59
    Input:  34 packets, 3220 bytes
            0 errors, 0 drops, 0 punt
    Output: 35 packets, 3422 bytes
            0 errors

LoopBack0 current state : UP (ifindex: 3)
Line protocol current state : UP (spoofing)
Description: 
Route Port,The Maximum Transmit Unit is 1500
Internet Address is 1.1.1.1/32
IPv6 Address is 2001:db8:ff::1/128
IP Sending Frames' Format is PKTFMT_ETHNT_2, Hardware address is dead-0000-0000
Current system time: 2026-12-11 13:09:59
    Input:  0 packets, 0 bytes
            0 errors, 3 drops, 0 punt
    Output: 6 packets, 596 bytes
            0 errors
```

### display interface brief

```
PHY: Physical
*down: administratively down
(l): loopback
(s): spoofing
(b): BFD down
(e): ETHOAM down
(d): Dampening Suppressed
InUti/OutUti: input utility/output utility
Interface                   PHY   Protocol  InUti OutUti   inErrors  outErrors
GE0/0/0                     up    up           0%     0%          0          0
GE0/0/1                     up    up           0%     0%          0          0
LoopBack0                   up    up(l)        0%     0%          0          0
```

### display interface GE0/0/0

```
GE0/0/0 current state : UP (ifindex: 1)
Line protocol current state : UP
Description: 
Route Port,The Maximum Transmit Unit is 1500
Internet Address is 10.0.12.1/24
IPv6 Address is 2001:db8:12::1/64
IP Sending Frames' Format is PKTFMT_ETHNT_2, Hardware address is 02fe-30b1-c0d3
Port Mode: COMMON FIBER
Speed : 1000,  Loopback: NONE
Duplex: FULL,  Negotiation: ENABLE
Current system time: 2026-12-11 13:09:59
    Input:  162 packets, 121600 bytes
            0 errors, 11 drops, 0 punt
    Output: 163 packets, 117301 bytes
            0 errors
```

### display interface LoopBack0

```
LoopBack0 current state : UP (ifindex: 3)
Line protocol current state : UP (spoofing)
Description: 
Route Port,The Maximum Transmit Unit is 1500
Internet Address is 1.1.1.1/32
IPv6 Address is 2001:db8:ff::1/128
IP Sending Frames' Format is PKTFMT_ETHNT_2, Hardware address is dead-0000-0000
Current system time: 2026-12-11 13:09:59
    Input:  0 packets, 0 bytes
            0 errors, 3 drops, 0 punt
    Output: 6 packets, 596 bytes
            0 errors
```

### display ip interface brief

```
*down: administratively down
^down: standby
(l): loopback
(s): spoofing
(E): E-Trunk down
The number of interface that is UP in Physical is 3
The number of interface that is DOWN in Physical is 0
The number of interface that is UP in Protocol is 3
The number of interface that is DOWN in Protocol is 0

Interface                         IP Address/Mask      Physical   Protocol  VPN
GE0/0/0                           10.0.12.1/24         up         up        --
GE0/0/1                           10.10.1.1/24         up         up        vpn1
LoopBack0                         1.1.1.1/32           up         up(s)     --
```

### display ipv6 interface brief

```
*down: administratively down
^down: standby
(l): loopback
(s): spoofing
(E): E-Trunk down
The number of interface that is UP in Physical is 3
The number of interface that is DOWN in Physical is 0
The number of interface that is UP in Protocol is 2
The number of interface that is DOWN in Protocol is 1

Interface                         Physical   Protocol
GE0/0/0                           up         up
[IPv6 Address] 2001:db8:12::1/64
GE0/0/1                           up         down
[IPv6 Address] Unassigned
LoopBack0                         up         up(s)
[IPv6 Address] 2001:db8:ff::1/128
```

### display ip interface GE0/0/0

```
GE0/0/0 current state : UP
Line protocol current state : UP
The Maximum Transmit Unit : 1500 bytes
input packets : 19, bytes : 121600, multicasts : 0
output packets : 163, bytes : 117301, multicasts : 0
Directed-broadcast packets:
 received packets:            0, sent packets:             0
 forwarded packets:           0, dropped packets:          0
Internet Address is 10.0.12.1/24
Broadcast address : 10.0.12.255
TTL being 1 packet number: 0
TTL invalid packet number: 0
```

### display ip routing-table

```
Route Flags: R - relay, D - download to fib, T - to vpn-instance, B - black hole route
------------------------------------------------------------------------------
Routing Tables: Public
         Destinations : 5        Routes : 5

Destination/Mask    Proto   Pre  Cost        Flags NextHop         Interface

        1.1.1.1/32  Direct  0    0           D     1.1.1.1         LoopBack0
        2.2.2.2/32  ISIS-L2 115  20          D     10.0.12.2       GE0/0/0
        3.3.3.3/32  ISIS-L2 115  30          D     10.0.12.2       GE0/0/0
      10.0.12.0/24  Direct  0    0           D     10.0.12.1       GE0/0/0
      10.0.23.0/24  ISIS-L2 115  20          D     10.0.12.2       GE0/0/0
```

### display ip routing-table 10.20.1.0

```
Route Flags: R - relay, D - download to fib, T - to vpn-instance, B - black hole route
------------------------------------------------------------------------------
Routing Tables: Public
         Destinations : 1        Routes : 0

Destination/Mask    Proto   Pre  Cost        Flags NextHop         Interface
```

### display ip routing-table protocol isis

```
Route Flags: R - relay, D - download to fib, T - to vpn-instance, B - black hole route
------------------------------------------------------------------------------
Public routing table : ISIS
         Destinations : 4        Routes : 3

Destination/Mask    Proto   Pre  Cost        Flags NextHop         Interface

        2.2.2.2/32  ISIS-L2 115  20          D     10.0.12.2       GE0/0/0
        3.3.3.3/32  ISIS-L2 115  30          D     10.0.12.2       GE0/0/0
      10.0.23.0/24  ISIS-L2 115  20          D     10.0.12.2       GE0/0/0
```

### display ip routing-table statistics

```
Summary Prefixes : 6
Proto      total      active     added      deleted    freed
           routes     routes     routes     routes     routes
DIRECT     2          2          2          0          0
ISIS       4          3          4          0          0
Total      6          5
```

### display ip routing-table vpn-instance vpn1

```
Route Flags: R - relay, D - download to fib, T - to vpn-instance, B - black hole route
------------------------------------------------------------------------------
Routing Table : vpn1
         Destinations : 2        Routes : 2

Destination/Mask    Proto   Pre  Cost        Flags NextHop         Interface

      10.10.1.0/24  Direct  0    0           D     10.10.1.1       GE0/0/1
      10.20.1.0/24  SRv6    200  0           RDT   ::              unspec(-)
```

### display ip routing-table vpn-instance vpn1 10.20.1.10

```
Route Flags: R - relay, D - download to fib, T - to vpn-instance, B - black hole route
------------------------------------------------------------------------------
Routing Table : vpn1
         Destinations : 1        Routes : 1

Destination/Mask    Proto   Pre  Cost        Flags NextHop         Interface

      10.20.1.0/24  SRv6    200  0           RDT   ::              unspec(-)
```

### display ipv6 routing-table

```
Route Flags: R - relay, D - download to fib, T - to vpn-instance, B - black hole route
------------------------------------------------------------------------------
_public_
         Destinations : 10        Routes : 10

 Destination  : 2001:db8:a::                            PrefixLength : 64
 NextHop      : ::                                      Preference   : 1
 Cost         : 0                                       Protocol     : Static
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : NULL0                                   Flags        : DB

 Destination  : 2001:db8:a:0:100::                      PrefixLength : 128
 NextHop      : ::                                      Preference   : 20
 Cost         : 0                                       Protocol     : SRv6
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : End.DT4(vpn1)                           Flags        : RD

 Destination  : 2001:db8:b::                            PrefixLength : 64
 NextHop      : fe80::fe:beff:febf:f18c                 Preference   : 115
 Cost         : 20                                      Protocol     : ISIS-L2
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : GE0/0/0                                 Flags        : D

 Destination  : 2001:db8:c::                            PrefixLength : 64
 NextHop      : fe80::fe:beff:febf:f18c                 Preference   : 115
 Cost         : 10                                      Protocol     : ISIS-L2
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : GE0/0/0                                 Flags        : D

 Destination  : 2001:db8:12::                           PrefixLength : 64
 NextHop      : 2001:db8:12::1                          Preference   : 0
 Cost         : 0                                       Protocol     : Direct
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : GE0/0/0                                 Flags        : D

 Destination  : 2001:db8:23::                           PrefixLength : 64
 NextHop      : fe80::fe:beff:febf:f18c                 Preference   : 115
 Cost         : 20                                      Protocol     : ISIS-L2
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : GE0/0/0                                 Flags        : D

 Destination  : 2001:db8:ff::1                          PrefixLength : 128
 NextHop      : 2001:db8:ff::1                          Preference   : 0
 Cost         : 0                                       Protocol     : Direct
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : LoopBack0                               Flags        : D

 Destination  : 2001:db8:ff::2                          PrefixLength : 128
 NextHop      : fe80::fe:beff:febf:f18c                 Preference   : 11
```

### display ipv6 routing-table protocol isis

```
Route Flags: R - relay, D - download to fib, T - to vpn-instance, B - black hole route
------------------------------------------------------------------------------
Public routing table : ISIS
         Destinations : 5        Routes : 5

 Destination  : 2001:db8:b::                            PrefixLength : 64
 NextHop      : fe80::fe:beff:febf:f18c                 Preference   : 115
 Cost         : 20                                      Protocol     : ISIS-L2
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : GE0/0/0                                 Flags        : D

 Destination  : 2001:db8:c::                            PrefixLength : 64
 NextHop      : fe80::fe:beff:febf:f18c                 Preference   : 115
 Cost         : 10                                      Protocol     : ISIS-L2
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : GE0/0/0                                 Flags        : D

 Destination  : 2001:db8:23::                           PrefixLength : 64
 NextHop      : fe80::fe:beff:febf:f18c                 Preference   : 115
 Cost         : 20                                      Protocol     : ISIS-L2
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : GE0/0/0                                 Flags        : D

 Destination  : 2001:db8:ff::2                          PrefixLength : 128
 NextHop      : fe80::fe:beff:febf:f18c                 Preference   : 115
 Cost         : 20                                      Protocol     : ISIS-L2
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : GE0/0/0                                 Flags        : D

 Destination  : 2001:db8:ff::3                          PrefixLength : 128
 NextHop      : fe80::fe:beff:febf:f18c                 Preference   : 115
 Cost         : 30                                      Protocol     : ISIS-L2
 RelayNextHop : ::                                      TunnelID     : 0x0
 Interface    : GE0/0/0                                 Flags        : D
```

### display fib

```
FIB Table:
 Total number of Routes : 14

Destination/Mask   Nexthop                  Flag  Interface      TunnelID
0.0.0.0/0          -                        B     NULL0          0x0
0.0.0.0/32         -                        B     NULL0          0x0
1.1.1.1/32         127.0.0.1                HU    InLoopBack0    0x0
2.2.2.2/32         10.0.12.2                DGU   GE0/0/0        0x0
3.3.3.3/32         10.0.12.2                DGU   GE0/0/0        0x0
10.0.12.0/32       -                        B     NULL0          0x0
10.0.12.0/24       -                        D     -              0x0
10.0.12.1/32       127.0.0.1                HU    InLoopBack0    0x0
10.0.12.2/32       10.0.12.2                DGU   GE0/0/0        0x0
10.0.12.255/32     -                        B     NULL0          0x0
10.0.23.0/24       10.0.12.2                DGU   GE0/0/0        0x0
224.0.0.0/4        -                        B     NULL0          0x0
240.0.0.0/4        -                        B     NULL0          0x0
255.255.255.255/32 -                        B     NULL0          0x0
```

### display arp

```
IP ADDRESS      MAC ADDRESS     EXPIRE(M) TYPE        INTERFACE      VPN-INSTANCE
                                          VLAN 
------------------------------------------------------------------------------
10.0.12.1       02fe-30b1-c0d3            I -         GE0/0/0        
10.10.1.1       02fe-8e05-5b02            I -         GE0/0/1        vpn1
10.0.12.2       02fe-bebf-f18c  18        D-0         GE0/0/0        
------------------------------------------------------------------------------
Total:3         Dynamic:1       Static:0    Interface:2
```

### display arp all

```
IP ADDRESS      MAC ADDRESS     EXPIRE(M) TYPE        INTERFACE      VPN-INSTANCE
                                          VLAN 
------------------------------------------------------------------------------
10.0.12.1       02fe-30b1-c0d3            I -         GE0/0/0        
10.10.1.1       02fe-8e05-5b02            I -         GE0/0/1        vpn1
10.0.12.2       02fe-bebf-f18c  18        D-0         GE0/0/0        
------------------------------------------------------------------------------
Total:3         Dynamic:1       Static:0    Interface:2
```

### display arp vpn-instance vpn1

```
IP ADDRESS      MAC ADDRESS     EXPIRE(M) TYPE        INTERFACE      VPN-INSTANCE
                                          VLAN 
------------------------------------------------------------------------------
10.10.1.1       02fe-8e05-5b02            I -         GE0/0/1        vpn1
------------------------------------------------------------------------------
Total:1         Dynamic:0       Static:0    Interface:1
```

### display ipv6 neighbors

```
-------------------------------------------------------------------------------
IPv6 Address : fe80::fe:beff:febf:f18c
Link-layer   : 02fe-bebf-f18c                State : STALE
Interface    : GE0/0/0                       Age   : 162
VLAN         : -                             CEVLAN: -
VPN name     :                               Is Router: TRUE
Secure FLAG  : UN-SECURE
-------------------------------------------------------------------------------
Total: 1    Dynamic: 1    Static: 0
```

### display ip vpn-instance

```
VPN-Instance    RD              Table   Mode    Color  Interfaces
vpn1            1.1.1.1:1       1001    te-be   101    GE0/0/1
```

### display ip vpn-instance verbose

```
VPN-Instance    RD              Table   Mode    Color  Interfaces
vpn1            1.1.1.1:1       1001    te-be   101    GE0/0/1
vrf vpn1 id 101001 table 1001
```

### display ip vpn-instance vpn1

```
VPN-Instance    RD              Table   Mode    Color  Interfaces
vpn1            1.1.1.1:1       1001    te-be   101    GE0/0/1
```

### display bgp peer

```

 BGP local router ID : 1.1.1.1
 Local AS number : 100
 Total number of peers : 1                 Peers in established state : 1

  Peer            V          AS  MsgRcvd  MsgSent  OutQ  Up/Down       State  PrefRcv
  3.3.3.3         4         100        7        9     0 00:02:30 Established        0
```

### display bgp evpn peer

```

 BGP local router ID : 1.1.1.1
 Local AS number : 100
 Address Family:L2VPN EVPN
 Total number of peers : 1                 Peers in established state : 1

  Peer            V          AS  MsgRcvd  MsgSent  OutQ  Up/Down       State  PrefRcv
  3.3.3.3         4         100        7        9     0 00:02:30 Established        1
```

### display bgp evpn all routing-table

```

 BGP Local router ID is 1.1.1.1
 Status codes: * - valid, > - best, d - damped, x - best external, a - add path,
               h - history,  i - internal, s - suppressed, S - Stale
               Origin : i - IGP, e - EGP, ? - incomplete

 EVPN address family:
  Number of Routes: 2
 Route Distinguisher: 1.1.1.1:1

       Network(EthTagId/IpPrefix/IpPrefixLen)                 NextHop
 *>    [5]:[0]:[24]:[10.10.1.0]                             0.0.0.0
          ExtCommunity: RT:100:1
          Prefix-sid: 2001:db8:a:0:100::

 Route Distinguisher: 3.3.3.3:1

       Network(EthTagId/IpPrefix/IpPrefixLen)                 NextHop
 *>i   [5]:[0]:[24]:[10.20.1.0]                             2001:db8:ff::3
          ExtCommunity: RT:100:1
          Prefix-sid: 2001:db8:b:0:100:: (SRv6-TE)
```

### display bgp evpn all routing-table prefix-route

```

 BGP Local router ID is 1.1.1.1
 Status codes: * - valid, > - best, d - damped, x - best external, a - add path,
               h - history,  i - internal, s - suppressed, S - Stale
               Origin : i - IGP, e - EGP, ? - incomplete

 EVPN address family:
  Number of Ip Prefix Routes: 2
 Route Distinguisher: 1.1.1.1:1

       Network(EthTagId/IpPrefix/IpPrefixLen)                 NextHop
 *>    [5]:[0]:[24]:[10.10.1.0]                             0.0.0.0
          ExtCommunity: RT:100:1
          Prefix-sid: 2001:db8:a:0:100::

 Route Distinguisher: 3.3.3.3:1

       Network(EthTagId/IpPrefix/IpPrefixLen)                 NextHop
 *>i   [5]:[0]:[24]:[10.20.1.0]                             2001:db8:ff::3
          ExtCommunity: RT:100:1
          Prefix-sid: 2001:db8:b:0:100:: (SRv6-TE)
```

### display bgp routing-table

```

 BGP Local router ID is 1.1.1.1
 Status codes: * - valid, > - best, d - damped, x - best external, a - add path,
               h - history,  i - internal, s - suppressed, S - Stale
               Origin : i - IGP, e - EGP, ? - incomplete

 Total Number of Routes: 0

        Network            NextHop        MED        LocPrf    PrefVal Path/Ogn
```

### display bgp vpnv4 all routing-table

```
Info: 本设备 L3VPN 采用 EVPN 承载（display bgp evpn all routing-table），不使用 VPNv4 地址族
```

### display isis peer

```

                          Peer information for ISIS(1)

  System Id     Interface          Circuit Id        State HoldTime Type     PRI
--------------------------------------------------------------------------------
vm              GE0/0/0            vm.01             Up    29s      L2       --

Total Peer(s): 1
```

### display isis interface

```
Area 1:
  Interface   CircId   State    Type     Level
  ge000       0x0      Up       p2p      L2       
  loopb0      0x0      Up       loopback L2
```

### display isis lsdb

```
Area 1:
IS-IS Level-2 link-state database:
LSP ID                  PduLen  SeqNumber   Chksum  Holdtime  ATT/P/OL
vm.00-00             *    167   0x00000005  0xfd24    1145    0/0/0
vm.00-00                  211   0x00000005  0xfd34    1086    0/0/0
vm.00-00                  167   0x00000003  0x4e94    1015    0/0/0
    3 LSPs
```

### display isis route

```
Area 1:
IS-IS L2 IPv4 routing table:

 Prefix        Metric  Interface  Nexthop    Label(s)  
 ------------------------------------------------------
 1.1.1.1/32    0       -          -          -         
 2.2.2.2/32    20      ge000      10.0.12.2  -         
 3.3.3.3/32    30      ge000      10.0.12.2  -         
 10.0.12.0/24  20      ge000      10.0.12.2  -         
 10.0.23.0/24  20      ge000      10.0.12.2  -         

IS-IS L2 IPv6 routing table:

 Prefix              Metric  Interface  Nexthop                  Label(s)  
 --------------------------------------------------------------------------
 2001:db8:a::/64     0       -          -                        -         
 2001:db8:b::/64     20      ge000      fe80::fe:beff:febf:f18c  -         
 2001:db8:c::/64     10      ge000      fe80::fe:beff:febf:f18c  -         
 2001:db8:12::/64    0       -          -                        -         
 2001:db8:23::/64    20      ge000      fe80::fe:beff:febf:f18c  -         
 2001:db8:ff::1/128  0       -          -                        -         
 2001:db8:ff::2/128  20      ge000      fe80::fe:beff:febf:f18c  -         
 2001:db8:ff::3/128  30      ge000      fe80::fe:beff:febf:f18c  -
```

### display ospf peer

```
Info: OSPF 未配置
```

### display ospf peer brief

```
Info: OSPF 未配置
```

### display ospf interface

```
Info: OSPF 未配置
```

### display ospf lsdb

```
Info: OSPF 未配置
```

### display segment-routing ipv6 locator

```
Locator Configuration Table
---------------------------
LocatorName   : MAIN                 LocatorID     : 1
IPv6Prefix    : 2001:db8:a::         PrefixLength  : 64
StaticLength  : 16                   Reference     : 0
Default       : N                    ArgsLength    : 0
Status        : Up

Total Locator(s): 1
```

### display segment-routing ipv6 local-sid

```
My Local-SID Table
------------------------------------------------------------------------
SID                                     FuncType  VPN         Origin
2001:db8:a:0:100::                      End.DT4   vpn1        bgp
Total SID(s): 1
---- VPP ----
SRv6 - My LocalSID Table:
=========================
	Address: 	2001:db8:a:0:100::/128
	Behavior: 	DT4 (Endpoint with decapsulation and specific IPv4 table lookup)
	Table: 	1001
	Good traffic: 	[36 packets : 3024 bytes]
	Bad traffic:  	[0 packets : 0 bytes]
--------------------
```

### display segment-routing ipv6 local-sid end-dt4

```
My Local-SID Table
------------------------------------------------------------------------
SID                                     FuncType  VPN         Origin
2001:db8:a:0:100::                      End.DT4   vpn1        bgp
Total SID(s): 1
```

### display srv6-te policy

```
Name            : TO-PEER
Endpoint        : 2001:db8:ff::3
Color           : 101
Binding SID     : -
State           : Up
  Candidate-path preference 100 (active)
    Segment-list weight 1 Valid: 2001:db8:c::1
```

### display srv6-te policy status

```
Info: 没有 SRv6-TE policy
```

### display bfd session all

```
Session count: 0
SessionId  LocalAddress                             PeerAddress                             Status         
=========  ============                             ===========                             ======
```

### display bfd session

```
Session count: 0
SessionId  LocalAddress                             PeerAddress                             Status         
=========  ============                             ===========                             ======
```

### display ip ip-prefix

```
Info: 没有配置地址前缀列表
```

### display route-policy

```
Route-policy : C101
  permit : 10 (matched counts: 0)
    apply sr-te color 101
Route-policy : SRV6-LOCATORS
  permit : 10 (matched counts: 0)
    if-match ipv6 address prefix-list SRV6-LOCATORS
```

### display acl all

```
---- VPP ----
show: unknown input `acl-plugin acl'
```

### display vlan

```
No VLAN
```

### display lldp neighbor brief

```
Error: 本设备暂不支持 LLDP（见 docs/华为路由器功能对比.md）
```

### display ntp-service status

```
 clock status: unsynchronized
 clock stratum: 16
 reference clock ID: none
 nominal frequency: 100.0000 Hz
 clock offset: 0.0000 ms
 configured servers: -
```

### display ntp-service sessions

```
      clock source: server
      ------------------------------------------------------------------
      Total sessions : 0
```

### display snmp-agent sys-info

```
   The contact person for this managed node:
           noc@example.com

   The physical location of this node:
           Lab-Rack-1

   SNMP version running in the system:
           SNMPV2C V3

   SNMP agent : enabled, UDP port 16101, process running
```

### display snmp-agent community

```
   Community name: %^%#gAAAAABrG_X8M8FXP43YiBHGCkQs50AyTuVtJnnltgNKItw1K9CyMgEg44rskBfLpap1c06kGDb2xi7KBcYc6iFUW9Rmk3nyPA==%^%#
       Group name: -
       Acl: -
       Storage-type: nonVolatile
       Access: read
```

### display info-center

```
Information Center:enabled
Log host:
Console:
    channel number : 0, channel name : console
Monitor:
    channel number : 1, channel name : monitor
Log buffer:
    enabled, max buffer size 1024, current buffer size 197, channel number : 4, channel name : logbuffer
```

### display logbuffer

```
Logging buffer configuration and contents : enabled
Allowed max buffer size : 1024
Actual buffer size : 197
Channel number : 4 , Channel name : logbuffer
Dropped messages : 0
Overwritten messages : 0
Current messages : 197
Dec 11 2026 13:09:57 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="undo info-center loghost 127.0.0.1", Result=Success)
Dec 11 2026 13:09:57 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="undo ntp-service unicast-server 127.0.0.2", Result=Success)
Dec 11 2026 13:09:57 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="system-view", Result=Success)
Dec 11 2026 13:09:46 PE1 %%01IFNET/5/LOG(N):The state of interface GE0/0/1 changed to UP.
Dec 11 2026 13:09:43 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="undo shutdown", Result=Success)
Dec 11 2026 13:09:43 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="interface GE0/0/1", Result=Success)
Dec 11 2026 13:09:43 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="system-view", Result=Success)
Dec 11 2026 13:09:37 PE1 %%01IFNET/4/LOG(W):The state of interface GE0/0/1 changed to DOWN.
Dec 11 2026 13:09:34 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="shutdown", Result=Success)
Dec 11 2026 13:09:33 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="interface GE0/0/1", Result=Success)
Dec 11 2026 13:09:33 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="system-view", Result=Success)
Dec 11 2026 13:09:16 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="ntp-service unicast-server 127.0.0.2", Result=Success)
Dec 11 2026 13:09:16 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="info-center loghost 127.0.0.1 udp-port 15514 level informational", Result=Success)
Dec 11 2026 13:09:16 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="snmp-agent trap enable", Result=Success)
Dec 11 2026 13:09:16 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="snmp-agent target-host trap address udp-domain 127.0.0.1 udp-port 16201 params securityname WbTrap@2026 v2c", Result=Success)
Dec 11 2026 13:09:16 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="snmp-agent usm-user v3 u1 privacy-mode aes128 Priv@12345", Result=Success)
Dec 11 2026 13:09:16 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="snmp-agent usm-user v3 u1 authentication-mode sha Auth@12345", Result=Success)
Dec 11 2026 13:09:16 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded command information. (Task=cli, Command="snmp-agent usm-user v3 u1 group G1", Result=Success)
Dec 11 2026 13:09:16 PE1 %%01SHELL/5/LOG(N):CMDRECORD: Recorded comma
```

### display trapbuffer

```
Info: 当前无活动告警
```

### display alarm active

```
Info: 当前无活动告警
```

### display netconf session

```
-------------------------------------------------------------------------------
Session-id  User-name        Source-host           Login-time                 In-RPCs  Lock
-------------------------------------------------------------------------------
Total sessions: 0
```

### display netconf capability

```
Capabilities:
  urn:ietf:params:netconf:base:1.0
  urn:ietf:params:netconf:base:1.1
  urn:ietf:params:netconf:capability:writable-running:1.0
  urn:ietf:params:netconf:capability:candidate:1.0
  urn:ietf:params:netconf:capability:validate:1.1
  urn:ietf:params:netconf:capability:startup:1.0
  urn:ietf:params:xml:ns:yang:ietf-interfaces?module=ietf-interfaces&revision=2018-02-20
  urn:ietf:params:xml:ns:yang:ietf-ip?module=ietf-ip&revision=2018-02-22
  urn:ietf:params:xml:ns:yang:ietf-system?module=ietf-system&revision=2014-08-06
  urn:ietf:params:xml:ns:yang:ietf-routing?module=ietf-routing&revision=2018-03-13
  urn:ietf:params:xml:ns:yang:ietf-ipv4-unicast-routing?module=ietf-ipv4-unicast-routing&revision=2018-03-13
  urn:ietf:params:xml:ns:yang:ietf-ipv6-unicast-routing?module=ietf-ipv6-unicast-routing&revision=2018-03-13
  urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring?module=ietf-netconf-monitoring&revision=2010-10-04
  urn:ietf:params:xml:ns:yang:iana-if-type?module=iana-if-type&revision=2014-05-08
  urn:ietf:params:xml:ns:yang:ietf-inet-types?module=ietf-inet-types&revision=2013-07-15
  urn:ietf:params:xml:ns:yang:ietf-yang-types?module=ietf-yang-types&revision=2013-07-15
  urn:ietf:params:xml:ns:yang:ietf-netconf-acm?module=ietf-netconf-acm&revision=2018-02-14
  urn:whitebox:params:xml:ns:yang:whitebox-cli?module=whitebox-cli&revision=2026-12-11
```

### display ssh server status

```
 SSH version                         :2.0
 SSH connection timeout              :60 seconds
 SSH server key generating interval  :0 hours
 SSH authentication retries          :3 times
 SFTP server                         :Disable
 Stelnet server                      :Enable
 Stelnet server port                 :2201  (listening)
 SNETCONF server                     :Enable
 NETCONF port                        :8301  (listening)
 Management namespace                :whitebox-host
```

### display ssh user-information

```
 User Name             : ro
 Authentication type   : password
 User public key name  : -
 Sftp directory        : -
 Service type          : stelnet
```

### display local-user

```
  ----------------------------------------------------------------
  User-name                State  AuthMask  AdminLevel
  ----------------------------------------------------------------
  admin                    A      HST       15
  netadmin                 A      ST        15
  ops                      A      S         2
  ro                       A      S         1
  ----------------------------------------------------------------
  Total 4, printed 4
```

### display aaa configuration

```
  Domain-name-delimiter              : @
  Authentication scheme              : default (local)
  Authorization scheme               : default (local)
  Local users                        : 4
  Login failures before lock         : 5
  Lock time                          : 5 minute(s)
```

### display user-interface

```
  Idx  Type     Tx/Rx      Modem Privi ActualPrivi Auth  Int
+ 0    CON 0    9600       -     15    15          N     -
  129  VTY 0    -          -     0     -           A     -
  130  VTY 1    -          -     0     -           A     -
  131  VTY 2    -          -     0     -           A     -
  132  VTY 3    -          -     0     -           A     -
  133  VTY 4    -          -     0     -           A     -
  UI(s) not in async mode -or- with no modem control.
  vty: authentication-mode aaa, protocol inbound ssh, idle-timeout 10 0
```

### display vrrp

```
Info: 当前未配置 VRRP（VRRP 暂未实现，见 docs/华为路由器功能对比.md）
```

### display dhcp server statistics

```
Info: DHCP 未使能
```

### display nat session all

```
        ^
Error: Ambiguous command found at '^' position.
```

### display qos policy

```
Info: 没有配置 QoS（接口限速：qos car cir ... pir ...）
```

### display traffic policy

```
Info: 没有配置流策略（MQC 流策略暂不支持，接口限速请用 qos car）
```

### display mpls ldp session

```
Info: 本设备不运行 MPLS LDP（承载网采用 SRv6）
```

### display diagnostic-information

```
===============display version===============
WhiteBox Versatile Routing Platform Software
WhiteBox-NE Software, Version 1.0.0 (profile routing)
Copyright (C) Unitechs. All rights reserved.
PE1 uptime is 0 days, 0 hours, 3 minutes
Host uptime is 0 days, 1 hour, 2 minutes

Control plane : FRRouting 8.4.4 (vm) on Linux(6.18.44-fc-v1523).
Data plane    : vpp v26.10-release built by root on 9bf8abc1ada3 at 2026-10-28T14:35:26
Architecture  : x86_64  Kernel: 6.18.44-fc-v1523
Edition       : 路由版

===============display clock===============
2026-12-11 13:10:02+00:00
Friday
Time Zone(Default Zone Name) : UTC+00:00

===============display cpu-usage===============
CPU Usage Stat. Cycle: 60 (Second)
CPU Usage            : 100% Max: 100%
CPU Usage Stat. Time : 2026-12-11  13:10:02
CPU utilization for five seconds: 100%: one minute: 100%: five minutes: 100%
Number of CPUs: 2  (VPP 主线程为轮询模式，占满一个核属正常)
Data plane vector rate: in 1.0159e0, out 9.6377e-1 pkts/s

===============display memory-usage===============
System Total Memory Is: 8413458432 bytes
Total Memory Used Is: 2036883456 bytes
Memory Using Percentage Is: 24%
Data plane main heap: total 256.00M, used 46.05M

===============display interface brief===============
PHY: Physical
*down: administratively down
(l): loopback
(s): spoofing
(b): BFD down
(e): ETHOAM down
(d): Dampening Suppressed
InUti/OutUti: input utility/output utility
Interface                   PHY   Protocol  InUti OutUti   inErrors  outErrors
GE0/0/0                     up    up           0%     0%          0          0
GE0/0/1                     up    up           0%     0%          0          0
LoopBack0                   up    up(l)        0%     0%          0          0

===============display ip interface brief===============
*down: administratively down
^down: standby
(l): loopback
(s): spoofing
(E): E-Trunk down
The number of interface that is UP in Physical is 3
The number of interface that is DOWN in Physical is 0
The number of interface that is UP in Protocol is 3
The number of interface that is DOWN in Protocol is 0

Interface                         IP Address/Mask      Physical   Protocol  VPN
GE0/0/0                           10.0.12.1/24         up         up        --
GE0/0/1                           10.10.1.1/24         up         up        vpn1
LoopBack0                         1.1.1.1/32           up         up(s)     --

===============display ip routing-table statistics===============
Summary Prefixes : 6
Proto      total      active     added      deleted    freed
           routes     routes     routes     routes     routes
DIRECT     2          2          2          0          0
ISIS       4          3          4          0          0
Total      6          5         

===============display bgp peer===============

 BGP local router ID : 1.1.1.1
 Local AS number : 100
 Total number of peers : 1                 Peers in established state : 1

  Peer            V          AS  MsgRcvd  MsgSent  OutQ  Up/Down       
```

### display license

```
Info: 白盒网元不需要 License，全部功能按版本（路由版/安全版）开放。
```

### display patch-information

```
Patch Package Name    :-
Patch Package Version :-
The state of the patch state file is: Idle
Software version      : whitebox-ne 1.0.0
```

### display startup

```
MainBoard:
  Configured startup system software:        whitebox-ne 1.0.0
  Startup system software:                   whitebox-ne 1.0.0
  Next startup system software:              whitebox-ne 1.0.0
  Startup saved-configuration file:          /var/lib/whitebox/pe1/startup-config.json
  Next startup saved-configuration file:     /var/lib/whitebox/pe1/startup-config.json
  Saved at:                                  2026-12-11 13:09:10
```

### display ip statistics

```
         Count  Node                         Reason
             1  ip6-local-hop-by-hop         Unknown protocol ip6 local h-b-h pa
             1  ip4-local                    ip4 source lookup miss
             1  ip6-icmp-input               neighbor solicitations from source
             1  ip6-icmp-input               neighbor advertisements sent
             5  ip4-icmp-input               unknown type
```

### display icmp statistics

```
         Count  Node                         Reason
             1  ip6-icmp-input               neighbor solicitations from source
             1  ip6-icmp-input               neighbor advertisements sent
             5  ip4-icmp-input               unknown type
```

### display tcp statistics

```
         Count  Node                         Reason
             1  tcp4-listen                  SYNs received
             2  tcp4-rcv-process             Packets pushed into rx fifo
             1  tcp4-rcv-process             Pure ACKs received
             1  tcp4-rcv-process             Connections accepted
             1  tcp4-syn-sent                SYN-ACKs received
             4  tcp4-established             Packets pushed into rx fifo
             7  tcp4-established             Pure ACKs received
            19  tcp4-output                  Packets sent
             1  tcp4-output                  Resets sent
```

### display elabel

```
[Board Properties]
BoardType=x86_64
BarCode=86BC6DE5EE66085FD19C8D780EF28D86
Item=WhiteBox NE
Description=WhiteBox NE, x86_64, 2 CPU
Manufactured=-
VendorName=-
```

### display esn

```
ESN of master: 86BC6DE5EE66085FD19C8D780EF28D86
```

### display health

```
-------------------------------------------------------------
Slot  Card  Sub-Card  CPU Usage  Memory Usage  Disk Usage  Temperature
0     -     -         100%        25%           80%         -
-------------------------------------------------------------
```

### display power

```
Info: 本主机没有可读的电源信息（虚拟机或容器环境）
```

### display fan

```
Info: 本主机没有可读的风扇传感器（虚拟机、容器或无风扇设备）
```

### display temperature all

```
Info: 本主机没有可读的温度传感器（虚拟机或容器环境）
```

### ping 10.0.12.2

```
  PING 10.0.12.2: 56  data bytes, press CTRL_C to break
    Reply from 10.0.12.2: bytes=56 Sequence=1 ttl=64 time=14 ms
    Reply from 10.0.12.2: bytes=56 Sequence=2 ttl=64 time=12 ms
    Reply from 10.0.12.2: bytes=56 Sequence=3 ttl=64 time=12 ms
    Reply from 10.0.12.2: bytes=56 Sequence=4 ttl=64 time=24 ms
    Reply from 10.0.12.2: bytes=56 Sequence=5 ttl=64 time=16 ms

  --- 10.0.12.2 ping statistics ---
    5 packet(s) transmitted
    5 packet(s) received
    0.00% packet loss
    round-trip min/avg/max = 12/16/24 ms
```

### ping -c 3 -s 200 10.0.12.2

```
  PING 10.0.12.2: 200  data bytes, press CTRL_C to break
    Reply from 10.0.12.2: bytes=200 Sequence=1 ttl=64 time=12 ms
    Reply from 10.0.12.2: bytes=200 Sequence=2 ttl=64 time=12 ms
    Reply from 10.0.12.2: bytes=200 Sequence=3 ttl=64 time=12 ms

  --- 10.0.12.2 ping statistics ---
    3 packet(s) transmitted
    3 packet(s) received
    0.00% packet loss
    round-trip min/avg/max = 12/12/12 ms
```

### ping -a 1.1.1.1 -c 3 3.3.3.3

```
  PING 3.3.3.3: 56  data bytes, press CTRL_C to break
    Reply from 3.3.3.3: bytes=56 Sequence=1 ttl=63 time=28 ms
    Reply from 3.3.3.3: bytes=56 Sequence=2 ttl=63 time=8 ms
    Reply from 3.3.3.3: bytes=56 Sequence=3 ttl=63 time=16 ms

  --- 3.3.3.3 ping statistics ---
    3 packet(s) transmitted
    3 packet(s) received
    0.00% packet loss
    round-trip min/avg/max = 8/18/28 ms
```

### ping -vpn-instance vpn1 -c 3 10.20.1.10

```
  PING 10.20.1.10: 56  data bytes, vpn-instance vpn1, press CTRL_C to break
    Reply from 10.20.1.10: bytes=56 Sequence=1 ttl=63 time=22 ms
    Reply from 10.20.1.10: bytes=56 Sequence=2 ttl=63 time=20 ms
    Reply from 10.20.1.10: bytes=56 Sequence=3 ttl=63 time=20 ms

  --- 10.20.1.10 ping statistics ---
    3 packet(s) transmitted
    3 packet(s) received
    0.00% packet loss
    round-trip min/avg/max = 20/21/22 ms
```

### ping -vpn-instance vpn1 -a 10.10.1.1 -c 3 10.20.1.10

```
  PING 10.20.1.10: 56  data bytes, vpn-instance vpn1, press CTRL_C to break
    Reply from 10.20.1.10: bytes=56 Sequence=1 ttl=63 time=6 ms
    Reply from 10.20.1.10: bytes=56 Sequence=2 ttl=63 time=20 ms
    Reply from 10.20.1.10: bytes=56 Sequence=3 ttl=63 time=25 ms

  --- 10.20.1.10 ping statistics ---
    3 packet(s) transmitted
    3 packet(s) received
    0.00% packet loss
    round-trip min/avg/max = 6/17/25 ms
```

### ping ipv6 2001:db8:12::2

```
  PING 2001:db8:12::2 : 56  data bytes, press CTRL_C to break
    Request time out
    Request time out
    Reply from 2001:db8:12::2
    bytes=56 Sequence=3 hop limit=64 time=12 ms
    Reply from 2001:db8:12::2
    bytes=56 Sequence=4 hop limit=64 time=13 ms
    Reply from 2001:db8:12::2
    bytes=56 Sequence=5 hop limit=64 time=13 ms

  --- 2001:db8:12::2 ping statistics ---
    5 packet(s) transmitted
    3 packet(s) received
    40.00% packet loss
    round-trip min/avg/max = 12/13/13 ms
```

### ping ipv6 -c 3 2001:db8:ff::3

```
  PING 2001:db8:ff::3 : 56  data bytes, press CTRL_C to break
    Reply from 2001:db8:ff::3
    bytes=56 Sequence=1 hop limit=63 time=19 ms
    Reply from 2001:db8:ff::3
    bytes=56 Sequence=2 hop limit=63 time=28 ms
    Reply from 2001:db8:ff::3
    bytes=56 Sequence=3 hop limit=63 time=16 ms

  --- 2001:db8:ff::3 ping statistics ---
    3 packet(s) transmitted
    3 packet(s) received
    0.00% packet loss
    round-trip min/avg/max = 16/21/28 ms
```

### tracert 3.3.3.3

```
 traceroute to 3.3.3.3(3.3.3.3), max hops: 30 ,packet length: 40,press CTRL_C to break
 1 10.0.12.2 3 ms 13 ms 12 ms 
 2 10.0.23.3 12 ms 14 ms 26 ms
```

### tracert -vpn-instance vpn1 10.20.1.10

```
 traceroute to 10.20.1.10(10.20.1.10), max hops: 30 ,packet length: 40,press CTRL_C to break vpn-instance vpn1
 1 * * * 
 2 * * * 
 3 10.20.1.10 24 ms 28 ms 15 ms
```

### tracert ipv6 2001:db8:ff::3

```
 traceroute to 2001:db8:ff::3(2001:db8:ff::3), max hops: 30 ,packet length: 60,press CTRL_C to break
 1 2001:db8:12::2 9 ms 16 ms 16 ms 
 2 2001:db8:23::3 13 ms 16 ms 32 ms
```

### reset counters interface

```
Info: 接口统计已清零
```

### reset arp dynamic

```
Info: 已清除 1 条动态 ARP 表项
```

### reset bgp all

```
Malformed address or name: all
```
