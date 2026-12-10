#!/bin/bash
# 停止网元。用法: sudo ./scripts/stop-ne.sh [名称]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
NAME="${1:-${NE_NAME:-cpe-routing}}"
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E PYTHONPATH="$PYTHONPATH" "$0" "$NAME"
fi
if [[ -f "/var/lib/whitebox/${NAME}/supervisor.pid" ]]; then
  kill "$(cat "/var/lib/whitebox/${NAME}/supervisor.pid")" 2>/dev/null || true
  sleep 0.5
fi
python3 -m ge_ne.startup stop --name "$NAME" || true
ip netns del "$NAME" 2>/dev/null || true
ip netns del "${NAME}-cp" 2>/dev/null || true
echo "stopped ${NAME}"
