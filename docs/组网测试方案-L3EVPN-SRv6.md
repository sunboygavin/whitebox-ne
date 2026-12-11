# 组网测试方案：L3EVPN over SRv6（BE / TE），两台 ARM64 虚机

本文给执行测试的人（或内网 AI）照抄执行。**不需要理解原理，也不要自己判断“算不算通过”**：每一步照抄命令，把输出和证据包原样交回，由开发方核对。

- 被测：whitebox-ne 合一模式（FRR + VPP，cpbridge），华为命令配置。
- 核心功能：L3EVPN（EVPN Type-5 路由）over SRv6，两种转发方式：
  - **BE**：PE 直接把用户报文封装到对端的 VPN SID。
  - **TE**：按颜色 101 匹配 SRv6-TE policy，报文先经过 P 节点的 End SID，再到对端 VPN SID。
- 不测：二层 EVPN、安全版、线速性能。

---

## 0. 执行规则（必须遵守）

1. 每条命令前面标了在哪台机器执行：**【A】** = 虚机 A，**【B】** = 虚机 B。标【A】的不要在 B 上执行。
2. 命令整段复制粘贴，不要改。需要替换的只有 `<A的IP>`、`<B的IP>` 两处，第 1 步会告诉你值从哪里来。
3. 每一步后面有“应看到”。看到的和写的不一样时：**不要尝试修复，不要改脚本**，执行该步“不对时”里的命令，把输出和本步的全部输出一起交回，然后继续做后面能做的步骤。
4. 所有输出都要保留（终端全部复制到一个文本文件），最后连同第 7 步列出的文件一起交回。

---

## 1. 准备两台虚机

要求：Ubuntu 24.04，**aarch64（ARM64）**，每台 ≥ 4 GB 内存、≥ 2 核、≥ 5 GB 空闲磁盘，有 root（sudo）。两台之间 IP 互通。

【A】【B】两台都执行：

```bash
uname -m
grep PRETTY_NAME /etc/os-release
free -g | head -2
ip -br addr
```

应看到：第一行 `aarch64`；第二行含 `Ubuntu 24.04`；内存 total ≥ 4。

记下两台虚机互通用的 IP（`ip -br addr` 里与对方同网段的那个，例如 192.168.6.220 / 192.168.6.221），下文分别写作 `<A的IP>`、`<B的IP>`。

【A】执行（把 `<B的IP>` 换成真实地址）：

```bash
ping -c 3 <B的IP>
```

应看到：`3 received`。不对时：把 `ip -br addr`、`ip route` 输出交回，停止测试。

**如果这两台机器上还跑着上一次测试的容器 cpe-a / cpe-b**（`docker ps` 能看到），先停掉，避免混淆：

```bash
sudo docker ps --format '{{.Names}}'
sudo docker stop cpe-a cpe-b 2>/dev/null; true
```

---

## 2. 安装离线包（两台都做）

离线包文件名：`whitebox-ne-offline-<版本>-arm64.tar.gz`，同目录有 `.sha256` 文件。把这两个文件拷到两台虚机的 `/root/`（用 scp 或 U 盘均可）。

【A】【B】两台都执行：

```bash
cd /root
sha256sum -c whitebox-ne-offline-*-arm64.tar.gz.sha256
tar xzf whitebox-ne-offline-*-arm64.tar.gz
cd whitebox-ne-offline-*-arm64
cat ARCH VERSION
sudo ./install.sh check
sudo ./install.sh host 2>&1 | tee /root/install.log
```

应看到：
- `sha256sum -c` 输出 `OK`；
- `cat ARCH` 输出 `arm64`；
- `install.sh check` 最后一行 `架构 arm64，版本 …，校验通过`；
- `install.sh host` 输出里有 `zebra version 8.4.4`、`vpp v26.10`，最后几行以 `已安装到 /usr` 开头。

不对时：交回 `/root/install.log`，以及 `dpkg -l | grep -E 'vpp|frr|libyang'` 的输出。

安装后自检：

```bash
ls -l /usr/lib/frr/modules/zebra_vpp.so /usr/lib/frr/libcpb_shim.so /usr/lib/aarch64-linux-gnu/vpp_plugins/cpbridge_plugin.so
file /usr/lib/frr/zebra
```

应看到：三个文件都存在；`file` 输出含 `ARM aarch64`。

---

## 3. 单机自测（两台都做，各约 5 分钟）

在一台虚机上起 3 个网元（PE1、P、PE2），跑完整的 BE / TE / 故障回退测试。目的是先确认软件在这台 ARM 机器上本身正常。

【A】执行：

