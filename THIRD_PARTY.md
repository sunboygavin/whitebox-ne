# 第三方组件

运行时安装，不把上游源码树提交进本仓库。

| 组件 | 版本 | 许可证 | 集成方式 |
| --- | --- | --- | --- |
| FRRouting | 8.4.4（Ubuntu noble） | GPL-2.0-or-later | 独立进程，`vtysh -N` |
| VPP / fd.io | 26.10-release | Apache-2.0 | 独立进程，`vppctl`。包来自 packagecloud `fdio/release` noble |
| python3-cryptography | 发行版自带 | Apache-2.0 / BSD | AES、DES、3DES |
| Net-SNMP | 发行版 `snmpd` | BSD 风格 | 可选，容器和 `install-deps.sh` 会安装 |
| py-gmssl | 未内嵌源码 | MIT | 只用来核对 SM2 测试向量，网元里的实现是 `src/ge_ne/gm.py` |

未并入运行路径：VyOS、SONiC、OpenWRT、DANOS、strongSwan、Kubernetes。
