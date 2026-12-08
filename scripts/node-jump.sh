#!/bin/bash
# 阿里云跳板：物理内存约 1.6G，只启动一个路由版实例。
# VPP main-heap 128M，不加载全量插件。不要占用宿主机 8081（huawei-learn）。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^cpe-'; then
  echo "跳板已有 cpe 容器。日常只留 1 个实例。要做双实例三层联调请用 scripts/jump-dual-l3vpn.sh（每实例堆 64M）。" >&2
  docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
  exit 1
fi
if ip netns list 2>/dev/null | grep -q '^cpe-'; then
  echo "跳板已有 cpe netns。先 stop-ne.sh 再启动。" >&2
  ip netns list
  exit 1
fi
export NE_PROFILE=routing
export NE_NAME="${NE_NAME:-cpe-a}"
export NE_VPP_HEAP=128M
export NE_VPP_PLUGINS=core
echo "跳板启动 ${NE_NAME} profile=routing heap=128M plugins=core"
echo "管理 HTTPS 在实例内 8080。跳板 Docker 映射到 TCP 8787，不要用 8081（huawei-learn）。"
exec "$ROOT/scripts/start-ne.sh" routing "$NE_NAME"
