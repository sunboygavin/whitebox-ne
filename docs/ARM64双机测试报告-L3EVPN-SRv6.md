# ARM64 双机测试报告：L3EVPN over SRv6（BE / TE）

| 项 | 内容 |
| --- | --- |
| 测试日期 | 2026-12-11 15:22–16:27（GMT+8） |
| 被测软件 | whitebox-ne 1.0.0（commit `c14984c`），合一模式（FRR 8.4.4 + VPP 26.10 + cpbridge 插件） |
| 测试对象 | 192.168.6.220（虚机 A）、192.168.6.221（虚机 B），均为 **aarch64** |
| 测试内容 | arm64 离线包安装、单机三网元 BE/TE 自测、双机 L3EVPN over SRv6 BE/TE 打流、TE 故障回退 |
| 总体结论 | **PASS**：两机单机自测各 34/0；双机 BE/TE 双向打流、抓包、故障回退全部通过；测试前修复 3 个环境/代码问题（见第二章） |

---

## 一、测试环境

| 项 | 虚机 A（220） | 虚机 B（221） |
| --- | --- | --- |
| 架构 / 系统 | aarch64 / Ubuntu 24.04.3 LTS | 同左 |
| 内核 | 6.8.0-71-generic | 同左 |
| 内存 / CPU | 31G / 8 核 | 31G / 8 核 |
| 管理 IP | 192.168.6.220 | 192.168.6.221 |
| Docker | 29.1.3（本轮未用，走宿主机直装） | 29.1.3 |
| 安装方式 | arm64 离线包 `install.sh host` | 同左 |

离线包：`whitebox-ne-offline-1.0.0-arm64.tar.gz`（169MB），本地 SHA256 校验 OK，传到两机后再次 `sha256sum -c` OK。

---

## 二、测试前问题与处置（重要）

测试首次启动失败，定位并修复 3 个问题。**前两个为产品代码缺陷，仅在两机测试环境修改并验证通过，仓库代码未改动**（按 PM 要求“先在测试环境修改，测试过了再改代码”）：

| # | 现象 | 根因 | 处置 | 性质 |
| --- | --- | --- | --- | --- |
| 1 | FRR daemon 起不来：`ERROR: ld.so: object '/usr/lib/x86_64-linux-gnu/libvcl_ldpreload.so' ... cannot be preloaded` | `src/ge_ne/startup.py:42` 把 VCL 库路径写死为 x86_64，arm64 机上不存在 | 测试环境改为 `/usr/lib/aarch64-linux-gnu/libvcl_ldpreload.so` | **产品代码 bug**（需改仓库） |
| 2 | daemon 报 `privs_init: user(root) is not part of vty group specified(frrvty)` 后退出 | 安装创建了 frrvty 组，但 daemon 用 `-u root -g root` 启动，root 不在该组 | 两机 `usermod -a -G frrvty root` | 环境配置（可固化到安装包） |
| 3 | bgpd 崩溃：`lib/thread.c:991: assertion "Number of FD's open is greater than FRR currently configured to handle"`，SIGABRT | `ulimit -n=1024`，FRR 8.4.4 默认 FD 上限不足，bgpd 经 VCL 打开大量 FD 触发断言 | 测试环境给 bgpd 加 `--limit-fds 32768` | **产品代码 bug**（需改仓库） |

修复 3 后单机自测从 `PASS 15 / FAIL 19` 直接变为 `PASS 34 / FAIL 0`，证明三个问题构成完整阻塞链。仓库代码截至报告时保持干净（`git status` 无改动）。

---

## 三、安装验证

两机均执行（方案第 2 步）：

```bash
cd /root
sha256sum -c whitebox-ne-offline-1.0.0-arm64.tar.gz.sha256   # OK
tar xzf whitebox-ne-offline-1.0.0-arm64.tar.gz
cd whitebox-ne-offline-1.0.0-arm64
./install.sh check     # 架构 arm64，版本 1.0.0 (c14984c)，校验通过
./install.sh host      # 已安装到 /usr（FRR/VPP 合一组件）与 /opt/whitebox-ne（管理面）
```

安装后自检（两机一致）：

