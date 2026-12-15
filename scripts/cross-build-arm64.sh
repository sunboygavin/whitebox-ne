#!/bin/bash
# 在 x86_64 构建机上交叉编译 arm64 产物（不需要 qemu，几分钟到十几分钟）。
# 产物目录结构与 docker/Dockerfile.cpe 的 artifacts 阶段相同，pack-offline.sh 可直接使用：
#   build/artifacts-arm64/out     FRR 8.4.4（含补丁）+ zebra_vpp + shim + VPP cpbridge 插件，按 / 布局
#   build/artifacts-arm64/debs    VPP 26.10 arm64 deb
#   build/artifacts-arm64/rtdebs  干净 Ubuntu 24.04 arm64 跑起来还缺的运行库 deb
#
# 用法：sudo ./scripts/cross-build-arm64.sh
#   之后：sudo ARTIFACTS_DIR=build/artifacts-arm64 ./scripts/pack-offline.sh arm64
# 在 ubuntu:24.04 amd64 容器里执行（自动 docker run）。已在容器里时加 --inside。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VPP_VER="${VPP_VER:-26.10-release}"
FRR_TAG="${FRR_TAG:-frr-8.4.4}"

if [[ "${1:-}" != "--inside" ]]; then
  [[ "$(id -u)" -eq 0 ]] || exec sudo -E "$0" "$@"
  mkdir -p "$ROOT/build/artifacts-arm64"
  mkdir -p "$ROOT/build/cross-work"
  exec docker run --rm --network host ${CROSS_DOCKER_ARGS:-} -v "$ROOT/build/cross-work:/build" \
    -e HTTPS_PROXY -e HTTP_PROXY -e https_proxy -e http_proxy \
    -e APT_SCHEME -e APT_CA -e GIT_SSL_CAINFO -e CURL_CA_BUNDLE -e SSL_CERT_FILE \
    -v "$ROOT:/src/whitebox-ne" -w /src/whitebox-ne ubuntu:24.04 \
    /src/whitebox-ne/scripts/cross-build-arm64.sh --inside
fi

export DEBIAN_FRONTEND=noninteractive
OUT=/src/whitebox-ne/build/artifacts-arm64
# 干净 ubuntu:24.04 的包清单，后面求运行库闭包用（必须在装任何包之前取）
mkdir -p /build && cp /var/lib/dpkg/status /build/status-base
# /build 挂在 build/cross-work，FRR 已交叉编译过（有 .frr-done）就只重做合一组件
if [[ ! -f /build/.frr-done ]]; then
  rm -rf "$OUT"/out /build/frr /build/frr-native
fi
rm -rf "$OUT"/debs "$OUT"/rtdebs /build/archives /build/vpp-arm64
mkdir -p "$OUT/out" "$OUT/debs" "$OUT/rtdebs"
SCHEME="${APT_SCHEME:-http}"

# ---------------- 交叉工具链与 arm64 开发库（多架构 apt，不执行 arm64 代码）
if [[ -n "${APT_CA:-}" ]]; then
  echo "Acquire::https::CAInfo \"$APT_CA\";" > /etc/apt/apt.conf.d/99ca
fi
dpkg --add-architecture arm64
cat > /etc/apt/sources.list.d/ubuntu.sources <<EOF
Types: deb
URIs: ${SCHEME}://archive.ubuntu.com/ubuntu/
Suites: noble noble-updates noble-security
Components: main restricted universe
Architectures: amd64
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg

Types: deb
URIs: ${SCHEME}://ports.ubuntu.com/ubuntu-ports/
Suites: noble noble-updates noble-security
Components: main restricted universe
Architectures: arm64
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
EOF
apt-get update -q
apt-get install -y -q --no-install-recommends \
  build-essential crossbuild-essential-arm64 pkg-config pkgconf git autoconf automake libtool make \
  bison flex texinfo python3 python3-dev protobuf-c-compiler cmake file curl ca-certificates \
  libelf-dev libjson-c-dev libreadline-dev libc-ares-dev libcap-dev libprotobuf-c-dev \
  libpcre2-dev libunwind-dev \
  libreadline-dev:arm64 libc-ares-dev:arm64 libjson-c-dev:arm64 libelf-dev:arm64 libcap-dev:arm64 \
  libyang2t64:arm64 libprotobuf-c-dev:arm64 libpcre2-dev:arm64 libunwind-dev:arm64
