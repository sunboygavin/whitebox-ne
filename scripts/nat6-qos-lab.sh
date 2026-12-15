#!/bin/bash
# NAT64、NAT66、接口限速（qos car）实网验收：报文真实经过转发面翻译 / 限速。
#
#   v6 侧主机 h6（用户态 IPv6，tests/v6host.py）2001:db8:61::10 ── GE0/0/1 2001:db8:61::1  网元 nq1
#   v4 侧主机 h4 198.51.100.20 ─────────────────────────────── GE0/0/0 198.51.100.1 / 2001:db8:62::1
#   v6 外侧主机 h6o 2001:db8:62::20（用户态）── 与 h4 同一个口（同一条链路上的另一台主机）
# 用法：sudo ./scripts/nat6-qos-lab.sh [--keep | --clean]
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
EVID="${ROOT}/build/evidence-nat6-qos"
[[ "${1:-}" == "--clean" ]] || { rm -rf "$EVID"; mkdir -p "$EVID"; }
REPORT="$EVID/report.txt"
PASS=0
FAIL=0
N=nq1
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
  local a=() c out
  for c in "$@"; do a+=(-c "$c"); done
  out="$(python3 -m ge_ne.cli --name "$N" "${a[@]}" 2>&1)"
  { echo "### $(date '+%F %T')"; for c in "$@"; do echo "> $c"; done; echo "$out"; } >> "$EVID/cli.log"
  if grep -q "Error:" <<<"$out"; then bad "配置出错：$(grep 'Error:' <<<"$out" | head -3 | tr '\n' ' ')"; return 1; fi
  return 0
}
show() { python3 -m ge_ne.cli --name "$N" -c "$1" 2>&1 | tee -a "$EVID/display.txt"; }
cleanup() {
  for ns in h6 h4; do ip netns pids "$ns" 2>/dev/null | xargs -r kill 2>/dev/null; ip netns del "$ns" 2>/dev/null; done
  "$ROOT/scripts/stop-ne.sh" "$N" >/dev/null 2>&1
  rm -rf "/var/lib/whitebox/$N" "/var/log/whitebox/$N"
}
cleanup
[[ "${1:-}" == "--clean" ]] && exit 0

log "===== 1. 启动安全版网元（NAT64/66 需要安全 License）====="
"$ROOT/scripts/lab-license.sh" "$N" | tee -a "$REPORT"
NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_PEER_TAG=q NE_PORT_ATTACH=veth-host-peer \
  NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_FACTORY_RESET=1 NE_MGMT_WEB_PORT=18471 \
  setsid nohup "$ROOT/scripts/start-ne.sh" security "$N" > "$EVID/start.log" 2>&1 &
wait_for 120 "$N 启动" grep -q "started $N" "$EVID/start.log" || exit 1
ip netns add h6; ip link set ge001q netns h6
ip netns add h4; ip link set ge000q netns h4
ip netns exec h6 sh -c 'ip link set lo up; ip link set ge001q up'
ip netns exec h4 sh -c 'ip link set lo up; ip link set ge000q up; ip addr add 198.51.100.20/24 dev ge000q'
# 地址池 203.0.113.64/28 由上游（h4）路由给本设备
ip netns exec h4 ip route add 203.0.113.64/28 via 198.51.100.1

cli "system-view" "sysname NQ1" \
  "interface GE0/0/0" "ip address 198.51.100.1 255.255.255.0" "ipv6 enable" "ipv6 address 2001:db8:62::1 64" "quit" \
  "interface GE0/0/1" "ipv6 enable" "ipv6 address 2001:db8:61::1 64" "quit" "return" && ok "接口地址"

log "===== 2. 接口限速 qos car：VPP policer 真正丢包 ====="
cli "system-view" "interface GE0/0/0" "qos car inbound cir 64 cbs 2000" "return" && ok "qos car inbound cir 64 kbps"
# 1000 个 1000 字节的包（约 8Mbit）在 1 秒内打进来：64kbps 限速下绝大多数应被丢
ip netns exec h4 ping -q -c 300 -i 0.002 -s 1000 -W 1 198.51.100.1 > "$EVID/car-ping.txt" 2>&1
loss="$(grep -o '[0-9.]*% packet loss' "$EVID/car-ping.txt" | cut -d% -f1)"
log "限速时 ping 丢包率 ${loss}%"
awk -v l="${loss:-0}" 'BEGIN{exit !(l >= 50)}' && ok "超过 CIR 的报文被丢弃（丢包 ${loss}%）" || bad "限速没生效（丢包 ${loss}%）"
show "display qos car" | tee -a "$REPORT" | grep -q "Dropped: [1-9]" && ok "display qos car 显示转发面丢弃计数" \
  || bad "display qos car 没有丢弃计数"
