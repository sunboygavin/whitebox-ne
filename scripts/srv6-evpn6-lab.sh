#!/bin/bash
# IPv6 L3EVPN over SRv6（End.DT6，BE / TE）单机三网元组网测试，VPN 内双栈。
# 拓扑与底层同 srv6-evpn-lab.sh（PE1 — P — PE2），在 vpn1 上再开 IPv6 地址族：
#   CE1 2001:db8:10:1::10/64 ── PE1 GE0/0/1 2001:db8:10:1::1     PE2 GE0/0/1 2001:db8:20:1::1 ── CE2 2001:db8:20:1::10/64
# 测试机内核没有 IPv6 时，CE 用 tests/v6host.py（用户态 IPv6 主机）。
# 用法：sudo ./scripts/srv6-evpn6-lab.sh [--keep | --clean]
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1
EVID="${ROOT}/build/evidence-lab6"
[[ "${1:-}" == "--clean" ]] || rm -rf "$EVID"
mkdir -p "$EVID"
source "$ROOT/scripts/lib-srv6-evpn.sh"
V6H="python3 ${ROOT}/tests/v6host.py"

cleanup() {
  pkill -f "v6host.py serve --dev ge001" 2>/dev/null
  for n in pe1 p1 pe2; do "$ROOT/scripts/stop-ne.sh" "$n" >/dev/null 2>&1; rm -rf "/var/lib/whitebox/$n" "/var/log/whitebox/$n"; done
  ip netns del ce1 2>/dev/null; ip netns del ce2 2>/dev/null
  ip link del lbr1 2>/dev/null; ip link del lbr2 2>/dev/null
  # 上一轮异常结束或热重启留下的宿主机侧端口：同名口在就会让新网元的端口移不出来
  for x in ge000a ge001a ge000p ge001p ge000b ge001b; do ip link del "$x" 2>/dev/null; done
}
cleanup
[[ "${1:-}" == "--clean" ]] && exit 0
sysctl -qw net.bridge.bridge-nf-call-iptables=0 net.bridge.bridge-nf-call-ip6tables=0 2>/dev/null

ce1ping() { local d="$1"; shift; ip netns exec ce1 $V6H ping --dev ge001a --ip 2001:db8:10:1::10 --gw 2001:db8:10:1::1 --dst "$d" "$@"; }
ce2ping() { local d="$1"; shift; ip netns exec ce2 $V6H ping --dev ge001b --ip 2001:db8:20:1::10 --gw 2001:db8:20:1::1 --dst "$d" "$@"; }
ce1ok() { ce1ping "$@" --count 3 --timeout 2 | grep -q "reply from"; }
dt6_sid() {
  vppctl -s "/run/vpp/$1.sock" show sr localsids | tr -d '\r' | awk '
    $1=="Address:" {a=$2} /DT6/ {sub("/128","",a); print a; exit}'
}

log "===== 1. 启动三台网元 ====="
start_ne() {
  NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_PEER_TAG="$2" \
    NE_PORT_ATTACH=veth-host-peer NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_FACTORY_RESET=1 \
    setsid nohup "$ROOT/scripts/start-ne.sh" routing "$1" >"$EVID/start-$1.log" 2>&1 &
}
start_ne pe1 a; start_ne p1 p; start_ne pe2 b
for n in pe1 p1 pe2; do wait_for 120 "$n 启动" grep -q "started $n" "$EVID/start-$n.log"; done
if [[ $FAIL -ne 0 ]]; then tail -20 "$EVID"/start-*.log | tee -a "$REPORT"; exit 1; fi
ip link add lbr1 type bridge && ip link set lbr1 up
ip link add lbr2 type bridge && ip link set lbr2 up
for x in ge000a ge000p; do ip link set "$x" master lbr1; ip link set "$x" up; done
for x in ge001p ge000b; do ip link set "$x" master lbr2; ip link set "$x" up; done
ip netns add ce1; ip link set ge001a netns ce1
ip netns add ce2; ip link set ge001b netns ce2
ip netns exec ce1 sh -c 'ip link set lo up; ip link set ge001a up; ip addr add 10.10.1.10/24 dev ge001a; ip route add default via 10.10.1.1'
ip netns exec ce2 sh -c 'ip link set lo up; ip link set ge001b up; ip addr add 10.20.1.10/24 dev ge001b; ip route add default via 10.20.1.1'
(ip netns exec ce1 $V6H serve --dev ge001a --ip 2001:db8:10:1::10 --seconds 3000 >/dev/null 2>&1 &)
(ip netns exec ce2 $V6H serve --dev ge001b --ip 2001:db8:20:1::10 --seconds 3000 >/dev/null 2>&1 &)