```bash
cd /opt/whitebox-ne
sudo ./scripts/srv6-evpn-lab.sh 2>&1 | tee /root/lab-A.log
```

【B】执行（A 跑完后再跑，或同时跑都可以）：

```bash
cd /opt/whitebox-ne
sudo ./scripts/srv6-evpn-lab.sh 2>&1 | tee /root/lab-B.log
```

应看到：最后有一行 `===== 结果：PASS 34 FAIL 0 =====`，下一行 `证据包：/opt/whitebox-ne/build/evidence-lab-<主机名>-<时间>.tar.gz`。

不对时：不要重跑多次，直接把 `/root/lab-A.log`（或 B）和那个证据包交回。若是 `启动` 就失败，再执行下面命令把输出交回：

```bash
tail -50 /opt/whitebox-ne/build/evidence-lab/start-*.log
ls /var/log/whitebox/
tail -30 /var/log/whitebox/pe1/vpp.log /var/log/whitebox/pe1/zebra.log
```

---

## 3A. 管理面与运维面验收（只在【A】做，约 5 分钟）

第 3 步结束后网元已被清掉。这一步重新起三网元并**保留**，然后检查：华为命令行全量审计、SSH 登录命令行、NETCONF、
SNMP（v2c/v3）、Trap、Syslog、NTP、VPN 内 ping/tracert。所有工具都在离线包里，不需要外网。

【A】执行（一条一条照抄）：

```bash
cd /opt/whitebox-ne
sudo ./scripts/srv6-evpn-lab.sh --keep 2>&1 | tail -3 | tee /root/mgmt-lab.log
export PYTHONPATH=/opt/whitebox-ne/src
sudo -E python3 tests/live_mgmt.py --name pe1 2>&1 | tee /root/mgmt-A.log
sudo -E python3 tests/live_oam.py --name pe1 2>&1 | tee /root/oam-A.log
sudo -E python3 tools/audit_cli.py --name pe1 --out /root/audit-A.md 2>&1 | tail -5 | tee -a /root/oam-A.log
sudo necli --name pe1 -c "ping -vpn-instance vpn1 -c 5 10.20.1.10" -c "tracert -vpn-instance vpn1 10.20.1.10" \
  -c "display ip routing-table vpn-instance vpn1" -c "display bgp evpn all routing-table prefix-route" \
  -c "display interface brief" -c "display netconf session" 2>&1 | tee /root/display-A.log
sudo ./scripts/srv6-evpn-lab.sh --clean
```

应看到：
- `mgmt-lab.log` 里 `PASS 34 FAIL 0`；
- `mgmt-A.log` 最后一行 `===== 管理面结果：PASS 41 FAIL 0 =====`；
- `oam-A.log` 里 `===== 运维面结果：PASS 16 FAIL 0 =====`，以及审计汇总 `{'OK': 107, ... 'ERR': 2}` 左右；
- `display-A.log` 里 ping `5 packet(s) received`。

注意：
- 这一步会在宿主机上监听 TCP 2201（SSH 命令行）、8301（NETCONF）、UDP 16101（SNMP）、16201/15514（本机收 Trap/Syslog），
  端口被占用会失败，把输出交回即可。
- `live_oam.py` 会把 PE1 的 GE0/0/1 关掉 8 秒再打开（为了触发 Trap），期间 CE 业务中断属正常。
- `live_oam.py` 需要 `127.0.0.2:123`（本机起一个模拟 NTP 服务器），一般 Linux 都可用。
- 有 FAIL 不要改任何东西，把下面第 7 节新增的文件交回。

---

## 4. 两台虚机组网

拓扑（与单机自测相同，只是把 PE2 放到了虚机 B）：

```
            虚机 A                                      虚机 B
  CE1 ── PE1 ═ link1 ═ P ══════ link2（跨机隧道）══════ PE2 ── CE2
 10.10.1.10                                                   10.20.1.10
```

link2 在两台虚机之间用二层隧道（默认 GRE，IP 协议号 47）连接。如果两台机器之间有防火墙/安全组，需放通 **GRE（协议 47）**；放不通时第 4.1 步改用 VXLAN（UDP 4790）。

### 4.1 起网元并配置（两台都做）

【A】执行（`<B的IP>` 换成 B 的地址）：

```bash
cd /opt/whitebox-ne
sudo ./scripts/srv6-evpn-2vm.sh vm-a setup <B的IP> 2>&1 | tee /root/2vm-A-setup.log
```

【B】执行（`<A的IP>` 换成 A 的地址）：

```bash
cd /opt/whitebox-ne
sudo ./scripts/srv6-evpn-2vm.sh vm-b setup <A的IP> 2>&1 | tee /root/2vm-B-setup.log
```