# libyang2-dev 不能多架构共存（头文件里有架构相关的 config.h），arm64 版只解包到单独目录
YANG=/build/yang-arm64
mkdir -p "$YANG" /build/dl && (cd /build/dl && apt-get download -q libyang2-dev:arm64) && \
  dpkg -x /build/dl/libyang2-dev_*_arm64.deb "$YANG"
cp -a /usr/lib/aarch64-linux-gnu/libyang.so.2* "$YANG/usr/lib/aarch64-linux-gnu/"
command -v aarch64-linux-gnu-pkg-config >/dev/null || \
  ln -sf "$(command -v pkgconf)" /usr/local/bin/aarch64-linux-gnu-pkg-config

# ---------------- FRR 源码 + 补丁
SRC=/build/frr
if [[ -f /build/.frr-done ]]; then
  echo "FRR 已交叉编译（/build/.frr-done），跳过；改了 FRR 补丁请删除 build/cross-work/.frr-done"
else
rm -rf "$SRC" /build/frr-native
if [[ -d /src/whitebox-ne/build/frr-src/.git ]]; then
  cp -a /src/whitebox-ne/build/frr-src "$SRC"
else
  git clone -q --depth 1 -b "$FRR_TAG" https://github.com/FRRouting/frr.git "$SRC"
