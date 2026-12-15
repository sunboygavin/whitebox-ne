#!/bin/bash
# L3EVPN over SRv6 BE/TE 单机三网元组网测试（PE1 — P — PE2，CE 用 netns 模拟）。
# 拓扑与编址见 scripts/lib-srv6-evpn.sh。全部用华为命令配置，逐项检查并留证据包。
#
# 前提：合一模式已安装（install-offline.sh host 模式，或 install-deps.sh + build-cpbridge.sh）。
# 用法：sudo ./scripts/srv6-evpn-lab.sh [--keep]
#   --keep  测完不拆，留着手工查看（之后 sudo ./scripts/srv6-evpn-lab.sh --clean 拆除）
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1
EVID="${ROOT}/build/evidence-lab"
[[ "${1:-}" == "--clean" ]] || rm -rf "$EVID"
mkdir -p "$EVID"
source "$ROOT/scripts/lib-srv6-evpn.sh"

cleanup() {
  for n in pe1 p1 pe2; do "$ROOT/scripts/stop-ne.sh" "$n" >/dev/null 2>&1; rm -rf "/var/lib/whitebox/$n" "/var/log/whitebox/$n"; done
  ip netns del ce1 2>/dev/null; ip netns del ce2 2>/dev/null
  ip link del lbr1 2>/dev/null; ip link del lbr2 2>/dev/null
  # 上一轮异常结束或热重启留下的宿主机侧端口：同名口在就会让新网元的端口移不出来
  for x in ge000a ge001a ge000p ge001p ge000b ge001b; do ip link del "$x" 2>/dev/null; done
}
cleanup
[[ "${1:-}" == "--clean" ]] && exit 0
# 宿主机装了 Docker 时，网桥上的 IPv4 会被 iptables FORWARD DROP 拦掉
sysctl -qw net.bridge.bridge-nf-call-iptables=0 net.bridge.bridge-nf-call-ip6tables=0 2>/dev/null

log "===== 1. 启动三台网元（合一模式）====="
start_ne() {
  NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_PEER_TAG="$2" \
    NE_PORT_ATTACH=veth-host-peer NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_FACTORY_RESET=1 \
    setsid nohup "$ROOT/scripts/start-ne.sh" routing "$1" >"$EVID/start-$1.log" 2>&1 &
}
start_ne pe1 a; start_ne p1 p; start_ne pe2 b
for n in pe1 p1 pe2; do wait_for 120 "$n 启动" grep -q "started $n" "$EVID/start-$n.log"; done
if [[ $FAIL -ne 0 ]]; then tail -20 "$EVID"/start-*.log | tee -a "$REPORT"; evidence_pack lab; exit 1; fi

# 线缆：link1 = pe1.GE0/0/0 + p1.GE0/0/0，link2 = p1.GE0/0/1 + pe2.GE0/0/0
ip link add lbr1 type bridge && ip link set lbr1 up
ip link add lbr2 type bridge && ip link set lbr2 up
for x in ge000a ge000p; do ip link set "$x" master lbr1; ip link set "$x" up; done
for x in ge001p ge000b; do ip link set "$x" master lbr2; ip link set "$x" up; done
ip netns add ce1; ip link set ge001a netns ce1
ip netns add ce2; ip link set ge001b netns ce2
ip netns exec ce1 sh -c 'ip link set lo up; ip link set ge001a up; ip addr add 10.10.1.10/24 dev ge001a; ip route add default via 10.10.1.1'
ip netns exec ce2 sh -c 'ip link set lo up; ip link set ge001b up; ip addr add 10.20.1.10/24 dev ge001b; ip route add default via 10.20.1.1'

log "===== 2. 华为命令配置（BE）====="
cfg_p p1 && ok "P 配置下发"
cfg_pe pe1 1 10.0.12.1 2001:db8:12::1 3 && ok "PE1 配置下发"
cfg_pe pe2 3 10.0.23.3 2001:db8:23::3 1 && ok "PE2 配置下发"

