#!/bin/bash
# 离线安装（安装包根目录下的 install.sh 就是本文件）。
#
#   sudo ./install.sh host                 宿主机直装：FRR+VPP 合一组件装到 /usr，管理面装到 /opt/whitebox-ne。
#                                          一台机上可起多个网元（netns），组网测试用这个。
#   sudo ./install.sh docker routing       容器方式起一个网元（routing | security）
#   sudo ./install.sh check                只做架构与完整性检查
#
# 先校验：包的架构（ARCH 文件）必须等于本机 dpkg 架构，SHA256SUMS 必须全部通过。
# 环境变量（docker 模式）：WEB_PORT（路由默认 8787，安全默认 18081）、SSH_PORT（2222 / 12222）、NE_VPP_HEAP、NE_NAME
set -euo pipefail
MODE="${1:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi

die() { echo "错误：$*" >&2; exit 1; }

check() {
  local want have
  want="$(cat "$HERE/ARCH" 2>/dev/null || echo unknown)"
  have="$(dpkg --print-architecture 2>/dev/null || uname -m)"
  [[ "$want" == "$have" ]] || die "安装包架构是 $want，本机是 $have。请换用 whitebox-ne-offline-*-$have.tar.gz"
  if [[ -f "$HERE/SHA256SUMS" ]]; then
    (cd "$HERE" && sha256sum --quiet -c SHA256SUMS) || die "安装包文件校验失败（SHA256SUMS）"
  fi
  grep -q "24.04" /etc/os-release 2>/dev/null || echo "提示：本包按 Ubuntu 24.04 构建，其他发行版未验证"
  echo "架构 $have，版本 $(cat "$HERE/VERSION" 2>/dev/null)，校验通过"
}