| 检查项 | 结果 |
| --- | --- |
| `/usr/lib/frr/modules/zebra_vpp.so` | 存在，1014824 字节 |
| `/usr/lib/frr/libcpb_shim.so` | 存在，138104 字节 |
| `/usr/lib/aarch64-linux-gnu/vpp_plugins/cpbridge_plugin.so` | 存在，146256 字节 |
| `file /usr/lib/frr/zebra` | ELF 64-bit LSB pie, **ARM aarch64** |
| `zebra --version` / `vpp --version` | 8.4.4 / 26.10-release |

---

## 四、单机三网元自测（各约 2 分钟）

两机各自起 PE1 — P — PE2 三网元（CE 用 netns），跑 `scripts/srv6-evpn-lab.sh` 完整 BE/TE/故障回退：

| 机 | 结果 | 证据包 |
| --- | --- | --- |
| A（220） | **PASS 34 / FAIL 0** | `evidence-lab-ubuntu-20261211-082157.tar.gz` |
| B（221） | **PASS 34 / FAIL 0** | `evidence-lab-ubuntu-20261211-082355.tar.gz` |

关键通过项（A 侧，B 侧对称）：BGP EVPN Established；VRF 里 10.20.1.0/24 带 seg6；End.DT4 `2001:db8:a:0:100::` 查表 1001；封装 SID == 对端 End.DT4；BE ping 10/10；TE ping 10/10、P End SID 计数 0→20、抓包外层目的=P End SID 带 SRH；TE 故障回退 BE 后业务不断。

---

## 五、双机组网与打流（核心）

### 5.1 拓扑与编址

```
   虚机 A（192.168.6.220）              虚机 B（192.168.6.221）
 CE1 ── PE1 ═ link1 ═ P ══ link2（gretap 跨机隧道）══ PE2 ── CE2
10.10.1.10                                              10.20.1.10
```

| 网元 | LoopBack0 / IPv6 | locator | VPN / RT | RD |
| --- | --- | --- | --- | --- |
| PE1（A） | 1.1.1.1 / 2001:db8:ff::1 | 2001:db8:a::/64 | vpn1 / 100:1 | 1.1.1.1:1 |
| P（A） | 2.2.2.2 / 2001:db8:ff::2 | 2001:db8:c::/64（End SID 2001:db8:c::1） | — | — |
| PE2（B） | 3.3.3.3 / 2001:db8:ff::3 | 2001:db8:b::/64 | vpn1 / 100:1 | 3.3.3.3:1 |

底层 IS-IS level-2（IPv4+IPv6），PE1↔PE2 iBGP（LoopBack 建会话）只开 l2vpn evpn；Type-5 路由带 SRv6 SID；TE 用 color 101 的 SRv6-TE policy，段列表 `[P End SID, 对端 VPN SID]`。跨机 link2 用 gretap（协议 47），两机均已 `modprobe ip_gre`。

### 5.2 配置下发（华为命令，脚本 `cfg_pe`/`cfg_p`/`cfg_te`）

PE1 配置节选（A 侧 `cli-pe1.log`，原始命令）：

```
system-view
interface LoopBack0
 ip address 1.1.1.1 255.255.255.255
 ipv6 address 2001:db8:ff::1 128
interface GE0/0/0
 ip address 10.0.12.1 255.255.255.0
 ipv6 address 2001:db8:12::1 64
isis 1
 network-entity 49.0001.0000.0000.0001.00
 is-level level-2
 cost-style wide
segment-routing ipv6
 encapsulation source-address 2001:db8:ff::1
 locator MAIN ipv6-prefix 2001:db8:a:: 64 static 16
ip vpn-instance vpn1
 ipv4-family
  route-distinguisher 1.1.1.1:1
  vpn-target 100:1 both evpn
interface GE0/0/1
 ip binding vpn-instance vpn1
 ip address 10.10.1.1 255.255.255.0
bgp 100
 router-id 1.1.1.1
 peer 3.3.3.3 as-number 100
 peer 3.3.3.3 connect-interface LoopBack0
 l2vpn-family evpn
  peer 3.3.3.3 enable
  peer 3.3.3.3 advertise encap-type srv6
 ipv4-family vpn-instance vpn1
  import-route direct
  advertise l2vpn evpn
  segment-routing ipv6 locator MAIN evpn
  segment-routing ipv6 best-effort evpn
```

TE 配置（两侧）：

```
segment-routing ipv6
 segment-list SL-VIA-P
  index 10 sid ipv6 2001:db8:c::1
 srv6-te policy TO-PEER endpoint <对端 LoopBack IPv6> color 101
  candidate-path preference 100
   segment-list SL-VIA-P
route-policy C101 permit node 10
 apply extcommunity color 0:101
ip vpn-instance vpn1
 ipv4-family
  import route-policy C101 evpn
```

