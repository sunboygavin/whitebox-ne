#!/bin/bash
# 离线安装（安装包根目录下的 install.sh 就是本文件）。
#
#   sudo ./install.sh preflight            安装前体检（不改系统）：架构、系统、CPU/内存、内核、端口、冲突服务
#   sudo ./install.sh host                 宿主机直装：FRR+VPP 合一组件装到 /usr，管理面装到 /opt/whitebox-ne。
#                                          一台机上可起多个网元（netns），组网测试用这个。
#   sudo ./install.sh upgrade              升级：记下在运行的网元 → 停 → 装新版本 → 起 → 等就绪；起不来自动回退旧版本
#   sudo ./install.sh rollback             回退到上一次安装前的版本（程序文件；网元配置不动）
#   sudo ./install.sh uninstall [--purge]  卸载（--purge 连网元配置 /var/lib/whitebox 一起删）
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
BK=/var/lib/whitebox-ne-install        # 每次安装前的旧版本备份（回退用）
VPP_HOLD=(vpp vpp-plugin-core vpp-crypto-engines libvppinfra)

# 安装前体检：只读，不改系统。FAIL 时 host/upgrade 拒绝继续（--force 跳过）
preflight() {
  local fail=0 warn=0
  p() { echo "PASS  $*"; }
  w() { echo "WARN  $*"; warn=$((warn + 1)); }
  f() { echo "FAIL  $*"; fail=$((fail + 1)); }
  local want have
  want="$(cat "$HERE/ARCH" 2>/dev/null || echo unknown)"; have="$(dpkg --print-architecture 2>/dev/null || uname -m)"
  [[ "$want" == "$have" ]] && p "架构 $have" || f "安装包架构 $want，本机 $have（换 whitebox-ne-offline-*-$have.tar.gz）"
  grep -q 'VERSION_ID="24.04"' /etc/os-release 2>/dev/null && p "Ubuntu 24.04" || w "不是 Ubuntu 24.04（未验证）"
  [[ "$(nproc)" -ge 2 ]] && p "CPU $(nproc) 核" || f "CPU 只有 $(nproc) 核（VPP 主线程轮询占满 1 核，至少 2 核）"
  local mem; mem=$(( $(awk '/MemTotal/{print $2}' /proc/meminfo) / 1024 ))
  [[ "$mem" -ge 2048 ]] && p "内存 ${mem} MB" || w "内存 ${mem} MB（每台网元建议 ≥1 GB，系统另留）"
  local kv; kv="$(uname -r)"
  [[ "$(printf '%s\n5.4\n' "${kv%%-*}" | sort -V | head -1)" == 5.4 ]] && p "内核 $kv" || w "内核 $kv 低于 5.4（af_xdp 不可用）"
  [[ -e /proc/net/packet ]] && p "内核支持 af_packet" || f "内核没有 AF_PACKET（modprobe af_packet）"
  local free; free=$(df -Pm /var | awk 'NR==2{print $4}')
  [[ "$free" -ge 2048 ]] && p "/var 剩余 ${free} MB" || w "/var 剩余 ${free} MB（日志与诊断建议 ≥2 GB）"
  local s
  for s in frr vpp snmpd; do
    systemctl is-active --quiet "$s" 2>/dev/null && w "系统服务 $s 在运行（安装时会停用）"
  done
  dpkg -s frr >/dev/null 2>&1 && w "装有发行版 frr 包（安装时会移除，本产品用带补丁的 FRR）"
  command -v ss >/dev/null && for s in 830 8080 9095; do
    ss -Hltn "sport = :$s" | grep -q . && w "TCP $s 已被占用：$(ss -Hltnp "sport = :$s" | grep -o 'users:(("[^"]*' | head -1 | cut -d'"' -f2)（网元管理服务用这个端口，可在网元上改）"
  done
  ss -Hltn "sport = :22" 2>/dev/null | grep -q . && w "TCP 22 是宿主机 sshd：网元 SSH 要换端口（ssh server port 2222）"
  [[ -d /run/systemd/system ]] && p "systemd" || w "没有 systemd（只能前台起网元，没有开机自启与看门狗）"
  echo "体检：失败 $fail，警告 $warn"
  return $fail
}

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

# 本包将覆盖的 /usr 文件先备份一份（回退用），连同上一版管理面、组件清单
backup() {
  mkdir -p "$BK"
  local old; old="$(cat /opt/whitebox-ne/VERSION 2>/dev/null | tr ' ()' '__' || echo none)"
  [[ -d /opt/whitebox-ne ]] || return 0
  rm -rf "$BK/prev"; mkdir -p "$BK/prev"
  tar -tzf "$HERE/host/frr-cpbridge-root.tar.gz" | sed 's#^\./#/#' | while read -r f; do [[ -f "$f" ]] && echo "$f"; done \
    > "$BK/prev/files.txt"
  tar -C / -czf "$BK/prev/usr-files.tar.gz" -T "$BK/prev/files.txt" 2>/dev/null || true
  cp -a /opt/whitebox-ne "$BK/prev/opt"
  [[ -f /opt/whitebox-ne/INSTALLED_FILES ]] && cp /opt/whitebox-ne/INSTALLED_FILES "$BK/prev/"
  # 旧版本的 deb 留一份，回退时能降回去
  [[ -d /opt/whitebox-ne/.debs ]] && cp -a /opt/whitebox-ne/.debs "$BK/prev/debs"
  echo "$old" > "$BK/prev/VERSION"
  echo "已备份当前版本 $old 到 $BK/prev（回退用）"
}

running_nes() {
  local d n
  for d in /var/lib/whitebox/*/; do
    n="$(basename "$d")"
    python3 - "$d" <<'PY' 2>/dev/null && echo "$n"
import json, os, sys
d = sys.argv[1]
try:
    pid = json.load(open(d + "process.json")).get("supervisor_pid")
    os.kill(int(pid), 0)
except Exception:
    sys.exit(1)
PY
  done
}

host() {
  check
  if [[ "${FORCE:-0}" != 1 ]]; then preflight >/dev/null || { preflight; die "安装前体检有失败项（确认无碍可加 --force）"; }; fi
  backup
  install_debs
  # VPP 与 cpbridge 插件、zebra_vpp 按同一版本编译：锁住，防止系统升级单独把 VPP 升上去导致插件加载失败
  local held=()
  for p in "${VPP_HOLD[@]}"; do dpkg -s "$p" >/dev/null 2>&1 && held+=("$p"); done
  [[ ${#held[@]} -gt 0 ]] && apt-mark hold "${held[@]}" >/dev/null && echo "已锁定 ${held[*]}（升级只用新离线包）"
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
  [[ -f "$HERE/COMPONENTS.json" ]] && cp "$HERE/COMPONENTS.json" /opt/whitebox-ne/
  tar -tzf "$HERE/host/frr-cpbridge-root.tar.gz" | sed 's#^\./#/#' | grep -v '/$' > /opt/whitebox-ne/INSTALLED_FILES
  mkdir -p /opt/whitebox-ne/.debs && cp "$HERE"/host/debs/vpp*.deb "$HERE"/host/debs/libvppinfra*.deb /opt/whitebox-ne/.debs/ 2>/dev/null || true
  chmod +x /opt/whitebox-ne/scripts/*.sh /opt/whitebox-ne/scripts/necli /opt/whitebox-ne/scripts/wbctl
  ln -sf /opt/whitebox-ne/scripts/necli /usr/local/bin/necli
  ln -sf /opt/whitebox-ne/scripts/wbctl /usr/local/bin/wbctl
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
  echo "统筹管理：     sudo wbctl doctor（体检）| versions（组件配套）| status <网元> | diag <网元>（诊断包）"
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
    SNMP_PORT="${SNMP_PORT:-1161}"; METRICS_PORT="${METRICS_PORT:-9096}"; SSH_PORT="${SSH_PORT:-12222}"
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

# 升级：停正在运行的网元 → 装 → 逐台起 → 等就绪；有网元起不来就整体回退并重新起旧版本
upgrade() {
  check
  local nes=() n ok=1 old new
  mapfile -t nes < <(running_nes)
  old="$(cat /opt/whitebox-ne/VERSION 2>/dev/null || echo 无)"; new="$(cat "$HERE/VERSION")"
  echo "升级 $old -> $new；运行中的网元：${nes[*]:-无}"
  # 网元不停：先装新版本（运行中的进程继续用已加载的旧程序），再让每个网元原地热重启换成新程序。
  # 原地热重启保留网络命名空间与业务口，按运行配置恢复（未保存的配置不丢）；停了再起会拆掉业务口。
  if ! ( host ); then
    echo "新版本安装失败"
    ok=0
  else
    for n in "${nes[@]}"; do ne_reload "$n" || { ok=0; echo "网元 $n 在新版本上没有就绪"; }; done
  fi
  if [[ $ok == 1 ]]; then
    echo "升级完成：$new"; return 0
  fi
  echo "升级失败，自动回退到 $old"
  rollback
  for n in "${nes[@]}"; do ne_reload "$n" || echo "回退后网元 $n 仍没有就绪，见 wbctl doctor $n"; done
  return 1
}

# 原地热重启（SIGUSR2）并等它重新就绪：换成新装的程序，按运行配置恢复
ne_reload() {
  local f="/var/lib/whitebox/$1/lifecycle.json" pid before i
  pid="$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['supervisor_pid'])" \
         "/var/lib/whitebox/$1/process.json" 2>/dev/null)" || return 1
  before="$(stat -c %Y.%N "$f" 2>/dev/null || echo 0)"
  kill -USR2 "$pid" 2>/dev/null || return 1
  for ((i = 0; i < 300; i++)); do
    if [[ "$(stat -c %Y.%N "$f" 2>/dev/null || echo 0)" != "$before" ]] && grep -q '"phase": "ready"' "$f" 2>/dev/null; then
      echo "网元 $1 已换成 $(cat /opt/whitebox-ne/VERSION) 并就绪"; return 0
    fi
    sleep 1
  done
  return 1
}

ne_stop() {
  local pid i
  pid="$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['supervisor_pid'])" \
         "/var/lib/whitebox/$1/process.json" 2>/dev/null || true)"
  if [[ -f /etc/systemd/system/whitebox-ne@.service ]] && systemctl is-active --quiet "whitebox-ne@$1"; then
    systemctl stop "whitebox-ne@$1"
  else
    /opt/whitebox-ne/scripts/stop-ne.sh "$1" >/dev/null 2>&1 || true
  fi
  # 等主程序真正退出（转发面占内存大，新旧同时在跑会把内存吃光）
  for ((i = 0; i < 60; i++)); do
    [[ -z "$pid" ]] || ! kill -0 "$pid" 2>/dev/null && break
    sleep 1
  done
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null
  return 0
}

ne_start() {
  local i
  if [[ -f /etc/systemd/system/whitebox-ne@.service && ( -f "/etc/whitebox-ne/$1.env" ) ]] || \
     systemctl is-enabled --quiet "whitebox-ne@$1" 2>/dev/null; then
    systemctl start "whitebox-ne@$1" || return 1
  else
    setsid nohup /opt/whitebox-ne/scripts/start-ne.sh routing "$1" >> "/var/log/whitebox/$1-start.out" 2>&1 &
  fi
  for ((i = 0; i < 240; i++)); do
    grep -q '"phase": "ready"' "/var/lib/whitebox/$1/lifecycle.json" 2>/dev/null && { echo "网元 $1 就绪"; return 0; }
    sleep 1
  done
  return 1
}

rollback() {
  [[ -d "$BK/prev/opt" ]] || die "没有可回退的版本（$BK/prev 不存在）"
  echo "回退到 $(cat "$BK/prev/VERSION")"
  if [[ -d "$BK/prev/debs" ]]; then
    apt-mark unhold "${VPP_HOLD[@]}" >/dev/null 2>&1 || true
    VPP_INSTALL_SKIP_SYSCTL=1 dpkg -i "$BK"/prev/debs/*.deb >/dev/null || echo "提示：VPP 包降级失败，保留当前 VPP"
  fi
  # 新版本多出来的文件删掉，再把旧文件放回
  if [[ -f /opt/whitebox-ne/INSTALLED_FILES && -f "$BK/prev/files.txt" ]]; then
    { grep -vxF -f "$BK/prev/files.txt" /opt/whitebox-ne/INSTALLED_FILES || true; } | while read -r f; do rm -f "$f"; done
  fi
  [[ -f "$BK/prev/usr-files.tar.gz" ]] && tar -C / -xzf "$BK/prev/usr-files.tar.gz"
  ldconfig
  rm -rf /opt/whitebox-ne
  cp -a "$BK/prev/opt" /opt/whitebox-ne
  local held=()
  for p in "${VPP_HOLD[@]}"; do dpkg -s "$p" >/dev/null 2>&1 && held+=("$p"); done
  [[ ${#held[@]} -gt 0 ]] && apt-mark hold "${held[@]}" >/dev/null
  echo "已回退到 $(cat /opt/whitebox-ne/VERSION 2>/dev/null)"
}

uninstall() {
  local n
  for n in $(running_nes); do ne_stop "$n"; done
  for n in $(systemctl list-units --all --plain --no-legend 'whitebox-ne@*' 2>/dev/null | awk '{print $1}'); do
    systemctl disable --now "$n" >/dev/null 2>&1 || true
  done
  if [[ -f /opt/whitebox-ne/INSTALLED_FILES ]]; then
    while read -r f; do rm -f "$f"; done < /opt/whitebox-ne/INSTALLED_FILES
  fi
  rm -f /usr/local/bin/necli /usr/local/bin/wbctl /etc/systemd/system/whitebox-ne@.service
  systemctl daemon-reload 2>/dev/null || true
  apt-mark unhold "${VPP_HOLD[@]}" >/dev/null 2>&1 || true
  rm -rf /opt/whitebox-ne /opt/whitebox-ne.old "$BK"
  if [[ "${PURGE:-0}" == 1 ]]; then
    rm -rf /var/lib/whitebox /var/log/whitebox /etc/whitebox-ne
    echo "已卸载并删除网元配置与日志"
  else
    echo "已卸载。网元配置与日志保留在 /var/lib/whitebox、/var/log/whitebox（--purge 一起删）"
  fi
  echo "VPP 软件包保留（apt remove vpp vpp-plugin-core 可删）"
}

for a in "$@"; do
  case "$a" in --force) FORCE=1 ;; --purge) PURGE=1 ;; esac
done

case "$MODE" in
  preflight) preflight ;;
  host) host ;;
  upgrade) upgrade ;;
  rollback)
    mapfile -t _nes < <(running_nes)
    rollback
    for _n in "${_nes[@]}"; do ne_reload "$_n" || echo "网元 $_n 回退后没有就绪，见 wbctl doctor $_n"; done ;;
  uninstall) uninstall ;;
  docker) docker_mode "${2:-routing}" ;;
  check) check ;;
  routing|security) docker_mode "$MODE" ;;   # 兼容旧用法 ./install.sh routing
  *) sed -n 2,16p "$0"; exit 2 ;;
esac
