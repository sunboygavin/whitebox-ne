#!/bin/bash
# Ubuntu 22.04/24.04 安装 FRR 与 VPP。阿里云 Alibaba Cloud Linux 请走 Docker，不要在宿主机混装。
set -euo pipefail
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo "$0" "$@"
fi
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y frr frr-pythontools snmpd snmp iproute2 python3 python3-cryptography curl ca-certificates
if ! command -v vpp >/dev/null 2>&1; then
  mkdir -p /tmp/vppdebs
  base=https://packagecloud.io/fdio/release/ubuntu
  for f in \
    pool/noble/main/libv/vpp/libvppinfra_26.10-release_amd64.deb \
    pool/noble/main/v/vpp/vpp_26.10-release_amd64.deb \
    pool/noble/main/v/vpp/vpp-plugin-core_26.10-release_amd64.deb \
    pool/noble/main/v/vpp/vpp-crypto-engines_26.10-release_amd64.deb
  do
    curl -fL --retry 3 -o "/tmp/vppdebs/$(basename "$f")" "$base/$f"
  done
  VPP_INSTALL_SKIP_SYSCTL=1 apt-get install -y /tmp/vppdebs/*.deb || VPP_INSTALL_SKIP_SYSCTL=1 dpkg --configure -a
fi
echo "FRR: $(vtysh -c 'show version' | head -1 || true)"
echo "VPP: $(vppctl show version 2>/dev/null || vpp --version || true)"