log "===== 2. 底层与 IPv4 VPN（同 srv6-evpn-lab.sh）====="
cfg_p p1 && ok "P 配置下发"
cfg_pe pe1 1 10.0.12.1 2001:db8:12::1 3 && ok "PE1 配置下发"
cfg_pe pe2 3 10.0.23.3 2001:db8:23::3 1 && ok "PE2 配置下发"

log "===== 3. vpn1 开 IPv6 地址族（End.DT6）====="
cfg_v6() {  # cfg_v6 <网元> <编号> <CE 侧网段第三段>
  cli "$1" "system-view" \
    "ip vpn-instance vpn1" "ipv6-family" "route-distinguisher ${2}.${2}.${2}.${2}:1" "vpn-target 100:1 both evpn" "quit" "quit" \
    "interface GE0/0/1" "ipv6 enable" "ipv6 address 2001:db8:${3}:1::1 64" "quit" \
    "bgp 100" "ipv6-family vpn-instance vpn1" "import-route direct" "advertise l2vpn evpn" \
    "segment-routing ipv6 locator MAIN evpn" "segment-routing ipv6 best-effort evpn" "quit" "quit" "return"
}
cfg_v6 pe1 1 10 && ok "PE1 IPv6 VPN 配置下发"
cfg_v6 pe2 3 20 && ok "PE2 IPv6 VPN 配置下发"
out="$(python3 -m ge_ne.cli --name pe1 -c 'display current-configuration')"
echo "$out" > "$EVID/pe1-config.txt"
grep -A4 "^ ipv6-family$" <<<"$out" | grep -q "vpn-target 100:1 both evpn" && ok "配置显示：vpn-instance 下 ipv6-family" || bad "配置里没有 vpn-instance ipv6-family"
grep -q "^ ipv6-family vpn-instance vpn1" <<<"$out" && ok "配置显示：bgp 下 ipv6-family vpn-instance vpn1" || bad "配置里没有 bgp ipv6-family vpn-instance"

log "===== 4. 控制面 ====="
wait_for 120 "PE1-PE2 BGP EVPN Established" sh -c "timeout 5 vtysh -N pe1 -c 'show bgp l2vpn evpn summary' | grep -E '^3\.3\.3\.3 ' | grep -qvE 'Idle|Active|Connect|Open|never'"
wait_for 120 "PE1 VRF 里有 2001:db8:20:1::/64（带 seg6）" sh -c "timeout 5 vtysh -N pe1 -c 'show ipv6 route vrf vpn1' | grep -A1 '2001:db8:20:1::/64' | grep -q seg6"
wait_for 60 "PE2 VRF 里有 2001:db8:10:1::/64（带 seg6）" sh -c "timeout 5 vtysh -N pe2 -c 'show ipv6 route vrf vpn1' | grep -A1 '2001:db8:10:1::/64' | grep -q seg6"
wait_for 60 "IPv4 VPN 路由照常（10.20.1.0/24 带 seg6）" sh -c "timeout 5 vtysh -N pe1 -c 'show ip route vrf vpn1' | grep -A1 '10.20.1.0/24' | grep -q seg6"
S6_1="$(dt6_sid pe1)"; S6_2="$(dt6_sid pe2)"; S4_2="$(dt4_sid pe2)"
log "PE1 End.DT6=$S6_1  PE2 End.DT6=$S6_2  PE2 End.DT4=$S4_2"
[[ "$S6_2" == 2001:db8:b:* ]] && ok "PE2 End.DT6 SID 在 locator 内" || bad "PE2 End.DT6 SID 异常：$S6_2"
[[ -n "$S6_2" && "$S6_2" != "$S4_2" ]] && ok "DT6 与 DT4 是两个不同的 SID" || bad "DT6 / DT4 SID 相同或缺失"
vpp pe2 show sr localsids | grep -A2 "$S6_2/128" | grep -Eq "Table:[[:space:]]*1001" && ok "PE2 End.DT6 查 vpn1 的 IPv6 表 1001" || bad "PE2 End.DT6 表不对"
SEG="$(vty pe1 'show ipv6 route vrf vpn1' | grep -A1 '2001:db8:20:1::/64' | grep -o 'seg6 [0-9a-f:]*' | head -1 | awk '{print $2}')"
[[ -n "$SEG" && "$SEG" == "$S6_2" ]] && ok "PE1 封装 SID == PE2 的 End.DT6 SID" || bad "SID 不一致：PE1 用 $SEG，PE2 是 $S6_2"
out="$(python3 -m ge_ne.cli --name pe1 -c 'display ipv6 routing-table vpn-instance vpn1')"; echo "$out" >> "$REPORT"
grep -qE "2001:db8:20:1:: +PrefixLength : 64" <<<"$out" && ok "display ipv6 routing-table vpn-instance vpn1 有对端网段" || bad "VPN IPv6 路由表显示没有对端网段"
out="$(python3 -m ge_ne.cli --name pe1 -c 'display segment-routing ipv6 local-sid')"; echo "$out" >> "$REPORT"
grep -q "End.DT6" <<<"$out" && ok "display segment-routing ipv6 local-sid 显示 End.DT6" || bad "local-sid 显示没有 End.DT6"

