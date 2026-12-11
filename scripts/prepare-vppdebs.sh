#!/bin/bash
# 按当前架构下载 VPP 26.10 的 6 个 deb 到 docker/vppdebs/，供 pack-offline.sh 构建 legacy 镜像使用。
# 宿主机先用稳定网络下载好 deb，避免 Dockerfile 内 curl 受网络波动/无 CA 证书影响。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ARCH="${1:-$(dpkg --print-architecture 2>/dev/null || echo amd64)}"
VPP_VER="${VPP_VER:-26.10-release}"
DEST="${VPP_DEBS_DIR:-$ROOT/docker/vppdebs}"
[[ "$ARCH" == "amd64" || "$ARCH" == "arm64" ]] || { echo "仅支持 amd64/arm64" >&2; exit 1; }
mkdir -p "$DEST"
base=https://packagecloud.io/fdio/release/ubuntu/pool/noble/main
specs=(
  "libv/vpp/libvppinfra_${VPP_VER}_${ARCH}.deb"
  "libv/vpp/libvppinfra-dev_${VPP_VER}_${ARCH}.deb"
  "v/vpp/vpp_${VPP_VER}_${ARCH}.deb"
  "v/vpp/vpp-dev_${VPP_VER}_${ARCH}.deb"
  "v/vpp/vpp-plugin-core_${VPP_VER}_${ARCH}.deb"
  "v/vpp/vpp-crypto-engines_${VPP_VER}_${ARCH}.deb"
)
echo "下载 VPP ${VPP_VER} ${ARCH} deb → ${DEST}"
for spec in "${specs[@]}"; do
  f="$(basename "$spec")"
  out="$DEST/$f"
  if [[ -s "$out" ]]; then echo "  跳过（已存在）$f"; continue; fi
  ok=0
  for attempt in 1 2 3; do
    if curl -fL --connect-timeout 20 --max-time 300 -o "$out" "$base/$spec" 2>/dev/null; then
      ok=1; break
    fi
    echo "  重试 $attempt/3 $f" >&2
    rm -f "$out"
  done
  [[ "$ok" -eq 1 ]] || { echo "下载失败 $f" >&2; exit 1; }
  echo "  OK $f ($(du -h "$out" | cut -f1))"
done
echo "VPP_DEBS_READY $ARCH $(ls "$DEST"/*_"${ARCH}".deb | wc -l) 个包"
