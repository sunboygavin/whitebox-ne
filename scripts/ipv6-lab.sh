#!/bin/bash
# IPv6 转发面单机组网测试：两台网元串接，两端各一台 IPv6 主机，业务流量经两台网元的转发面。
#
#   主机 H1 2001:db8:1::10/64                                         主机 H2 2001:db8:2::10/64
#        │ 网桥 v6a                                                         │ 网桥 v6b
#   GE0/0/1 2001:db8:1::1 [R1] GE0/0/0 2001:db8:12::1 ── 网桥 v6c ── 2001:db8:12::2 GE0/0/0 [R2] GE0/0/1 2001:db8:2::1
#   LoopBack0 2001:db8:ff::1/128                                     LoopBack0 2001:db8:ff::2/128
#   （同一组网另配 IPv4 双栈：10.61.0.0/24、10.62.0.0/24、10.63.0.0/24）
#
# 依次验证：接口与链路本地地址、ND 邻居、静态路由转发（跳数递减、大包、双栈）、ICMPv6 差错（跳数超时、目的不可达）、
# 网元自身 ping/tracert ipv6、IS-IS IPv6、BGP4+、OSPFv3、转发面热重启后 IPv6 业务恢复、配置保存回放。
# 主机用 tests/v6host.py（纯用户态 IPv6 主机：自己收发以太帧、应答 ND 与 ping），宿主机内核有没有 IPv6 都能跑。
# 用法：sudo ./scripts/ipv6-lab.sh [--keep | --clean]
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1
EVID="${ROOT}/build/evidence-ipv6"
[[ "${1:-}" == "--clean" ]] || { rm -rf "$EVID"; mkdir -p "$EVID"; }
REPORT="$EVID/report.txt"
PASS=0
FAIL=0
log() { echo "$@" | tee -a "$REPORT"; }
ok() { PASS=$((PASS + 1)); log "PASS $*"; }
bad() { FAIL=$((FAIL + 1)); log "FAIL $*"; }
chk() { local what="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$what"; else bad "$what"; fi; }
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
h() { local ns="$1"; shift; ip netns exec "$ns" "$@"; }
V6H="python3 ${ROOT}/tests/v6host.py"
# H1 发探测：v6ping <目的> [--hlim N] [--size N] [--count N] [--expect reply|time-exceeded|unreachable]
v6ping() { local d="$1"; shift; h v6h1 $V6H ping --dev h1i --ip 2001:db8:1::10 --gw 2001:db8:1::1 --dst "$d" --count 2 "$@"; }
v6ping2() { local d="$1"; shift; h v6h2 $V6H ping --dev h2i --ip 2001:db8:2::10 --gw 2001:db8:2::1 --dst "$d" --count 2 "$@"; }
ping6ok() { v6ping "$@" >/dev/null 2>&1 || v6ping "$@" >/dev/null 2>&1; }  # 第一包可能在下一跳等邻居解析时被丢
ping6ok2() { v6ping2 "$@" >/dev/null 2>&1 || v6ping2 "$@" >/dev/null 2>&1; }
necli_has() { python3 -m ge_ne.cli --name "$1" -c "$2" 2>&1 | grep -qi -- "$3"; }

cleanup() {
  for n in r61 r62; do "$ROOT/scripts/stop-ne.sh" "$n" >/dev/null 2>&1; rm -rf "/var/lib/whitebox/$n" "/var/log/whitebox/$n"; done
  pkill -f "v6host.py serve" 2>/dev/null
  for ns in v6h1 v6h2; do ip netns del "$ns" 2>/dev/null; done
  for b in v6a v6b v6c h1v h2v; do ip link del "$b" 2>/dev/null; done
}
cleanup
[[ "${1:-}" == "--clean" ]] && exit 0
sysctl -qw net.bridge.bridge-nf-call-ip6tables=0 2>/dev/null
sysctl -qw net.bridge.bridge-nf-call-iptables=0 2>/dev/null

