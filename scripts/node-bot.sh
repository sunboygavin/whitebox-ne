#!/bin/bash
# 跨机 L3VPN over SRv6 依赖内核 SRv6/VRF，默认按 legacy 数据面运行（见 docs/开发说明-FRR与VPP合一.md 当前边界）
# Bot 电脑：另一台 Linux，用 Docker 起对端。Bot 能 SSH 到跳板，跳板进不了 Bot 内网。
# 安全版管理口映射 18081，避开跳板和 huawei-learn 的 8081。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PROFILE="${1:-routing}"
if [[ "$PROFILE" != "routing" && "$PROFILE" != "security" ]]; then
  echo "用法: $0 routing|security" >&2
  exit 2
fi
NAME="cpe-b"
if ! command -v docker >/dev/null; then
  echo "Bot 上需要 Docker。" >&2
  exit 1
fi
docker rm -f "$NAME" >/dev/null 2>&1 || true
mkdir -p /var/lib/whitebox
if [[ "$PROFILE" == "routing" ]]; then
  # 与跳板对打 L3VPN 的通过组合：core 插件、FRR 最小集、host 网络绑 wg0。
  HEAP="${NE_VPP_HEAP:-128M}"
  docker run -d --name "$NAME" --network host --restart unless-stopped \
    --cap-add NET_ADMIN --cap-add NET_RAW --cap-add SYS_ADMIN --cap-add IPC_LOCK \
    --device /dev/net/tun \
    -v /var/lib/whitebox:/var/lib/whitebox \
    -e NE_PROFILE=routing -e NE_NAME="$NAME" -e NE_IN_CONTAINER=1 -e NE_DATAPATH="${NE_DATAPATH:-legacy}" \
    -e NE_VPP_HEAP="$HEAP" \
    -e NE_VPP_PLUGINS="${NE_VPP_PLUGINS:-core}" \
    -e NE_FRR_MINIMAL="${NE_FRR_MINIMAL:-1}" \
    -e NE_PORT_COUNT="${NE_PORT_COUNT:-2}" \
    whitebox-cpe:latest
  echo "Bot ${NAME} profile=routing heap=${HEAP} plugins=${NE_VPP_PLUGINS:-core} frr=minimal network=host"
  echo "管理 HTTPS 在宿主机 TCP 8080。不要占用 8081。"
else
  HEAP="${NE_VPP_HEAP:-512M}"
  PLUGINS="${NE_VPP_PLUGINS:-full}"
  WEB_PORT=18081
  if ss -ltn 2>/dev/null | grep -q ':18081 ' || ss -ltn 2>/dev/null | grep -q ':8081 '; then
    WEB_PORT=8787
    echo "18081 或 8081 已被占用，安全版管理口改用 TCP 8787"
  fi
  docker run -d --name "$NAME" --restart unless-stopped \
    --cap-add NET_ADMIN --cap-add NET_RAW --cap-add SYS_ADMIN --cap-add IPC_LOCK \
    --device /dev/net/tun \
    -v /var/lib/whitebox:/var/lib/whitebox \
    -e NE_PROFILE=security -e NE_NAME="$NAME" -e NE_IN_CONTAINER=1 -e NE_DATAPATH="${NE_DATAPATH:-legacy}" \
    -e NE_VPP_HEAP="$HEAP" -e NE_VPP_PLUGINS="$PLUGINS" \
    -p 1179:179/tcp -p "${WEB_PORT}:8080/tcp" -p 19095:9095/tcp -p 28443:18443/tcp \
    whitebox-cpe:latest
  echo "Bot ${NAME} profile=security heap=${HEAP} plugins=${PLUGINS} web=${WEB_PORT}"
fi
echo "进入 CLI: docker exec -it ${NAME} python3 -m ge_ne.cli --name ${NAME}"
