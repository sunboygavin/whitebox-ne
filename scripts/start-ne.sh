#!/bin/bash
# 启动一个数联 CPE 虚拟化网元。
# 用法: sudo ./scripts/start-ne.sh [routing|security] [名称]
# 一个版本：安全能力看网元的 License（license active 后重启生效），第一个参数只用于缺省网元名 cpe-<参数>。
# 容器内由 entrypoint 设置 NE_IN_CONTAINER=1，不再套 ip netns。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
# 输出重定向到文件时 python 会整块缓冲，"started" 行要及时落盘（脚本靠它判断启动完成）。
export PYTHONUNBUFFERED=1
PROFILE="${1:-${NE_PROFILE:-routing}}"
# 管理面解释器（缺省 python3；Ubuntu 24.04 就是系统自带的 3.12，gRPC 等运行库按它装）
PY="${NE_PYTHON:-python3}"
NAME="${2:-${NE_NAME:-cpe-${PROFILE}}}"
if [[ "${NE_IN_CONTAINER:-}" == "1" ]]; then
  exec "$PY" -m ge_ne.startup start --profile "$PROFILE" --name "$NAME" --foreground
fi
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E NE_PROFILE="$PROFILE" NE_NAME="$NAME" PYTHONPATH="$PYTHONPATH" "$0" "$PROFILE" "$NAME"
fi
ip netns add "$NAME" 2>/dev/null || true
# 给宿主机自己的网络命名空间起个名字，网元把 GE 口的宿主机侧 veth 放回这里
HOST_NS=""
# 已有的 whitebox-host 必须就是当前宿主机命名空间（主机/容器重启后旧挂载点会失效）
if [[ -e /run/netns/whitebox-host ]] && \
   [[ "$(stat -L -c %i /run/netns/whitebox-host 2>/dev/null)" != "$(stat -L -c %i /proc/$$/ns/net)" ]]; then
  ip netns del whitebox-host 2>/dev/null || { umount -l /run/netns/whitebox-host 2>/dev/null; rm -f /run/netns/whitebox-host 2>/dev/null; } || true
fi
ip netns attach whitebox-host $$ 2>/dev/null || true
# 只有确实指向当前宿主机命名空间时才用它（同时启动多台网元时可能有别的实例正在重建这个挂载点）
if [[ "$(stat -L -c %i /run/netns/whitebox-host 2>/dev/null)" == "$(stat -L -c %i /proc/$$/ns/net)" ]]; then
  HOST_NS=whitebox-host
fi
# 合一模式下 FRR 放在独立的控制面 netns，里面没有数据口；必须在宿主机命名空间里创建才对外可见
if [[ "${NE_DATAPATH:-cpbridge}" != "legacy" ]]; then
  ip netns add "${NAME}-cp" 2>/dev/null || true
fi
mkdir -p /var/lib/whitebox /var/log/whitebox /run/vpp /var/run/frr
# 转发面资源按 License：有安全 License 时 full 插件在 256M 堆上建 L2FIB 会 OOM，默认 512M；否则 256M。
read -r DEFAULT_HEAP DEFAULT_PLUGINS < <(python3 -m ge_ne.license resources "$NAME" 2>/dev/null || echo "256M full")
exec ip netns exec "$NAME" env \
  NE_INSIDE=1 NE_PROFILE="$PROFILE" NE_NAME="$NAME" PYTHONPATH="$PYTHONPATH" \
  NE_VPP_HEAP="${NE_VPP_HEAP:-$DEFAULT_HEAP}" NE_VPP_PLUGINS="${NE_VPP_PLUGINS:-$DEFAULT_PLUGINS}" \
  NE_FRR_MINIMAL="${NE_FRR_MINIMAL:-}" NE_PORT_COUNT="${NE_PORT_COUNT:-}" \
  NE_FACTORY_RESET="${NE_FACTORY_RESET:-}" NE_DATAPATH="${NE_DATAPATH:-}" \
  NE_BOOTSTRAP="${NE_BOOTSTRAP:-}" NE_PORT_PEER_TAG="${NE_PORT_PEER_TAG:-}" \
  NE_PORT_ATTACH="${NE_PORT_ATTACH:-}" NE_HOST_NETNS="${HOST_NS}" \
  "$PY" -m ge_ne.startup start --profile "$PROFILE" --name "$NAME" --foreground
