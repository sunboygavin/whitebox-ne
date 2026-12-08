#!/bin/bash
# 离线安装。先有安装包里的 image/whitebox-cpe.tar.gz，或当前目录已 docker load。
# 用法：
#   sudo ./install.sh routing
#   sudo ./install.sh security
# 环境变量：WEB_PORT（路由默认 8787，安全默认 18081）、NE_VPP_HEAP、NE_NAME
# 不要把管理口映射到宿主机 8081。
set -euo pipefail
PROFILE="${1:-routing}"
if [[ "$PROFILE" != "routing" && "$PROFILE" != "security" ]]; then
  echo "用法: $0 routing|security" >&2
  exit 1
fi
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E "$0" "$@"
fi
if ! command -v docker >/dev/null; then
  echo "安装机需要已安装的 Docker。本包不负责在无网环境安装 Docker 引擎。" >&2
  exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
TAR=""
for c in \
  "$HERE/image/whitebox-cpe.tar.gz" \
  "$HERE/../image/whitebox-cpe.tar.gz" \
  "$HERE/whitebox-cpe.tar.gz"; do
  if [[ -f "$c" ]]; then TAR="$c"; break; fi
done
if [[ -n "$TAR" ]]; then
  echo "docker load $TAR"
  gzip -dc "$TAR" | docker load
fi
if ! docker image inspect whitebox-cpe:latest >/dev/null 2>&1; then
  echo "没有镜像 whitebox-cpe:latest。请先 docker load 离线包里的 image/whitebox-cpe.tar.gz" >&2
  exit 1
fi

if [[ "$PROFILE" == "security" ]]; then
  NAME="${NE_NAME:-cpe-security}"
  WEB_PORT="${WEB_PORT:-18081}"
  HEAP="${NE_VPP_HEAP:-512M}"
  PLUGINS="${NE_VPP_PLUGINS:-full}"
  BGP_PORT="${BGP_PORT:-1179}"
  NETCONF_PORT="${NETCONF_PORT:-1830}"
  SNMP_PORT="${SNMP_PORT:-1161}"
  METRICS_PORT="${METRICS_PORT:-9096}"
  EXTRA=(-p "18443:18443/tcp")
else
  NAME="${NE_NAME:-cpe-routing}"
  WEB_PORT="${WEB_PORT:-8787}"
  HEAP="${NE_VPP_HEAP:-128M}"
  PLUGINS="${NE_VPP_PLUGINS:-core}"
  BGP_PORT="${BGP_PORT:-179}"
  NETCONF_PORT="${NETCONF_PORT:-830}"
  SNMP_PORT="${SNMP_PORT:-161}"
  METRICS_PORT="${METRICS_PORT:-9095}"
  EXTRA=()
fi
if [[ "$WEB_PORT" == "8081" || "$BGP_PORT" == "8081" || "$NETCONF_PORT" == "8081" ]]; then
  echo "宿主机 8081 已被占用。路由版用 8787，安全版用 18081，或设置 WEB_PORT 为已放行的其他端口。" >&2
  exit 1
fi

mkdir -p /var/lib/whitebox
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --restart unless-stopped \
  --cap-add NET_ADMIN --cap-add NET_RAW --cap-add SYS_ADMIN --cap-add IPC_LOCK \
  --device /dev/net/tun \
  -e NE_PROFILE="$PROFILE" \
  -e NE_NAME="$NAME" \
  -e NE_IN_CONTAINER=1 \
  -e NE_VPP_HEAP="$HEAP" \
  -e NE_VPP_PLUGINS="$PLUGINS" \
  -v /var/lib/whitebox:/var/lib/whitebox \
  -p "${WEB_PORT}:8080/tcp" \
  -p "${BGP_PORT}:179/tcp" \
  -p "${NETCONF_PORT}:830/tcp" \
  -p "${SNMP_PORT}:161/udp" \
  -p "${METRICS_PORT}:9095/tcp" \
  "${EXTRA[@]}" \
  whitebox-cpe:latest

echo "已启动 ${NAME}  profile=${PROFILE}  heap=${HEAP}  plugins=${PLUGINS}"
echo "管理口 https://<本机>:${WEB_PORT}/  用户 admin，口令在 /var/lib/whitebox/${NAME}/mgmt.password"
echo "CLI: docker exec -it ${NAME} python3 -m ge_ne.cli"
echo "保存: 在用户视图执行 save。启动配置在 /var/lib/whitebox/${NAME}/startup-config.json，重建容器不会丢掉。"
echo "双实例 EVPN L3VPN：不要和本实例同时占用 8787/18081，改跑 scripts/jump-dual-l3vpn.sh"