PE2（B 侧）对称：LoopBack 3.3.3.3 / 2001:db8:ff::3，locator 2001:db8:b::/64，RD 3.3.3.3:1，peer 1.1.1.1，GE0/0/0 10.0.23.3 / 2001:db8:23::3。

### 5.3 BE 打流

| 项 | A → B（vm-a test-be） | B → A（vm-b test-be） |
| --- | --- | --- |
| 结果 | PASS 10 / FAIL 0 | PASS 8 / FAIL 0 |
| IS-IS / locator / EVPN | 全 Up / 学到 / Established | 同 |
| VRF 路由 | `10.20.1.0/24` 带 seg6 | `10.10.1.0/24` 带 seg6 |
| CE 打流 | `ce1 ping 10.20.1.10 20/20`，0% 丢包 | `ce2 ping 10.10.1.10 20/20`，0% 丢包 |
| 封装用对端 VPN SID | `2001:db8:b:0:100::` | `2001:db8:a:0:100::` |
| 本端 End.DT4 | `2001:db8:a:0:100::` | `2001:db8:b:0:100::` |
| steering | `vpn1 10.20.1.0/24 path=be BSID=fdff:ffff:ffff::1 seg=[2001:db8:b:0:100::]` | 对称 |

**SID 交叉核对通过**：A 封装用的 SID = B 的 End.DT4（`2001:db8:b:0:100::`）；B 封装用的 = A 的 End.DT4（`2001:db8:a:0:100::`）。两端 VPP `show sr localsids` 显示 DT4 Table=1001，Good traffic 分别为 111 / 44 包。

### 5.4 TE 打流 + 抓包 + 故障回退

| 项 | A → B（vm-a test-te） | B → A（vm-b test-te） |
| --- | --- | --- |
| 结果 | PASS 21 / FAIL 0 | PASS 13 / FAIL 0 |
| policy | `TO-PEER` endpoint 2001:db8:ff::3 color 101 State Up，segment-list `2001:db8:c::1` | endpoint 2001:db8:ff::1，对称 |
| vpn1 路由 | `path=te BSID=fdff:ffff:ffff::2 seg=[2001:db8:c::1, 2001:db8:b:0:100::]` | `BSID=...::4 seg=[2001:db8:c::1, 2001:db8:a:0:100::]` |
| VPP 首段 | `show sr policies` 首段为 P End SID `2001:db8:c::1` | 同 |
| CE 打流 | `ce1 ping 10.20.1.10 20/20` | `ce2 ping 10.10.1.10 20/20` |
| P End SID 计数 | 0 → 44（≥20，证明流量确实经 P） | — |
| 抓包 | `te-link1.pcap` 外层目的 `2001:db8:c::1`，SRH `segleft=1` | — |
| 故障回退 | 撤 P locator → 回退 BE（1s）ping 10/10；恢复 → 回 TE（27s）ping 10/10 | — |

抓包原文（`te-link1.txt`，A 侧 link1）：

```
IP6 2001:db8:ff::1 > 2001:db8:c::1: RT6 (len=4, type=4, segleft=1,
  [0]2001:db8:b:0:100::, [1]2001:db8:c::1)
  IP 10.10.1.10 > 10.20.1.10: ICMP echo request
IP6 2001:db8:ff::3 > 2001:db8:a:0:100::: RT6 (segleft=0,
  [0]2001:db8:a:0:100::, [1]2001:db8:c::1)
  IP 10.20.1.10 > 10.10.1.10: ICMP echo reply
```

外层目的为 P 的 End SID 并带 SRH（符合 TE），内层为 CE 间 ICMP，双向对称。

---

## 六、判定核对（方案第 6 节）