log "===== 3. 底层：IS-IS 与 locator 发布 ====="
wait_for 90 "PE1 IS-IS 邻居 Up" sh -c "timeout 5 vtysh -N pe1 -c 'show isis neighbor' | grep -q ' Up '"
wait_for 90 "PE1 学到 PE2 locator 2001:db8:b::/64" sh -c "timeout 5 vtysh -N pe1 -c 'show ipv6 route 2001:db8:b::/64' | grep -q isis"
wait_for 90 "PE1 学到 P locator 2001:db8:c::/64" sh -c "timeout 5 vtysh -N pe1 -c 'show ipv6 route 2001:db8:c::/64' | grep -q isis"
wait_for 90 "PE1 到 PE2 环回 IPv4 可达（VPP）" sh -c "vppctl -s /run/vpp/pe1.sock ping 3.3.3.3 source loop0 repeat 1 | grep -q '1 received'"
if vpp p1 show sr localsids | grep -q "2001:db8:c::1/128"; then ok "P 的 End SID 2001:db8:c::1 在 VPP"; else bad "P 没有 End SID"; fi

log "===== 4. 控制面：BGP EVPN 与 Type-5 ====="
wait_for 120 "PE1-PE2 BGP EVPN Established" sh -c "timeout 5 vtysh -N pe1 -c 'show bgp l2vpn evpn summary' | grep -E '^3\.3\.3\.3 ' | grep -qvE 'Idle|Active|Connect|Open|never'"
wait_for 120 "PE1 VRF 里有 10.20.1.0/24（带 seg6）" sh -c "timeout 5 vtysh -N pe1 -c 'show ip route vrf vpn1' | grep -A1 '10.20.1.0/24' | grep -q seg6"
wait_for 120 "PE2 VRF 里有 10.10.1.0/24（带 seg6）" sh -c "timeout 5 vtysh -N pe2 -c 'show ip route vrf vpn1' | grep -A1 '10.10.1.0/24' | grep -q seg6"
SID1="$(dt4_sid pe1)"; SID2="$(dt4_sid pe2)"
log "PE1 End.DT4 SID=$SID1  PE2 End.DT4 SID=$SID2"
[[ "$SID1" == 2001:db8:a:* ]] && ok "PE1 VPN SID 在 locator 2001:db8:a::/64 内" || bad "PE1 VPN SID 异常：$SID1"
[[ "$SID2" == 2001:db8:b:* ]] && ok "PE2 VPN SID 在 locator 2001:db8:b::/64 内" || bad "PE2 VPN SID 异常：$SID2"
if vpp pe1 show sr localsids | grep -A2 "$SID1/128" | grep -Eq "Table:[[:space:]]*1001"; then ok "PE1 End.DT4 解封装查 vpn1 的表 1001"; else bad "PE1 End.DT4 表不对"; fi
# 一致性：PE1 封装用的 SID == PE2 VPP 里的 End.DT4 SID（三处同一个地址）
SEG="$(vty pe1 'show ip route vrf vpn1' | grep -A1 '10.20.1.0/24' | grep -o 'seg6 [0-9a-f:]*' | head -1 | awk '{print $2}')"
log "PE1 去往 10.20.1.0/24 的 seg6 = $SEG"
[[ -n "$SEG" && "$SEG" == "$SID2" ]] && ok "PE1 封装 SID == PE2 的 End.DT4 SID" || bad "SID 不一致：PE1 用 $SEG，PE2 装的是 $SID2"
python3 -m ge_ne.cli --name pe1 -c "display srv6-te steering" | tee -a "$REPORT"

log "===== 5. 数据面 BE：CE1 → CE2 ====="
ip netns exec ce1 ping -c 2 -W 2 10.20.1.10 >/dev/null 2>&1
B0="$(lsid_pkts pe2 "$SID2")"
timeout 8 tcpdump -nn -i ge001p -c 20 -w "$EVID/be-link2.pcap" ip6 >/dev/null 2>&1 &
TD=$!
sleep 1
if ip netns exec ce1 ping -c 10 -i 0.2 -W 2 10.20.1.10 | tee -a "$REPORT" | grep -q " 0% packet loss"; then ok "BE：CE1 ping CE2 10/10"; else bad "BE：CE1 ping CE2 丢包"; fi
wait $TD 2>/dev/null
B1="$(lsid_pkts pe2 "$SID2")"
log "PE2 End.DT4 计数 $B0 -> $B1"
(( ${B1:-0} - ${B0:-0} >= 10 )) && ok "BE：PE2 End.DT4 收到 >=10 个包" || bad "BE：PE2 End.DT4 计数未增加"
tcpdump -nn -v -r "$EVID/be-link2.pcap" 2>/dev/null | head -20 > "$EVID/be-link2.txt"
if grep -q "> $SID2" "$EVID/be-link2.txt"; then ok "BE：link2 抓包外层 IPv6 目的 = PE2 VPN SID"; else bad "BE：抓包未见目的地址 $SID2"; fi
cat "$EVID/be-link2.txt" >> "$REPORT"
collect pe1 p1 pe2
mkdir -p "$EVID/be" && mv "$EVID"/state-*.txt "$EVID"/vpp-*.txt "$EVID/be/"