log "===== 5. 数据面 BE：CE1 → CE2（IPv6）====="
wait_for 30 "CE1 → CE2 IPv6 通" ce1ok 2001:db8:20:1::10
C0="$(lsid_pkts pe2 "$S6_2")"
out="$(ce1ping 2001:db8:20:1::10 --count 10 --timeout 2 2>&1)"; echo "$out" >> "$REPORT"
[[ "$(grep -c 'reply from' <<<"$out")" -eq 10 ]] && ok "BE：CE1 ping6 CE2 10/10" || bad "BE：CE1 ping6 CE2 丢包"
grep -q "hlim=62" <<<"$out" && ok "跳数：CE2 发 64，CE1 收到 62（经两台 PE，P 只转外层）" || bad "跳数不对：$(grep -o 'hlim=[0-9]*' <<<"$out" | head -1)"
C1="$(lsid_pkts pe2 "$S6_2")"
(( ${C1:-0} - ${C0:-0} >= 10 )) && ok "BE：PE2 End.DT6 计数 $C0 → $C1" || bad "BE：PE2 End.DT6 计数未增加（$C0 → $C1）"
out="$(ce1ping 2001:db8:20:1::10 --count 2 --size 1300 --timeout 2 2>&1)"
grep -q "reply from" <<<"$out" && ok "BE：1300 字节 IPv6 包（外层加 40 字节）" || bad "BE：大包不通"
ip netns exec ce1 ping -c 3 -W 2 10.20.1.10 >/dev/null 2>&1 && ok "同一 VPN 的 IPv4 业务照常（双栈）" || bad "IPv4 VPN 业务断了"
ip netns exec ce2 true
out="$(ce2ping 2001:db8:10:1::10 --count 3 --timeout 2 2>&1)"
grep -q "reply from" <<<"$out" && ok "CE2 → CE1 反向 IPv6 通" || bad "CE2 → CE1 不通"

log "===== 6. 网元 VPN 内 ping / tracert ipv6 ====="
out="$(python3 -m ge_ne.cli --name pe1 -c 'ping ipv6 -vpn-instance vpn1 -c 3 2001:db8:20:1::10')"; echo "$out" >> "$REPORT"
grep -q "3 packet(s) received" <<<"$out" && ok "PE1 ping ipv6 -vpn-instance vpn1 CE2" || bad "PE1 VPN 内 ping ipv6 不通"
out="$(python3 -m ge_ne.cli --name pe1 -c 'ping ipv6 -vpn-instance vpn1 -a 2001:db8:10:1::1 -c 2 2001:db8:20:1::1')"; echo "$out" >> "$REPORT"
grep -q "2 packet(s) received" <<<"$out" && ok "PE1 ping ipv6 -vpn-instance -a 到 PE2 的 VPN 接口" || bad "PE1 VPN 内带源地址 ping 不通"
out="$(python3 -m ge_ne.cli --name pe1 -c 'tracert ipv6 -vpn-instance vpn1 -m 5 2001:db8:20:1::10')"; echo "$out" >> "$REPORT"
grep -q "2001:db8:20:1::10" <<<"$out" && tail -1 <<<"$out" | grep -q "ms" && ok "PE1 tracert ipv6 -vpn-instance 到达 CE2" || bad "VPN 内 tracert ipv6 没到达"
grep -qE "^ 1 2001:db8:20:1::1 " <<<"$out" && ok "VPN 内 tracert ipv6 中间一跳显示出口 PE（2001:db8:20:1::1），不是 *" || bad "VPN 内 tracert ipv6 中间 PE 没有回超时报文"
out="$(python3 -m ge_ne.cli --name pe1 -c 'tracert -vpn-instance vpn1 -m 5 10.20.1.10')"; echo "$out" >> "$REPORT"
grep -qE "^ 1 10\.20\.1\.1 " <<<"$out" && grep -q "10.20.1.10" <<<"$out" && ok "VPN 内 tracert（IPv4）中间一跳显示出口 PE 10.20.1.1，并到达 CE2" || bad "VPN 内 tracert（IPv4）中间 PE 仍是 *"
out="$(ce1ping 2001:db8:20:1::10 --count 1 --hlim 2 --expect time-exceeded 2>&1)"; echo "$out" >> "$REPORT"
grep -q "time-exceeded from 2001:db8:20:1::1" <<<"$out" && ok "CE1 发跳数 2 的包：出口 PE2 在 VPN 里回跳数超时（源是 PE2 的 VPN 接口）" || bad "CE1 收不到出口 PE 的跳数超时（$out）"