| 判定项 | 证据 | 结论 |
| --- | --- | --- |
| 安装 | 两机 install.log；三个合一组件存在；zebra=ARM aarch64 | PASS |
| 单机三网元 | lab-A/B.log + 两个证据包，PASS 34 FAIL 0 | PASS |
| 底层 | 2vm-*-be.log：IS-IS Up、对端 locator 学到 | PASS |
| 控制面 | state-*.txt：双向 Type-5、RT 100:1、VRF 路由带 seg6 | PASS |
| SID 一致 | 两侧 be.log SID 行 + vpp localsids：A 封装=B 的 End.DT4，Table=1001 | PASS |
| BE 数据面 | ping 20/20 0% 丢包，End.DT4 Good traffic 增加 | PASS |
| TE 数据面 | ping 20/20，P End SID 计数 0→44，抓包外层目的=2001:db8:c::1 带 SRH | PASS |
| TE 回退 | 撤 locator 回退 BE 不断流（10/10），恢复回 TE（10/10） | PASS |
| 进程健康 | 证据包 proc-*.txt：zebra/bgpd/isisd/bfdd/staticd 均在，无 `Received signal` | PASS（修复后） |

---

## 七、证据清单

| 文件 | 位置 |
| --- | --- |
| 安装日志 | 两机 `/root/install.log` |
| 单机自测日志 | 两机 `/root/lab-A.log`、`/root/lab-B.log` |
| 单机证据包 | `/opt/whitebox-ne/build/evidence-lab-ubuntu-20261211-082157.tar.gz`（A）、`...-082355.tar.gz`（B） |
| 双机 setup/BE/TE 日志 | 两机 `/root/2vm-{A,B}-{setup,be,te,test-te}.log` |
| 双机证据包 | `evidence-2vm-vm-a-ubuntu-20261211-082651.tar.gz`、`evidence-2vm-vm-b-ubuntu-20261211-082653.tar.gz` |
| 抓包 | 证据包内 `te-link1.pcap` / `te-link1.txt` |

---

## 八、结论与遗留

1. **双机 ARM64 真机上 L3EVPN over SRv6 的 BE/TE 转发、SID 一致性、TE 故障回退均验证通过**，含逐包打流与抓包证据，达到方案判定标准。
2. 测试过程暴露 3 个必须在正式版本中修复的问题（第二章）：VCL 路径架构硬编码、`--limit-fds` 不足、frrvty 组归属。本次仅在测试环境绕过并验证；**仓库代码尚未修改**，需由开发方合入后重新出包复测。
3. 未覆盖：二层 EVPN / Type-2 MAC、安全版、线速性能、长稳（本轮为功能验证）。
4. 按方案 4.5，测试完成后可在两机执行 `sudo ./scripts/srv6-evpn-2vm.sh vm-{a,b} clean` 收尾（本次保留现场以便复查，登录与查询方法见第九章）。

---

## 九、如何登录设备与查询复核（现场复查手册）

> 本章所有命令均于 2026-12-11 16:46–16:53 在两机实跑验证，输出与本报告一致，可直接复制。

### 9.1 登录

| 项 | 值 |
| --- | --- |
| 虚机 A（PE1 / P） | `192.168.6.220` |
| 虚机 B（PE2） | `192.168.6.221` |
| 账号 / 密码 | `root` / （内网交接单提供，不写入代码库） |
| 认证 | SSH 密码认证，22 端口开放 |

```bash
# 交互式（提示输密码）
ssh -o StrictHostKeyChecking=no root@192.168.6.220
ssh -o StrictHostKeyChecking=no root@192.168.6.221

# 本地免交互执行单条命令（macOS 自带 expect，无 sshpass）
expect /tmp/wb_rex.exp 192.168.6.220 'vtysh -N pe1 -c "show bgp l2vpn evpn"'

# 配免密（可选）：ssh-copy-id root@192.168.6.220 后直接 ssh
```

#### 9.1.1 登录网元（第二层，与登录设备不是一回事）

**设备是 220/221 物理机；网元是机上跑的逻辑实例（PE1 / P / PE2 / CE）**。网元没有独立 SSH 端口和登录 IP，不能 `ssh` 进去——必须先 SSH 登录设备，再在本机"进入"网元。合一模式下每个网元拆成两个 netns：

| netns | 承载 | 进入后能看到 |
| --- | --- | --- |
| `pe1` / `p1` / `pe2`（数据面） | VPP、业务接口 | `ge000`、`ge001`、`gretap0` |
| `pe1-cp` / `p1-cp` / `pe2-cp`（控制面） | FRR daemon | `zebra` / `bgpd` / `isisd` |
| `ce1` / `ce2` | 模拟客户侧 CE | 业务 IP `10.10.1.10` / `10.20.1.10` |
| `whitebox-host` | 宿主机对接 | 跨机链路 |

四种"登录网元"的方式，按贴近真实设备的程度排序：

