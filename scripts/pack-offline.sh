#!/bin/bash
# 生成离线安装包（按架构各一个）。在有网络、装了 Docker（含 buildx）的构建机上执行。
#
#   sudo ./scripts/pack-offline.sh            # 本机架构
#   sudo ./scripts/pack-offline.sh arm64      # 交叉打 arm64（构建机需 qemu binfmt，比较慢）
#   sudo ./scripts/pack-offline.sh amd64
#
# 产物：dist/whitebox-ne-offline-<版本>-<架构>.tar.gz（及 .sha256）
# 包内：
#   ARCH / VERSION            架构与版本（install.sh 会校验架构）
#   install.sh                安装脚本：host（宿主机直装，多网元/组网测试用）或 docker（单网元容器）
#   host/frr-cpbridge-root.tar.gz   FRR 8.4.4（含本仓库补丁）+ zebra_vpp + shim + VPP cpbridge 插件
#   host/debs/                VPP 26.10 与运行库 deb（干净的 Ubuntu 24.04 缺什么就带什么）
#   image/whitebox-cpe.tar.gz 容器镜像（docker 模式用）
#   app/                      管理面（华为 CLI、脚本、文档），装到 /opt/whitebox-ne
#
# 可选环境变量：
#   DOCKERFILE=...    换用别的 Dockerfile（默认 docker/Dockerfile.cpe）
#   ARTIFACTS_DIR=... 已有的 artifacts 目录（跳过构建），IMAGE=已有镜像名（跳过镜像构建）
#   BUILD_ARGS="..."  追加给 docker buildx build 的参数（如代理）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
command -v docker >/dev/null || { echo "构建机需要 Docker" >&2; exit 1; }

ARCH="${1:-$(dpkg --print-architecture 2>/dev/null || echo amd64)}"
[[ "$ARCH" == amd64 || "$ARCH" == arm64 ]] || { echo "只支持 amd64 / arm64" >&2; exit 1; }
VERSION="$(python3 -c 'import sys; sys.path.insert(0,"src"); import ge_ne; print(ge_ne.__version__)')"
GIT="$(git rev-parse --short HEAD 2>/dev/null || echo nogit)"
DOCKERFILE="${DOCKERFILE:-docker/Dockerfile.cpe}"
read -r -a EXTRA <<<"${BUILD_ARGS:-}"
ART="${ARTIFACTS_DIR:-$ROOT/build/artifacts-$ARCH}"
IMAGE="${IMAGE:-}"

if [[ -z "${ARTIFACTS_DIR:-}" ]]; then
  echo "== 构建产物（$ARCH）"
  rm -rf "$ART"
  docker buildx build --platform "linux/$ARCH" "${EXTRA[@]}" -f "$DOCKERFILE" \
    --target artifacts --output "type=local,dest=$ART" .
fi
if [[ -z "$IMAGE" ]]; then
  IMAGE="whitebox-cpe:${VERSION}-${ARCH}"
  echo "== 构建镜像 $IMAGE"
  docker buildx build --platform "linux/$ARCH" "${EXTRA[@]}" -f "$DOCKERFILE" -t "$IMAGE" --load .
fi
IMG_ARCH="$(docker image inspect --format '{{.Architecture}}' "$IMAGE")"
[[ "$IMG_ARCH" == "$ARCH" ]] || { echo "镜像架构 $IMG_ARCH 与目标 $ARCH 不一致" >&2; exit 1; }
[[ -x "$ART/out/usr/lib/frr/zebra" ]] || { echo "$ART 里没有 FRR 产物" >&2; exit 1; }
file "$ART/out/usr/lib/frr/zebra" 2>/dev/null | grep -q "$([[ $ARCH == arm64 ]] && echo aarch64 || echo x86-64)" \
  || { echo "FRR 产物架构不是 $ARCH" >&2; exit 1; }

