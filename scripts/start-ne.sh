#!/bin/bash
# 启动一个数联 CPE 虚拟化网元。
# 用法: sudo ./scripts/start-ne.sh routing|security [名称]
# 容器内由 entrypoint 设置 NE_IN_CONTAINER=1，不再套 ip netns。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
PROFILE="${1:-${NE_PROFILE:-routing}}"
NAME="${2:-${NE_NAME:-cpe-${PROFILE}}}"
if [[ "${NE_IN_CONTAINER:-}" == "1" ]]; then
  exec python3 -m ge_ne.startup start --profile "$PROFILE" --name "$NAME" --foreground
fi
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E NE_PROFILE="$PROFILE" NE_NAME="$NAME" PYTHONPATH="$PYTHONPATH" "$0" "$PROFILE" "$NAME"
fi
ip netns add "$NAME" 2>/dev/null || true
mkdir -p /var/lib/whitebox /var/log/whitebox /run/vpp /var/run/frr
# 安全版 full 插件在 256M 堆上建 L2FIB 会 OOM。默认 512M。路由版冒烟仍用 256M full。
if [[ "$PROFILE" == "security" ]]; then
  DEFAULT_HEAP=512M
else
  DEFAULT_HEAP=256M
fi
exec ip netns exec "$NAME" env \
  NE_INSIDE=1 NE_PROFILE="$PROFILE" NE_NAME="$NAME" PYTHONPATH="$PYTHONPATH" \
  NE_VPP_HEAP="${NE_VPP_HEAP:-$DEFAULT_HEAP}" NE_VPP_PLUGINS="${NE_VPP_PLUGINS:-full}" \
  NE_FRR_MINIMAL="${NE_FRR_MINIMAL:-}" NE_PORT_COUNT="${NE_PORT_COUNT:-}" \
  NE_FACTORY_RESET="${NE_FACTORY_RESET:-}" \
  python3 -m ge_ne.startup start --profile "$PROFILE" --name "$NAME" --foreground
