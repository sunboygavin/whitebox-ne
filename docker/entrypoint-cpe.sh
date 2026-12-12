#!/bin/bash
# 容器入口：一个版本，安全能力看网元的 License（/var/lib/whitebox/<名称>/license/active.lic）。
# NE_PROFILE 只用于缺省网元名 cpe-<NE_PROFILE>，不再决定版本。
set -euo pipefail
export NE_IN_CONTAINER=1
export PYTHONPATH=/opt/whitebox-ne/src
PROFILE="${NE_PROFILE:-routing}"
NAME="${NE_NAME:-cpe-${PROFILE}}"
# 没有显式给 NE_VPP_HEAP / NE_VPP_PLUGINS 时按 License 定转发面资源
if [[ -z "${NE_VPP_HEAP:-}" || -z "${NE_VPP_PLUGINS:-}" ]]; then
  read -r _HEAP _PLUGINS < <(python3 -m ge_ne.license resources "$NAME" 2>/dev/null || echo "256M full")
  export NE_VPP_HEAP="${NE_VPP_HEAP:-$_HEAP}" NE_VPP_PLUGINS="${NE_VPP_PLUGINS:-$_PLUGINS}"
fi
exec python3 -m ge_ne.startup start --profile "$PROFILE" --name "$NAME" --foreground