fi
cd "$SRC"
git checkout -q -- . && git clean -qfdx
for p in /src/whitebox-ne/src/cpbridge/frr_patches/*.patch; do git apply "$p"; echo "applied $(basename "$p")"; done
./bootstrap.sh >/dev/null

# 本机 clippy（FRR 交叉编译要求用构建机架构的 clippy 生成代码）
cp -a "$SRC" /build/frr-native
(cd /build/frr-native && PYTHON=python3 ./configure --enable-clippy-only >/dev/null && make -j"$(nproc)" lib/clippy >/dev/null)

PKG_CONFIG=aarch64-linux-gnu-pkg-config PKG_CONFIG_LIBDIR=/usr/lib/aarch64-linux-gnu/pkgconfig:/usr/share/pkgconfig \
LIBYANG_CFLAGS="-I$YANG/usr/include" LIBYANG_LIBS="-L$YANG/usr/lib/aarch64-linux-gnu -lyang" \
PYTHON=python3 ./configure --host=aarch64-linux-gnu --build=x86_64-linux-gnu \
  --with-clippy=/build/frr-native/lib/clippy \
  --prefix=/usr --sysconfdir=/etc/frr --localstatedir=/var/run/frr \
  --sbindir=/usr/lib/frr --with-moduledir=/usr/lib/frr/modules \
  --enable-user=frr --enable-group=frr --enable-vty-group=frrvty \
  --enable-multipath=64 --disable-doc --disable-snmp --enable-fpm \
  --enable-configfile-mask=0640 --enable-logfile-mask=0640 \
  --disable-scripting CFLAGS="-O2 -g" >/dev/null
make -j"$(nproc)" >/dev/null
make install DESTDIR="$OUT/out" >/dev/null
install -D -m 0644 tools/etc/frr/daemons "$OUT/out/etc/frr/daemons"
install -D -m 0644 tools/etc/frr/vtysh.conf "$OUT/out/etc/frr/vtysh.conf"
touch /build/.frr-done
fi
file "$OUT/out/usr/lib/frr/zebra"

# ---------------- VPP arm64（头文件与库只解包，不安装）
cd "$OUT/debs"
base=https://packagecloud.io/fdio/release/ubuntu/pool/noble/main
for f in libv/vpp/libvppinfra_${VPP_VER}_arm64.deb libv/vpp/libvppinfra-dev_${VPP_VER}_arm64.deb \
         v/vpp/vpp_${VPP_VER}_arm64.deb v/vpp/vpp-dev_${VPP_VER}_arm64.deb \
         v/vpp/vpp-plugin-core_${VPP_VER}_arm64.deb v/vpp/vpp-crypto-engines_${VPP_VER}_arm64.deb; do
  local_copy="/src/whitebox-ne/docker/vppdebs/$(basename "$f")"
  if [[ -s "$local_copy" ]]; then cp "$local_copy" .; else
    curl -fsSL --retry 5 --connect-timeout 20 -o "$(basename "$f")" "$base/$f"; fi
done
VSYS=/build/vpp-arm64
for d in libvppinfra_*.deb libvppinfra-dev_*.deb vpp_*.deb vpp-dev_*.deb; do dpkg -x "$d" "$VSYS"; done

# ---------------- 合一组件
CC=aarch64-linux-gnu-gcc
make -C /src/whitebox-ne/src/cpbridge/frr clean >/dev/null
make -C /src/whitebox-ne/src/cpbridge/frr FRR_SRC="$SRC" CC=$CC \
  CFLAGS="-O2 -g -I$VSYS/usr/include -I$YANG/usr/include" LDFLAGS="-L$VSYS/usr/lib/aarch64-linux-gnu -Wl,-rpath-link,$VSYS/usr/lib/aarch64-linux-gnu"
make -C /src/whitebox-ne/src/cpbridge/frr install DESTDIR="$OUT/out" FRR_SRC="$SRC"
make -C /src/whitebox-ne/src/cpbridge/frr clean >/dev/null
make -C /src/whitebox-ne/src/cpbridge/shim clean >/dev/null
make -C /src/whitebox-ne/src/cpbridge/shim CC=$CC
make -C /src/whitebox-ne/src/cpbridge/shim install DESTDIR="$OUT/out"
make -C /src/whitebox-ne/src/cpbridge/shim clean >/dev/null
mkdir -p "$OUT/out/usr/lib/aarch64-linux-gnu/vpp_plugins"
$CC -O3 -DNDEBUG -fPIC -I"$VSYS/usr/include" -I"$VSYS/usr/include/vpp_plugins" \
  -I/src/whitebox-ne/src/cpbridge/include -Wno-address-of-packed-member -march=armv8-a+crc \
  -fvisibility=hidden -ffunction-sections -fdata-sections -shared -Wl,--gc-sections \
  -o "$OUT/out/usr/lib/aarch64-linux-gnu/vpp_plugins/cpbridge_plugin.so" \
  /src/whitebox-ne/src/cpbridge/vpp_plugin/*.c
file "$OUT/out/usr/lib/frr/modules/zebra_vpp.so" "$OUT/out/usr/lib/frr/libcpb_shim.so" \
  "$OUT/out/usr/lib/aarch64-linux-gnu/vpp_plugins/cpbridge_plugin.so"

# ---------------- 运行库 deb（以 ubuntu:24.04 基础镜像为起点，求 arm64 依赖闭包，只下载）
STATUS=/build/status-arm64
sed 's/^Architecture: amd64$/Architecture: arm64/' /build/status-base > "$STATUS"
mkdir -p /build/archives/partial
apt-get -q -o APT::Architecture=arm64 -o APT::Architectures::=arm64 -o Dir::State::status="$STATUS" \
  -o Dir::Cache::archives=/build/archives -o Debug::NoLocking=1 \
  install -y --download-only --no-install-recommends \
  iproute2 python3 python3-cryptography python3-paramiko python3-ncclient python3-grpcio snmpd snmp procps tcpdump \
  libc-ares2 libjson-c5 libyang2t64 libprotobuf-c1 libpcre2-8-0 libcap2 libelf1t64 libunwind8 \
  libreadline8t64 \
  "$OUT"/debs/libvppinfra_*.deb "$OUT"/debs/vpp_*.deb "$OUT"/debs/vpp-plugin-core_*.deb \
  "$OUT"/debs/vpp-crypto-engines_*.deb
cp /build/archives/*.deb "$OUT/rtdebs/"
ls "$OUT/rtdebs" | wc -l
chmod -R a+rX "$OUT"
echo "CROSS_BUILD_DONE $OUT"
