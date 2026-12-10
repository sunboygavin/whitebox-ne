# FRR 与 VPP 合一（cpbridge）开发说明

网元默认运行在「合一」数据面模式（`NE_DATAPATH=cpbridge`）：FRR 只做控制面，VPP 是唯一的转发面，两者之间不经过 Linux 内核协议栈。旧模式（FRR 走内核、管理面再往 VPP 补一遍）保留为 `NE_DATAPATH=legacy`，只给尚未迁移的 EVPN / SRv6 VPN 实验脚本用。

## 1. 总体结构

```
          控制面 netns <名称>-cp（只有 lo，没有任何数据口）
 ┌──────────────────────────────────────────────────────────────┐
 │ zebra -M vpp          ospfd/isisd/bfdd/ripd     bgpd          │
 │  ├ 接口：收 cpbridge     （LD_PRELOAD            （LD_PRELOAD   │
 │  │ IF_UPDATE 建接口       libcpb_shim.so）        shim + VCL）  │
 │  └ 表项：dplane provider                                       │
 │    → VPP 二进制 API      raw/UDP/AF_PACKET        TCP 会话      │
 └────┬───────────┬────────────────┬──────────────────┬──────────┘
      │VAPI(uds)  │unix seqpacket  │unix seqpacket    │共享内存 FIFO
      │           │（接口事件）     │（协议报文）       │（session layer）
 ┌────▼───────────▼────────────────▼──────────────────▼──────────┐
 │ VPP（网元 netns）                                               │
 │  cpbridge 插件：接口发现/上报 · punt 节点 · 报文发送             │
 │  FIB / mFIB / ARP / ND / host stack(TCP)                        │
 │  af_packet host-geXXX（GE 口）、loopN（LoopBack，tag=loopbN）     │
 └───────────────────────────────────────────────────────────────┘
```

四条流程与需求一一对应：

| 需求 | 实现 |
| --- | --- |
| VPP 发现接口，上报接口名与状态给 FRR | `cpbridge` 插件遍历 VPP 接口（新增/删除/管理态/链路态回调 + 1 秒巡检），经 unix socket 发 `CPB_IF_UPDATE/DELETE`；`zebra_vpp` 模块据此建立 zebra 接口，ifindex = `sw_if_index + 1000`。zebra 不再靠 netlink 发现接口——控制面 netns 里本来就没有数据口 |
| VPP 收到协议报文，经 punt 节点和协议通道上送 FRR | 插件在 VPP 图里登记截获点：OSPF/VRRP 按 IP 协议号（`ip4/ip6_register_protocol`），BFD/RIP 按 UDP 端口（`udp_register_dst_port`），IS-IS 按 LLC 0xFE（`llc_register_input_protocol`）；punt 节点把报文连同入接口、MAC 写给订阅了它的进程 |
| FRR 收到协议报文后走原有处理逻辑 | 协议进程源码不改。`libcpb_shim.so` 以 LD_PRELOAD 接管它们的 raw / UDP / AF_PACKET socket：返回的 fd 是 AF_UNIX 数据报对，`poll/recvmsg` 语义不变，并还原 `IP_PKTINFO`、`IP_TTL`、`sockaddr_ll` 等辅助信息；发送时补 IP/UDP 头写给 VPP |
| 协议交互生成的表项由 zebra 经 VPP API 下发 | `zebra_vpp` 注册 `PRE_KERNEL` dplane provider：路由（含多路径、黑洞、MPLS 标签）、接口地址走 VAPI（`ip_route_add_del`、`sw_interface_add_del_address`），成功后打 `skip_kernel`，内核 provider 不再写 netlink；`shutdown/undo shutdown` 经 zebra 钩子调 `sw_interface_set_flags` |

BGP 是 TCP，不能靠逐包转发让 FRR 自己当 TCP 栈。bgpd 的 TCP 会话建在 VPP host stack 上（VCL LD_PRELOAD，数据经共享内存 FIFO），同样不经过内核。

## 2. 代码位置

