#!/bin/bash
# VRRP（主备网关切换、上行联动）与 LLDP 邻居发现 单机组网测试。
#
#            主机 H 10.5.0.10（网关 = 虚地址 10.5.0.1）
#                       │ 网桥 lan5
#        GE0/0/0 10.5.0.2 ┴ 10.5.0.3 GE0/0/0
#          [R1] VRRP 1 优先级 120          [R2] VRRP 1 优先级 100
#        GE0/0/1 10.6.0.2 ┬ 10.6.0.3 GE0/0/1
#                       │ 网桥 up6
#            服务器 S 10.6.0.10
#
# 用法：sudo ./scripts/vrrp-lldp-lab.sh [--keep | --clean]
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1
EVID="${ROOT}/build/evidence-vrrp"
[[ "${1:-}" == "--clean" ]] || { rm -rf "$EVID"; mkdir -p "$EVID"; }
REPORT="$EVID/report.txt"
PASS=0
FAIL=0
log() { echo "$@" | tee -a "$REPORT"; }
ok() { PASS=$((PASS + 1)); log "PASS $*"; }
bad() { FAIL=$((FAIL + 1)); log "FAIL $*"; }
wait_for() {
  local t="$1" what="$2"; shift 2
  local i
  for ((i = 0; i < t; i++)); do
    if "$@" >/dev/null 2>&1; then ok "$what (${i}s)"; return 0; fi
    sleep 1
  done
  bad "$what (超时 ${t}s)"
  return 1
}
cli() {
  local n="$1"; shift
  local a=() c out
  for c in "$@"; do a+=(-c "$c"); done
  out="$(python3 -m ge_ne.cli --name "$n" "${a[@]}" 2>&1)"
  { echo "### $(date '+%F %T') $n"; for c in "$@"; do echo "> $c"; done; echo "$out"; } >> "$EVID/cli-$n.log"
  if grep -q "Error:" <<<"$out"; then bad "$n 配置出错：$(grep 'Error:' <<<"$out" | head -3 | tr '\n' ' ')"; return 1; fi
  return 0
}
show() {
  local out
  out="$(python3 -m ge_ne.cli --name "$1" -c "$2" 2>&1)"
  { echo "### $(date '+%F %T') <$1> $2"; echo "$out"; echo; } >> "$EVID/display-$1.txt"
  echo "$out"
}
state() { show "$1" "display vrrp brief" | awk '$1=="1"{print $2}'; }

cleanup() {
  for n in r1 r2; do "$ROOT/scripts/stop-ne.sh" "$n" >/dev/null 2>&1; rm -rf "/var/lib/whitebox/$n" "/var/log/whitebox/$n"; done
  for ns in vh vs; do ip netns del "$ns" 2>/dev/null; done
  ip link del lan5 2>/dev/null; ip link del up6 2>/dev/null; ip link del vhh 2>/dev/null; ip link del vsh 2>/dev/null
}
cleanup
[[ "${1:-}" == "--clean" ]] && exit 0
sysctl -qw net.bridge.bridge-nf-call-iptables=0 2>/dev/null

log "===== 1. 启动两台路由版网元 ====="
for n in r1:v r2:w; do
  NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_PEER_TAG="${n#*:}" \
    NE_PORT_ATTACH=veth-host-peer NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_FACTORY_RESET=1 \
    setsid nohup "$ROOT/scripts/start-ne.sh" routing "${n%%:*}" >"$EVID/start-${n%%:*}.log" 2>&1 &
done
for n in r1 r2; do wait_for 120 "$n 启动" grep -q "started $n" "$EVID/start-$n.log"; done
ip link add lan5 type bridge && ip link set lan5 up
ip link add up6 type bridge && ip link set up6 up
# Linux 网桥缺省不转发 01:80:C2:00:00:0E（LLDP）：打开 group_fwd_mask 第 14 位，模拟直连线缆
for b in lan5 up6; do echo 16384 > "/sys/class/net/$b/bridge/group_fwd_mask"; done
for x in ge000v ge000w; do ip link set "$x" master lan5; ip link set "$x" up; done
for x in ge001v ge001w; do ip link set "$x" master up6; ip link set "$x" up; done
ip netns add vh; ip link add vhh type veth peer name vh0; ip link set vhh master lan5; ip link set vhh up; ip link set vh0 netns vh
ip netns add vs; ip link add vsh type veth peer name vs0; ip link set vsh master up6; ip link set vsh up; ip link set vs0 netns vs
ip netns exec vh sh -c 'ip link set lo up; ip link set vh0 up; ip addr add 10.5.0.10/24 dev vh0; ip route add default via 10.5.0.1'
ip netns exec vs sh -c 'ip link set lo up; ip link set vs0 up; ip addr add 10.6.0.10/24 dev vs0; ip route add 10.5.0.0/24 via 10.6.0.2'