log "===== 7. TE：颜色 101 的 policy 经 P（IPv6 VPN 路由同样走 TE）====="
cfg_te pe1 2001:db8:ff::3 && ok "PE1 TE 配置"
cfg_te pe2 2001:db8:ff::1 && ok "PE2 TE 配置"
cli pe1 "system-view" "ip vpn-instance vpn1" "ipv6-family" "import route-policy C101 evpn" "quit" "quit" \
  "bgp 100" "ipv6-family vpn-instance vpn1" "segment-routing ipv6 traffic-engineer evpn" "return" && ok "PE1 IPv6 地址族 TE 配置"
wait_for 60 "PE1 去 2001:db8:20:1::/64 走 TE" sh -c "python3 -c \"import json,sys; d=json.load(open('/var/run/frr/pe1/zebra_vpp.status.json')); sys.exit(0 if any(r['prefix'].startswith('2001:db8:20:1::') and r['path']=='te' for r in d.get('steering',[])) else 1)\""
P0="$(lsid_pkts p1 2001:db8:c::1)"
out="$(ce1ping 2001:db8:20:1::10 --count 10 --timeout 2 2>&1)"
[[ "$(grep -c 'reply from' <<<"$out")" -eq 10 ]] && ok "TE：CE1 ping6 CE2 10/10" || bad "TE：丢包"
P1C="$(lsid_pkts p1 2001:db8:c::1)"
(( ${P1C:-0} - ${P0:-0} >= 10 )) && ok "TE：IPv6 VPN 流量经 P 的 End SID（$P0 → $P1C）" || bad "TE：P End SID 计数不足（$P0 → $P1C）"
python3 -m ge_ne.cli --name pe1 -c "display srv6-te steering" | tee -a "$REPORT"

log "===== 8. 撤销与重启 ====="
cli pe2 "system-view" "bgp 100" "ipv6-family vpn-instance vpn1" "undo advertise l2vpn evpn" "return"
wait_for 60 "PE2 撤销 IPv6 发布后 PE1 不再有 2001:db8:20:1::/64" sh -c "! timeout 5 vtysh -N pe1 -c 'show ipv6 route vrf vpn1' | grep -q '2001:db8:20:1::/64'"
ip netns exec ce1 ping -c 2 -W 2 10.20.1.10 >/dev/null 2>&1 && ok "撤 IPv6 不影响 IPv4 VPN" || bad "撤 IPv6 后 IPv4 VPN 也断了"
cli pe2 "system-view" "bgp 100" "ipv6-family vpn-instance vpn1" "advertise l2vpn evpn" "return"
wait_for 60 "恢复发布后 CE1 → CE2 IPv6 通" ce1ok 2001:db8:20:1::10
cli pe1 "save" && cli pe2 "save"
pkill -9 -f "vpp -c /var/log/whitebox/pe2/startup.conf"
sleep 3
wait_for 150 "PE2 转发面热重启后 IPv6 VPN 恢复" ce1ok 2001:db8:20:1::10
out="$(python3 -m ge_ne.cli --name pe2 -c 'display alarm active')"
grep -q config-restore-partial <<<"$out" && bad "PE2 热重启回放有失败：$(grep config-restore <<<"$out")" || ok "PE2 热重启回放无失败"

collect pe1 p1 pe2
log "===== 结果：PASS ${PASS} FAIL ${FAIL} ====="
evidence_pack lab6
if [[ $KEEP -eq 0 ]]; then cleanup; fi
[[ $FAIL -eq 0 ]]
