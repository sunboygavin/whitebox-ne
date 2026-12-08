#!/bin/bash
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
HEAP="${NE_VPP_HEAP:-256M}"
PLUGINS="${NE_VPP_PLUGINS:-full}"
WEB_PORT=18081
if ss -ltn 2>/dev/null | grep -q ':18081 ' || ss -ltn 2>/dev/null | grep -q ':8081 '; then
  WEB_PORT=8787
  echo "18081 或 8081 已被占用，安全版管理口改用 TCP 8787"
fi
if [[ "$PROFILE" == "routing" ]]; then
  PUBLISH=(-p 1179:179/tcp -p "${WEB_PORT}:8080/tcp" -p 19095:9095/tcp)
else
  PUBLISH=(-p 1179:179/tcp -p "${WEB_PORT}:8080/tcp" -p 19095:9095/tcp -p 28443:18443/tcp)
fi
if ! command -v docker >/dev/null; then
  echo "Bot 上需要 Docker。" >&2
  exit 1
fi
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" \
  --cap-add NET_ADMIN --cap-add NET_RAW --cap-add SYS_ADMIN --cap-add IPC_LOCK \
  --device /dev/net/tun \
  -e NE_PROFILE="$PROFILE" -e NE_NAME="$NAME" -e NE_IN_CONTAINER=1 \
  -e NE_VPP_HEAP="$HEAP" -e NE_VPP_PLUGINS="$PLUGINS" \
  "${PUBLISH[@]}" \
  whitebox-cpe:latest
echo "Bot 节点 ${NAME} profile=${PROFILE} heap=${HEAP} plugins=${PLUGINS}"
echo "进入 CLI: docker exec -it ${NAME} python3 -m ge_ne.cli --name ${NAME}"
