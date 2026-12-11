# CLI 审计 pe1 2026-12-11 12:15:19

{'OK': 46, 'RAW': 17, 'EMPTY': 6, 'ERR': 40}

| 分类 | 命令 | 耗时 | 首行 |
| --- | --- | --- | --- |
| OK | `display version` | 0.3s | WhiteBox CPE, VRP-style CLI compatibility layer |
| OK | `display device` | 0.0s | Device name : CPE-RT |
| OK | `display clock` | 0.0s | 2026-12-11 12:14:46 |
| OK | `display cpu-usage` | 0.0s | Time 152.7, 10.000000 sec internal node vector rate 1.00 loops/sec 633 |
| OK | `display memory-usage` | 0.2s | Memory statistics for zebra: |
| OK | `display current-configuration` | 0.0s | sysname CPE-RT |
| ERR | `display current-configuration interface` | 0.0s | Error: 不支持的 display current-configuration interface |
| ERR | `display current-configuration configuration bgp` | 0.0s | Error: 不支持的 display current-configuration configuration bgp |
| ERR | `display current-configuration | include isis` | 0.0s | Error: 不支持的 display current-configuration / include isis |
| OK | `display saved-configuration` | 0.0s | system-view |
| EMPTY | `display startup` | 0.1s |  |
| OK | `display users` | 0.0s | User-intf Delay Type User |
| ERR | `display history-command` | 0.1s | Error: Unrecognized command found at '^' position. |
| RAW | `display interface` | 0.0s | Name Idx State MTU (L3/IP4/IP6/MPLS) Counter Count  |
| OK | `display interface brief` | 0.0s | Interface IP Address/Mask Physical Protocol Media |
| RAW | `display interface GE0/0/0` | 0.1s | Interface ge000 is up, line protocol is up |
| RAW | `display interface LoopBack0` | 0.1s | Interface loopb0 is up, line protocol is up |
| OK | `display ip interface brief` | 0.0s | Interface IP Address/Mask Physical Protocol Media |
| OK | `display ipv6 interface brief` | 0.0s | Interface IPv6 Address Physical |
| ERR | `display ip interface GE0/0/0` | 0.0s | Error: 不支持的 display ip interface GE0/0/0 |
| RAW | `display ip routing-table` | 0.1s | Codes: K - kernel route, C - connected, S - static, R - RIP, |
| EMPTY | `display ip routing-table 10.20.1.0` | 0.1s |  |
| RAW | `display ip routing-table protocol isis` | 0.1s | Codes: K - kernel route, C - connected, S - static, R - RIP, |
| RAW | `display ip routing-table statistics` | 0.1s | Route Source Routes FIB (vrf default) |
| RAW | `display ip routing-table vpn-instance vpn1` | 0.1s | Codes: K - kernel route, C - connected, S - static, R - RIP, |
| RAW | `display ip routing-table vpn-instance vpn1 10.20.1.10` | 0.1s | Codes: K - kernel route, C - connected, S - static, R - RIP, |
| RAW | `display ipv6 routing-table` | 0.1s | Codes: K - kernel route, C - connected, S - static, R - RIPng, |
| RAW | `display ipv6 routing-table protocol isis` | 0.1s | Codes: K - kernel route, C - connected, S - static, R - RIPng, |
| ERR | `display fib` | 0.1s | Error: Unrecognized command found at '^' position. |
| OK | `display arp` | 0.0s | Age IP Flags Ethernet Interface  |
| OK | `display arp all` | 0.0s | Age IP Flags Ethernet Interface  |
| OK | `display arp vpn-instance vpn1` | 0.0s | Age IP Flags Ethernet Interface  |
| OK | `display ipv6 neighbors` | 0.0s | Age IP Flags Ethernet Interface  |
| OK | `display ip vpn-instance` | 0.0s | VPN-Instance RD Table Mode Color Interfaces |
| OK | `display ip vpn-instance verbose` | 0.1s | VPN-Instance RD Table Mode Color Interfaces |
| OK | `display ip vpn-instance vpn1` | 0.0s | VPN-Instance RD Table Mode Color Interfaces |
| RAW | `display bgp peer` | 0.1s | BGP router identifier 1.1.1.1, local AS number 100 vrf-id 0 |
| RAW | `display bgp evpn peer` | 0.2s | BGP router identifier 1.1.1.1, local AS number 100 vrf-id 0 |
| RAW | `display bgp evpn all routing-table` | 0.1s | BGP table version is 1, local router ID is 1.1.1.1 |
| RAW | `display bgp evpn all routing-table prefix-route` | 0.1s | BGP table version is 1, local router ID is 1.1.1.1 |
| OK | `display bgp routing-table` | 0.1s | No BGP prefixes displayed, 0 exist |
| ERR | `display bgp vpnv4 all routing-table` | 0.1s | Error: Unrecognized command found at '^' position. |
| OK | `display isis peer` | 0.1s | Area 1: |
| OK | `display isis interface` | 0.1s | Area 1: |
| OK | `display isis lsdb` | 0.1s | Area 1: |
| OK | `display isis route` | 0.1s | Area 1: |
| EMPTY | `display ospf peer` | 0.1s |  |
| RAW | `display ospf peer brief` | 0.1s | % OSPF is not enabled in vrf default |
| RAW | `display ospf interface` | 0.1s | % OSPF is not enabled in vrf default |
| RAW | `display ospf lsdb` | 0.1s | % OSPF is not enabled in vrf default |
| ERR | `display segment-routing ipv6 locator` | 0.0s | Error: 不支持的 display segment-routing ipv6 locator |
| OK | `display segment-routing ipv6 local-sid` | 0.0s | My Local-SID Table |
| ERR | `display segment-routing ipv6 local-sid end-dt4` | 0.0s | Error: 不支持的 display segment-routing ipv6 local-sid end-dt4 |
| OK | `display srv6-te policy` | 0.0s | Name : TO-PEER |
| OK | `display srv6-te policy status` | 0.0s | Info: 没有 SRv6-TE policy |
| OK | `display bfd session all` | 0.1s | Session count: 0 |
| OK | `display bfd session` | 0.1s | Session count: 0 |
| EMPTY | `display ip ip-prefix` | 0.1s |  |
| OK | `display route-policy` | 0.1s | ZEBRA: |
| OK | `display acl all` | 0.0s | ---- VPP ---- |
| OK | `display vlan` | 0.0s | No VLAN |
| ERR | `display lldp neighbor brief` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display ntp-service status` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display ntp-service sessions` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display snmp-agent sys-info` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display snmp-agent community` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display info-center` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display logbuffer` | 0.0s | {"ts": "2026-12-11T12:14:48Z", "source": "cli", "command": "display ip |
| OK | `display trapbuffer` | 0.0s | config-fail [warning] 2026-12-11T12:14:51Z cli 失败: display info-center |
| OK | `display alarm active` | 0.0s | config-fail [warning] 2026-12-11T12:14:51Z cli 失败: display info-center |
| ERR | `display netconf session` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display netconf capability` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display ssh server status` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display ssh user-information` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display local-user` | 0.2s | Error: Unrecognized command found at '^' position. |
| ERR | `display aaa configuration` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display user-interface` | 0.1s | Error: Unrecognized command found at '^' position. |
| OK | `display vrrp` | 0.1s | vrrpd is not running |
| ERR | `display dhcp server statistics` | 0.1s | Error: Unrecognized command found at '^' position. |
| OK | `display nat session all` | 0.0s | ^ |
| EMPTY | `display qos policy` | 0.0s |  |
| ERR | `display traffic policy` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display mpls ldp session` | 0.0s | Error: 不支持的 display mpls ldp session |
| ERR | `display diagnostic-information` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display license` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display patch-information` | 0.2s | Error: Unrecognized command found at '^' position. |
| EMPTY | `display startup` | 0.1s |  |
| ERR | `display ip statistics` | 0.0s | Error: 不支持的 display ip statistics |
| ERR | `display icmp statistics` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display tcp statistics` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display elabel` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display esn` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display health` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display power` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display fan` | 0.1s | Error: Unrecognized command found at '^' position. |
| ERR | `display temperature all` | 0.1s | Error: Unrecognized command found at '^' position. |
| OK | `ping 10.0.12.2` | 5.0s | 116 bytes from 10.0.12.2: icmp_seq=1 ttl=64 time=7.5348 ms |
| OK | `ping -c 3 -s 200 10.0.12.2` | 3.0s | 116 bytes from 10.0.12.2: icmp_seq=1 ttl=64 time=9.4930 ms |
| OK | `ping -a 1.1.1.1 -c 3 3.3.3.3` | 3.1s | 116 bytes from 3.3.3.3: icmp_seq=1 ttl=63 time=25.9573 ms |
| OK | `ping -vpn-instance vpn1 -c 3 10.20.1.10` | 3.1s | Failed: no egress interface |
| OK | `ping -vpn-instance vpn1 -a 10.10.1.1 -c 3 10.20.1.10` | 3.1s | Failed: no egress interface |
| OK | `ping ipv6 2001:db8:12::2` | 5.0s | 76 bytes from 2001:db8:12::2: icmp_seq=3 ttl=64 time=11.6219 ms |
| OK | `ping ipv6 -c 3 2001:db8:ff::3` | 3.0s | 76 bytes from 2001:db8:ff::3: icmp_seq=1 ttl=63 time=15.9819 ms |
| OK | `tracert 3.3.3.3` | 0.0s | ^ |
| OK | `tracert -vpn-instance vpn1 10.20.1.10` | 0.0s | ^ |
| OK | `tracert ipv6 2001:db8:ff::3` | 0.0s | ^ |
| ERR | `reset counters interface` | 0.0s | Error: 请先进入 system-view |
| ERR | `reset arp dynamic` | 0.0s | Error: 请先进入 system-view |
| OK | `reset bgp all` | 0.2s | Malformed address or name: all |

## 原始输出

### display version

```
WhiteBox CPE, VRP-style CLI compatibility layer
Software Version : 1.0.0
Profile          : routing (路由版)
Control plane    : FRR
Data plane       : VPP
---- FRR ----
FRRouting 8.4.4 (vm) on Linux(6.18.44-fc-v1523).
Copyright 1996-2005 Kunihiro Ishiguro, et al.
configured with:
    '--prefix=/usr' '--sysconfdir=/etc/frr' '--localstatedir=/var/run/frr' '--sbindir=/usr/lib/frr' '--with-moduledir=/usr/lib/frr/modules' '--enable-user=frr' '--enable-group=frr' '--enable-vty-group=frrvty' '--enable-multipath=64' '--disable-doc' '--disable-snmp' '--enable-fpm' '--enable-configfile-mask=0640' '--enable-logfile-mask=0640' '--disable-scripting' 'CC=ccache gcc' 'PYTHON=/usr/bin/python3.12'
---- VPP ----
vpp v26.10-release built by root on 9bf8abc1ada3 at 2026-10-28T14:35:26
```

### display device

```
Device name          : CPE-RT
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
2026-12-11 12:14:46
```

### display cpu-usage

```
Time 152.7, 10.000000 sec internal node vector rate 1.00 loops/sec 6332913.05
  vector rates in 1.1260e0, out 1.0868e0, drop 3.9330e-2, punt 0.0000e0
             Name                 State         Calls          Vectors        Suspends      Packet-Clocks   Vectors/Call  
af-packet-input               interrupt wa             152             158               0          1.35e4            1.04
api-rx-from-ring               "any wait"                0               0              54          4.19e6            0.00
arp-input                        active                  4               4               0          4.51e3            1.00
arp-reply                        active                  4               4               0          1.47e5            1.00
bfd-process                   "event wait"               0               0               1          4.00e3            0.00
bond-process                  "event wait"               0               0               1          5.80e3            0.00
cpbridge-osi                     active                 72              73               0          4.10e5            1.01
cpbridge-process               "any wait"                0               0             188          8.49e4            0.00
deleted-408                   "not started               1               0               0          1.74e4            0.00
drop                             active                  6               6               0          3.85e3            1.00
error-drop                       active                  6               6               0          4.22e3            1.00
ethernet-input                   active                155             161               0          7.08e3            1.04
fib-walk                       "any wait"                0               0              76          1.19e4            0.00
flow-report-process            "any wait"                0               0               1          3.99e3            0.00
host-ge000-output                active                127             129               0          5.06e3            1.02
host-ge000-tx                    active                127             129               0          3.50e5            1.02
host-ge001-output                active                 34              34               0          3.10e3            1.00
host-ge001-tx                    active                 34              34               0          1.60e5            1.00
icmp6-neighbor-solicitation      active                  2               2               0          3.99e4            1.00
interface-output                 active                 80              80               0          6.23e3            1.00
ip-neighbor-event             "event wait"               0               0               1          2.82e3            0.00
ip4-drop                         active                  1               1               0          2.39e3            1.00
ip4-full-reassembly-e
```

### display memory-usage

```
Memory statistics for zebra:
System allocator statistics:
  Total heap allocated:  15 MiB
  Holding block headers: 0 bytes
  Used small blocks:     0 bytes
  Used ordinary blocks:  12 MiB
  Free small blocks:     3168 bytes
  Free ordinary blocks:  3262 KiB
  Ordinary blocks:       23
  Small blocks:          74
  Holding blocks:        0
(see system documentation for 'mallinfo' for meaning)
--- qmem libfrr ---
Type                          : Current#   Size       Total     Max#  MaxBytes
Buffer                        :        9     24         216       11       264
Buffer data                   :        1   4120        4120        2      8240
Host config                   :        6 variable       240        6       240
Command Tokens                :     4755     72      342488     4763    343064
Command Token Text            :     3417 variable    113096     3425    113304
Command Token Help            :     3417 variable     82088     3425     82280
Command Argument              :        2 variable        48       10       240
Command Argument Name         :     1144 variable     27456     1150     27600
Lexer token (temporary)       :        0 variable         0        2        64
RCU thread                    :        9    128        1224        9      1224
FRR POSIX Thread              :       18 variable      1440       18      1440
POSIX sync primitives         :       18 variable       896       18       896
Graph                         :       30      8         720       31       744
Graph Node                    :     5562     32      223056     5567    223256
Hash                          :     1568 variable     76032     1568     76032
Hash Bucket                   :     1064     32       42720     1066     42800
Hash Index                    :      784 variable    215200      785    215272
Hook entry                    :        2     48         112        2       112
Interface                     :        5    272        1400        5      1400
Connected                     :        7     48         408        8       464
Link List                     :       62     40        2512       70      2832
Link Node                     :      854     24       20656      967     23512
Temporary memory              :       13 variable     25352       21     25784
Bitfield memory               :        1   2052        2056        1      2056
Module loading name           :        1      4          24        1        24
SRV6 locator                  :        1    344         344        1       344
SRV6 locator chunk            :        1    296         296        1       296
Nexthop                       :       15    144        2296       19      2904
Nexthop label                 :        3      8          72        6       144
Nexthop srv6                  :        4     44         224        7       392
NetNS Context                 :        2 variable       128        2       128
NetNS Name                    :        1     18          
```

### display current-configuration

```
sysname CPE-RT
# NE_PROFILE routing
#
interface LoopBack0
 ip address 1.1.1.1 255.255.255.255
 ipv6 address 2001:db8:ff::1/128
 undo shutdown
#
interface GE0/0/0
 ip address 10.0.12.1 255.255.255.0
 ipv6 address 2001:db8:12::1/64
 undo shutdown
#
interface GE0/0/1
 ip address 10.10.1.1 255.255.255.0
 ip binding vpn-instance vpn1
 undo shutdown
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
isis 1
 network-entity 49.0001.0000.0000.0001.00
 is-level level-2
 segment-routing ipv6 locator MAIN
ip vpn-instance vpn1
 ipv4-family
  route-distinguisher 1.1.1.1:1
  vpn-target 100:1 both evpn
  import route-policy C101 evpn
#
route-policy C101 permit node 10
 apply extcommunity color 0:101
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
telemetry sample-interval 50
return
```

### display current-configuration interface

```
Error: 不支持的 display current-configuration interface
```

### display current-configuration configuration bgp

```
Error: 不支持的 display current-configuration configuration bgp
```

### display current-configuration | include isis

```
Error: 不支持的 display current-configuration | include isis
```

### display saved-configuration

```
system-view
sysname CPE-RT
return
```

### display startup

```

```

### display users

```
User-intf  Delay  Type  User
+ 0        00:00  CLI   console
```

### display history-command

```
Error: Unrecognized command found at '^' position.
% Unknown command: show history-command
```

### display interface

```
Name               Idx    State  MTU (L3/IP4/IP6/MPLS)     Counter          Count     
host-ge000                        1      up          1500/0/0/0     rx packets                   124
                                                                    rx bytes                   85023
                                                                    tx packets                   129
                                                                    tx bytes                   87871
                                                                    drops                          3
                                                                    ip4                           17
                                                                    ip6                           32
host-ge001                        2      up          1500/0/0/0     rx packets                    34
                                                                    rx bytes                    3220
                                                                    tx packets                    34
                                                                    tx bytes                    3272
                                                                    ip4                           32
local0                            0     down          0/0/0/0       
loop0                             3      up          9000/0/0/0     tx packets                     6
                                                                    tx bytes                     596
                                                                    drops                          3
                                                                    ip6                            2
```

### display interface brief

```
Interface                         IP Address/Mask    Physical   Protocol   Media
LoopBack0                         1.1.1.1/32         up         up         loopback
GE0/0/0                           10.0.12.1/24       up         up         optical
GE0/0/1                           10.10.1.1/24       up         up         optical
```

### display interface GE0/0/0

```
Interface ge000 is up, line protocol is up
  Link ups:       0    last: (never)
  Link downs:     0    last: (never)
  vrf: default
  index 1001 metric 0 mtu 1500 speed 0 
  flags: <UP,BROADCAST,RUNNING,MULTICAST>
  Type: Ethernet
  HWaddr: 02:fe:91:f5:f2:46
  inet 10.0.12.1/24
  inet6 fe80::fe:91ff:fef5:f246/64
  inet6 2001:db8:12::1/64
  Interface Type Other
  Interface Slave Type None
  protodown: off
---- VPP ----
Name               Idx    State  MTU (L3/IP4/IP6/MPLS)     Counter          Count     
host-ge000                        1      up          1500/0/0/0     rx packets                   124
                                                                    rx bytes                   85023
                                                                    tx packets                   129
                                                                    tx bytes                   87871
                                                                    drops                          3
                                                                    ip4                           17
                                                                    ip6                           32
```

### display interface LoopBack0

```
Interface loopb0 is up, line protocol is up
  Link ups:       0    last: (never)
  Link downs:     0    last: (never)
  vrf: default
  index 1003 metric 0 mtu 9000 speed 0 
  flags: <UP,LOOPBACK,RUNNING>
  Type: Loopback
  HWaddr: de:ad:00:00:00:00
  inet 1.1.1.1/32
  inet6 2001:db8:ff::1/128
  Interface Type Other
  Interface Slave Type None
  protodown: off
---- VPP ----
show interface: unknown input `host-loopb0'
```

### display ip interface brief

```
Interface                         IP Address/Mask    Physical   Protocol   Media
LoopBack0                         1.1.1.1/32         up         up         loopback
GE0/0/0                           10.0.12.1/24       up         up         optical
GE0/0/1                           10.10.1.1/24       up         up         optical
```

### display ipv6 interface brief

```
Interface                         IPv6 Address                  Physical
LoopBack0                         2001:db8:ff::1/128            up
GE0/0/0                           2001:db8:12::1/64             up
GE0/0/1                           unassigned                    up
```

### display ip interface GE0/0/0

```
Error: 不支持的 display ip interface GE0/0/0
```

### display ip routing-table

```
Codes: K - kernel route, C - connected, S - static, R - RIP,
       O - OSPF, I - IS-IS, B - BGP, E - EIGRP, N - NHRP,
       T - Table, v - VNC, V - VNC-Direct, A - Babel, F - PBR,
       f - OpenFabric,
       > - selected route, * - FIB route, q - queued, r - rejected, b - backup
       t - trapped, o - offload failure

C>* 1.1.1.1/32 is directly connected, loopb0, 00:02:20
I>* 2.2.2.2/32 [115/20] via 10.0.12.2, ge000, weight 1, 00:01:49
I>* 3.3.3.3/32 [115/30] via 10.0.12.2, ge000, weight 1, 00:01:38
I   10.0.12.0/24 [115/20] via 10.0.12.2, ge000 inactive, weight 1, 00:01:49
C>* 10.0.12.0/24 is directly connected, ge000, 00:02:19
I>* 10.0.23.0/24 [115/20] via 10.0.12.2, ge000, weight 1, 00:01:49
```

### display ip routing-table 10.20.1.0

```

```

### display ip routing-table protocol isis

```
Codes: K - kernel route, C - connected, S - static, R - RIP,
       O - OSPF, I - IS-IS, B - BGP, E - EIGRP, N - NHRP,
       T - Table, v - VNC, V - VNC-Direct, A - Babel, F - PBR,
       f - OpenFabric,
       > - selected route, * - FIB route, q - queued, r - rejected, b - backup
       t - trapped, o - offload failure

I>* 2.2.2.2/32 [115/20] via 10.0.12.2, ge000, weight 1, 00:01:50
I>* 3.3.3.3/32 [115/30] via 10.0.12.2, ge000, weight 1, 00:01:39
I   10.0.12.0/24 [115/20] via 10.0.12.2, ge000 inactive, weight 1, 00:01:50
I>* 10.0.23.0/24 [115/20] via 10.0.12.2, ge000, weight 1, 00:01:50
```

### display ip routing-table statistics

```
Route Source         Routes               FIB  (vrf default)
connected            2                    2                    
isis                 4                    3                    
------
Totals               6                    5
```

### display ip routing-table vpn-instance vpn1

```
Codes: K - kernel route, C - connected, S - static, R - RIP,
       O - OSPF, I - IS-IS, B - BGP, E - EIGRP, N - NHRP,
       T - Table, v - VNC, V - VNC-Direct, A - Babel, F - PBR,
       f - OpenFabric,
       > - selected route, * - FIB route, q - queued, r - rejected, b - backup
       t - trapped, o - offload failure

VRF vpn1:
C>* 10.10.1.0/24 is directly connected, ge001, 00:02:15
B>  10.20.1.0/24 [200/0] via 2001:db8:ff::3 (vrf default) (recursive), label 4096, seg6local unspec unknown(seg6local_context2str), seg6 2001:db8:b:0:100::, weight 1, 00:01:37
  *                        via fe80::fe:bdff:fe9b:6043, ge000 (vrf default), label 4096, seg6local unspec unknown(seg6local_context2str), seg6 2001:db8:b:0:100::, weight 1, 00:01:37
```

### display ip routing-table vpn-instance vpn1 10.20.1.10

```
Codes: K - kernel route, C - connected, S - static, R - RIP,
       O - OSPF, I - IS-IS, B - BGP, E - EIGRP, N - NHRP,
       T - Table, v - VNC, V - VNC-Direct, A - Babel, F - PBR,
       f - OpenFabric,
       > - selected route, * - FIB route, q - queued, r - rejected, b - backup
       t - trapped, o - offload failure

VRF vpn1:
C>* 10.10.1.0/24 is directly connected, ge001, 00:02:15
B>  10.20.1.0/24 [200/0] via 2001:db8:ff::3 (vrf default) (recursive), label 4096, seg6local unspec unknown(seg6local_context2str), seg6 2001:db8:b:0:100::, weight 1, 00:01:37
  *                        via fe80::fe:bdff:fe9b:6043, ge000 (vrf default), label 4096, seg6local unspec unknown(seg6local_context2str), seg6 2001:db8:b:0:100::, weight 1, 00:01:37
```

### display ipv6 routing-table

```
Codes: K - kernel route, C - connected, S - static, R - RIPng,
       O - OSPFv3, I - IS-IS, B - BGP, N - NHRP, T - Table,
       v - VNC, V - VNC-Direct, A - Babel, F - PBR,
       f - OpenFabric,
       > - selected route, * - FIB route, q - queued, r - rejected, b - backup
       t - trapped, o - offload failure

S>* 2001:db8:a::/64 [1/0] unreachable (blackhole), weight 1, 00:02:18
B>* 2001:db8:a:0:100::/128 [20/0] is directly connected, vpn1, seg6local End.DT4 table 1001, seg6 ::, weight 1, 00:02:12
I>* 2001:db8:b::/64 [115/20] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:39
I>* 2001:db8:c::/64 [115/10] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:00:33
C>* 2001:db8:12::/64 is directly connected, ge000, 00:02:20
I>* 2001:db8:23::/64 [115/20] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:50
C>* 2001:db8:ff::1/128 is directly connected, loopb0, 00:02:21
I>* 2001:db8:ff::2/128 [115/20] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:50
I>* 2001:db8:ff::3/128 [115/30] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:39
C>* fe80::/64 is directly connected, ge000, 00:02:31
```

### display ipv6 routing-table protocol isis

```
Codes: K - kernel route, C - connected, S - static, R - RIPng,
       O - OSPFv3, I - IS-IS, B - BGP, N - NHRP, T - Table,
       v - VNC, V - VNC-Direct, A - Babel, F - PBR,
       f - OpenFabric,
       > - selected route, * - FIB route, q - queued, r - rejected, b - backup
       t - trapped, o - offload failure

I>* 2001:db8:b::/64 [115/20] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:39
I>* 2001:db8:c::/64 [115/10] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:00:33
I>* 2001:db8:23::/64 [115/20] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:50
I>* 2001:db8:ff::2/128 [115/20] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:50
I>* 2001:db8:ff::3/128 [115/30] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:39
```

### display fib

```
Error: Unrecognized command found at '^' position.
% Unknown command: show fib
```

### display arp

```
Age                       IP                    Flags      Ethernet              Interface       
    109.7492                10.0.12.2                  D    02:fe:bd:9b:60:43 host-ge000
    109.7492         fe80::fe:bdff:fe9b:6043           D    02:fe:bd:9b:60:43 host-ge000
     26.6821               10.10.1.10                  D    46:2d:35:a4:2b:3b host-ge001
```

### display arp all

```
Age                       IP                    Flags      Ethernet              Interface       
    109.7851                10.0.12.2                  D    02:fe:bd:9b:60:43 host-ge000
    109.7851         fe80::fe:bdff:fe9b:6043           D    02:fe:bd:9b:60:43 host-ge000
     26.7180               10.10.1.10                  D    46:2d:35:a4:2b:3b host-ge001
```

### display arp vpn-instance vpn1

```
Age                       IP                    Flags      Ethernet              Interface       
    109.7878                10.0.12.2                  D    02:fe:bd:9b:60:43 host-ge000
    109.7877         fe80::fe:bdff:fe9b:6043           D    02:fe:bd:9b:60:43 host-ge000
     26.7206               10.10.1.10                  D    46:2d:35:a4:2b:3b host-ge001
```

### display ipv6 neighbors

```
Age                       IP                    Flags      Ethernet              Interface       
    109.8011         fe80::fe:bdff:fe9b:6043           D    02:fe:bd:9b:60:43 host-ge000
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
BGP router identifier 1.1.1.1, local AS number 100 vrf-id 0
BGP table version 0
RIB entries 0, using 0 bytes of memory
Peers 1, using 724 KiB of memory

Neighbor        V         AS   MsgRcvd   MsgSent   TblVer  InQ OutQ  Up/Down State/PfxRcd   PfxSnt Desc
3.3.3.3         4        100         6         8        0    0    0 00:01:38            0        0 N/A

Total number of neighbors 1
```

### display bgp evpn peer

```
BGP router identifier 1.1.1.1, local AS number 100 vrf-id 0
BGP table version 0
RIB entries 3, using 576 bytes of memory
Peers 1, using 724 KiB of memory

Neighbor        V         AS   MsgRcvd   MsgSent   TblVer  InQ OutQ  Up/Down State/PfxRcd   PfxSnt Desc
3.3.3.3         4        100         6         8        0    0    0 00:01:39            1        1 N/A

Total number of neighbors 1
```

### display bgp evpn all routing-table

```
BGP table version is 1, local router ID is 1.1.1.1
Status codes: s suppressed, d damped, h history, * valid, > best, i - internal
Origin codes: i - IGP, e - EGP, ? - incomplete
EVPN type-1 prefix: [1]:[EthTag]:[ESI]:[IPlen]:[VTEP-IP]:[Frag-id]
EVPN type-2 prefix: [2]:[EthTag]:[MAClen]:[MAC]:[IPlen]:[IP]
EVPN type-3 prefix: [3]:[EthTag]:[IPlen]:[OrigIP]
EVPN type-4 prefix: [4]:[ESI]:[IPlen]:[OrigIP]
EVPN type-5 prefix: [5]:[EthTag]:[IPlen]:[IP]

   Network          Next Hop            Metric LocPrf Weight Path
                    Extended Community
Route Distinguisher: 1.1.1.1:1
*> [5]:[0]:[24]:[10.10.1.0]
                    0.0.0.0                  0         32768 ?
                    RT:100:1
Route Distinguisher: 3.3.3.3:1
*>i[5]:[0]:[24]:[10.20.1.0]
                    0.0.0.0                  0    100      0 ?
                    RT:100:1

Displayed 2 prefixes (2 paths) (of requested type)
```

### display bgp evpn all routing-table prefix-route

```
BGP table version is 1, local router ID is 1.1.1.1
Status codes: s suppressed, d damped, h history, * valid, > best, i - internal
Origin codes: i - IGP, e - EGP, ? - incomplete
EVPN type-1 prefix: [1]:[EthTag]:[ESI]:[IPlen]:[VTEP-IP]:[Frag-id]
EVPN type-2 prefix: [2]:[EthTag]:[MAClen]:[MAC]:[IPlen]:[IP]
EVPN type-3 prefix: [3]:[EthTag]:[IPlen]:[OrigIP]
EVPN type-4 prefix: [4]:[ESI]:[IPlen]:[OrigIP]
EVPN type-5 prefix: [5]:[EthTag]:[IPlen]:[IP]

   Network          Next Hop            Metric LocPrf Weight Path
                    Extended Community
Route Distinguisher: 1.1.1.1:1
*> [5]:[0]:[24]:[10.10.1.0]
                    0.0.0.0                  0         32768 ?
                    RT:100:1
Route Distinguisher: 3.3.3.3:1
*>i[5]:[0]:[24]:[10.20.1.0]
                    0.0.0.0                  0    100      0 ?
                    RT:100:1

Displayed 2 prefixes (2 paths) (of requested type)
```

### display bgp routing-table

```
No BGP prefixes displayed, 0 exist
```

### display bgp vpnv4 all routing-table

```
Error: Unrecognized command found at '^' position.
% Unknown command: show bgp vpnv4 all routing-table
```

### display isis peer

```
Area 1:
  System Id           Interface   L  State        Holdtime SNPA
 vm                  ge000       2  Up            29       2020.2020.2020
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
vm.00-00             *    167   0x00000003  0x0222    1085    0/0/0
vm.00-00                  211   0x00000005  0xfd34    1116    0/0/0
vm.00-00                  167   0x00000003  0x4e94    1097    0/0/0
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
 2001:db8:b::/64     20      ge000      fe80::fe:bdff:fe9b:6043  -         
 2001:db8:c::/64     10      ge000      fe80::fe:bdff:fe9b:6043  -         
 2001:db8:12::/64    0       -          -                        -         
 2001:db8:23::/64    20      ge000      fe80::fe:bdff:fe9b:6043  -         
 2001:db8:ff::1/128  0       -          -                        -         
 2001:db8:ff::2/128  20      ge000      fe80::fe:bdff:fe9b:6043  -         
 2001:db8:ff::3/128  30      ge000      fe80::fe:bdff:fe9b:6043  -
```

### display ospf peer

```

```

### display ospf peer brief

```
% OSPF is not enabled in vrf default
```

### display ospf interface

```
% OSPF is not enabled in vrf default
```

### display ospf lsdb

```
% OSPF is not enabled in vrf default
```

### display segment-routing ipv6 locator

```
Error: 不支持的 display segment-routing ipv6 locator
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
	Good traffic: 	[31 packets : 2604 bytes]
	Bad traffic:  	[0 packets : 0 bytes]
--------------------
```

### display segment-routing ipv6 local-sid end-dt4

```
Error: 不支持的 display segment-routing ipv6 local-sid end-dt4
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

```

### display route-policy

```
ZEBRA:
route-map: C101 Invoked: 0 Optimization: enabled Processed Change: false
 permit, sequence 10 Invoked 0
  Match clauses:
  Set clauses:
  Call clause:
  Action:
    Exit routemap
route-map: SRV6-LOCATORS Invoked: 0 Optimization: enabled Processed Change: false
 permit, sequence 10 Invoked 0
  Match clauses:
    ipv6 address prefix-list SRV6-LOCATORS
  Set clauses:
  Call clause:
  Action:
    Exit routemap
RIP:
route-map: C101 Invoked: 0 Optimization: enabled Processed Change: false
 permit, sequence 10 Invoked 0
  Match clauses:
  Set clauses:
  Call clause:
  Action:
    Exit routemap
route-map: SRV6-LOCATORS Invoked: 0 Optimization: enabled Processed Change: false
 permit, sequence 10 Invoked 0
  Match clauses:
  Set clauses:
  Call clause:
  Action:
    Exit routemap
OSPF:
route-map: C101 Invoked: 0 Optimization: enabled Processed Change: false
 permit, sequence 10 Invoked 0
  Match clauses:
  Set clauses:
  Call clause:
  Action:
    Exit routemap
route-map: SRV6-LOCATORS Invoked: 0 Optimization: enabled Processed Change: false
 permit, sequence 10 Invoked 0
  Match clauses:
  Set clauses:
  Call clause:
  Action:
    Exit routemap
BGP:
route-map: C101 Invoked: 0 Optimization: enabled Processed Change: false
 permit, sequence 10 Invoked 0
  Match clauses:
  Set clauses:
    sr-te color 101
  Call clause:
  Action:
    Exit routemap
route-map: SRV6-LOCATORS Invoked: 0 Optimization: enabled Processed Change: false
 permit, sequence 10 Invoked 0
  Match clauses:
    ipv6 address prefix-list SRV6-LOCATORS
  Set clauses:
  Call clause:
  Action:
    Exit routemap
ISIS:
route-map: C101 Invoked: 0 Optimization: enabled Processed Change: false
 permit, sequence 10 Invoked 0
  Match clauses:
  Set clauses:
  Call clause:
  Action:
    Exit routemap
route-map: SRV6-LOCATORS Invoked: 1 Optimization: enabled Processed Change: false
 permit, sequence 10 Invoked 1
  Match clauses:
    ipv6 address prefix-list SRV6-LOCATORS
  Set clauses:
  Call clause:
  Action:
    Exit routemap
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
Error: Unrecognized command found at '^' position.
% Unknown command: show lldp neighbor brief
```

### display ntp-service status

```
Error: Unrecognized command found at '^' position.
% Unknown command: show ntp-service status
```

### display ntp-service sessions

```
Error: Unrecognized command found at '^' position.
% Unknown command: show ntp-service sessions
```

### display snmp-agent sys-info

```
Error: Unrecognized command found at '^' position.
% Unknown command: show snmp-agent sys-info
```

### display snmp-agent community

```
Error: Unrecognized command found at '^' position.
% Unknown command: show snmp-agent community
```

### display info-center

```
Error: Unrecognized command found at '^' position.
% Unknown command: show info-center
```

### display logbuffer

```
{"ts": "2026-12-11T12:14:48Z", "source": "cli", "command": "display ipv6 routing-table protocol isis", "ok": true, "result": "Codes: K - kernel route, C - connected, S - static, R - RIPng,\n       O - OSPFv3, I - IS-IS, B - BGP, N - NHRP, T - Table,\n       v - VNC, V - VNC-Direct, A - Babel, F - PBR,\n       f - OpenFabric,\n       > - selected route, * - FIB route, q - queued, r - rejected, b - backup\n       t - trapped, o - offload failure\n\nI>* 2001:db8:b::/64 [115/20] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:39\nI>* 2001:db8:c::/64 [115/10] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:00:33\nI>* 2001:db8:23::/64 [115/20] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:50\nI>* 2001:db8:ff::2/128 [115/20] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:50\nI>* 2001:db8:ff::3/128 [115/30] via fe80::fe:bdff:fe9b:6043, ge000, weight 1, 00:01:39"}
{"ts": "2026-12-11T12:14:48Z", "source": "cli", "command": "display fib", "ok": false, "result": "Error: Unrecognized command found at '^' position.\n% Unknown command: show fib"}
{"ts": "2026-12-11T12:14:48Z", "source": "cli", "command": "display arp", "ok": true, "result": "Age                       IP                    Flags      Ethernet              Interface       \n    109.7492                10.0.12.2                  D    02:fe:bd:9b:60:43 host-ge000\n    109.7492         fe80::fe:bdff:fe9b:6043           D    02:fe:bd:9b:60:43 host-ge000\n     26.6821               10.10.1.10                  D    46:2d:35:a4:2b:3b host-ge001"}
{"ts": "2026-12-11T12:14:48Z", "source": "cli", "command": "display arp all", "ok": true, "result": "Age                       IP                    Flags      Ethernet              Interface       \n    109.7851                10.0.12.2                  D    02:fe:bd:9b:60:43 host-ge000\n    109.7851         fe80::fe:bdff:fe9b:6043           D    02:fe:bd:9b:60:43 host-ge000\n     26.7180               10.10.1.10                  D    46:2d:35:a4:2b:3b host-ge001"}
{"ts": "2026-12-11T12:14:48Z", "source": "cli", "command": "display arp vpn-instance vpn1", "ok": true, "result": "Age                       IP                    Flags      Ethernet              Interface       \n    109.7878                10.0.12.2                  D    02:fe:bd:9b:60:43 host-ge000\n    109.7877         fe80::fe:bdff:fe9b:6043           D    02:fe:bd:9b:60:43 host-ge000\n     26.7206               10.10.1.10                  D    46:2d:35:a4:2b:3b host-ge001"}
{"ts": "2026-12-11T12:14:48Z", "source": "cli", "command": "display ipv6 neighbors", "ok": true, "result": "Age                       IP                    Flags      Ethernet              Interface       \n    109.8011         fe80::fe:bdff:fe9b:6043           D    02:fe:bd:9b:60:43 host-ge000"}
{"ts": "2026-12-11T12:14:48Z", "source": "cli", "command": "display ip vpn-instance", "ok": true, "result": "VPN-Instance    RD              Table   Mode    Color  Interfaces\nvpn1            1.1.1.1:1       1001   
```

### display trapbuffer

```
config-fail [warning] 2026-12-11T12:14:51Z cli 失败: display info-center
```

### display alarm active

```
config-fail [warning] 2026-12-11T12:14:51Z cli 失败: display info-center
```

### display netconf session

```
Error: Unrecognized command found at '^' position.
% Unknown command: show netconf session
```

### display netconf capability

```
Error: Unrecognized command found at '^' position.
% Unknown command: show netconf capability
```

### display ssh server status

```
Error: Unrecognized command found at '^' position.
% Unknown command: show ssh server status
```

### display ssh user-information

```
Error: Unrecognized command found at '^' position.
% Unknown command: show ssh user-information
```

### display local-user

```
Error: Unrecognized command found at '^' position.
% Unknown command: show local-user
```

### display aaa configuration

```
Error: Unrecognized command found at '^' position.
% Unknown command: show aaa configuration
```

### display user-interface

```
Error: Unrecognized command found at '^' position.
% Unknown command: show user-interface
```

### display vrrp

```
vrrpd is not running
```

### display dhcp server statistics

```
Error: Unrecognized command found at '^' position.
% Unknown command: show dhcp server statistics
```

### display nat session all

```
        ^
Error: Ambiguous command found at '^' position.
```

### display qos policy

```

```

### display traffic policy

```
Error: Unrecognized command found at '^' position.
% Unknown command: show traffic policy
```

### display mpls ldp session

```
Error: 不支持的 display mpls ldp session
```

### display diagnostic-information

```
Error: Unrecognized command found at '^' position.
% Unknown command: show diagnostic-information
```

### display license

```
Error: Unrecognized command found at '^' position.
% Unknown command: show license
```

### display patch-information

```
Error: Unrecognized command found at '^' position.
% Unknown command: show patch-information
```

### display startup

```

```

### display ip statistics

```
Error: 不支持的 display ip statistics
```

### display icmp statistics

```
Error: Unrecognized command found at '^' position.
% Unknown command: show icmp statistics
```

### display tcp statistics

```
Error: Unrecognized command found at '^' position.
% Unknown command: show tcp statistics
```

### display elabel

```
Error: Unrecognized command found at '^' position.
% Unknown command: show elabel
```

### display esn

```
Error: Unrecognized command found at '^' position.
% Unknown command: show esn
```

### display health

```
Error: Unrecognized command found at '^' position.
% Unknown command: show health
```

### display power

```
Error: Unrecognized command found at '^' position.
% Unknown command: show power
```

### display fan

```
Error: Unrecognized command found at '^' position.
% Unknown command: show fan
```

### display temperature all

```
Error: Unrecognized command found at '^' position.
% Unknown command: show temperature all
```

### ping 10.0.12.2

```
116 bytes from 10.0.12.2: icmp_seq=1 ttl=64 time=7.5348 ms
116 bytes from 10.0.12.2: icmp_seq=2 ttl=64 time=20.1472 ms
116 bytes from 10.0.12.2: icmp_seq=3 ttl=64 time=15.9582 ms
116 bytes from 10.0.12.2: icmp_seq=4 ttl=64 time=16.0879 ms
116 bytes from 10.0.12.2: icmp_seq=5 ttl=64 time=16.3372 ms

Statistics: 5 sent, 5 received, 0% packet loss
```

### ping -c 3 -s 200 10.0.12.2

```
116 bytes from 10.0.12.2: icmp_seq=1 ttl=64 time=9.4930 ms
116 bytes from 10.0.12.2: icmp_seq=2 ttl=64 time=12.0495 ms
116 bytes from 10.0.12.2: icmp_seq=3 ttl=64 time=19.9975 ms

Statistics: 3 sent, 3 received, 0% packet loss
```

### ping -a 1.1.1.1 -c 3 3.3.3.3

```
116 bytes from 3.3.3.3: icmp_seq=1 ttl=63 time=25.9573 ms
116 bytes from 3.3.3.3: icmp_seq=2 ttl=63 time=12.1369 ms
116 bytes from 3.3.3.3: icmp_seq=3 ttl=63 time=28.0890 ms

Statistics: 3 sent, 3 received, 0% packet loss
```

### ping -vpn-instance vpn1 -c 3 10.20.1.10

```
Failed: no egress interface
Failed: no egress interface
Failed: no egress interface

Statistics: 0 sent, 0 received, 0% packet loss
```

### ping -vpn-instance vpn1 -a 10.10.1.1 -c 3 10.20.1.10

```
Failed: no egress interface
Failed: no egress interface
Failed: no egress interface

Statistics: 0 sent, 0 received, 0% packet loss
```

### ping ipv6 2001:db8:12::2

```
76 bytes from 2001:db8:12::2: icmp_seq=3 ttl=64 time=11.6219 ms
76 bytes from 2001:db8:12::2: icmp_seq=4 ttl=64 time=15.9942 ms
76 bytes from 2001:db8:12::2: icmp_seq=5 ttl=64 time=6.2654 ms

Statistics: 5 sent, 3 received, 40% packet loss
```

### ping ipv6 -c 3 2001:db8:ff::3

```
76 bytes from 2001:db8:ff::3: icmp_seq=1 ttl=63 time=15.9819 ms
76 bytes from 2001:db8:ff::3: icmp_seq=2 ttl=63 time=24.1295 ms
76 bytes from 2001:db8:ff::3: icmp_seq=3 ttl=63 time=8.0725 ms

Statistics: 3 sent, 3 received, 0% packet loss
```

### tracert 3.3.3.3

```
^
Error: Unrecognized command found at '^' position.
```

### tracert -vpn-instance vpn1 10.20.1.10

```
^
Error: Unrecognized command found at '^' position.
```

### tracert ipv6 2001:db8:ff::3

```
^
Error: Unrecognized command found at '^' position.
```

### reset counters interface

```
Error: 请先进入 system-view
```

### reset arp dynamic

```
Error: 请先进入 system-view
```

### reset bgp all

```
Malformed address or name: all
```