log "===== 1. 启动两台网元（另开 OSPFv3、BGP4+ 以便一并验证） ====="
for n in r61:x r62:y; do
  NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_PEER_TAG="${n#*:}" NE_ENABLE=ospfv3,bgp4plus \
    NE_PORT_ATTACH=veth-host-peer NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_FACTORY_RESET=1 \
    setsid nohup "$ROOT/scripts/start-ne.sh" routing "${n%%:*}" >"$EVID/start-${n%%:*}.log" 2>&1 &
done
for n in r61 r62; do wait_for 150 "$n 启动" grep -q "started $n" "$EVID/start-$n.log"; done
for b in v6a v6b v6c; do ip link add "$b" type bridge && ip link set "$b" up; done
for x in ge000x ge000y; do ip link set "$x" master v6c; ip link set "$x" up; done
ip link set ge001x master v6a; ip link set ge001x up
ip link set ge001y master v6b; ip link set ge001y up
ip netns add v6h1; ip link add h1v type veth peer name h1i; ip link set h1v master v6a; ip link set h1v up; ip link set h1i netns v6h1
ip netns add v6h2; ip link add h2v type veth peer name h2i; ip link set h2v master v6b; ip link set h2v up; ip link set h2i netns v6h2
for x in 1 2; do h v6h$x ip link set lo up; h v6h$x ip link set h${x}i up; done
# IPv4 双栈对照：内核有 IPv4 就用内核
h v6h1 ip addr add 10.61.0.10/24 dev h1i; h v6h1 ip route add default via 10.61.0.1
h v6h2 ip addr add 10.62.0.10/24 dev h2i; h v6h2 ip route add default via 10.62.0.1
# 两台 IPv6 主机常驻：应答 ND 与 ping
h v6h1 setsid $V6H serve --dev h1i --ip 2001:db8:1::10 --seconds 3000 >/dev/null 2>&1 &
h v6h2 setsid $V6H serve --dev h2i --ip 2001:db8:2::10 --seconds 3000 >/dev/null 2>&1 &

log "===== 2. 接口双栈地址 ====="
cli r61 "system-view" "sysname R61" \
  "interface GE0/0/0" "ipv6 enable" "ipv6 address 2001:db8:12::1 64" "ip address 10.63.0.1 255.255.255.0" "quit" \
  "interface GE0/0/1" "ipv6 enable" "ipv6 address 2001:db8:1::1 64" "ip address 10.61.0.1 255.255.255.0" "quit" \
  "interface LoopBack0" "ipv6 enable" "ipv6 address 2001:db8:ff::1 128" "quit" "return"
cli r62 "system-view" "sysname R62" \
  "interface GE0/0/0" "ipv6 enable" "ipv6 address 2001:db8:12::2 64" "ip address 10.63.0.2 255.255.255.0" "quit" \
  "interface GE0/0/1" "ipv6 enable" "ipv6 address 2001:db8:2::1 64" "ip address 10.62.0.1 255.255.255.0" "quit" \
  "interface LoopBack0" "ipv6 enable" "ipv6 address 2001:db8:ff::2 128" "quit" "return"
out="$(show r61 "display ipv6 interface brief")"
chk "display ipv6 interface brief 有全局地址" grep -q "2001:DB8:1::1\|2001:db8:1::1" <<<"$out"
out="$(show r61 "display ipv6 interface GE0/0/1")"
chk "接口有链路本地地址（FE80::）" grep -qi "fe80::" <<<"$out"

