# 二层：802.1Q 与 EVPN Type-2

三层 L3VPN over SRv6 见 `docs/跨主机L3VPN-SRv6.md`。这里是同一套网元上的二层。

这台实验内核没有 `vlan`、`bridge`、`vxlan` 设备类型。802.1Q 由 VPP 子接口打标签，Type-2 MAC 由 FRR `bgp local-mac` 注入。不要把「内核桥学到 MAC」写成已经实现。

## VLAN 子接口

```text
interface GE0/0/0.100
 dot1q termination vid 100
 ip address 10.1.100.1 255.255.255.0
```

数据面会执行 `create sub-interfaces` 和 `set interface state … up`。本机构建的 VPP 26.10 在 `set interface l2 bridge` 里走到 `set_int_l2_mode` 后进程退出，所以出厂配置不发这条命令。VLAN 互通用子接口上的 IP，不依赖桥域。

本机检查（两个 64M VPP，只开 af_packet）：

```bash
sudo ./scripts/vlan-vpp-lab.sh
```

通过时 A 侧 `ping 10.1.100.2` 能从 VLAN 100 的子接口到达 B。

## EVPN 二层（Type-2）

```text
bgp 65001
 router-id 10.0.0.1
evpn vni 100 rd 65001:100 rt 65001:100 mac 02:00:00:00:00:0a interface GE0/0/0.100
display evpn
```

FRR 收到 `address-family l2vpn evpn`、`advertise-all-vni`、`vni` 和 `route-target both`。这是 L2 VNI，不是 `ipv4 vpn`。

`bgp local-mac` 在 FRR 8.4 上要求该 VNI 已经是内核 VXLAN 活口。日志原文是 `VNI hash entry for VNI … not live at MACIP ADD`。本内核创建 vxlan 设备会返回 `Unknown device type`，所以这条命令不会把 MAC 写进 EVPN RIB。CLI 记下 MAC，但不调用会打崩 VPP 的 `l2fib`/`l2 bridge`。验收看 EVPN 邻居和 `show bgp l2vpn evpn vni` 里的 L2 VNI，不把空的 Type-2 表说成已经学到 MAC。

不依赖公网的控制面检查：

```bash
sudo ./scripts/l2vpn-local-lab.sh
```

通过时两边 `show bgp l2vpn evpn summary` 里对端不再是 Active/Idle，并且 `show bgp l2vpn evpn vni` 有该 L2 VNI、`Advertise All VNI flag: Enabled`。

## 和跳板 / Bot 的 WireGuard 一起用

Underlay 仍然是 `fd00:c::1` 与 `fd00:c::2`，并且 `wg0` 上要有 `fe80::`。三层邻居已经 Established 时，再下发二层，地址族可以并存。

跳板容器 `cpe-a`：

```bash
docker exec cpe-a python3 -m ge_ne.l2vpn apply --instance cpe-a \
  --local-asn 65001 --peer-asn 65002 \
  --local-v6 fd00:c::1 --peer-v6 fd00:c::2 \
  --vni 100 --rd 65001:100 --rt 65001:100 --mac 02:00:00:00:00:0a
```

Bot 容器 `cpe-b` 把 ASN、地址和 MAC 对调（MAC `02:00:00:00:00:0b`，RD `65002:100`，RT 仍是 `65001:100`）。

检查：

```bash
docker exec cpe-a python3 -m ge_ne.l2vpn check --instance cpe-a \
  --local-v6 fd00:c::1 --peer-v6 fd00:c::2 \
  --mac 02:00:00:00:00:0b --vni 100
```

跨机的二层数据面没有走 Linux VXLAN：低内存 core 插件集不加载 `vxlan_plugin.so`，内核也没有 vxlan。本轮验收是 Type-2 控制面，加上本机 VPP 子接口互通。

## SRv6 policy 与 localsid

Bot 的 FRR locator 改成 `2001:db8:b::/64` 之后，出厂 VPP SID 可能还停在 `2001:db8:a::`。`python3 -m ge_ne.l3vpn apply` 在 FRR 成功后会按 locator 重装 `end.dt4` / `end.dt6`。CLI 里再次执行 `locator … prefix` 也会迁移已经装过的 opcode。

在 VPP 套接字上查看一条 policy：

```bash
sudo ./scripts/srv6-policy-check.sh /run/vpp/cpe-a.sock
```

容器内套接字路径与 `NE_NAME` 相同。通过时 `show sr policies` 含 binding SID。

## 安全版双节点

约 1.6G 内存不能把两个安全版都开成 512M 全量插件。低内存组合是：

```bash
sudo ./scripts/jump-dual-security.sh
```

每实例堆 64M、core 插件、`NE_FRR_MINIMAL=1`。管理口 A 为 TCP 8787，B 为 TCP 18081，零信任分别映射 18443 和 28443。core 没有 nat 插件时，NAT 记在引擎里，启动不中断。要 VPP 上的 NAT66/IPsec，用单实例 `NE_VPP_PLUGINS=full` 且堆 **512M**。256M full 在 `l2fib_table_init` 会 OOM，所以出厂子接口不进入桥域。
