#!/bin/bash
# 容器入口：同一镜像，NE_PROFILE 决定路由版或安全版。
set -euo pipefail
export NE_IN_CONTAINER=1
export PYTHONPATH=/opt/whitebox-ne/src
PROFILE="${NE_PROFILE:-routing}"
NAME="${NE_NAME:-cpe-${PROFILE}}"
exec python3 -m ge_ne.startup start --profile "$PROFILE" --name "$NAME" --foreground