log "===== 3. ND 邻居 ====="
wait_for 20 "H1 邻居解析网关（ND）" h v6h1 $V6H resolve --dev h1i --ip 2001:db8:1::10 --gw 2001:db8:1::1
wait_for 20 "H1 ping 网关 2001:db8:1::1" ping6ok 2001:db8:1::1
wait_for 10 "H2 ping 网关 2001:db8:2::1" ping6ok2 2001:db8:2::1
out="$(show r61 "display ipv6 neighbors")"
chk "display ipv6 neighbors 有 H1" grep -qi "2001:db8:1::10" <<<"$out"
wait_for 10 "网元 ping ipv6 H1" necli_has r61 "ping ipv6 -c 2 2001:db8:1::10" "bytes from\|Reply from"
out="$(show r61 "display ipv6 interface GE0/0/1")"
chk "display ipv6 interface：链路本地地址" grep -qi "link-local address is FE80::" <<<"$out"
chk "display ipv6 interface：缺省不发 RA（与华为一致）" grep -qi "advertisement is halted" <<<"$out"
cli r61 "system-view" "interface GE0/0/1" "ipv6 enable" "return" && ok "ipv6 enable 重复下发不报错"

log "===== 4. 静态路由：两台网元转发 ====="
cli r61 "system-view" "ipv6 route-static 2001:db8:2:: 64 2001:db8:12::2" "ipv6 route-static 2001:db8:ff::2 128 2001:db8:12::2" \
  "ip route-static 10.62.0.0 255.255.255.0 10.63.0.2" "return"
cli r62 "system-view" "ipv6 route-static 2001:db8:1:: 64 2001:db8:12::1" "ipv6 route-static 2001:db8:ff::1 128 2001:db8:12::1" \
  "ip route-static 10.61.0.0 255.255.255.0 10.63.0.1" "return"
out="$(show r61 "display ipv6 routing-table")"
chk "R61 路由表有静态路由 2001:DB8:2::/64" grep -qiE "Destination +: 2001:db8:2:: +PrefixLength : 64" <<<"$out"
out="$(show r61 "display ipv6 routing-table 2001:db8:2::10")"
chk "display ipv6 routing-table <地址> 查到静态路由" grep -qi "Static" <<<"$out"
out="$(show r61 "display ipv6 routing-table protocol static")"
chk "display ipv6 routing-table protocol static" grep -qi "2001:db8:2::" <<<"$out"
wait_for 20 "H1 → H2 IPv6 经两台网元互通" ping6ok 2001:db8:2::10
out="$(v6ping 2001:db8:2::10 2>&1)"; echo "$out" >> "$EVID/v6ping.txt"
chk "回包跳数减 2（H2 发 64，H1 收到 62）" grep -q "hlim=62" <<<"$out"
chk "H1 → H2 大包 1400 字节" ping6ok 2001:db8:2::10 --size 1400
chk "H1 → H2 IPv4 同时可用（双栈）" h v6h1 ping -c 2 -W 1 10.62.0.10
chk "H1 → R62 环回 2001:db8:ff::2" ping6ok 2001:db8:ff::2
c1="$(vppctl -s /run/vpp/r61.sock show interface 2>/dev/null | grep -A8 '^host-ge001 ' | awk '/ip6/{print $2; exit}' | tr -dc 0-9)"
v6ping 2001:db8:2::10 --count 20 >/dev/null 2>&1
c2="$(vppctl -s /run/vpp/r61.sock show interface 2>/dev/null | grep -A8 '^host-ge001 ' | awk '/ip6/{print $2; exit}' | tr -dc 0-9)"
log "  R61 转发面 GE0/0/1 收到的 ip6 报文：${c1:-0} → ${c2:-0}"
chk "IPv6 业务走转发面（转发面 ip6 计数增加 ≥20）" test "$(( ${c2:-0} - ${c1:-0} ))" -ge 20

log "===== 5. ICMPv6 差错 ====="
out="$(v6ping 2001:db8:2::10 --count 1 --hlim 1 --expect time-exceeded 2>&1)"; echo "$out" >> "$EVID/icmp6.txt"
chk "跳数 1 → R61 回跳数超时（Time exceeded），源是 R61" grep -qi "time-exceeded from 2001:db8:1::1" <<<"$out"
out="$(v6ping 2001:db8:2::10 --count 1 --hlim 2 --expect time-exceeded 2>&1)"; echo "$out" >> "$EVID/icmp6.txt"
chk "跳数 2 → R62 回跳数超时，源是 R62" grep -qi "time-exceeded from 2001:db8:12::2" <<<"$out"
out="$(v6ping 2001:db8:99::1 --count 1 --expect unreachable 2>&1)"; echo "$out" >> "$EVID/icmp6.txt"
if grep -qi "unreachable" <<<"$out"; then ok "没有路由的目的 → 目的不可达（$(head -1 <<<"$out")）"; else bad "没有路由的目的没回目的不可达（${out}）"; fi