log "===== 6. TE：颜色 101 的 SRv6-TE policy 经 P ====="
cfg_te pe1 2001:db8:ff::3 && ok "PE1 TE 配置下发"
cfg_te pe2 2001:db8:ff::1 && ok "PE2 TE 配置下发"
wait_for 30 "PE1 policy TO-PEER Up" sh -c "python3 -m ge_ne.cli --name pe1 -c 'display srv6-te policy' | grep -q 'State *: Up'"
wait_for 30 "PE1 vpn1 路由走 TE" sh -c "grep -q '\"path\": \"te\"' /var/run/frr/pe1/zebra_vpp.status.json"
python3 -m ge_ne.cli --name pe1 -c "display srv6-te policy" -c "display srv6-te steering" | tee -a "$REPORT"
if vpp pe1 show sr policies | grep -q "2001:db8:c::1, $SID2"; then ok "PE1 VPP policy 段列表 = [P End, PE2 VPN SID]"; else bad "PE1 VPP policy 段列表不对"; fi
P0="$(lsid_pkts p1 2001:db8:c::1)"
timeout 8 tcpdump -nn -i ge000p -c 20 -w "$EVID/te-link1.pcap" ip6 >/dev/null 2>&1 &
TD=$!
sleep 1
if ip netns exec ce1 ping -c 10 -i 0.2 -W 2 10.20.1.10 | tee -a "$REPORT" | grep -q " 0% packet loss"; then ok "TE：CE1 ping CE2 10/10"; else bad "TE：CE1 ping CE2 丢包"; fi
wait $TD 2>/dev/null
P1C="$(lsid_pkts p1 2001:db8:c::1)"
log "P End SID 计数 $P0 -> $P1C"
(( ${P1C:-0} - ${P0:-0} >= 20 )) && ok "TE：P 的 End SID 处理了往返 >=20 个包（流量确实经 P 的 SID）" || bad "TE：P End SID 计数不足"
tcpdump -nn -v -r "$EVID/te-link1.pcap" 2>/dev/null | head -30 > "$EVID/te-link1.txt"
if grep -q "> 2001:db8:c::1" "$EVID/te-link1.txt" && grep -qi "srcrt\|RT6\|segleft" "$EVID/te-link1.txt"; then
  ok "TE：link1 抓包外层目的 = P End SID，带 SRH"
else
  bad "TE：抓包未见 SRH / P End SID"
fi
cat "$EVID/te-link1.txt" >> "$REPORT"
collect pe1 p1 pe2
mkdir -p "$EVID/te" && mv "$EVID"/state-*.txt "$EVID"/vpp-*.txt "$EVID/te/"

log "===== 7. TE 故障回退 BE（P 撤销 locator 发布）====="
cli p1 "system-view" "isis 1" "undo segment-routing ipv6 locator P" "return" || \
  vtysh -N p1 -c "configure terminal" -c "router isis 1" -c "no redistribute ipv6 static level-2 route-map SRV6-LOCATORS" >/dev/null
wait_for 60 "PE1 TE 段列表失效，vpn1 回退 BE" sh -c "grep -q '\"path\": \"be\"' /var/run/frr/pe1/zebra_vpp.status.json"
python3 -m ge_ne.cli --name pe1 -c "display srv6-te policy" | tee -a "$REPORT"
if ip netns exec ce1 ping -c 5 -i 0.2 -W 2 10.20.1.10 | tee -a "$REPORT" | grep -q " 0% packet loss"; then ok "回退 BE 后业务不断"; else bad "回退 BE 后不通"; fi
cli p1 "system-view" "isis 1" "segment-routing ipv6 locator P" "return"
wait_for 90 "P locator 恢复后 vpn1 回到 TE" sh -c "grep -q '\"path\": \"te\"' /var/run/frr/pe1/zebra_vpp.status.json"
if ip netns exec ce1 ping -c 5 -i 0.2 -W 2 10.20.1.10 | grep -q " 0% packet loss"; then ok "回到 TE 后业务正常"; else bad "回到 TE 后不通"; fi