cli "system-view" "interface GE0/0/0" "undo qos car inbound" "return" && ok "undo qos car inbound"
ip netns exec h4 ping -q -c 100 -i 0.01 -s 1000 -W 1 198.51.100.1 > "$EVID/car-ping2.txt" 2>&1
loss2="$(grep -o '[0-9.]*% packet loss' "$EVID/car-ping2.txt" | cut -d% -f1)"
awk -v l="${loss2:-100}" 'BEGIN{exit !(l <= 2)}' && ok "撤销限速后不再丢包（丢包 ${loss2}%）" || bad "撤销后仍丢包 ${loss2}%"

log "===== 3. NAT66：内侧地址一对一翻译 ====="
cli "system-view" "nat66 static local 2001:db8:61::10 global 2001:db8:99::10" \
  "interface GE0/0/1" "nat66 inside" "quit" "interface GE0/0/0" "nat66 outside" "return" && ok "NAT66 配置下发"
ip netns exec h4 python3 "$ROOT/tests/v6host.py" serve --dev ge000q --ip 2001:db8:62::20 --seconds 40 \
  > "$EVID/h6o-serve.txt" 2>&1 &
SV=$!
sleep 1
ip netns exec h6 python3 "$ROOT/tests/v6host.py" ping --dev ge001q --ip 2001:db8:61::10 --gw 2001:db8:61::1 \
  --dst 2001:db8:61::1 --count 1 >/dev/null 2>&1
ip netns exec h6 python3 "$ROOT/tests/v6host.py" ping --dev ge001q --ip 2001:db8:61::10 --gw 2001:db8:61::1 \
  --dst 2001:db8:62::20 --count 1 >/dev/null 2>&1   # 首包触发转发面邻居解析
ip netns exec h6 python3 "$ROOT/tests/v6host.py" ping --dev ge001q --ip 2001:db8:61::10 --gw 2001:db8:61::1 \
  --dst 2001:db8:62::20 --count 3 --expect reply > "$EVID/nat66-ping.txt" 2>&1 \
  && ok "内侧主机 ping 外侧 IPv6 主机通（经 NAT66）" || bad "NAT66 ping 不通：$(tail -2 "$EVID/nat66-ping.txt" | tr '\n' ' ')"
kill $SV 2>/dev/null; wait $SV 2>/dev/null
grep -q "2001:db8:99::10" "$EVID/h6o-serve.txt" && ok "外侧主机看到的源地址是翻译后的 2001:db8:99::10" \
  || bad "外侧主机没看到翻译后的地址：$(head -3 "$EVID/h6o-serve.txt" | tr '\n' ' ')"
show "display nat66" | tee -a "$REPORT" | grep -q "2001:db8:99::10" && ok "display nat66 显示映射" || bad "display nat66 没有映射"

out="$(python3 -m ge_ne.cli --name "$N" -c "system-view" -c "interface GE0/0/1" -c "nat64 enable" -c "return" 2>&1)"
grep -q "只能做其中一种" <<<"$out" && ok "同一接口 NAT66 与 NAT64 互斥（配置时拒绝）" || bad "同一接口能同时配 NAT66 与 NAT64：$out"
cli "system-view" "interface GE0/0/1" "undo nat66 inside" "quit" "interface GE0/0/0" "undo nat66 outside" "quit" \
  "undo nat66 static local 2001:db8:61::10" "return" && ok "撤销 NAT66"

log "===== 4. NAT64：IPv6 用户经 64:ff9b::/96 访问 IPv4 主机 ====="
cli "system-view" "nat64 prefix 64:ff9b:: 96" "nat64 address-group 1 203.0.113.65 203.0.113.70" \
  "interface GE0/0/1" "nat64 enable" "quit" "interface GE0/0/0" "nat64 outbound address-group 1" "return" \
  && ok "NAT64 配置下发"
show "display current-configuration | include nat64" | tee -a "$REPORT" >/dev/null
ip netns exec h4 tcpdump -nni ge000q -c 6 icmp > "$EVID/h4-tcpdump.txt" 2>&1 &
TD=$!
sleep 1
ip netns exec h6 python3 "$ROOT/tests/v6host.py" ping --dev ge001q --ip 2001:db8:61::10 --gw 2001:db8:61::1 \
  --dst 64:ff9b::c633:6414 --count 1 >/dev/null 2>&1   # 首包触发 ARP
