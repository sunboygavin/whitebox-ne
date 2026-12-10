#!/bin/bash
# FRR+VPP 合一（cpbridge）双网元联调。
#
#   hostA ── GE0/0/1 [cpe-a] GE0/0/0 ══ GE0/0/0 [cpe-b] GE0/0/1 ── hostB
#            192.168.1.1/24  10.0.0.1/24   10.0.0.2/24  192.168.2.1/24
#
# 两个网元都用华为命令配置（necli），检查：
#   - VPP 发现接口并经 cpbridge 上报 zebra（FRR 接口 ifindex = sw_if_index+1000）
#   - 控制面 netns 里没有任何数据口（FRR 不再依赖内核接口与 netlink）
#   - OSPF / IS-IS / BFD 报文经 VPP punt 节点 + unix socket 收发，邻居建立
#   - BGP 会话建在 VPP host stack 上
#   - 协议路由由 zebra 经 VPP API 进 VPP FIB，主机之间经 VPP 转发互通
#   - undo shutdown / shutdown 由 zebra 改 VPP 接口状态
#
# 前提：scripts/install-deps.sh 装好 VPP 26.10，scripts/build-cpbridge.sh 装好合一组件。
# 用法：sudo ./scripts/cpbridge-lab.sh [--keep]
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E "$0" "$@"
fi
mkdir -p "${ROOT}/build"
REPORT="${ROOT}/build/cpbridge-lab-report.txt"
: > "$REPORT"
PASS=0
FAIL=0
log() { echo "$@" | tee -a "$REPORT"; }
ok() { PASS=$((PASS + 1)); log "PASS $*"; }
bad() { FAIL=$((FAIL + 1)); log "FAIL $*"; }
cli() { local n="$1"; shift; local a=(); for c in "$@"; do a+=(-c "$c"); done; python3 -m ge_ne.cli --name "$n" "${a[@]}"; }
vpp() { vppctl -s "/run/vpp/$1.sock" "${@:2}"; }
vty() { timeout 10 vtysh -N "$1" -c "$2"; }
wait_for() {  # wait_for <秒> <描述> <命令...>
  local t="$1" what="$2"; shift 2
  local i
  for ((i = 0; i < t; i++)); do
    if "$@" >/dev/null 2>&1; then ok "$what (${i}s)"; return 0; fi
    sleep 1
  done
  bad "$what (超时 ${t}s)"
  return 1
}

cleanup() {
  for n in cpe-a cpe-b; do "$ROOT/scripts/stop-ne.sh" "$n" >/dev/null 2>&1; done
  ip netns del lab-host-a 2>/dev/null
  ip netns del lab-host-b 2>/dev/null
  ip link del cpblab0 2>/dev/null
  rm -rf /var/lib/whitebox/cpe-a /var/lib/whitebox/cpe-b
}
cleanup

start_ne() {
  local name="$1" tag="$2"
  NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_PEER_TAG="$tag" \
    NE_PORT_ATTACH=veth-host-peer NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_FACTORY_RESET=1 \
    setsid nohup "$ROOT/scripts/start-ne.sh" routing "$name" >"${ROOT}/build/${name}.log" 2>&1 &
}
log "===== 启动 cpe-a / cpe-b（合一模式）====="
start_ne cpe-a a
start_ne cpe-b b
wait_for 60 "cpe-a 启动" grep -q "started cpe-a" "${ROOT}/build/cpe-a.log"
wait_for 60 "cpe-b 启动" grep -q "started cpe-b" "${ROOT}/build/cpe-b.log"
if [[ $FAIL -ne 0 ]]; then
  tail -20 "${ROOT}/build/cpe-a.log" "${ROOT}/build/cpe-b.log" | tee -a "$REPORT"
  [[ $KEEP -eq 0 ]] && cleanup
  exit 1
fi

# 线缆：宿主机网桥把两侧 GE0/0/0 接起来；GE0/0/1 各接一台主机
ip link add cpblab0 type bridge && ip link set cpblab0 up
for t in a b; do ip link set "ge000$t" master cpblab0; ip link set "ge000$t" up; done
for t in a b; do
  ip netns add "lab-host-$t"
  ip link set "ge001$t" netns "lab-host-$t"
done
ip netns exec lab-host-a sh -c 'ip link set lo up; ip addr add 192.168.1.10/24 dev ge001a; ip link set ge001a up; ip route add default via 192.168.1.1'
ip netns exec lab-host-b sh -c 'ip link set lo up; ip addr add 192.168.2.10/24 dev ge001b; ip link set ge001b up; ip route add default via 192.168.2.1'

log "===== 接口发现 ====="
for n in cpe-a cpe-b; do
  if vty "$n" "show interface ge000" | grep -q "index 1001"; then ok "$n zebra 的 ge000 来自 VPP（ifindex 1001）"; else bad "$n ge000 ifindex"; fi
  extra="$(ip netns exec "$n-cp" ip -o link | grep -v ': lo:' | wc -l)"
  if [[ "$extra" == "0" ]]; then ok "$n 控制面 netns 只有 lo"; else bad "$n 控制面 netns 有 $extra 个非 lo 接口"; fi
done

