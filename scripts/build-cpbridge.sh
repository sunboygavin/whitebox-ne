#!/bin/bash
# 编译并安装 FRR+VPP 合一所需的组件（Ubuntu 24.04）：
#   1. FRR 8.4.4 源码 + src/cpbridge/frr_patches（zebra 管理状态钩子）
#   2. zebra 模块 zebra_vpp.so（接口来自 VPP，表项走 VPP API）
#   3. 协议进程 shim libcpb_shim.so（报文走 cpbridge unix socket）
#   4. VPP 插件 cpbridge_plugin.so（接口上报、punt 上送、报文下发）
#
# 前提：已安装 VPP 26.10 的 vpp / vpp-dev / libvppinfra-dev（scripts/install-deps.sh 会装）。
# 用法：sudo ./scripts/build-cpbridge.sh [--skip-frr | --only-frr]
#   FRR_SRC=/path  复用已编译的 FRR 源码树
#   DESTDIR=/out   安装到暂存目录（Docker 多阶段构建用）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FRR_TAG="${FRR_TAG:-frr-8.4.4}"
FRR_SRC="${FRR_SRC:-/usr/src/frr}"
DESTDIR="${DESTDIR:-}"
JOBS="${JOBS:-$(nproc)}"
SKIP_FRR=0
ONLY_FRR=0
[[ "${1:-}" == "--skip-frr" ]] && SKIP_FRR=1
[[ "${1:-}" == "--only-frr" ]] && ONLY_FRR=1
# 有 ccache 就用（Docker 构建挂了缓存目录时，改补丁后的重编只编改动的文件）
if command -v ccache >/dev/null && [[ -z "${CC:-}" ]]; then
  export CC="ccache gcc"
fi

export DEBIAN_FRONTEND=noninteractive
if [[ "${NO_APT:-}" != "1" ]]; then
  apt-get update -q
  apt-get install -y -q --no-install-recommends \
    build-essential cmake pkg-config git autoconf automake libtool make \
    libreadline-dev texinfo bison flex libc-ares-dev python3-dev \
    libjson-c-dev libelf-dev libcap-dev libyang2-dev libprotobuf-c-dev \
    protobuf-c-compiler libpcre2-dev libunwind-dev ca-certificates ccache
fi

if ! getent group frrvty >/dev/null; then groupadd -r frrvty; fi
if ! getent group frr >/dev/null; then groupadd -r frr; fi
if ! id frr >/dev/null 2>&1; then
  useradd -r -g frr -G frrvty -s /usr/sbin/nologin -d /var/run/frr frr
fi

if [[ $SKIP_FRR -eq 0 ]]; then
  if [[ ! -d "$FRR_SRC/.git" ]]; then
    git clone --depth 1 -b "$FRR_TAG" https://github.com/FRRouting/frr.git "$FRR_SRC"
  fi
  cd "$FRR_SRC"
  for p in "$ROOT"/src/cpbridge/frr_patches/*.patch; do
    if git apply --check "$p" 2>/dev/null; then
      git apply "$p"
      echo "applied $(basename "$p")"
    else
      git apply --reverse --check "$p" 2>/dev/null && echo "already applied $(basename "$p")"
    fi
  done
  if [[ ! -f Makefile ]]; then
    ./bootstrap.sh
    # FRR 8.4 的 clippy 不兼容 Python 3.13，固定用系统 3.12
    PYTHON="$(command -v python3.12 || command -v python3)" ./configure \
      --prefix=/usr --sysconfdir=/etc/frr --localstatedir=/var/run/frr \
      --sbindir=/usr/lib/frr --with-moduledir=/usr/lib/frr/modules \
      --enable-user=frr --enable-group=frr --enable-vty-group=frrvty \
      --enable-multipath=64 --disable-doc --disable-snmp --enable-fpm \
      --enable-configfile-mask=0640 --enable-logfile-mask=0640 \
      --disable-scripting CFLAGS="-O2 -g"
  fi
  make -j"$JOBS"
  make install DESTDIR="$DESTDIR"
  install -D -m 0644 tools/etc/frr/daemons "$DESTDIR/etc/frr/daemons"
  install -D -m 0644 tools/etc/frr/vtysh.conf "$DESTDIR/etc/frr/vtysh.conf"
  [[ -z "$DESTDIR" ]] && ldconfig
fi
if [[ $ONLY_FRR -eq 1 ]]; then
  echo "FRR installed${DESTDIR:+ into $DESTDIR}"
  exit 0
fi

make -C "$ROOT/src/cpbridge/frr" FRR_SRC="$FRR_SRC" clean all
make -C "$ROOT/src/cpbridge/frr" FRR_SRC="$FRR_SRC" install DESTDIR="$DESTDIR"
make -C "$ROOT/src/cpbridge/shim" clean all
make -C "$ROOT/src/cpbridge/shim" install DESTDIR="$DESTDIR"

BUILD="$(mktemp -d)"
cmake -S "$ROOT/src/cpbridge/vpp_plugin" -B "$BUILD" -DCMAKE_BUILD_TYPE=Release >/dev/null
cmake --build "$BUILD" -j"$JOBS"
# x86_64-linux-gnu / aarch64-linux-gnu，与 VPP 插件目录一致
MULTIARCH="$(gcc -dumpmachine 2>/dev/null | sed 's/-pc-/-/; s/-unknown-/-/')"
[[ -n "$MULTIARCH" ]] || MULTIARCH="$(dpkg-architecture -qDEB_HOST_MULTIARCH)"
install -D -m 0644 "$BUILD/lib/vpp_plugins/cpbridge_plugin.so" \
  "$DESTDIR/usr/lib/${MULTIARCH}/vpp_plugins/cpbridge_plugin.so"
rm -rf "$BUILD"

echo "cpbridge components installed${DESTDIR:+ into $DESTDIR}:"
echo "  /usr/lib/frr/modules/zebra_vpp.so"
echo "  /usr/lib/frr/libcpb_shim.so"
echo "  /usr/lib/${MULTIARCH}/vpp_plugins/cpbridge_plugin.so"