ip netns exec h6 python3 "$ROOT/tests/v6host.py" ping --dev ge001q --ip 2001:db8:61::10 --gw 2001:db8:61::1 \
  --dst 64:ff9b::c633:6414 --count 3 --expect reply > "$EVID/nat64-ping.txt" 2>&1 \
  && ok "IPv6 主机 ping 64:ff9b::198.51.100.20 收到回应（经 NAT64）" || bad "NAT64 ping 不通：$(tail -2 "$EVID/nat64-ping.txt" | tr '\n' ' ')"
sleep 1; kill $TD 2>/dev/null; wait $TD 2>/dev/null
grep -q "IP 203.0.113.6[5-9] > 198.51.100.20: ICMP echo request\|IP 203.0.113.70 > 198.51.100.20: ICMP echo request" "$EVID/h4-tcpdump.txt" \
  && ok "IPv4 主机看到的源地址来自地址池（$(grep -o 'IP 203.0.113.[0-9]*' "$EVID/h4-tcpdump.txt" | head -1)）" \
  || bad "IPv4 侧没看到地址池源地址：$(head -3 "$EVID/h4-tcpdump.txt" | tr '\n' ' ')"
show "display nat64" | tee -a "$REPORT" | grep -q "Sessions          : [1-9]" && ok "display nat64 有会话" || bad "display nat64 没有会话"
show "display nat64 session" >> "$REPORT"

log "===== 5. 保存、重启后 NAT64 仍生效；撤销 NAT64 出口后该口恢复普通 IPv4 ====="
cli "save" >/dev/null
"$ROOT/scripts/stop-ne.sh" "$N" >/dev/null 2>&1
# 主机接口随网元退出回到宿主机：重新放回去
sleep 1
NE_DATAPATH=cpbridge NE_PORT_COUNT=2 NE_PORT_PEER_TAG=q NE_PORT_ATTACH=veth-host-peer NE_VPP_HEAP=256M \
  NE_VPP_PLUGINS=core NE_MGMT_WEB_PORT=18471 setsid nohup "$ROOT/scripts/start-ne.sh" security "$N" > "$EVID/start2.log" 2>&1 &
wait_for 120 "$N 重启" grep -q "started $N" "$EVID/start2.log"
for x in ge001q:h6 ge000q:h4; do
  dev="${x%%:*}"; ns="${x##*:}"
  ip link show "$dev" >/dev/null 2>&1 && ip link set "$dev" netns "$ns"
  ip netns exec "$ns" ip link set "$dev" up
done
ip netns exec h4 ip addr add 198.51.100.20/24 dev ge000q 2>/dev/null
ip netns exec h4 ip route replace 203.0.113.64/28 via 198.51.100.1
sleep 3
ip netns exec h6 python3 "$ROOT/tests/v6host.py" ping --dev ge001q --ip 2001:db8:61::10 --gw 2001:db8:61::1 \
  --dst 64:ff9b::c633:6414 --count 1 >/dev/null 2>&1   # 首包触发 ARP
ip netns exec h6 python3 "$ROOT/tests/v6host.py" ping --dev ge001q --ip 2001:db8:61::10 --gw 2001:db8:61::1 \
  --dst 64:ff9b::c633:6414 --count 3 --expect reply > "$EVID/nat64-ping2.txt" 2>&1 \
  && ok "重启后 NAT64 仍通" || bad "重启后 NAT64 不通：$(tail -2 "$EVID/nat64-ping2.txt" | tr '\n' ' ')"
if ip netns exec h4 ping -c 2 -W 1 198.51.100.1 >/dev/null 2>&1; then bad "NAT64 出口上竟能 ping 本设备（与转发面行为不符）"
else ok "NAT64 出口上的非地址池 IPv4 报文被转发面丢弃（已在配置时提示）"; fi
cli "system-view" "interface GE0/0/0" "undo nat64 outbound" "return" && ok "undo nat64 outbound"
wait_for 10 "撤销后该口恢复普通 IPv4（宿主机 ping 本设备）" ip netns exec h4 ping -c 1 -W 1 198.51.100.1

log "===== 结果：PASS $PASS FAIL $FAIL ====="
[[ "${1:-}" == "--keep" ]] || cleanup
exit $((FAIL > 0))
