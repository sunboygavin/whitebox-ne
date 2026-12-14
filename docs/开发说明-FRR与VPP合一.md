# FRR 与 VPP 合一（cpbridge）开发说明

网元默认运行在「合一」数据面模式（`NE_DATAPATH=cpbridge`）：FRR 只做控制面，VPP 是唯一的转发面，两者之间不经过 Linux 内核协议栈。L3EVPN / L3VPN over SRv6（BE、TE）只在合一模式下工作（第 7 节）。旧模式（FRR 走内核、管理面再往 VPP 补一遍，`NE_DATAPATH=legacy`）**不再支持**：配套的跨机/二层演示脚本与文档已删除，代码路径仅为兼容保留，它的 SRv6 VPN 数据面不工作（见 `docs/VPP工作原理核查.md` 第 3 节）。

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
| `src/cpbridge/frr/zebra_vpp.c` | zebra 模块：接口事件、IPv6 链路本地地址、dplane provider、管理态钩子 |
| `src/cpbridge/frr/zebra_vpp_srv6.c` | zebra 模块：VRF 创建与接口归属、SRv6 localsid、VPN 路由的 SR policy 封装与引流、TE policy 选路、状态文件 |
| `src/cpbridge/frr/vppapi.c/.h` | VAPI 封装（与 FRR 头文件隔离，内部加锁） |
| `src/cpbridge/frr_patches/0001-zebra-admin-flags-hook.patch` | FRR 8.4.4 补丁：`if_set_flags/if_unset_flags` 前调用 `zebra_if_admin_flags` 钩子，外部数据面接管时不走 ioctl |
| `src/cpbridge/frr_patches/0002-bgpd-evpn-type5-over-srv6.patch` | FRR 8.4.4 补丁：EVPN Type-5 over SRv6（RFC 9252），见 7.2 |
| `src/cpbridge/frr_patches/0003-bfdd-skip-vrf-without-kernel-device.patch` | FRR 8.4.4 补丁：VPP 侧建的 VRF（如 vpn1）在控制面 netns 里没有内核设备，原版 bfdd 建 VRF 套接字失败会 assert 退出；改为跳过该 VRF 的 BFD 套接字（VRF 内 BFD 暂不支持，默认 VRF 不受影响） |
| `src/ge_ne/srv6evpn.py` | 华为 VPN 实例 / SRv6 / TE policy / L3EVPN 命令的落地（生成 `zebra_vpp.conf` 与 FRR 配置） |
| `src/ge_ne/frrmap.py`、`src/ge_ne/data/frr_cli.json`、`tools/gen_frr_cli.py` | FRR 全量命令的华为化（见《华为命令参考》第二章） |
| `scripts/srv6-evpn-lab.sh`、`scripts/srv6-evpn-2vm.sh`、`scripts/lib-srv6-evpn.sh` | L3EVPN over SRv6 组网测试（单机三网元 / 两台虚机） |
| `scripts/cross-build-arm64.sh`、`scripts/pack-offline.sh`、`scripts/install-offline.sh` | arm64 交叉编译、按架构打离线包、离线安装（host / docker） |
| `src/cpbridge/shim/cpb_shim.c` | 协议进程 socket 接管；另含 bgpd 用的 `ppoll→poll`（带退避睡眠，避免 VCL 忙轮询空转，`CPB_SHIM_POLL_MAX_US` 调上限）、`__read_chk`、TCP 软选项兼容 |
| `src/cpbridge/vpp_plugin/icmpvrf.c` | 解封装进入 VPN 的报文跳数超时 / 需要分片时，ICMP 差错改在 VPN 表里转发（VPN 内 tracert 中间 PE 可见） |
| `src/ge_ne/inband.py` | 带内管理：VCL 中继进程（`ssh server-source` 的业务面监听、`stelnet -i/-vpn-instance` 的业务面建连），VPN 用绑定 VPN 表的 VPP 应用命名空间 |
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
   - `bgpd -P 0 -l 0.0.0.0 -l ::`（IPv4、IPv6 都监听，BGP4+ 邻居才能被动建立）：`LD_PRELOAD="libcpb_shim.so libvcl_ldpreload.so"`、`VCL_CONFIG`（只开 `app-scope-global`，本地作用域会把连对端 179 的连接匹配到本机监听上）、`LDP_SID_BIT=12`、`CPB_SHIM_PPOLL_TO_POLL=1`、`CPB_SHIM_TCP_SOFTOPTS=1`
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

