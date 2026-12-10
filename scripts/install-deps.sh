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
  mkdir -p /tmp/vppdebs
  base=https://packagecloud.io/fdio/release/ubuntu
  for f in \
    pool/noble/main/libv/vpp/libvppinfra_26.10-release_amd64.deb \
    pool/noble/main/libv/vpp/libvppinfra-dev_26.10-release_amd64.deb \
    pool/noble/main/v/vpp/vpp_26.10-release_amd64.deb \
    pool/noble/main/v/vpp/vpp-dev_26.10-release_amd64.deb \
    pool/noble/main/v/vpp/vpp-plugin-core_26.10-release_amd64.deb \
    pool/noble/main/v/vpp/vpp-crypto-engines_26.10-release_amd64.deb
  do
    curl -fL --retry 3 -o "/tmp/vppdebs/$(basename "$f")" "$base/$f"
  done
  VPP_INSTALL_SKIP_SYSCTL=1 apt-get install -y /tmp/vppdebs/*.deb || VPP_INSTALL_SKIP_SYSCTL=1 dpkg --configure -a
fi
if [[ "${NE_DATAPATH:-cpbridge}" == "legacy" ]]; then
  apt-get install -y frr frr-pythontools
else
  # FRR 从源码编译（带 zebra 钩子补丁），并装 zebra_vpp / cpbridge shim / VPP 插件
  "$ROOT/scripts/build-cpbridge.sh"
fi
echo "FRR: $(/usr/lib/frr/zebra --version 2>/dev/null | head -1 || true)"
echo "VPP: $(vpp --version 2>/dev/null || true)"