log "===== 2. 华为命令配置 ====="
cfg() {  # cfg <网元> <末位> <优先级>
  cli "$1" "system-view" "sysname ${1^^}" \
    "interface LoopBack0" "ip address 9.9.9.$2 255.255.255.255" "quit" \
    "interface GE0/0/0" "undo shutdown" "description to-LAN" "ip address 10.5.0.$2 255.255.255.0" \
    "vrrp vrid 1 virtual-ip 10.5.0.1" "vrrp vrid 1 priority $3" \
    "vrrp vrid 1 track interface GE0/0/1 reduced 30" "quit" \
    "interface GE0/0/1" "undo shutdown" "description to-core" "ip address 10.6.0.$2 255.255.255.0" "quit" \
    "lldp enable" "return"
}
cfg r1 2 120 && ok "R1 配置下发"
cfg r2 3 100 && ok "R2 配置下发"

log "===== 3. VRRP 选举与转发 ====="
wait_for 20 "R1 为 Master" sh -c "[ \"\$(python3 -m ge_ne.cli --name r1 -c 'display vrrp brief' | awk '\$1==\"1\"{print \$2}')\" = Master ]"
wait_for 20 "R2 为 Backup" sh -c "[ \"\$(python3 -m ge_ne.cli --name r2 -c 'display vrrp brief' | awk '\$1==\"1\"{print \$2}')\" = Backup ]"
show r1 "display vrrp" | tee -a "$REPORT" >/dev/null
show r2 "display vrrp brief" | tee -a "$REPORT"
wait_for 10 "主机 ping 虚地址 10.5.0.1" ip netns exec vh ping -c 1 -W 1 10.5.0.1
wait_for 10 "主机经虚网关访问服务器" ip netns exec vh ping -c 1 -W 1 10.6.0.10

log "===== 4. 主设备下行口故障：备升主，业务不断 ====="
ip netns exec vh ping -i 0.2 -c 100 -W 1 10.5.0.1 > "$EVID/ping-failover.txt" 2>&1 &
PING=$!
sleep 2
cli r1 "system-view" "interface GE0/0/0" "shutdown" "return"
wait_for 10 "R2 升为 Master" sh -c "[ \"\$(python3 -m ge_ne.cli --name r2 -c 'display vrrp brief' | awk '\$1==\"1\"{print \$2}')\" = Master ]"
wait "$PING"
lost="$(awk '/packets transmitted/{print $1-$4}' "$EVID/ping-failover.txt")"
log "切换期间 100 个 ping（间隔 0.2 秒）丢 ${lost} 个"
[[ "${lost:-99}" -le 20 ]] && ok "主备切换丢包 ${lost} 个（≤4 秒）" || bad "切换丢包过多：${lost}"
cli r1 "system-view" "interface GE0/0/0" "undo shutdown" "return"
wait_for 15 "R1 恢复后抢占回 Master" sh -c "[ \"\$(python3 -m ge_ne.cli --name r1 -c 'display vrrp brief' | awk '\$1==\"1\"{print \$2}')\" = Master ]"

log "===== 5. 上行口联动：R1 上行 down，优先级降 30 → R2 接管 ====="
cli r1 "system-view" "interface GE0/0/1" "shutdown" "return"
wait_for 15 "R1 上行 down 后 R2 为 Master" sh -c "[ \"\$(python3 -m ge_ne.cli --name r2 -c 'display vrrp brief' | awk '\$1==\"1\"{print \$2}')\" = Master ]"
show r1 "display vrrp" | tee -a "$REPORT" | grep -q "PriorityRun     : 90" && ok "R1 运行优先级 120-30=90" || bad "R1 运行优先级不是 90"
cli r1 "system-view" "interface GE0/0/1" "undo shutdown" "return"
wait_for 15 "R1 上行恢复后回到 Master" sh -c "[ \"\$(python3 -m ge_ne.cli --name r1 -c 'display vrrp brief' | awk '\$1==\"1\"{print \$2}')\" = Master ]"

log "===== 6. LLDP ====="
wait_for 40 "R1 在 GE0/0/0 上发现 R2" sh -c "python3 -m ge_ne.cli --name r1 -c 'display lldp neighbor brief' | grep -q '^GE0/0/0'"
show r1 "display lldp neighbor brief" | tee -a "$REPORT"
show r1 "display lldp neighbor" >/dev/null
show r1 "display lldp local" | tee -a "$REPORT" >/dev/null
if show r1 "display lldp neighbor brief" | grep -E '^GE0/0/0 ' | grep -qE '([0-9a-f]{2}:){5}[0-9a-f]{2} +GE0/0/0 '; then
  ok "R1 GE0/0/0 的邻居：机箱 ID 为 MAC，对端端口 GE0/0/0"
else bad "邻居机箱 ID/端口不对"; fi
show r1 "display current-configuration" | grep -E "lldp|vrrp" | tee -a "$REPORT" >/dev/null