| 路径 | 内容 |
| --- | --- |
| `src/cpbridge/include/cpbridge_proto.h` | 线协议（两端共用） |
| `src/cpbridge/vpp_plugin/cpbridge.c` | VPP 插件：unix socket 服务端、接口扫描、punt 节点、发包、`show cpbridge` |
| `src/cpbridge/frr/zebra_vpp.c` | zebra 模块：接口事件、dplane provider、管理态钩子 |
| `src/cpbridge/frr/vppapi.c/.h` | VAPI 封装（与 FRR 头文件隔离，内部加锁） |
| `src/cpbridge/frr_patches/0001-zebra-admin-flags-hook.patch` | FRR 8.4.4 补丁：`if_set_flags/if_unset_flags` 前调用 `zebra_if_admin_flags` 钩子，外部数据面接管时不走 ioctl |
| `src/cpbridge/shim/cpb_shim.c` | 协议进程 socket 接管；另含 bgpd 用的 `ppoll→poll`、`__read_chk`、TCP 软选项兼容 |
| `scripts/build-cpbridge.sh` | 编译安装全部组件（FRR 源码 + 补丁、模块、shim、插件） |
| `scripts/cpbridge-lab.sh` | 双网元联调与验收 |
| `src/ge_ne/startup.py` | 合一模式启动编排：VPP 配置、控制面 netns、各进程的模块与预加载 |
| `src/ge_ne/node.py` | 合一模式下地址/路由/接口状态只配 FRR；子接口、LoopBack 在 VPP 里建 |

## 3. 线协议

一条 `AF_UNIX / SOCK_SEQPACKET` 连接，一条消息一个报文。头部 `struct cpb_hdr {type, flags, len}`。

| 类型 | 方向 | 负载 |
| --- | --- | --- |
| `CPB_HELLO` | 双向 | `cpb_hello{version, role, name}`；服务端回 HELLO 后推送全量接口，最后发 `CPB_IF_DUMP_DONE` |
| `CPB_IF_UPDATE` / `CPB_IF_DELETE` | VPP→FRR | `cpb_if{sw_if_index, flags(admin/link/loopback/subif/p2p), mtu, speed, table_id, vlan, mac, name, vpp_name}` |
| `CPB_REGISTER` / `CPB_UNREGISTER` | FRR→VPP | `cpb_register{kind(IP 协议号/UDP 端口/OSI), af, proto, port, sw_if_index}` |
| `CPB_PKT_RX` | VPP→FRR | `cpb_pkt{sw_if_index, table_id, kind, af, src_mac, dst_mac}` + 完整 IP 报文（OSI 为 LLC+PDU） |
| `CPB_PKT_TX` | FRR→VPP | 同上。指定出接口时组播/广播/OSI 由 VPP 按接口生成二层头（子接口带 802.1Q）；单播查该接口所在 FIB，标记为本机始发（不减 TTL）；源地址为 0 时 VPP 按出接口补齐，IPv6 UDP 校验和由 VPP 计算 |

接口名规则：VPP 接口有 tag 用 tag，否则去掉 `host-` 前缀。GE 口 `host-ge000` → `ge000`，子接口 `host-ge000.100` → `ge000.100`，LoopBack 由管理面建 VPP loopback 后打 tag `loopb0`。新接口观察 0.2 秒再上报，避免 tag 还没打上就以旧名上报。

## 4. 进程与配置

`ge_ne.startup` 在合一模式下：