```bash
# ① 华为风格 CLI（最贴近"登录网元"，需 PYTHONPATH）
cd /opt/whitebox-ne
PYTHONPATH=/opt/whitebox-ne/src necli --name pe1 -c "display bgp evpn all routing-table"
PYTHONPATH=/opt/whitebox-ne/src necli --name pe1 \
  -c "display ip routing-table vpn-instance vpn1" -c "display segment-routing ipv6 local-sid"

# ② 进控制面 netns，交互式 vtysh（等同登录设备后的 FRR 命令行）
ip netns exec pe1-cp vtysh -N pe1          # 进去后敲 show bgp l2vpn evpn / show running-config
ip netns exec pe2-cp vtysh -N pe2          # 221 侧

# ③ 进数据面 netns，交互式 VPP CLI
ip netns exec pe1 vppctl -s /run/vpp/pe1.sock     # 进去后敲 show sr localsids / show interface

# ④ 直接进任意 netns 的 shell（排查用）
ip netns exec pe1 bash                     # 数据面
ip netns exec pe1-cp bash                  # 控制面
ip netns exec ce1 bash                     # CE 侧，可 ping 业务地址
```

实例名对照（**进错实例会查不到数据**）：

| 设备 | 网元 | 实例名 | 数据面 socket |
| --- | --- | --- | --- |
| 220 | PE1（A 侧） | `pe1` / `pe1-cp` | `/run/vpp/pe1.sock` |
| 220 | P（中间节点） | `p1` / `p1-cp` | `/run/vpp/p1.sock` |
| 220 | CE1 | `ce1` | — |
| 221 | PE2（B 侧） | `pe2` / `pe2-cp` | `/run/vpp/pe2.sock` |
| 221 | CE2 | `ce2` | — |

实测（16:55）：`ip netns exec ce1 ping -c 2 10.20.1.10` → `2 received, 0% packet loss, rtt 8.9–10.0ms`；221 侧 `ce2 ping 10.10.1.10` 同样 0% 丢包。即业务面当前仍通，登录网元后可直接复测打流。

> 注意：`vtysh -N pe1` 在设备全局 namespace 直接执行也能连通（socket 全局可见），但**要模拟"登录到网元"应在 `pe1-cp` netns 内执行**，两者看到的接口视图不同。

登录后工作目录建议 `cd /opt/whitebox-ne`。**三套查询入口各自独立，不能混用**：

| 入口 | 作用 | 实例参数 |
| --- | --- | --- |
| `necli`（华为风格 CLI） | 看业务配置/路由 | `--name pe1` / `p1` / `pe2` |
| `vtysh`（FRR 原生） | 看 BGP / IS-IS / SRv6 locator | `-N pe1` / `p1` / `pe2` |
| `vppctl`（VPP 数据面） | 看 localsid / 接口 / SR policy | `-s /run/vpp/pe1.sock` 等 |

### 9.2 三个必踩的坑（实测）

1. **`necli` 必须带 PYTHONPATH**，否则报 `ModuleNotFoundError: No module named 'ge_ne'`：
   ```bash
   cd /opt/whitebox-ne && PYTHONPATH=/opt/whitebox-ne/src necli --name pe1 -c "display bgp evpn all routing-table"
   ```
2. **`vtysh` 必须带 `-N <实例名>`**，否则连的是全局 socket，报 `failed to connect to any daemons`。
3. **VPP 进程名是 `vpp_main` 不是 `vpp`**；`ps -eo comm | grep ^vpp$` 会误判为 0。用 `ps -eo comm,args | grep "vpp -c"` 查。

另：`show bgp ipv4 vpn` 返回 `No BGP prefixes displayed` 是**正常**的——本次走 `l2vpn evpn` Type-5，不是 VPNv4，不要据此判断失败。

### 9.3 FRR 控制面查询（vtysh）

```bash
# 220 / PE1
vtysh -N pe1 -c "show bgp l2vpn evpn summary"       # 邻居 3.3.3.3，Established
vtysh -N pe1 -c "show bgp l2vpn evpn"                # Type-5：本地 10.10.1.0/24、远端 10.20.1.0/24，RT 100:1
vtysh -N pe1 -c "show ip route vrf vpn1"             # B> 10.20.1.0/24 via 2001:db8:ff::3，seg6 2001:db8:b:0:100::
vtysh -N pe1 -c "show segment-routing srv6 locator"  # MAIN 2001:db8:a::/64 Up
vtysh -N pe1 -c "show running-config"                # 全量配置（BGP/IS-IS/SRv6/VRF）

# 221 / PE2（实例名换成 pe2）
vtysh -N pe2 -c "show bgp l2vpn evpn"
vtysh -N pe2 -c "show ip route vrf vpn1"
```

