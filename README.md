# whitebox-ne：数联 CPE 虚拟化网元（FRR + VPP 合一）

同一套代码，用参数启动两个版本，对标 Excel **D 列「数联CPE」**：

- `NE_PROFILE=routing`：GE 基础款
- `NE_PROFILE=security`：GE 安全款，在路由能力上打开 IPsec、国密、NAT66/NAT64、零信任和内容安全

控制面是 FRR，转发面是 VPP，两者**合一**：VPP 发现接口并上报 FRR，协议报文经 VPP punt 节点与 unix socket 在两者之间收发，FRR 生成的表项由 zebra 经 VPP API 下发，不经过 Linux 内核协议栈。命令行是华为 VRP 风格，支持 `?` 在线帮助、Tab 补全和关键字缩写；FRR 的全部命令也能以华为形式输入。

核心业务 **L3EVPN over SRv6**（EVPN Type-5 携带 SRv6 SID，RFC 9252），两种转发：**BE**（直接封装到对端 VPN SID）与 **TE**（按颜色选 SRv6-TE policy，失效时回退 BE）。

## 快速开始

```bash
sudo ./scripts/install-deps.sh                    # VPP 26.10 + 编译合一组件（FRR 源码、zebra 模块、shim、VPP 插件）
sudo ./scripts/start-ne.sh routing cpe-routing     # 宿主机 netns 方式启动
sudo ./scripts/necli --name cpe-routing            # 进入华为风格命令行，? 查看帮助
sudo ./scripts/cpbridge-lab.sh                     # 双网元联调：OSPF/IS-IS/BFD/BGP、FIB、转发
sudo ./scripts/srv6-evpn-lab.sh                    # PE1—P—PE2：L3EVPN over SRv6 BE/TE、打流、抓包、TE 回退
```

离线安装（不需要外网，amd64 / arm64 各一个包）：

```bash
tar xzf whitebox-ne-offline-<版本>-arm64.tar.gz && cd whitebox-ne-offline-<版本>-arm64
sudo ./install.sh host          # 宿主机直装（多网元、组网测试）；或 sudo ./install.sh docker routing
```

容器方式：

```bash
docker compose -f docker-compose.cpe.yml --profile routing up -d --build
docker exec -it cpe-routing python3 -m ge_ne.cli
```

## 文档

| 文档 | 内容 |
| --- | --- |
| `docs/开发说明-FRR与VPP合一.md` | 合一架构、代码位置、线协议、进程编排、排障、当前边界 |
| `docs/部署与使用.md` | 安装、启停、管理口、低内存、常见问题 |
| `docs/华为命令参考.md` | 华为风格命令、`?` 帮助、Tab 补全、缩写、L3EVPN over SRv6 BE/TE 配置 |
| `docs/华为命令-FRR全量对照.md` | FRR 全部命令的华为写法（自动生成） |
| `docs/华为路由器功能对比.md` | 与华为路由器逐项对比：可用 / 部分 / 未实现及优先级；命令审计结果 |
| `docs/组网测试方案-L3EVPN-SRv6.md` | 两台虚机组网测试的逐步操作与交回清单 |
| `docs/VPP工作原理核查.md` | VPP 数据面各路径的工作方式、证据与发现的问题 |
| `docs/技术选型.md` | 方案选择与开源组件 |
| `docs/数联CPE对标矩阵.md` | D 列逐项对标 |
| `docs/离线安装.md` / `docs/阿里云部署.md` / `docs/运维.md` | 离线包、云上部署、备份与回滚 |
| `docs/跨主机L3VPN-SRv6.md` / `docs/二层EVPN.md` | 旧的跨机脚本（legacy 模式；SRv6 VPN 只有控制面，见核查文档） |
| `docs/测试报告.md` | 真机与云端测试记录 |

## 目录

```
src/ge_ne/        管理面：华为 CLI（cli/cmdtree/hwdisplay/ops/diag/static）、AAA 与 SSH/NETCONF（aaa/mgmtcli/sshd/netconf）、
                  SNMP/Syslog/NTP（oam/snmp_if）、启动编排、扩展引擎；YANG 在 src/ge_ne/data/yang
src/cpbridge/     合一组件：VPP 插件、zebra 模块、协议进程 shim、FRR 补丁、线协议头
scripts/          启停、编译、联调与验收脚本
docker/           单容器镜像
tests/            单元测试（test_unit.py）与活网元验收（live_mgmt.py 管理面、live_oam.py 运维面）
tools/            FRR 命令生成、命令文档生成、命令行审计（audit_cli.py）
```

部署是单机 Docker Compose，或 Ubuntu 24.04 上的 `ip netns`，不使用 Kubernetes。配置执行 `save` 后写入启动配置，重启回放。