应看到：A 的输出里有 `PASS pe1 启动`、`PASS p1 启动`、`PASS link2 隧道 l2tuna 已接入 lbr2a`、`PASS P 配置下发`、`PASS PE1 配置下发`；B 的输出里有 `PASS pe2 启动`、`PASS link2 隧道 l2tunb 已接入 lbr2b`、`PASS PE2 配置下发`。最后一行 `setup 完成：PASS n FAIL 0`。

不对时：
- 出现 `建 gretap 失败`：两台都先执行 `sudo ./scripts/srv6-evpn-2vm.sh <vm-a 或 vm-b> clean`，再在**两台**命令前加 `LINK2_MODE=vxlan`，例如 `sudo LINK2_MODE=vxlan ./scripts/srv6-evpn-2vm.sh vm-a setup <B的IP>`，重做 4.1。
- 其他失败：交回日志，继续 4.2。

### 4.2 BE 测试

两台都 setup 完成后，【A】执行：

```bash
sudo ./scripts/srv6-evpn-2vm.sh vm-a test-be 2>&1 | tee /root/2vm-A-be.log
```

然后【B】执行：

```bash
sudo ./scripts/srv6-evpn-2vm.sh vm-b test-be 2>&1 | tee /root/2vm-B-be.log
```

应看到（A，B 类似）：
- `PASS pe1 IS-IS 邻居 Up`、`PASS pe1 学到对端 locator`、`PASS pe1 BGP EVPN Established`、`PASS pe1 VRF 路由带 seg6`
- 一行 `pe1 封装用的对端 VPN SID：2001:db8:b:...`，一行 `本端 End.DT4：2001:db8:a:...`
- `PASS BE：ce1 ping 10.20.1.10 20/20`

B 的输出里对应 `封装用的对端 VPN SID：2001:db8:a:...` 和 `本端 End.DT4：2001:db8:b:...`。

**交叉核对（照抄，结果交回即可）**：A 输出的“对端 VPN SID”应等于 B 输出的“本端 End.DT4”，反之亦然。

【A】【B】都执行，把输出交回：

```bash
sudo necli --name pe1 -c "display bgp evpn all routing-table" -c "display ip routing-table vpn-instance vpn1" -c "display segment-routing ipv6 local-sid" -c "display srv6-te steering" 2>/dev/null
sudo necli --name pe2 -c "display bgp evpn all routing-table" -c "display ip routing-table vpn-instance vpn1" -c "display segment-routing ipv6 local-sid" -c "display srv6-te steering" 2>/dev/null
```
（A 上只有 pe1 的输出，B 上只有 pe2 的输出，另一条报错属正常。）

### 4.3 TE 测试

【A】【B】都执行：

```bash
sudo ./scripts/srv6-evpn-2vm.sh vm-a te 2>&1 | tee /root/2vm-A-te.log      # 只在 A
sudo ./scripts/srv6-evpn-2vm.sh vm-b te 2>&1 | tee /root/2vm-B-te.log      # 只在 B
```

应看到：A 有 `PASS pe1 TE 配置下发`，B 有 `PASS pe2 TE 配置下发`。

然后【A】执行（含流量和故障回退，约 3 分钟）：

```bash
sudo ./scripts/srv6-evpn-2vm.sh vm-a test-te 2>&1 | tee /root/2vm-A-test-te.log
```

应看到：
- `PASS pe1 policy Up`、`PASS pe1 vpn1 走 TE`、`PASS pe1 VPP policy 首段为 P 的 End SID`
- `PASS TE：ce1 ping 10.20.1.10 20/20`
- 一行 `P End SID 计数 X -> Y`，且 `PASS TE：P End SID 计数增加 >=20`
- `PASS TE：抓包外层目的 = P End SID`
- 故障回退：`PASS PE1 回退 BE`、`PASS 回退 BE：... 10/10`、`PASS PE1 回到 TE`、`PASS 回到 TE：... 10/10`

再【B】执行：

```bash
sudo ./scripts/srv6-evpn-2vm.sh vm-b test-te 2>&1 | tee /root/2vm-B-test-te.log
```

应看到：`PASS pe2 policy Up`、`PASS pe2 vpn1 走 TE`、`PASS TE（CE2->CE1）：ce2 ping 10.10.1.10 20/20`。

### 4.4 生成证据包

【A】【B】都执行：

```bash
sudo ./scripts/srv6-evpn-2vm.sh vm-a collect 2>&1 | tail -3     # 只在 A
sudo ./scripts/srv6-evpn-2vm.sh vm-b collect 2>&1 | tail -3     # 只在 B
```