STAGE="$(mktemp -d)"
NAME="whitebox-ne-offline-${VERSION}-${ARCH}"
PKG="$STAGE/$NAME"
mkdir -p "$PKG/host/debs" "$PKG/image" "$PKG/app"
echo "$ARCH" > "$PKG/ARCH"
echo "${VERSION} (${GIT})" > "$PKG/VERSION"
tar -C "$ART/out" -czf "$PKG/host/frr-cpbridge-root.tar.gz" .
cp "$ART"/rtdebs/*.deb "$PKG/host/debs/"
cp -n "$ART"/debs/*.deb "$PKG/host/debs/" 2>/dev/null || true
echo "== 导出镜像"
docker tag "$IMAGE" whitebox-cpe:latest
docker save whitebox-cpe:latest | gzip -1 > "$PKG/image/whitebox-cpe.tar.gz"
cp scripts/install-offline.sh "$PKG/install.sh"
mkdir -p "$PKG/app/src" "$PKG/app/scripts" "$PKG/app/docs" "$PKG/app/docker"
cp -a src/ge_ne "$PKG/app/src/"
find "$PKG/app/src" -name __pycache__ -prune -exec rm -rf {} +
cp -a scripts/. "$PKG/app/scripts/"
cp -a docs/. "$PKG/app/docs/"
# 现场验收工具：管理面/运维面活网元测试、命令审计
mkdir -p "$PKG/app/tests" "$PKG/app/tools"
cp tests/test_ipv6.py tests/live_mgmt.py tests/live_oam.py tests/live_supervisor.py tests/live_session.py tests/live_stelnet.py tests/perf_pg.py \
   tests/report_capture.py tests/test_unit.py tests/test_fuzz.py tests/test_behavior.py tests/test_license.py \
   tests/test_remoteauth.py tests/test_stelnet.py tests/test_ipv6.py tests/fakeaaa.py tests/v6host.py "$PKG/app/tests/"
cp tools/audit_cli.py tools/audit_cli.txt tools/license_tool.py tools/ne_behavior_check.py \
   tools/ne_integration_check.py tools/telemetry_collector.py tools/gen_manifest.py "$PKG/app/tools/"
cp -a tools/login_e2e "$PKG/app/tools/"
cp docker/entrypoint-cpe.sh "$PKG/app/docker/"
mkdir -p "$PKG/app/packaging" && cp -a packaging/. "$PKG/app/packaging/"
cp docker-compose.cpe.yml README.md "$PKG/app/" 2>/dev/null || true
chmod +x "$PKG/install.sh" "$PKG/app/scripts/"*.sh "$PKG/app/scripts/necli" "$PKG/app/scripts/wbctl"
# 组件清单：期望版本、deb 版本、装到 /usr 的每个文件的 sha256（wbctl versions / verify / doctor 用）
python3 tools/gen_manifest.py --root "$ART/out" --debs "$PKG/host/debs" --version "${VERSION} (${GIT})" \
  --arch "$ARCH" -o "$PKG/COMPONENTS.json"
cp "$PKG/COMPONENTS.json" "$PKG/app/COMPONENTS.json"

cat > "$PKG/README.txt" <<EOF
数联 CPE 离线安装包 ${VERSION}（${GIT}），架构 ${ARCH}
FRR 8.4.4 + VPP 26.10 合一（cpbridge），不需要外网。

安装前体检（不改系统）：
  sudo ./install.sh preflight
宿主机直装（组网测试、一台机多网元）：
  sudo ./install.sh host
升级（停网元 → 装新版本 → 起网元，起不来自动回退）/ 回退 / 卸载：
  sudo ./install.sh upgrade      sudo ./install.sh rollback      sudo ./install.sh uninstall [--purge]
装好后的统筹管理：
  sudo wbctl list | status <网元> | versions | verify | doctor | diag <网元> | logs <网元> [组件]
  然后：cd /opt/whitebox-ne && sudo ./scripts/srv6-evpn-lab.sh          # 单机三网元 L3EVPN over SRv6
        两台虚机组网见 docs/组网测试方案-L3EVPN-SRv6.md
容器（单网元）：
  sudo ./install.sh docker routing      # 或 security
校验：sha256sum -c SHA256SUMS
架构不符（例如 arm64 包装到 x86 机）时 install.sh 直接退出。
EOF
(cd "$PKG" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)

mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/${NAME}.tar.gz"
tar -C "$STAGE" -czf "$OUT" "$NAME"
(cd "$ROOT/dist" && sha256sum "$(basename "$OUT")" | tee "$(basename "$OUT").sha256")
rm -rf "$STAGE"
echo "OFFLINE_PACKAGE $OUT"
