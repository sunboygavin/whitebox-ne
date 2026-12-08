#!/bin/bash
# 在已经起来的 VPP 上配置并查看一条 SRv6 policy。
# 用法: sudo ./scripts/srv6-policy-check.sh /run/vpp/cpe-b.sock
set -euo pipefail
SOCK="${1:-}"
if [[ -z "$SOCK" || ! -S "$SOCK" ]]; then
  echo "用法: $0 /run/vpp/<实例>.sock" >&2
  echo "容器里常见路径是 /run/vpp/cpe-b.sock。先确认 vppctl -s 该套接字 show version 有输出。" >&2
  exit 2
fi
BSID="${BSID:-2001:db8:b::b1}"
NEXT="${NEXT:-2001:db8:a::d4}"
PREFIX="${PREFIX:-10.10.1.0/24}"
vppctl -s "$SOCK" "sr policy add bsid ${BSID} next ${NEXT}"
vppctl -s "$SOCK" "sr steer l3 ${PREFIX} via bsid ${BSID}"
out="$(vppctl -s "$SOCK" "show sr policies")"
echo "$out"
echo "$out" | grep -q "${BSID}"
echo "PASS SRv6 policy bsid ${BSID} steering ${PREFIX}"
