# 跨主机三层：L3VPN over SRv6 BE

## 同一跳板上的双实例

可以在阿里云跳板这一台机器上起两个容器做 EVPN L3VPN over SRv6。内存约 1.6G，所以每个实例 VPP 堆 **64M**、只要核心插件、只建 2 个口。管理口 A 用 TCP **8787**，B 用 TCP **18081**，都不要用 8081。

```bash
cd /root/whitebox-ne
sudo docker build -f docker/Dockerfile.cpe -t whitebox-cpe:latest .
sudo ./scripts/jump-dual-l3vpn.sh
```

有 compose 插件时也可以 `docker compose -f docker-compose.dual.yml up -d`，然后仍用上面的脚本做互联和检查；脚本本身用 `docker run`，不依赖插件。

通过时两边 `show bgp ipv4 vpn` 都有对端 IPv4 前缀，并且输出里有 `sid=`。`vppctl show sr localsids` 能看到 End.DT4。这是三层 VPN，不是 MAC EVPN。

## 两台机器

日常也可以一台跳板加一台 Bot。跳板日常只留 1 个实例（堆 128M）；上面的双实例是专门的联调。

| 节点 | 机器 | 内存 | 启动 | 管理口 |
| --- | --- | --- | --- | --- |
| A | 阿里云跳板 `59.110.34.246`。代码在 `/root/whitebox-ne`。已有 4G swap、Docker 24.0.9 和 compose 插件。物理内存约 1.6G | `node-jump.sh`：堆 **64M**、`NE_VPP_PLUGINS=core`、`NE_FRR_MINIMAL=1`、`--network host`。双实例用 `jump-dual-l3vpn.sh`，每实例 64M | `NE_PROFILE=routing` | host 网络时管理 HTTPS 在宿主机 **TCP 8080**。不要用 **8081**。端口映射模式才用 8787 |
| B | Bot 电脑，另一台 Linux，可装 Docker | 路由版对打：堆 **128M**、core、`NE_FRR_MINIMAL=1`、`--network host`。安全版默认堆 **512M**、全量插件 | `NE_PROFILE=routing`，需要安全功能再用 `security` | 路由版同样是宿主机 **8080**。安全版映射 **18081**，不是 8081 |

跳板到不了 Bot 内网。Bot 可以 SSH 到跳板。两边都没有全局 IPv6。SRv6 的 underlay 用隧道里的 IPv6。

## 互通前提

1. Bot 能访问跳板公网 IP 的 SSH（已通）。
2. 跳板安全组另放行一条 **Bot → 跳板** 的入方向：
   - WireGuard：跳板监听 **UDP 8887**。Bot 主动连 `59.110.34.246:8887`。不要用 UDP 51820。
   - **TCP 8787** 是跳板管理/备用映射（容器 8080 映射到 8787）。安全版 Web 仍避开 8081；Bot 上若 18081 被占，再改用 8787。
3. 隧道内地址：跳板 `fd00:c::1/64`，Bot `fd00:c::2/64`。
4. Locator 走隧道：`2001:db8:a::/64` 在跳板，`2001:db8:b::/64` 在 Bot，经 `fd00:c::` 互指。
5. BGP 用这条 IPv6 建邻居，地址族是 **ipv4 vpn**（三层 VPN 前缀）加上 EVPN 里的 `advertise ipv4 unicast`（Type-5 三层前缀）。验收不看 MAC/Type-2。
6. `wg0` 必须有 IPv6 link-local：跳板 `fe80::1/64`，Bot `fe80::2/64`。没有它时 FRR 报 `nexthop_set failed`，BGP 建不起来。`wg-underlay.sh` 会写进 `Address` 并再执行一次 `ip -6 addr replace`。已有隧道时不要 down/up，只补这一条地址。
7. 跨机容器用 `--network host`，FRR 才能绑到宿主机的 `wg0`。同一台机器上的双容器仍用端口映射，不要两个实例同时 host 网络抢 179/8080。

## 启动

跳板（只此一个）：

```bash
cd /root/whitebox-ne
sudo ./scripts/node-jump.sh
```

Bot：

```bash
sudo docker build -f docker/Dockerfile.cpe -t whitebox-cpe:latest .
sudo ./scripts/node-bot.sh routing
# 需要安全模块时：sudo ./scripts/node-bot.sh security
# 安全版管理口是宿主机 18081
```

## 隧道

两边各生成一次密钥，把打印出的公钥写到对端 `/etc/wireguard/peer.pub`，再执行：

```bash
# 跳板，监听 UDP 8887
sudo ./scripts/wg-underlay.sh jump

# Bot 主动连 59.110.34.246:8887
sudo ./scripts/wg-underlay.sh bot
```

隧道起来后，`ip -6 addr show dev wg0` 应同时看到全局地址（跳板 `fd00:c::1/64` 或 Bot `fd00:c::2/64`）和 link-local（`fe80::1/64` 或 `fe80::2/64`）。`ping -6 -c 1 fd00:c::对方` 通，这才是 SRv6 的 IPv6 underlay。

期望：`ip -6 addr show dev wg0` 能看到 `fd00:c::1` 或 `fd00:c::2`，`ping -6 -c 1 fd00:c::对方` 通。

## 三层 VPN

跳板：