应看到：`证据包：/opt/whitebox-ne/build/evidence-2vm-vm-a-<主机名>-<时间>.tar.gz`（B 是 vm-b）。

### 4.5 收尾（交回文件后再做）

```bash
sudo ./scripts/srv6-evpn-2vm.sh vm-a clean     # 只在 A
sudo ./scripts/srv6-evpn-2vm.sh vm-b clean     # 只在 B
```

---

## 5. （可选）手工看华为命令

任一台上，在单机自测时加 `--keep` 可保留环境手工查看：

```bash
cd /opt/whitebox-ne && sudo ./scripts/srv6-evpn-lab.sh --keep
sudo necli --name pe1
```

进入后可以试：`display ?`、`dis srv6-te pol`（缩写）、`system-view` → `segment-routing ipv6` → `?`。手工看完：`sudo ./scripts/srv6-evpn-lab.sh --clean`。

---

## 6. 判定标准（开发方核对用，执行方不需要判断）

| 项 | 证据 | 通过条件 |
| --- | --- | --- |
| 安装 | install.log | 架构 arm64，三个合一组件存在，无缺库 |
| 单机三网元 | lab-A.log / lab-B.log + 证据包 | PASS 34 FAIL 0 |
| 底层 | 2vm-*-be.log、state-*.txt | IS-IS Up，对端 locator 学到 |
| 控制面 | state-*.txt（show bgp l2vpn evpn route detail type prefix / json） | 双向 Type-5 路由，RT 100:1，VRF 路由带 seg6 |
| SID 一致 | 两边 be.log 的 SID 行，vpp-*.txt 的 `show sr localsids` | A 封装用的 SID = B 的 End.DT4，反之亦然；End.DT4 的 Table = 1001 |
| BE 数据面 | be.log ping 20/20，vpp-*.txt localsid 计数 | 0% 丢包，End.DT4 Good traffic 增加 |
| TE 数据面 | test-te.log，te-link1.pcap/txt | 0% 丢包，P End SID 计数增加 ≥ 20，抓包外层目的 = 2001:db8:c::1 且带 SRH（RT6 … segleft=1） |
| TE 回退 | test-te.log | 撤 P locator 后回退 BE 不断流，恢复后回到 TE |
| 管理面 | mgmt-A.log | PASS 41 FAIL 0（AAA、SSH 命令行、NETCONF 读写/candidate/锁/错误处理、权限级别） |
| 运维面 | oam-A.log | PASS 16 FAIL 0（SNMP v2c/v3 读 IF-MIB、Trap、Syslog、NTP） |
| 命令审计 | audit-A.md | 汇总里 ERR 只有 lldp、traffic policy 两条 |
| 进程健康 | 证据包里的 proc-*.txt | 每个网元 zebra/bgpd/isisd/bfdd/staticd 都在；`grep -l "Received signal"` 一行文件名都没有（有就是守护进程崩过） |

---

## 7. 交回清单

1. 全部终端输出（一个文本文件）。
2. `/root/install.log`（两台各一份，改名 install-A.log / install-B.log）。
3. `/root/lab-A.log`、`/root/lab-B.log`。
4. `/root/2vm-*.log`（A、B 各 3~4 个）。
5. 证据包：
   - `/opt/whitebox-ne/build/evidence-lab-*.tar.gz`（两台各一个）
   - `/opt/whitebox-ne/build/evidence-2vm-vm-a-*.tar.gz`（A）
   - `/opt/whitebox-ne/build/evidence-2vm-vm-b-*.tar.gz`（B）
6. 第 4.2 步交叉核对的两段 display 输出。
7. 第 3A 步：`/root/mgmt-lab.log`、`/root/mgmt-A.log`、`/root/oam-A.log`、`/root/audit-A.md`、`/root/display-A.log`。

---

## 8. 常见问题（照做即可）

| 现象 | 处理 |
| --- | --- |
| `install.sh check` 说架构不符 | 拿错了包。ARM 机器用 `*-arm64.tar.gz` |
| `建 gretap 失败` | 见 4.1“不对时”，改 `LINK2_MODE=vxlan` |
| 4.2 一直等 `IS-IS 邻居 Up` 超时 | 两台之间 GRE（或 UDP 4790）被防火墙挡了。执行 `sudo ufw status`、`sudo iptables -S | head -50`，输出交回 |
| ping 丢包但前面都 PASS | 交回证据包即可，不要改配置 |
| 脚本报 `需要 root` 或权限错误 | 命令前加 `sudo` |
| 想重做某一步 | 先 `clean`，再从 4.1 开始 |