实测关键输出（220）：`B> 10.20.1.0/24 [200/0] via 2001:db8:ff::3 (vrf default) (recursive), label 4096, seg6 2001:db8:b:0:100::`。

### 9.4 VPP 数据面查询（vppctl）

```bash
# 220 / PE1 + P
vppctl -s /run/vpp/pe1.sock show sr localsids
vppctl -s /run/vpp/pe1.sock show interface
vppctl -s /run/vpp/pe1.sock show sr policies

# 221 / PE2
vppctl -s /run/vpp/pe2.sock show sr localsids
```

实测输出：

| 项 | 220（PE1） | 221（PE2） |
| --- | --- | --- |
| End.DT4 localsid | `2001:db8:a:0:100::/128`，Table 1001 | `2001:db8:b:0:100::/128`，Table 1001 |
| Good traffic | 111 packets / 9324 bytes | 112 packets / 9408 bytes |
| 接口 | `host-ge000`、`host-ge001` up | 同构 |
| SR policy（TE） | BSID `fdff:ffff:ffff::4`，段列表 `<2001:db8:c::1, 2001:db8:b:0:100::>`，weight 1 | 同构 |

> TE policy 在 FRR 侧用 `show sr-te policy` 会报 `pathd is not running`（本方案由 VPP 承担 steering），**必须在 VPP 侧查**。

### 9.5 归档证据包（不依赖现场是否存活）

两机证据在 `/opt/whitebox-ne/build/`，可**不解包直接查**：

```bash
cd /opt/whitebox-ne/build
EVA=evidence-2vm-vm-a-ubuntu-20261211-082651.tar.gz
EVB=evidence-2vm-vm-b-ubuntu-20261211-082653.tar.gz

tar tzf $EVA                                                          # 列全部文件
tar xzOf $EVA evidence-2vm-vm-a/report.txt | grep -E '^(PASS|FAIL)'     # 逐项判定
tar xzOf $EVA evidence-2vm-vm-a/te-link1.txt | head -3                  # TE 抓包文本
tar xzOf $EVA evidence-2vm-vm-a/cli-pe1.log | head -20                   # 华为命令原始下发记录
tar xzOf $EVA evidence-2vm-vm-a/state-pe1.txt                            # 控制面状态
tar xzOf $EVA evidence-2vm-vm-a/vpp-pe1.txt                               # VPP localsid/接口
```

抓包原文（打流实证）：

```
08:25:54.495209 2001:db8:ff::1 > 2001:db8:c::1: RT6 (segleft=1,
  [0]2001:db8:b:0:100::, [1]2001:db8:c::1)
  10.10.1.10 > 10.20.1.10: ICMP echo request, seq 1
```

外层目的 = P End SID `2001:db8:c::1`，SRH 段列表 = `[对端 VPN SID, P End SID]`，内层为 CE1→CE2 的 ICMP，即 TE 封装生效。

| 想复核什么 | 查哪里 |
| --- | --- |
| 逐项 PASS/FAIL | 证据包 `report.txt` |
| 设备全量配置 | 证据包 `cli-pe1.log` / `cli-pe2.log`，或现场 `show running-config` |
| 打流与抓包 | 证据包 `te-link1.txt` / `te-link1.pcap`、`report.txt` 的 `ping 20/20` |
| TE 故障回退 | 证据包 `report.txt` 的 `回退 BE 10/10` / `回到 TE 10/10` |
| 现场实时状态 | 9.3 / 9.4 的 `vtysh` / `vppctl` 命令 |

### 9.6 现场当前状态（16:53 复采）

两机**环境仍存活、可直接登录复查**：netns 为 `pe1 / p1 / ce1 / pe1-cp / p1-cp / whitebox-host`（A）与 `pe2 / ce2 / pe2-cp / whitebox-host`（B）；VPP 进程 220 两个（pe1、p1）、221 一个（pe2），进程名 `vpp_main`；FRR daemon 均在。BGP EVPN 邻居 Established（Up/Down 00:25:30），Type-5 路由、VRF seg6 路由、End.DT4 localsid 及计数均与报告一致。
