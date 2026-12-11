# VPP 数据面工作原理核查

核查日期 2026-12-11。范围：合一模式（`NE_DATAPATH=cpbridge`，默认）下 VPP 侧的每一条工作路径，以及上一轮在线测试所用 legacy 模式的 SRv6 VPN 数据面。每项写明“怎么工作 → 用什么证据确认 → 发现的问题与处理”。证据来自 `scripts/srv6-evpn-lab.sh`（PE1—P—PE2 三网元）与 `scripts/cpbridge-lab.sh`（两网元协议联调）的证据包。

## 结论

| 路径 | 结论 |
| --- | --- |
| 接口发现与上报（VPP → FRR） | 正确。新增 IPv6 链路本地地址同步（原来缺，导致 IS-IS/OSPFv3 的 IPv6 下一跳不可用） |
| 协议报文上送（punt → unix socket → 协议进程） | 正确 |
| 协议报文下发（协议进程 → unix socket → VPP 发出） | 正确 |
| 路由/地址/接口状态下发（zebra → VPP API） | 正确 |
| BGP 会话（VPP 会话层 TCP） | 有缺陷，已修：连接刚建立时读返回 ENOTCONN，会话反复重建 |
| VRF（VPN 实例） | 原来没有，已实现：VPP 每个 VPN 一张表，接口归属以 VPP 为准同步给 zebra |
| SRv6 Endpoint（End / End.DT4） | 原来没有，已实现：BGP 分配的 VPN SID 经 zebra 下到 VPP localsid，解封装后查 VPN 表 |
| SRv6 Headend（BE 封装 / TE policy 引流） | 原来没有，已实现：VPN 路由按段列表建 VPP SR policy 并 `sr steer l3` |
| legacy 模式的 SRv6 VPN 数据面 | **不工作**（上一轮在线测试只验了控制面），原因见第 3 节 |

---

## 1. 合一模式各路径

### 1.1 接口发现与上报

- 工作方式：VPP 插件 `cpbridge`（`src/cpbridge/vpp_plugin/cpbridge.c`）监听 VNET 接口增删/状态回调，另有 1 秒一次的全量比对；新接口等 0.2 秒再上报（让管理面先设好 tag 作为接口名）。经 unix socket（SEQPACKET）发 `CPB_IF_UPDATE` 给 zebra 模块 `zebra_vpp`。zebra 按上报建接口，ifindex = sw_if_index + 1000，FRR 不再用 netlink 发现接口（FRR 所在 netns 里只有 lo）。
- 证据：`show interface` 中 ge000 的 index 1001；`ip netns exec <网元>-cp ip link` 只有 lo；VPP 侧 `vppctl set interface state … down` 后 zebra 立即看到 down（cpbridge-lab 第 8 项）。
- 问题与处理：**IPv6 链路本地地址原来不进 zebra**。内核会自动生成并通告，VPP 不会，结果 isisd 在 IIH 里没有 IPv6 接口地址，对端算不出 IPv6 下一跳，IPv6 路由全部缺失。现由 `zebra_vpp` 按 VPP 接口 MAC 生成 EUI-64 链路本地地址，同时设到 VPP（`sw_interface_ip6_set_link_local_address`）和 zebra（connected），两边一致。证据：`show ipv6 route` 里 IS-IS 路由经 `fe80::…` 下一跳，VPP `show ip6 fib` 同一下一跳已解析。

### 1.2 协议报文上送（RX）

- 工作方式：插件注册 VPP 的协议分发：IPv4/IPv6 协议号 89（OSPF）、112（VRRP）走 `ip4/ip6_register_protocol`；UDP 3784/4784/3785（BFD）、520/521（RIP/RIPng）走 `udp_register_dst_port`；IS-IS 走 `llc_register_input_protocol`（LLC 0xFE）。组播收包靠每个接口加 224.0.0.0/24、ff02::/16 的 mfib accept。报文连同入接口、MAC 写进对应订阅者（协议进程）的 socket。协议进程经 LD_PRELOAD 的 shim 把 raw/UDP/AF_PACKET socket 换成这条通道，协议代码不改。
- 证据：IS-IS / OSPF / BFD 邻居建立；`show cpbridge` 里 isisd/ospfd/bfdd 的 punt 计数持续增长。