log "===== 7. IPv6 VRRP（vrrp6，VRRPv3）====="
V6H="python3 ${ROOT}/tests/v6host.py"
(ip netns exec vs $V6H serve --dev vs0 --ip 2001:db8:6::10 --seconds 900 >/dev/null 2>&1 &)
vh6() { ip netns exec vh $V6H ping --dev vh0 --ip 2001:db8:5::10 --gw 2001:db8:5::1 --dst "$1" --count "${2:-2}" --timeout 2; }
state6() { python3 -m ge_ne.cli --name "$1" -c 'display vrrp6 brief' | awk '$1=="2"{print $2}'; }
cfg6() {  # cfg6 <网元> <末位> <优先级>
  cli "$1" "system-view" \
    "interface GE0/0/0" "ipv6 enable" "ipv6 address 2001:db8:5::$2 64" \
    "vrrp6 vrid 2 virtual-ip FE80::1 link-local" "vrrp6 vrid 2 virtual-ip 2001:db8:5::1" "vrrp6 vrid 2 priority $3" \
    "vrrp6 vrid 2 track interface GE0/0/1 reduced 30" "quit" \
    "interface GE0/0/1" "ipv6 enable" "ipv6 address 2001:db8:6::$2 64" "return"
}
cfg6 r1 2 120 && ok "R1 vrrp6 配置下发"
cfg6 r2 3 100 && ok "R2 vrrp6 配置下发"
wait_for 20 "R1 vrrp6 为 Master" sh -c "[ \"\$(python3 -m ge_ne.cli --name r1 -c 'display vrrp6 brief' | awk '\$1==\"2\"{print \$2}')\" = Master ]"
wait_for 20 "R2 vrrp6 为 Backup" sh -c "[ \"\$(python3 -m ge_ne.cli --name r2 -c 'display vrrp6 brief' | awk '\$1==\"2\"{print \$2}')\" = Backup ]"
show r1 "display vrrp6" | tee -a "$REPORT" >/dev/null
show r1 "display vrrp6 brief" | tee -a "$REPORT"
[[ "$(state r1)" == Master ]] && ok "IPv4 VRRP 备份组 1 不受影响（R1 仍为 Master）" || bad "IPv4 VRRP 状态被影响"
wait_for 15 "主机 ping IPv6 虚地址 2001:db8:5::1" vh6 2001:db8:5::1 1
wait_for 15 "主机经 IPv6 虚网关访问服务器 2001:db8:6::10" vh6 2001:db8:6::10 1
cli r1 "system-view" "interface GE0/0/0" "shutdown" "return"
wait_for 15 "R1 下行 down：R2 vrrp6 升为 Master" sh -c "[ \"\$(python3 -m ge_ne.cli --name r2 -c 'display vrrp6 brief' | awk '\$1==\"2\"{print \$2}')\" = Master ]"
wait_for 15 "切换后主机经虚网关访问服务器" vh6 2001:db8:6::10 1
cli r1 "system-view" "interface GE0/0/0" "undo shutdown" "return"
wait_for 20 "R1 恢复后 vrrp6 抢占回 Master" sh -c "[ \"\$(python3 -m ge_ne.cli --name r1 -c 'display vrrp6 brief' | awk '\$1==\"2\"{print \$2}')\" = Master ]"
cli r1 "system-view" "interface GE0/0/1" "shutdown" "return"
wait_for 15 "R1 上行 down（联动降 30）：R2 vrrp6 为 Master" sh -c "[ \"\$(python3 -m ge_ne.cli --name r2 -c 'display vrrp6 brief' | awk '\$1==\"2\"{print \$2}')\" = Master ]"
cli r1 "system-view" "interface GE0/0/1" "undo shutdown" "return"
wait_for 20 "R1 上行恢复后 vrrp6 回到 Master" sh -c "[ \"\$(python3 -m ge_ne.cli --name r1 -c 'display vrrp6 brief' | awk '\$1==\"2\"{print \$2}')\" = Master ]"
show r1 "display current-configuration interface GE0/0/0" | tee -a "$REPORT" | grep -q "vrrp6 vrid 2 virtual-ip FE80::1 link-local" && ok "配置显示 vrrp6" || bad "配置里没有 vrrp6"
pkill -f "v6host.py serve --dev vs0" 2>/dev/null

log "===== 结果：PASS $PASS FAIL $FAIL ====="
for n in r1 r2; do vppctl -s "/run/vpp/$n.sock" show vrrp vr > "$EVID/vpp-vrrp-$n.txt" 2>&1; vppctl -s "/run/vpp/$n.sock" show lldp detail > "$EVID/vpp-lldp-$n.txt" 2>&1; done
[[ $KEEP -eq 1 ]] || cleanup
exit $(( FAIL > 0 ))