log "===== 6. 网元自身 ping / tracert ipv6 ====="
out="$(show r61 "ping ipv6 -c 3 2001:db8:2::10")"
chk "R61 ping ipv6 H2" grep -q "bytes from\|Reply from" <<<"$out"
out="$(show r61 "ping ipv6 -c 2 -a 2001:db8:ff::1 2001:db8:ff::2")"
chk "R61 ping ipv6 -a 环回作源" grep -q "bytes from\|Reply from" <<<"$out"
out="$(show r61 "tracert ipv6 2001:db8:2::10")"
chk "R61 tracert ipv6 经 R62 到 H2" grep -qi "2001:db8:12::2" <<<"$out"
chk "R61 tracert ipv6 最后一跳是 H2" grep -qi "2001:db8:2::10" <<<"$out"

log "===== 7. IS-IS IPv6（去掉静态路由，改由 IS-IS 学习） ====="
for n in r61:1 r62:2; do
  cli "${n%%:*}" "system-view" "isis 1" "network-entity 49.0001.0000.0000.000${n#*:}.00" "is-level level-2" "cost-style wide" \
    "ipv6 enable topology ipv6" "quit" \
    "interface GE0/0/0" "isis enable 1" "isis ipv6 enable 1" "isis circuit-type p2p" "quit" \
    "interface GE0/0/1" "isis enable 1" "isis ipv6 enable 1" "quit" \
    "interface LoopBack0" "isis enable 1" "isis ipv6 enable 1" "quit" "return"
done
cli r61 "system-view" "undo ipv6 route-static 2001:db8:2:: 64 2001:db8:12::2" "undo ipv6 route-static 2001:db8:ff::2 128 2001:db8:12::2" "return"
cli r62 "system-view" "undo ipv6 route-static 2001:db8:1:: 64 2001:db8:12::1" "undo ipv6 route-static 2001:db8:ff::1 128 2001:db8:12::1" "return"
wait_for 60 "IS-IS 邻居 Up" sh -c "python3 -m ge_ne.cli --name r61 -c 'display isis peer' | grep -qi ' up'"
wait_for 60 "R61 经 IS-IS 学到 2001:db8:2::/64" sh -c "python3 -m ge_ne.cli --name r61 -c 'display ipv6 routing-table protocol isis' | grep -qi '2001:db8:2::'"
show r61 "display ipv6 routing-table protocol isis" >/dev/null
wait_for 20 "H1 → H2 经 IS-IS IPv6 路由互通" ping6ok 2001:db8:2::10

log "===== 8. BGP4+（IPv6 单播，环回建邻居，宣告主机网段） ====="
cli r61 "system-view" "bgp 65061" "router-id 10.63.0.1" "peer 2001:db8:ff::2 as-number 65062" \
  "peer 2001:db8:ff::2 connect-interface LoopBack0" "peer 2001:db8:ff::2 ebgp-max-hop 2" \
  "ipv6-family unicast" "peer 2001:db8:ff::2 enable" "network 2001:db8:61:: 64" "quit" "quit" \
  "interface LoopBack1" "ipv6 enable" "ipv6 address 2001:db8:61::1 64" "quit" "return"
cli r62 "system-view" "bgp 65062" "router-id 10.63.0.2" "peer 2001:db8:ff::1 as-number 65061" \
  "peer 2001:db8:ff::1 connect-interface LoopBack0" "peer 2001:db8:ff::1 ebgp-max-hop 2" \
  "ipv6-family unicast" "peer 2001:db8:ff::1 enable" "quit" "quit" "return"