1. VPP `startup.conf` 增加 `socksvr`（二进制 API socket）、`session { enable use-app-socket-api }`、`cpbridge { socket-name ... }`，`unix runtime-dir` 每个网元独立；禁用 `linux_cp`/`linux_nl`（内核镜像思路，与合一冲突）和 `osi` 插件（会抢 LLC 0xFE）；core 模式额外启用 `cpbridge`、`ping` 插件。
2. GE 口仍用 veth/ipvlan + `host-interface` 接入 VPP（相当于网卡驱动），VPP 侧 MTU 设为 1500，与 veth 一致。
3. FRR 全部进程放进 `<名称>-cp` netns，以前台方式由 supervisor 托管：
   - `zebra -M vpp`，环境变量 `CPB_SOCKET`、`VPP_API_SOCKET`
   - `ospfd/isisd/bfdd/ripd`：`LD_PRELOAD=/usr/lib/frr/libcpb_shim.so`
   - `bgpd -P 0 -l 0.0.0.0`：`LD_PRELOAD="libcpb_shim.so libvcl_ldpreload.so"`、`VCL_CONFIG`（只开 `app-scope-global`，本地作用域会把连对端 179 的连接匹配到本机监听上）、`LDP_SID_BIT=12`、`CPB_SHIM_PPOLL_TO_POLL=1`、`CPB_SHIM_TCP_SOFTOPTS=1`
4. 等 zebra 收到 VPP 上报的全部 GE 口后再回放华为命令配置。

排障命令：

```bash
vppctl -s /run/vpp/<名称>.sock show cpbridge        # 客户端、订阅、上送/下发计数、上报的接口
vtysh -N <名称> -c "show interface brief"           # 接口来自 VPP，ifindex ≥ 1000
ip netns exec <名称>-cp ip -br link                 # 控制面 netns 只有 lo
vppctl -s /run/vpp/<名称>.sock show session verbose # BGP 会话在 VPP host stack 上
necli --name <名称> -c "display cpbridge"
```

日志：`/var/log/whitebox/<名称>/zebra.log` 里 `vpp:` 开头的行是模块日志；`CPB_SHIM_DEBUG=1` 打开 shim 调试。

## 5. 编译与测试

```bash
sudo ./scripts/install-deps.sh          # VPP 26.10（含 vpp-dev）+ build-cpbridge.sh
sudo ./scripts/cpbridge-lab.sh          # 双网元联调，报告在 build/cpbridge-lab-report.txt
PYTHONPATH=src python3 -m unittest tests.test_unit
```

只改插件或模块时：`FRR_SRC=<已编译的 FRR 源码树> ./scripts/build-cpbridge.sh --skip-frr`。

`cpbridge-lab.sh` 的检查项：接口来自 VPP、控制面 netns 无数据口、地址经 zebra 下到 VPP、OSPF Full、IS-IS Up、BFD up、BGP Established（VPP host stack）、OSPF/BGP 路由进 VPP FIB、两台主机经两台 VPP 互通、`shutdown/undo shutdown` 下到 VPP、VPP 侧链路 down 上报 zebra 并触发 BFD down、恢复后 OSPF 重新 Full。

## 6. 当前边界

以下在合一模式下尚未完成，需要时用 `NE_DATAPATH=legacy`：

| 项 | 说明 |
| --- | --- |
| BGP IPv6 会话 | bgpd 只监听 `0.0.0.0`；VCL 的 IPv6 双栈监听在 accept 时拿不到对端地址 |
| BGP TTL 安全 / MD5 | VPP host stack 不支持 `IP_TTL/IP_MINTTL`（被忽略，eBGP 单跳不强制 TTL=1）；`TCP_MD5SIG` 不支持，配置 `password` 会建不起会话 |
| OSPFv3 / RIPng / VRRP | shim 未做 IPv6 raw socket 校验和；vrrpd 依赖内核 macvlan，合一模式下不启动 |
| VRF | dplane 已按 table id 下发到 VPP 对应表，但接口入 VRF 的上报与绑定还没做，当前只验证了默认 VRF |
| SRv6 VPN / EVPN | BGP 学到的 SRv6 封装路由不翻译成 VPP SR policy（日志会提示跳过）；EVPN L2VNI 依赖内核 vxlan。`l2vpn-local-lab.sh`、`l3vpn-local-lab.sh`、跳板双实例脚本仍按 legacy 运行 |
| IPv6 链路本地地址 | VPP 自动生成的 fe80:: 还没上报 zebra |

SRv6 locator/SID、IPsec、NAT、ACL、QoS 这些 FRR 不管的特性，仍由管理面直接调 VPP。