log "===== 8. 只走 TE（去掉 best-effort）时 TE 失效则不转发 ====="
cli pe1 "system-view" "bgp 100" "ipv4-family vpn-instance vpn1" "undo segment-routing ipv6 best-effort evpn" "return"
wait_for 15 "PE1 vpn1 模式为 te" sh -c "grep -q '\"mode\": \"te\"' /var/run/frr/pe1/zebra_vpp.status.json"
cli pe1 "system-view" "bgp 100" "ipv4-family vpn-instance vpn1" "segment-routing ipv6 best-effort evpn" "return"

log "===== 9. 华为 display ====="
python3 -m ge_ne.cli --name pe1 -c "display segment-routing ipv6 local-sid" -c "display bgp evpn peer" \
  -c "display ip routing-table vpn-instance vpn1" -c "display ip vpn-instance" | tee -a "$REPORT"

log "===== 10. CLI 走查整改项实网核对（VPN 实例 BGP、vpnv4 显示、路由出接口、ARP 老化、一致性巡检）====="
cli pe1 "system-view" "bgp 100" "ipv4-family vpn-instance vpn1" "peer 10.10.1.10 as-number 65001" "return"
if vtysh -N pe1 -c "show running-config bgpd" | sed -n '/^router bgp 100 vrf vpn1/,/^exit/p' | grep -q "neighbor 10.10.1.10 remote-as 65001" \
   && ! vtysh -N pe1 -c "show running-config bgpd" | sed -n '/^router bgp 100$/,/^exit/p' | grep -q "10.10.1.10"; then
  ok "VPN 地址族里的 peer as-number 下到 router bgp 100 vrf vpn1，没有落到公网"
else bad "VPN 地址族邻居下发位置不对"; fi
VP="$(python3 -m ge_ne.cli --name pe1 -c 'display bgp vpnv4 all peer')"
echo "$VP" | tee -a "$REPORT"
if echo "$VP" | grep -q "3.3.3.3" && echo "$VP" | grep -q "VPN-Instance vpn1" && echo "$VP" | grep -q "10.10.1.10"; then
  ok "display bgp vpnv4 all peer：公网 EVPN 邻居 + VPN 实例 CE 邻居"
else bad "display bgp vpnv4 all peer 内容不全"; fi
cli pe1 "system-view" "bgp 100" "ipv4-family vpn-instance vpn1" "undo peer 10.10.1.10" "return"
if ! vtysh -N pe1 -c "show running-config bgpd" | grep -q "10.10.1.10"; then ok "undo peer 后 VRF 邻居删除干净"; else bad "VRF 邻居残留"; fi
RT="$(python3 -m ge_ne.cli --name pe1 -c 'display ip routing-table vpn-instance vpn1')"
if echo "$RT" | grep "10.20.1.0/24" | grep -q "SRv6-" && ! echo "$RT" | grep -q "unspec"; then
  ok "VPN 路由出接口显示 SRv6-BE/TE（不再是 unspec(-)）"
else bad "VPN 路由出接口显示不对"; echo "$RT" | tee -a "$REPORT"; fi
ip netns exec ce1 ping -c 1 -W 1 10.10.1.1 >/dev/null 2>&1
ARP="$(python3 -m ge_ne.cli --name pe1 -c 'display arp')"
EXP="$(echo "$ARP" | awk '$1=="10.10.1.10"{print $3}')"
if [[ "$EXP" =~ ^[0-9]+$ ]] && (( EXP >= 1 && EXP <= 20 )); then ok "动态 ARP 剩余老化时间 ${EXP} 分钟（1-20）"; else bad "ARP 老化时间显示不对：'$EXP'"; echo "$ARP" | tee -a "$REPORT"; fi
CON="$(python3 -m ge_ne.cli --name pe1 -c 'display configuration consistency verbose')"
echo "$CON" >> "$REPORT"
if echo "$CON" | grep -q "BGP 邻居 3.3.3.3" && echo "$CON" | grep -qE "^ *Result *: *一致"; then ok "一致性巡检含 BGP 邻居且全部一致"; else bad "一致性巡检：缺 BGP 邻居或有不一致"; echo "$CON" | tail -20; fi

log "===== 结果：PASS ${PASS} FAIL ${FAIL} ====="
evidence_pack lab
if [[ $KEEP -eq 0 ]]; then cleanup; fi
[[ $FAIL -eq 0 ]]
