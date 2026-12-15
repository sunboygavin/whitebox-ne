# whitebox-ne：白盒路由网元（FRR + VPP 合一，华为 VRP 风格）

运行在通用 x86_64 / ARM64 服务器上的运营商网关网元。同一套代码，用参数启动两个版本：

- 基础能力（不需要 License）：接口、静态路由、OSPF、IS-IS、BGP、VPN 实例、L3EVPN over SRv6（BE/TE）、BFD、VRRP、LLDP、GRE、QoS CAR
- 安全能力（导入安全 License，`license active` 后重启生效，见使用手册 2.10）：基础能力全部，另加 IPsec VPN（IKEv2）、安全区域与安全策略（有状态防火墙）、NAT44、NAT64、NAT66、防 IP 欺骗

控制面是 FRR 8.4.4，转发面是 VPP 26.10，两者**合一**：VPP 发现接口并上报 FRR，协议报文经 cpbridge 在两者之间收发，FRR 的路由由 zebra 直接下发 VPP，不经过 Linux 内核协议栈。一个主程序拉起并看护 VPP 与全部 FRR 进程（自动拉起、热重启、systemd 看门狗）。

命令行、配置与显示格式按华为 VRP 设计：`?` 在线帮助、Tab 补全、关键字缩写、`^` 定位报错、`display current-configuration` / `save` / `compare configuration`。管理接口有 SSH、NETCONF（含 RFC 5277 事件通知）、HTTPS Web/REST、SNMP v2c/v3、Syslog、NTP、Telemetry（华为静态订阅 gRPC dial-out）。宿主机上的 `wbctl` 统筹管理各开源组件：版本配套、完整性校验、体检、诊断包、组件重启。

## 快速开始

离线安装（不需要外网，amd64 / arm64 各一个包）：

```bash
sha256sum -c whitebox-ne-offline-<版本>-amd64.tar.gz.sha256
tar xzf whitebox-ne-offline-<版本>-amd64.tar.gz && cd whitebox-ne-offline-<版本>-amd64
sudo ./install.sh preflight                         # 安装前体检（只读）
sudo ./install.sh host                              # 宿主机直装（生产、多网元、组网测试）；升级用 upgrade，回退 rollback
sudo wbctl doctor                                   # 安装后体检
sudo systemctl enable --now whitebox-ne@cpe1        # 启动网元 cpe1（参数在 /etc/whitebox-ne/cpe1.env）
sudo necli --name cpe1                              # 进入命令行
```

或者容器方式：`sudo ./install.sh docker routing`。

从源码运行（开发机）：

```bash
sudo ./scripts/install-deps.sh                      # VPP 26.10 + 编译合一组件
sudo ./scripts/start-ne.sh routing cpe1
sudo ./scripts/necli --name cpe1
```

**安装、登录、配置、运维的完整说明见 [`docs/使用手册.md`](docs/使用手册.md)。**

## 文档

| 文档 | 内容 |
| --- | --- |
| `docs/使用手册.md` | **使用手册**：安装、首次开局、登录方式、命令行、业务配置、运维、备份升级、故障排查 |
| `docs/华为命令参考.md` | 华为风格命令清单与示例 |
| `docs/华为命令-FRR全量对照.md` | FRR 全部命令的华为写法（自动生成） |
| `docs/华为路由器功能对比.md` | 与华为路由器逐项对比：可用 / 部分 / 未实现及优先级 |
| `docs/主程序与守护.md` | 主程序、进程守护、热重启、systemd 部署 |
| `docs/安全能力-IPsec与防火墙.md` | IPsec VPN、安全区域与策略、NAT、防 IP 欺骗 |
| `docs/组网测试方案-L3EVPN-SRv6.md` | 两台虚机三网元 L3EVPN over SRv6 组网测试 |
| `docs/测试报告-2026-12-12.md` | 全量测试报告（组网、登录、配置、命令回显、性能） |
| `docs/内网部署与测试方案-2026-12-12.md` | 内网部署与验收步骤 |
| `docs/开发说明-FRR与VPP合一.md` | 合一架构、代码位置、线协议、进程编排、排障 |
| `docs/VPP工作原理核查.md` | VPP 数据面各路径的工作方式与证据 |
| `docs/技术选型.md` | 方案选择与开源组件 |

## 目录

```
src/ge_ne/        管理面：华为 CLI（cli/cmdtree/hwdisplay/ops/diag/static）、AAA 与 SSH/NETCONF（aaa/mgmtcli/sshd/netconf）、
                  SNMP/Syslog/NTP（oam/snmp_if）、主程序与守护（startup/supervisor）、IPsec（ipsec）、防火墙/NAT（firewall）、
                  VRRP/LLDP（l2ext）；YANG 在 src/ge_ne/data/yang
src/cpbridge/     合一组件：VPP 插件、zebra 模块、协议进程 shim、FRR 补丁、线协议头
scripts/          安装、启停、编译、离线打包、联调与验收脚本
packaging/        systemd 单元
docker/           单容器镜像
tests/            单元测试（test_unit.py、test_fuzz.py）、活网元验收（live_*.py）、性能（perf_pg.py）
tools/            FRR 命令生成、命令文档生成、命令行审计（audit_cli.py）
```