| 项 | 说明 |
| --- | --- |
| BGP IPv6 会话 | bgpd 只监听 `0.0.0.0`；IPv6 地址直接建 BGP 会话未验证。L3EVPN 用 IPv4 LoopBack 建会话、IPv6 作 VPN 下一跳 |
| BGP TTL 安全 / MD5 | VPP host stack 不支持 `IP_TTL/IP_MINTTL`（被忽略）；`TCP_MD5SIG` 不支持，配置 `password` 会建不起会话 |
| OSPFv3 / RIPng / VRRP | shim 未做 IPv6 raw socket 校验和；vrrpd 依赖内核 macvlan，合一模式下不启动 |
| 二层 EVPN | 依赖内核 vxlan，仍用 legacy |
| SRv6 | VPN SID 只有 End.DT4/End.DT6（FRR 8.4 按地址族分配），无 End.DT46、uSID；VPP 不对封装后报文分片，骨干 MTU 需 ≥1600 |

IPsec、NAT、ACL、QoS 这些 FRR 不管的特性，仍由管理面直接调 VPP。

## 7. VRF 与 SRv6（L3EVPN / L3VPN over SRv6）

### 7.1 zebra_vpp 的 VRF/SRv6 配置

管理面（`src/ge_ne/srv6evpn.py`）把华为配置翻成 `/var/run/frr/<名称>/zebra_vpp.conf`，zebra 启动时由环境变量 `ZVPP_CONF` 指定，`zebra_vpp` 每秒检查一次修改时间：

```text
encap-source 2001:db8:ff::1
vrf vpn1 table 1001 mode te-be color 101
local-sid 2001:db8:c::1 end                       # 静态 SID（P 节点 End）
policy TO-PE2 color 101 endpoint 2001:db8:ff::3 [bsid X]
candidate TO-PE2 preference 100 segments 2001:db8:c::1[,...] weight 1
```

状态写到 `ZVPP_STATUS`（`/var/run/frr/<名称>/zebra_vpp.status.json`）：本端 SID、policy 与段列表有效性、每条 VPN 路由的走向（te/be）与 BSID、VPP 里的派生 policy。`display srv6-te policy|steering`、`display segment-routing ipv6 local-sid` 读它。

| 对象 | VPP | zebra |
| --- | --- | --- |
| VRF | `ip_table_add_del`（ip4+ip6，表号 = VRF 表号） | `vrf_update` + `vrf_enable`，vrf_id = 100000 + 表号，并建 VRF 设备接口（seg6local 下一跳指向它） |
| 接口入 VRF | 管理面 `set interface ip/ip6 table` | 上报的 `cpb_if.table_id` 变化 → `if_handle_vrf_change` |
| End.DT4/DT6（BGP 分配） | `sr_localsid_add_del` behavior DT4/DT6，查表号 = seg6local ctx.table | dplane 收到 seg6local 路由 |
| End（静态） | 同上 behavior End | 配置文件 `local-sid` |
| VPN 路由封装 | 段列表集合 → `sr_policy_add`（H.Encaps，BSID 自动分配在 `fdff:ffff:ffff::/96`）→ `sr_steering_add_del` L3 引流（VRF 表） | dplane 收到带 seg6 的路由（下一跳 = 对端 PE IPv6、seg6 = VPN SID、srte_color） |
| 封装源 | `sr_set_encap_source` | 配置文件 `encap-source` |

选路：每个下一跳按 颜色（路由自带，或 VRF 缺省颜色）+ 端点 找 policy；policy 当前候选路径（优先级最高且有有效段列表）的每条段列表后追加 VPN SID；VRF 模式 `te` 只走 TE，`be` 只走 BE，`te-be` TE 优先、无可用 policy 时 BE。段列表有效 = 首个 SID 在默认 VRF 的 IPv6 RIB 有非缺省路由；主线程每秒评估，变化时重新引流。dplane 线程与主线程共享的状态由一把互斥锁保护，VAPI 调用另有自己的锁（顺序固定：状态锁 → API 锁）。

### 7.2 FRR 补丁 0002：EVPN Type-5 over SRv6

FRR 8.4（直到当前主线）的 EVPN Type-5 只支持 VXLAN L3VNI。补丁让没有 L3VNI 的 VRF 在 `address-family l2vpn evpn` 下配置 `encapsulation srv6` 后：