log "===== 华为命令配置 ====="
cfg_ne() {
  local n="$1" id="$2" wan="$3" lan="$4" asn="$5" peer="$6" peer_as="$7"
  cli "$n" "system-view" \
    "interface LoopBack0" "ip address ${id}.${id}.${id}.${id} 255.255.255.255" "quit" \
    "interface GE0/0/0" "undo shutdown" "ip address ${wan} 255.255.255.0" "quit" \
    "interface GE0/0/1" "undo shutdown" "ip address ${lan} 255.255.255.0" "quit" \
    "ospf 1 router-id ${id}.${id}.${id}.${id}" "area 0.0.0.0" \
    "network 10.0.0.0 0.0.0.255" "network ${id}.${id}.${id}.${id} 0.0.0.0" "quit" "quit" \
    "isis 1" "network-entity 49.0001.0000.0000.000${id}.00" "is-level level-2" "quit" \
    "interface GE0/0/0" "isis enable 1" "quit" \
    "bgp ${asn}" "router-id ${id}.${id}.${id}.${id}" "peer ${peer} as-number ${peer_as}" \
    "ipv4-family unicast" "network 192.168.${id}.0 255.255.255.0" "quit" "quit" \
    "bfd" "session wan peer ${peer} interface GE0/0/0" \
    "min-tx-interval 100" "min-rx-interval 100" "detect-multiplier 3" "quit" "quit" \
    "return" | tee -a "$REPORT"
}
cfg_ne cpe-a 1 10.0.0.1 192.168.1.1 65001 10.0.0.2 65002
cfg_ne cpe-b 2 10.0.0.2 192.168.2.1 65002 10.0.0.1 65001

log "===== 地址经 zebra 下到 VPP ====="
for n in cpe-a cpe-b; do
  id=1; [[ $n == cpe-b ]] && id=2
  wait_for 10 "$n LoopBack0 地址 ${id}.${id}.${id}.${id}/32 在 VPP" sh -c "vppctl -s /run/vpp/$n.sock show int addr | grep -q '${id}.${id}.${id}.${id}/32'"
  wait_for 10 "$n GE0/0/0 地址在 VPP" sh -c "vppctl -s /run/vpp/$n.sock show int addr host-ge000 | grep -q '10.0.0.${id}/24'"
done

log "===== 协议（报文经 VPP punt / unix socket）====="
wait_for 90 "OSPF 邻居 Full" sh -c "timeout 5 vtysh -N cpe-a -c 'show ip ospf neighbor' | grep -q Full"
wait_for 60 "IS-IS 邻居 Up" sh -c "timeout 5 vtysh -N cpe-a -c 'show isis neighbor' | grep -q ' Up '"
wait_for 60 "BFD 会话 up" sh -c "timeout 5 vtysh -N cpe-a -c 'show bfd peers brief' | grep -qw up"
wait_for 90 "BGP 会话 Established（VPP host stack）" sh -c "timeout 5 vtysh -N cpe-a -c 'show bgp summary' | grep -E '^10\.0\.0\.2 ' | grep -qvE 'Idle|Active|Connect|OpenSent|OpenConfirm'"

log "===== 表项进 VPP FIB ====="
wait_for 60 "OSPF 路由 2.2.2.2/32 进 VPP" sh -c "vppctl -s /run/vpp/cpe-a.sock show ip fib 2.2.2.2/32 | grep -q 'via 10.0.0.2'"
wait_for 60 "BGP 路由 192.168.2.0/24 进 VPP" sh -c "vppctl -s /run/vpp/cpe-a.sock show ip fib 192.168.2.0/24 | grep -q 'via 10.0.0.2'"
if vpp cpe-a show cpbridge | grep -q "client ospfd"; then ok "VPP 侧可见 ospfd 客户端"; else bad "VPP 侧无 ospfd 客户端"; fi
vpp cpe-a show cpbridge | tee -a "$REPORT"

log "===== 数据面转发 ====="
ip netns exec lab-host-a ping -c 2 -W 2 192.168.2.10 >/dev/null 2>&1
if ip netns exec lab-host-a ping -c 3 -W 2 192.168.2.10 | tee -a "$REPORT" | grep -q " 0% packet loss"; then
  ok "hostA → hostB 经两台 VPP 转发"
else
  bad "hostA → hostB 不通"
fi

log "===== 接口管理状态（zebra → VPP API）====="
cli cpe-a "system-view" "interface GE0/0/1" "shutdown" "return" >/dev/null
sleep 2
if vpp cpe-a show interface host-ge001 | grep -q " down "; then ok "shutdown 后 VPP host-ge001 down"; else bad "shutdown 未下到 VPP"; fi
cli cpe-a "system-view" "interface GE0/0/1" "undo shutdown" "return" >/dev/null
sleep 2
if vpp cpe-a show interface host-ge001 | grep -q " up "; then ok "undo shutdown 后 VPP host-ge001 up"; else bad "undo shutdown 未下到 VPP"; fi

log "===== VPP 侧链路变化上报（VPP → zebra）====="
vpp cpe-b set interface state host-ge000 down
wait_for 15 "cpe-b zebra 看到 ge000 down" sh -c "timeout 5 vtysh -N cpe-b -c 'show interface brief' | grep -E '^ge000 ' | grep -q down"
wait_for 15 "cpe-a BFD 检测到对端 down" sh -c "timeout 5 vtysh -N cpe-a -c 'show bfd peers brief' | grep -qw down"
vpp cpe-b set interface state host-ge000 up
wait_for 90 "恢复后 OSPF 重新 Full" sh -c "timeout 5 vtysh -N cpe-a -c 'show ip ospf neighbor' | grep -q Full"

log "===== 结果：PASS ${PASS} FAIL ${FAIL} ====="
if [[ $KEEP -eq 0 ]]; then cleanup; fi
[[ $FAIL -eq 0 ]]
