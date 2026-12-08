#!/bin/bash
# 阿里云上一键启动。优先单机 Docker Compose；没有 Docker 且是 Ubuntu 时走宿主机 netns。
# 用法: sudo ./scripts/aliyun-up.sh routing
#       sudo ./scripts/aliyun-up.sh security
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROFILE="${1:-routing}"
if [[ "$PROFILE" != "routing" && "$PROFILE" != "security" ]]; then
  echo "用法: $0 routing|security" >&2
  exit 2
fi
cd "$ROOT"
if command -v docker >/dev/null 2>&1; then
  docker compose -f docker-compose.cpe.yml --profile "$PROFILE" up -d --build
  echo "容器已请求启动。进入 CLI:"
  echo "  docker exec -it cpe-${PROFILE} python3 -m ge_ne.cli --name cpe-${PROFILE}"
  exit 0
fi
if [[ -f /etc/debian_version ]]; then
  "$ROOT/scripts/install-deps.sh"
  "$ROOT/scripts/start-ne.sh" "$PROFILE" "cpe-${PROFILE}"
  exit 0
fi
echo "未发现 Docker，且当前不是 Debian/Ubuntu。请在阿里云安装 Docker 后重跑本脚本。" >&2
echo "不要部署 Kubernetes。" >&2
exit 1