- **发布**：Type-5 路由携带 SRv6 L3 Service TLV（Prefix-SID 属性，SID 结构与转置规则与 VPNv4 相同，SID 取自该 VRF `sid vpn export auto` 分配的 SID，NLRI 的 label 字段放转置的 function）；下一跳为 IPv6（`nexthop vpn export` 配置的地址，未配时用会话的本端地址）；只带 RT，不带 VXLAN 封装与 Router MAC 扩展团体属性。
- **接收**：按 VRF 的 import RT 导入；导入的路由保留 IPv6 下一跳（在默认实例里解析），把 SID 与 label 放进 path extra，交给 zebra 时作为 seg6 下一跳；路由自带的 Color 扩展团体属性转成 SR-TE 颜色。
- 其他：`is_l3vni_live()` 对 SRv6 VRF 为真（RT 映射、导入、发布流程复用 L3VNI 的逻辑）；SID 分配或变更后重新发布该 VRF 的 Type-5 路由；EVPN 发送时 IPv6 下一跳为空则填会话本端地址。

改补丁后：`cd <FRR 源码树> && git diff > src/cpbridge/frr_patches/0002-…patch`，并重新生成命令表（`tools/gen_frr_cli.py`）。

### 7.3 测试

```bash
sudo ./scripts/srv6-evpn-lab.sh            # PE1—P—PE2 三网元：BE/TE 控制面、SID 一致性、打流、抓包、TE 回退
```

两台虚机：`scripts/srv6-evpn-2vm.sh`，步骤见 `docs/组网测试方案-L3EVPN-SRv6.md`。

## 8. 离线包（amd64 / arm64）

```bash
sudo ./scripts/pack-offline.sh amd64                         # Docker 多阶段构建（docker/Dockerfile.cpe）
sudo ./scripts/cross-build-arm64.sh                          # x86 上交叉编译 arm64（不用 qemu）
sudo ARTIFACTS_DIR=build/artifacts-arm64 IMAGE=<arm64 镜像> ./scripts/pack-offline.sh arm64
```

包内 `install.sh host` 宿主机直装（一台机多网元、组网测试），`install.sh docker` 起单网元容器；都会先校验包架构与本机一致。

## 9. 管理面与运维面（12-11 第二轮）

| 模块 | 作用 |
| --- | --- |
| `src/ge_ne/cmdtree.py` | 命令树。新增“选项集合”语法 `@名字`：任意顺序、可重复的选项（ping/tracert/静态路由的可选参数），`?` 帮助按上下文给出 |
| `src/ge_ne/hwdisplay.py` | 华为格式的 display：路由表、BGP/EVPN、IS-IS/OSPF 邻居、接口、ARP/ND、版本、CPU/内存、SRv6 locator。数据取 FRR `json` 输出与 VPP |
| `src/ge_ne/ops.py` | 配置文件（compare/reset saved-configuration/display startup）、reset 类、诊断信息、硬件信息、fib、路由策略显示 |
| `src/ge_ne/diag.py` + `src/cpbridge/vpp_plugin/probe.c` | ping/tracert。VPP 插件新增 `cpb probe`：在指定 FIB 表里构造 ICMP/UDP 探测送进 ip4/ip6-lookup，接管 ICMP echo-reply/超时/不可达（不是本会话的 echo-reply 转交 ping 插件），支持 TTL、TOS、DF、源地址/源接口 |
| `src/ge_ne/static.py` | 静态路由（vpn-instance、NULL0、出接口、tag、description），FRR staticd 下发 |
| `src/ge_ne/aaa.py` / `mgmtcli.py` | 本地用户（PBKDF2）、口令策略、登录锁定、权限级别；aaa / stelnet / ssh user / user-interface vty / netconf 命令与 display |
| `src/ge_ne/sshd.py` | paramiko SSH 服务：STelnet 命令行（与 necli 同一个行编辑器）、exec、netconf 子系统；监听套接字在管理命名空间里创建（setns 只作用于建套接字的线程） |
| `src/ge_ne/netconf.py` | NETCONF 服务端（RFC 6241/6242）。写操作一律翻译成华为 CLI 交给 Shell 执行，与命令行同路径、同审计 |
| `src/ge_ne/oam.py` / `snmp_if.py` | SNMP（按配置生成 snmpd.conf，IF-MIB 由 pass_persist 从 VPP 取）、Trap、Syslog、NTP（SNTP）、时区；cipher 用网元本地密钥可逆加密 |

管理命名空间：宿主机方式为 `whitebox-host`（即宿主机网络），容器方式为容器自身；可用 `NE_MGMT_NETNS` 覆盖。
网元数据口所在的命名空间不对外提供管理服务。

运行配置（`display current-configuration`）由状态渲染，顺序与华为一致；接口/IS-IS/OSPF 视图里执行成功、但渲染器没有专门字段的命令
记在 `cfg_extra`，渲染时补回对应配置块，保证“敲过的配置都看得到”。