### 1.3 协议报文下发（TX）

- 工作方式：组播/指定出接口的报文由插件用 `vnet_build_rewrite_for_sw_interface` 构造二层头，送 `interface-output`；单播按出接口所在表送 `ip4/ip6-lookup` 并标记本机始发；补源地址、IPv6 UDP 校验和。
- 证据：同 1.2，`show cpbridge` 的 tx 计数；邻居双向建立。

### 1.4 表项下发

- 工作方式：`zebra_vpp` 注册 PRE_KERNEL 的 dplane provider，路由、接口地址经 VAPI（VPP 二进制 API，unix socket）下发，成功后给 ctx 打 skip_kernel，内核 provider 不再写 netlink；地址装好后按内核通告的同一路径回送 zebra 生成直连路由。shutdown / undo shutdown 经 FRR 补丁 `0001` 的钩子改成 VPP `sw_interface_set_flags`。
- 证据：协议路由出现在 VPP FIB（cpbridge-lab 第 6 项）；`shutdown` 后 VPP 接口 down。

### 1.5 BGP 会话

- 工作方式：bgpd 预加载 shim + VCL，TCP 建在 VPP 会话层（`session { enable use-app-socket-api }`），BGP 报文不经内核。
- 问题与处理：**非阻塞 connect 之后，VPP 的“已连接”事件可能晚于 bgpd 的第一次读**，读返回 ENOTCONN，bgpd 当作致命错误重建会话（日志 `bgp_read_packet error: Transport endpoint is not connected`），用 LoopBack 建 iBGP 时几乎必现，会话长时间 Active。处理：shim 记录 connect 时间，10 秒内的 ENOTCONN 改报 EAGAIN；`getsockopt(SO_ERROR)` 以对端地址可取为准判断连接完成（原来看本端地址，绑定了 update-source 时一开始就有，判断失效）。证据：修复后三网元 lab 的 iBGP（LoopBack）会话 0 秒内 Established，日志无该错误。

### 1.6 VRF

- 工作方式：VPN 实例由管理面写进 `zebra_vpp.conf`（`vrf vpn1 table 1001`）；`zebra_vpp` 在 VPP 建同号 ip4/ip6 表，在 zebra 里创建 VRF（vrf_id = 100000 + 表号，并建 VRF 设备接口，等价于内核上报一个 vrf 设备）。接口绑定由管理面改 VPP 接口所在表，cpbridge 上报的 `table_id` 变化后 zebra 用 `if_handle_vrf_change` 把接口挪进 VRF。
- 证据：`show vrf` 有 vpn1；`show interface brief` 中 ge001 在 vpn1；VPP `show ip fib table 1001` 有 VPN 路由。

### 1.7 SRv6 Endpoint

- 工作方式：BGP 为 VRF 分配 SID（`sid vpn export auto`，从 locator 切片），以 seg6local 路由（End.DT4 + VRF 表号）交给 zebra，`zebra_vpp` 转成 VPP `sr_localsid_add_del`（behavior DT4，查表号 1001）。P 节点的静态 End SID 来自华为 `opcode ::1 end`，经 `zebra_vpp.conf` 下发。
- 证据：PE1 `show sr localsids` 中 `2001:db8:a:0:100::/128 DT4 Table 1001`，与 PE2 路由里的 `seg6 2001:db8:a:0:100::` 相同（lab 第 4 项“SID 一致”）；BE 打流后 PE2 的 End.DT4 Good traffic 计数增加；TE 打流后 P 的 End SID 计数增加 ≥ 20。

### 1.8 SRv6 Headend