wait_for 90 "BGP4+ 邻居 Established" sh -c "python3 -m ge_ne.cli --name r62 -c 'display bgp ipv6 peer' | grep -q '2001:DB8:FF::1.*Established\\|2001:db8:ff::1.*Established'"
show r62 "display bgp ipv6 peer" >/dev/null
wait_for 60 "R62 经 BGP4+ 学到 2001:db8:61::/64" sh -c "python3 -m ge_ne.cli --name r62 -c 'display ipv6 routing-table protocol bgp' | grep -qi '2001:db8:61::'"
show r62 "display ipv6 routing-table protocol bgp" >/dev/null
wait_for 20 "H2 → R61 的 BGP 宣告网段 2001:db8:61::1" ping6ok2 2001:db8:61::1

log "===== 9. OSPFv3（在 GE0/0/0 链路上另起 OSPFv3，宣告 LoopBack2） ====="
cli r61 "system-view" "ospfv3 1" "router-id 10.63.0.1" "area 0.0.0.0" "quit" "quit" \
  "interface GE0/0/0" "ospfv3 1 area 0.0.0.0" "quit" \
  "interface LoopBack2" "ipv6 enable" "ipv6 address 2001:db8:63::1 64" "ospfv3 1 area 0.0.0.0" "quit" "return" \
  && ok "R61 OSPFv3 配置"
cli r62 "system-view" "ospfv3 1" "router-id 10.63.0.2" "area 0.0.0.0" "quit" "quit" \
  "interface GE0/0/0" "ospfv3 1 area 0.0.0.0" "quit" "return" && ok "R62 OSPFv3 配置"
wait_for 90 "R62 经 OSPFv3 学到 2001:db8:63::/64" sh -c "python3 -m ge_ne.cli --name r62 -c 'display ipv6 routing-table protocol ospfv3' | grep -qi '2001:db8:63::'"
show r62 "display ospfv3 peer" >/dev/null
show r62 "display ipv6 routing-table protocol ospfv3" >/dev/null

log "===== 10. 保存配置，转发面热重启后 IPv6 业务恢复 ====="
cli r61 "save" && cli r62 "save"
pkill -9 -f "vpp -c /var/log/whitebox/r61/startup.conf"
sleep 3
wait_for 120 "R61 转发面热重启后 H1 → H2 IPv6 恢复" ping6ok 2001:db8:2::10
wait_for 90 "热重启后 H2 → 2001:db8:61::1（BGP4+）恢复" ping6ok2 2001:db8:61::1
out="$(show r61 "display current-configuration")"
chk "热重启后配置里 IPv6 地址都在" grep -qi "ipv6 address 2001:db8:61::1 64" <<<"$out"
out="$(show r61 "display alarm active")"
chk "热重启回放没有部分失败（无 config-restore-partial）" bash -c "! grep -q config-restore-partial <<<\"\$1\"" _ "$out"

log "===== 11. 撤销路由后不再转发 ====="
cli r61 "system-view" "interface GE0/0/1" "undo isis ipv6 enable" "undo isis enable" "quit" "return"
wait_for 60 "撤销 R61 侧 IS-IS 后 R62 不再有 2001:db8:1::/64" bash -c "! python3 -m ge_ne.cli --name r62 -c 'display ipv6 routing-table' | grep -qiE 'Destination +: 2001:db8:1:: +PrefixLength : 64'"
wait_for 30 "撤销后 H2 → H1 不通" bash -c "! ip netns exec v6h2 $V6H ping --dev h2i --ip 2001:db8:2::10 --gw 2001:db8:2::1 --dst 2001:db8:1::10 --count 1 --timeout 1"
out="$(show r61 "display current-configuration interface GE0/0/1")"
chk "undo isis enable 后接口配置里不再有 isis" bash -c "! grep -q 'isis' <<<\"\$1\"" _ "$out"

log ""
log "===== 结果：PASS $PASS FAIL $FAIL ====="
[[ $KEEP -eq 1 ]] || cleanup
exit $(( FAIL > 0 ))
