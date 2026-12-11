#!/bin/bash
# Ubuntu 24.04 宿主机安装运行依赖：VPP 26.10（含开发包），并编译安装 FRR+VPP 合一组件。
# 阿里云 Alibaba Cloud Linux 请走 Docker，不要在宿主机混装。
#   NE_DATAPATH=legacy 时只装发行版 frr 包（旧路径，FRR 走内核）。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E "$0" "$@"
fi
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y iproute2 python3 python3-cryptography curl ca-certificates snmpd snmp
if ! dpkg -s vpp-dev >/dev/null 2>&1; then
  # 架构自适应：amd64 构建机取 amd64 包，arm64 构建机取 arm64 包。
  # 可用 VPP_DEBS_DIR 指向预先下载好的 deb 目录（无外网安装场景）。
  ARCH="$(dpkg --print-architecture)"
  if [[ "$ARCH" != "amd64" && "$ARCH" != "arm64" ]]; then
    echo "不支持的架构 $ARCH（仅 amd64/arm64）" >&2
    exit 1
  fi
  DEBSDIR="${VPP_DEBS_DIR:-/tmp/vppdebs}"
  mkdir -p "$DEBSDIR"
  if ! compgen -G "$DEBSDIR/libvppinfra_*_${ARCH}.deb" >/dev/null 2>&1; then
    base=https://packagecloud.io/fdio/release/ubuntu
    for f in \
      pool/noble/main/libv/vpp/libvppinfra_26.10-release_${ARCH}.deb \
      pool/noble/main/libv/vpp/libvppinfra-dev_26.10-release_${ARCH}.deb \
      pool/noble/main/v/vpp/vpp_26.10-release_${ARCH}.deb \
      pool/noble/main/v/vpp/vpp-dev_26.10-release_${ARCH}.deb \
      pool/noble/main/v/vpp/vpp-plugin-core_26.10-release_${ARCH}.deb \
      pool/noble/main/v/vpp/vpp-crypto-engines_26.10-release_${ARCH}.deb
    do
      curl -fL --connect-timeout 20 --max-time 300 --retry 3 -o "$DEBSDIR/$(basename "$f")" "$base/$f"
    done
  fi
  VPP_INSTALL_SKIP_SYSCTL=1 apt-get install -y "$DEBSDIR"/*_"${ARCH}".deb || VPP_INSTALL_SKIP_SYSCTL=1 dpkg --configure -a
fi
if [[ "${NE_DATAPATH:-cpbridge}" == "legacy" ]]; then
  apt-get install -y frr frr-pythontools
else
  # FRR 从源码编译（带 zebra 钩子补丁），并装 zebra_vpp / cpbridge shim / VPP 插件
  "$ROOT/scripts/build-cpbridge.sh"
fi
echo "FRR: $(/usr/lib/frr/zebra --version 2>/dev/null | head -1 || true)"
echo "VPP: $(vpp --version 2>/dev/null || true)"