- 工作方式：VRF 路由的下一跳是对端 PE 的 IPv6 地址并带 seg6 SID。`zebra_vpp` 把每个下一跳换成段列表：BE = [VPN SID]；TE = [policy 段列表…, VPN SID]（按“颜色 + 端点”匹配 SRv6-TE policy，段列表首个 SID 在 RIB 中可达为有效）。相同段列表集合共用一个 VPP SR policy（H.Encaps，BSID 自动分配在 `fdff:ffff:ffff::/96`），前缀用 `sr_steering_add_del`（L3，VRF 表）引到 policy；多下一跳即多段列表 ECMP。policy/有效性变化时重新引流。
- 证据（抓包原文件在证据包）：
  - BE，link2：`2001:db8:ff::1 > 2001:db8:b:0:100::: next-header IPIP` —— 外层目的就是对端 VPN SID，单 SID 不带 SRH（reduced）。
  - TE，link1：`2001:db8:ff::1 > 2001:db8:c::1: RT6 (type=4, segleft=1, [0]2001:db8:b:0:100::, [1]2001:db8:c::1)` —— 先到 P 的 End SID，SRH 里带对端 VPN SID。
  - 撤销 P 的 locator 发布后 1 秒内切回 BE，业务不断；恢复后回到 TE。

---

## 2. 仍需注意

| 项 | 说明 |
| --- | --- |
| MTU | SRv6 封装增加 40 字节（BE，无 SRH）或 40 + 8 + 16×段数（TE）。VPP 不对封装后的报文分片。骨干口建议 `mtu 1600` 以上（宿主机侧虚链路同样要放大），否则大包丢弃 |
| VPN SID 行为 | 只用 End.DT4 / End.DT6（FRR 8.4 按地址族分配）。没有 End.DT46、uSID |
| BGP 传输 | lab 用 IPv4 LoopBack 建会话，EVPN 下一跳用 IPv6（`nexthop vpn export`）。IPv6 地址直接建 BGP 会话未在本轮验证 |
| 转发性能 | lab 用 af_packet（host-interface）+ 中断模式，只验证正确性，不代表线速。生产应换 DPDK 网卡驱动 |
| 颜色来源 | 本端 import 策略或路由自带的 Color 扩展团体属性。FRR 8.4 不能在发布端用 route-policy 加 Color 扩展团体属性 |

---

## 3. legacy 模式的 SRv6 VPN 数据面为什么不工作

上一轮在线测试（`docs/测试报告.md` 之前的版本）用的是 legacy 模式（FRR 走内核 + VPP linux-cp），只验证了 BGP 控制面。按原理逐项看：

1. **SID 对不上**：BGP 发布的 VPN SID 是 locator 加转置的 function（例如报告里 `sid=2001:db8:a::`、label 8192，实际 SID 为 `2001:db8:a:0:200::` 一类），而 VPP 里装的是出厂静态的 `2001:db8:a::d4`。对端封装到的地址在本端没有 localsid，报文被丢弃。报告里写“两者层级不同，属预期”不成立。
2. **解封装查错表**：静态 End.DT4 的表号是 0（全局表），VPN 路由在 VRF 里，解封装后查不到 VPN 前缀。
3. **没有封装**：FRR 把 VPN 路由以 seg6 lwtunnel 的形式装进内核，linux-cp / linux-nl 只同步普通路由，不翻译 seg6 封装，VPP 里没有任何 SR policy / steering（报告里 `show sr policies` 为空正是这个原因，不是“BE 不需要 policy”）。
4. **“EVPN”其实是 VPNv4**：在线测试的配置把 `advertise ipv4 unicast` 放在默认 BGP 实例下，VPN 路由实际走 `ipv4 vpn`（L3VPN）地址族；FRR 8.4 的 EVPN Type-5 必须有 VXLAN L3VNI，SRv6 下不会发。本轮新增的 FRR 补丁 `0002-bgpd-evpn-type5-over-srv6.patch` 才使 VRF 的 Type-5 路由携带 SRv6 SID（RFC 9252）。

因此 L3EVPN over SRv6 一律使用合一模式；legacy 模式保留给二层 EVPN 演示与旧的跨机脚本。