```bash
sudo python3 -m ge_ne.l3vpn apply --instance cpe-a \
  --local-asn 65001 --peer-asn 65002 --router-id 10.0.0.1 \
  --local-v6 fd00:c::1 --peer-v6 fd00:c::2 \
  --locator-prefix 2001:db8:a::/64 --rd 65001:1 --rt 65001:1 \
  --local-prefix 10.10.1.0/24
```

Bot 容器内（实例名 `cpe-b`）：

```bash
sudo docker exec cpe-b python3 -m ge_ne.l3vpn apply --instance cpe-b \
  --local-asn 65002 --peer-asn 65001 --router-id 10.0.0.2 \
  --local-v6 fd00:c::2 --peer-v6 fd00:c::1 \
  --locator-prefix 2001:db8:b::/64 --rd 65002:1 --rt 65001:1 \
  --local-prefix 10.20.1.0/24
```

两端 RT 都是 `65001:1`，所以 VRF 会进口对端的 IPv4 前缀。`sid vpn export auto` 把 SRv6 SID 挂到这条三层 VPN 路由上。

## 三层验收

在跳板上：

```bash
sudo python3 -m ge_ne.l3vpn check --instance cpe-a \
  --local-v6 fd00:c::1 --peer-v6 fd00:c::2 \
  --locator-prefix 2001:db8:a::/64 \
  --local-prefix 10.10.1.0/24 --remote-prefix 10.20.1.0/24
```

期望同时满足：

1. `ping -6 fd00:c::2` 通（隧道 IPv6）。
2. `show bgp ipv4 vpn` 里有对端三层前缀，并且是最优路径，带 `sid=`。跳板看 Bot 时应类似：

```text
Route Distinguisher: 65002:1
*> 10.20.1.0/24     10.0.0.2                 0             0 65002 i
    UN=10.0.0.2 EC{65001:1} label=8192 sid=2001:db8:b:: sid_structure=[40,24,16,0] type=bgp, subtype=0
```

这是 IPv4 VPN 前缀加重叠的 SRv6 SID，不是 EVPN Type-2 MAC。
3. 内核有 VRF 时，`show ip route vrf vpn1` / `show bgp vrf vpn1 ipv4` 里也有 `10.20.1.0/24`。没有 VRF 模块时，这一条会显示 `VRF vpn1 not active`，三层验收以上面的 VPN RIB 为准。
4. `show running-config` 含 `address-family ipv4 vpn`、`export vpn`、`sid vpn export auto`、`advertise ipv4 unicast`。
5. 不要用只出现 MAC/Type-2 当作通过。

Bot 上把 `--remote-prefix` 换成 `10.10.1.0/24`，`--instance cpe-b`。

本机可先跑不依赖公网的控制面检查：`sudo ./scripts/l3vpn-local-lab.sh`。通过时两边 VRF BGP 表都有对方的 IPv4 前缀。

## 低内存（约 1.6G 跳板）

2026-12-08 跨机控制面是按下面这组参数跑通的：跳板 `cpe-a` 堆 64M，Bot `cpe-b` 堆 128M，两边都是 routing、`NE_VPP_PLUGINS=core`、`NE_FRR_MINIMAL=1`、`NE_PORT_COUNT=2`、`--network host`。两边 `show bgp ipv4 vpn` 都有对端前缀且带 `sid=`（跳板看到 `10.20.1.0/24 ... sid=2001:db8:b::`，Bot 看到 `10.10.1.0/24 ... sid=2001:db8:a::`）。`ge_ne.l3vpn check` 两边退出码 0。

- **core 不能是空插件目录。** 空目录时 `create host-interface` 不存在。core 关闭默认插件，只启用 `af_packet_plugin.so` 和 `policer_plugin.so`。SRv6 的 End.DT 在 VPP 主程序里，不靠插件。
- **`NE_FRR_MINIMAL=1`** 只启动 zebra、staticd、bgpd。把 ospfd/isisd/bfdd 一起拉起来会在 1.6G 上把内存打满。这时出厂配置不再下发 OSPF、ISIS、BFD、RIP；静态路由、BGP、VRF、SRv6 locator 仍下发。
- **出厂 `qos car` 保留。** policer 插件在时会下发到 VPP。CLI 不存在时只记在引擎里并继续启动，不把整段初始配置打失败。
- 跳板若 IPv6 被关掉或 overcommit 很紧，先执行 `sysctl -w vm.overcommit_memory=1` 和 `sysctl -w net.ipv6.conf.all.disable_ipv6=0`。`node-jump.sh` 会写入 `/etc/sysctl.d/99-whitebox-cpe.conf`。
- `l3vpn apply` 会按本端 locator 重装 VPP `end.dt4` / `end.dt6`。Bot 使用 `2001:db8:b::/64` 时，localsid 不再停在出厂的 `2001:db8:a::`。套接字不存在时只跳过这一步，三层 BGP 检查照常。
- 二层 VLAN 与 EVPN Type-2、SRv6 policy 查看、安全版双实例，见 `docs/二层EVPN.md`。

## 和单机 compose 的差别

`docker-compose.cpe.yml` 仍是一台机器上的单个 profile。跳板上只 `--profile routing`。不要在跳板同时起 routing 和 security。安全版给 Bot 用，宿主机端口 18081。
