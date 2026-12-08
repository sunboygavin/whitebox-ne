#!/bin/bash
# 在有网络的构建机上生成离线安装包。安装机不需要访问 Ubuntu 或 packagecloud。
# 产物：dist/whitebox-ne-offline-<version>.tar.gz
# GitHub 上同一文件由工作流 offline-package 上传为 Actions artifact「whitebox-ne-offline」。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if ! command -v docker >/dev/null; then
  echo "构建机需要 Docker" >&2
  exit 1
fi
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E "$0" "$@"
fi

VERSION="$(python3 -c 'import sys; sys.path.insert(0,"src"); import ge_ne; print(ge_ne.__version__)')"
STAGE="$(mktemp -d)"
PKG="$STAGE/whitebox-ne-offline"
mkdir -p "$PKG/image" "$PKG/compose" "$PKG/scripts" "$PKG/docs" "$PKG/src/ge_ne"

echo "构建镜像 whitebox-cpe:latest"
docker build -f docker/Dockerfile.cpe -t whitebox-cpe:latest "$ROOT"
echo "导出镜像（安装机执行 docker load，不再 apt/curl）"
docker save whitebox-cpe:latest | gzip -1 > "$PKG/image/whitebox-cpe.tar.gz"

cp docker-compose.cpe.yml docker-compose.dual.yml "$PKG/compose/"
cp scripts/install-offline.sh "$PKG/install.sh"
cp scripts/jump-dual-l3vpn.sh scripts/jump-dual-security.sh scripts/l2vpn-local-lab.sh \
   scripts/vlan-vpp-lab.sh scripts/srv6-policy-check.sh \
   scripts/node-jump.sh scripts/node-bot.sh \
   scripts/wg-underlay.sh scripts/necli scripts/stop-ne.sh scripts/start-ne.sh \
   "$PKG/scripts/"
cp docs/部署与使用.md docs/离线安装.md docs/运维.md docs/跨主机L3VPN-SRv6.md docs/二层EVPN.md docs/阿里云部署.md \
   docs/华为命令与操作.md docs/数联CPE对标矩阵.md "$PKG/docs/"
cp -a src/ge_ne/. "$PKG/src/ge_ne/"
chmod +x "$PKG/install.sh" "$PKG/scripts/"*.sh "$PKG/scripts/necli"

cat > "$PKG/README.txt" << EOF
数联 CPE 离线安装包 ${VERSION}
镜像已包含 FRR 与 VPP，安装机不需要外网。
安装：sudo ./install.sh routing
      sudo ./install.sh security
双实例三层：sudo ./scripts/jump-dual-l3vpn.sh
双实例安全版：sudo ./scripts/jump-dual-security.sh
二层 EVPN：sudo ./scripts/l2vpn-local-lab.sh
VLAN 子接口：sudo ./scripts/vlan-vpp-lab.sh
SRv6 policy：sudo ./scripts/srv6-policy-check.sh <vpp.sock>
用法见 docs/部署与使用.md 和 docs/离线安装.md
管理口不要使用宿主机 8081。路由版默认 TCP 8787，安全版默认 TCP 18081。
EOF

mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/whitebox-ne-offline-${VERSION}.tar.gz"
tar -C "$STAGE" -czf "$OUT" whitebox-ne-offline
sha256sum "$OUT" | tee "$OUT.sha256"
rm -rf "$STAGE"
echo "OFFLINE_PACKAGE $OUT"
