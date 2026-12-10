#!/bin/bash
# 跨机 L3VPN over SRv6 依赖内核 SRv6/VRF，默认按 legacy 数据面运行（见 docs/开发说明-FRR与VPP合一.md 当前边界）
# 阿里云跳板：物理内存约 1.6G，只启动一个路由版实例。
# 真机通过的组合：VPP 堆 64M、core 插件（af_packet + policer）、FRR 只起 zebra/staticd/bgpd、
# --network host，这样 FRR 能绑到宿主机 wg0。管理 HTTPS 落在宿主机 8080。不要占用 8081。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E "$0" "$@"
fi
NAME="${NE_NAME:-cpe-a}"
if docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^cpe-'; then
  echo "跳板已有 cpe 容器。日常只留 1 个实例。要做双实例三层联调请用 scripts/jump-dual-l3vpn.sh（每实例堆 64M）。" >&2
  docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
  exit 1
fi
if ! docker image inspect whitebox-cpe:latest >/dev/null 2>&1; then
  echo "没有镜像 whitebox-cpe:latest。先 docker load 离线包，或在有网的机器构建。" >&2
  exit 1
fi
sysctl -w vm.overcommit_memory=1 >/dev/null || true
sysctl -w net.ipv6.conf.all.disable_ipv6=0 >/dev/null || true
sysctl -w net.ipv6.conf.default.disable_ipv6=0 >/dev/null || true
mkdir -p /etc/sysctl.d
cat > /etc/sysctl.d/99-whitebox-cpe.conf << 'EOF'
vm.overcommit_memory = 1
net.ipv6.conf.all.disable_ipv6 = 0
net.ipv6.conf.default.disable_ipv6 = 0
EOF
mkdir -p /var/lib/whitebox
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --network host --restart unless-stopped \
  --cap-add NET_ADMIN --cap-add NET_RAW --cap-add SYS_ADMIN --cap-add IPC_LOCK \
  --device /dev/net/tun \
  -v /var/lib/whitebox:/var/lib/whitebox \
  -e NE_PROFILE=routing -e NE_NAME="$NAME" -e NE_IN_CONTAINER=1 -e NE_DATAPATH="${NE_DATAPATH:-legacy}" \
  -e NE_VPP_HEAP="${NE_VPP_HEAP:-64M}" \
  -e NE_VPP_PLUGINS=core \
  -e NE_FRR_MINIMAL=1 \
  -e NE_PORT_COUNT="${NE_PORT_COUNT:-2}" \
  whitebox-cpe:latest
echo "跳板 ${NAME} profile=routing heap=${NE_VPP_HEAP:-64M} plugins=core frr=minimal network=host"
echo "管理 HTTPS 在宿主机 TCP 8080。不要改到 8081（huawei-learn）。"
echo "CLI: docker exec -it ${NAME} python3 -m ge_ne.cli"