# 只装本机没有、或比本机旧的 deb，避免降级
install_debs() {
  local f pkg ver cur todo=()
  for f in "$HERE"/host/debs/*.deb; do
    pkg="$(dpkg-deb -f "$f" Package)"
    ver="$(dpkg-deb -f "$f" Version)"
    cur="$(dpkg-query -W -f='${Version}' "$pkg" 2>/dev/null || true)"
    if [[ -z "$cur" ]] || dpkg --compare-versions "$cur" lt "$ver"; then
      todo+=("$f")
    fi
  done
  if [[ ${#todo[@]} -gt 0 ]]; then
    echo "安装 ${#todo[@]} 个 deb（离线）"
    VPP_INSTALL_SKIP_SYSCTL=1 dpkg -i "${todo[@]}" || {
      echo "dpkg 报依赖问题，尝试用本地包补齐（不联网）"
      VPP_INSTALL_SKIP_SYSCTL=1 apt-get install -y --no-download \
        "${todo[@]}" || die "依赖未满足，见上面的 dpkg 输出"
    }
  else
    echo "运行库与 VPP 已是同版本或更新，跳过 deb"
  fi
}

host() {
  check
  install_debs
  # 宿主机自带的 frr 包会占用同名路径
  if dpkg -s frr >/dev/null 2>&1; then
    echo "检测到发行版 frr 包，先停用并移除（合一模式需要本包带补丁的 FRR）"
    systemctl stop frr 2>/dev/null || true
    dpkg -r frr-pythontools frr >/dev/null 2>&1 || true
  fi
  systemctl disable --now vpp 2>/dev/null || true   # 网元自己起 VPP，不用系统服务
  # 网元按自己的 SNMP 配置在管理命名空间里起 snmpd；系统自带的 snmpd 服务会抢 161 端口
  systemctl disable --now snmpd 2>/dev/null || true
  # 网元主程序的 systemd 单元（每个网元一个实例 whitebox-ne@<网元名>，带看门狗与自动重启）
  if [[ -d /etc/systemd/system ]]; then
    install -m 0644 "$HERE/app/packaging/systemd/whitebox-ne@.service" /etc/systemd/system/whitebox-ne@.service
    mkdir -p /etc/whitebox-ne
    systemctl daemon-reload 2>/dev/null || true
  fi
  getent group frrvty >/dev/null || groupadd -r frrvty
  getent group frr >/dev/null || groupadd -r frr
  id frr >/dev/null 2>&1 || useradd -r -g frr -G frrvty -s /usr/sbin/nologin -d /var/run/frr frr
  # FRR daemon 以 -u root -g root 启动，vty 组校验要求 root 属于 frrvty，
  # 否则 privs_init 失败、所有 daemon 退出（ARM64 双机实测阻塞点）
  getent group frrvty >/dev/null && usermod -a -G frrvty root || true
  tar -C / -xzf "$HERE/host/frr-cpbridge-root.tar.gz"
  ldconfig
  mkdir -p /var/run/frr /var/log/frr /etc/frr /var/lib/whitebox /var/log/whitebox
  chown frr:frr /var/run/frr /var/log/frr
  rm -rf /opt/whitebox-ne.old
  [[ -d /opt/whitebox-ne ]] && mv /opt/whitebox-ne /opt/whitebox-ne.old
  cp -a "$HERE/app" /opt/whitebox-ne
  cp "$HERE/VERSION" "$HERE/ARCH" /opt/whitebox-ne/
  chmod +x /opt/whitebox-ne/scripts/*.sh /opt/whitebox-ne/scripts/necli
  ln -sf /opt/whitebox-ne/scripts/necli /usr/local/bin/necli
  # 自检
  /usr/lib/frr/zebra -v | head -1
  /usr/bin/vpp --version 2>&1 | head -1
  ls /usr/lib/frr/modules/zebra_vpp.so /usr/lib/frr/libcpb_shim.so >/dev/null
  ls /usr/lib/*-linux-gnu/vpp_plugins/cpbridge_plugin.so >/dev/null
  ldd /usr/lib/frr/modules/zebra_vpp.so | grep -q "not found" && die "zebra_vpp.so 缺依赖库"
  echo
  echo "已安装到 /usr（FRR/VPP 合一组件）与 /opt/whitebox-ne（管理面）。"
  echo "起一个网元（推荐，带守护与开机自启）：sudo systemctl enable --now whitebox-ne@cpe1"
  echo "    参数放在 /etc/whitebox-ne/cpe1.env（如 NE_PORT_COUNT=4）；安全能力导入 License 后重启生效"
  echo "起一个网元（前台调试）：   sudo /opt/whitebox-ne/scripts/start-ne.sh routing cpe1"
  echo "安全能力：签发方按设备 ESN（display license esn）签 License，放到网元目录后 license active <文件>，重启生效"
  echo "华为命令行：   sudo necli --name cpe1"
  echo "单机组网测试： cd /opt/whitebox-ne && sudo ./scripts/srv6-evpn-lab.sh"
  echo "两台虚机组网： 见 /opt/whitebox-ne/docs/组网测试方案-L3EVPN-SRv6.md"
}

docker_mode() {
  local PROFILE="${1:-routing}"
  [[ "$PROFILE" == routing || "$PROFILE" == security ]] || die "用法: $0 docker routing|security"
  check
  command -v docker >/dev/null || die "安装机需要已安装的 Docker（本包不负责安装 Docker 引擎）"
  gzip -dc "$HERE/image/whitebox-cpe.tar.gz" | docker load
  local img_arch
  img_arch="$(docker image inspect --format '{{.Architecture}}' whitebox-cpe:latest)"
  [[ "$img_arch" == "$(dpkg --print-architecture)" ]] || die "镜像架构 $img_arch 与本机不符"
  local NAME WEB_PORT HEAP PLUGINS BGP_PORT NETCONF_PORT SNMP_PORT METRICS_PORT SSH_PORT EXTRA=()
  # 一个版本：第二个参数只选端口布局和缺省网元名（便于同机起两台），安全能力看网元的 License。
  # 转发面堆和插件没显式给时由容器入口按 License 定。
  HEAP="${NE_VPP_HEAP:-}"; PLUGINS="${NE_VPP_PLUGINS:-}"
  if [[ "$PROFILE" == "security" ]]; then
    NAME="${NE_NAME:-cpe-security}"; WEB_PORT="${WEB_PORT:-18081}"; BGP_PORT="${BGP_PORT:-1179}"; NETCONF_PORT="${NETCONF_PORT:-1830}"
    SNMP_PORT="${SNMP_PORT:-1161}"; METRICS_PORT="${METRICS_PORT:-9096}"; SSH_PORT="${SSH_PORT:-12222}"; EXTRA=(-p "18443:18443/tcp")
  else
    NAME="${NE_NAME:-cpe-routing}"; WEB_PORT="${WEB_PORT:-8787}"; BGP_PORT="${BGP_PORT:-179}"; NETCONF_PORT="${NETCONF_PORT:-830}"
    SNMP_PORT="${SNMP_PORT:-161}"; METRICS_PORT="${METRICS_PORT:-9095}"; SSH_PORT="${SSH_PORT:-2222}"
  fi
  [[ "$WEB_PORT" != 8081 && "$BGP_PORT" != 8081 && "$NETCONF_PORT" != 8081 ]] || \
    die "宿主机 8081 已被占用。路由版用 8787，安全版用 18081，或设置 WEB_PORT"
  mkdir -p /var/lib/whitebox /etc/whitebox-ne/license
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker run -d --name "$NAME" --restart unless-stopped \
    --cap-add NET_ADMIN --cap-add NET_RAW --cap-add SYS_ADMIN --cap-add IPC_LOCK \
    --device /dev/net/tun \
    -e NE_PROFILE="$PROFILE" -e NE_NAME="$NAME" -e NE_IN_CONTAINER=1 \
    ${HEAP:+-e NE_VPP_HEAP="$HEAP"} ${PLUGINS:+-e NE_VPP_PLUGINS="$PLUGINS"} \
    -v /var/lib/whitebox:/var/lib/whitebox -v /etc/whitebox-ne/license:/etc/whitebox-ne/license:ro \
    -p "${WEB_PORT}:8080/tcp" -p "${BGP_PORT}:179/tcp" -p "${NETCONF_PORT}:830/tcp" \
    -p "${SNMP_PORT}:161/udp" -p "${METRICS_PORT}:9095/tcp" -p "${SSH_PORT}:22/tcp" "${EXTRA[@]}" \
    whitebox-cpe:latest
  echo "已启动 ${NAME}  转发面资源：${HEAP:-按 License}  安全能力：看网元 License（display license）"
  echo "CLI: docker exec -it ${NAME} python3 -m ge_ne.cli"
  echo "Web: https://<本机地址>:${WEB_PORT}/  用户 admin，口令见 /var/lib/whitebox/${NAME}/mgmt.password"
  echo "SSH: 在网元上 stelnet server enable 后 ssh -p ${SSH_PORT} <用户>@<本机地址>（容器内 SSH 端口保持缺省 22）"
}

case "$MODE" in
  host) host ;;
  docker) docker_mode "${2:-routing}" ;;
  check) check ;;
  routing|security) docker_mode "$MODE" ;;   # 兼容旧用法 ./install.sh routing
  *) sed -n 2,11p "$0"; exit 2 ;;
esac
