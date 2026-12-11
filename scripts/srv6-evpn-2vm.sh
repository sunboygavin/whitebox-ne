#!/bin/bash
# L3EVPN over SRv6 BE/TE 两台虚机组网测试。拓扑与编址见 scripts/lib-srv6-evpn.sh。
#
#   虚机 A：PE1 + P（同机，link1 用本机网桥），CE1（netns）
#   虚机 B：PE2，CE2（netns）
#   link2（P.GE0/0/1 <-> PE2.GE0/0/0）跨两台虚机：两端各建网桥 lbr2，用二层隧道连通
#     LINK2_MODE=gretap（缺省，需 ip_gre 模块）| vxlan（UDP 4790）| nic（LINK2_DEV 指定一块直连网卡）
#
# 用法（两台虚机都在仓库/安装目录下执行，<对端地址> 是另一台虚机的管理/业务 IP）：
#   A: sudo ./scripts/srv6-evpn-2vm.sh vm-a setup <B的地址>
#   B: sudo ./scripts/srv6-evpn-2vm.sh vm-b setup <A的地址>
#   A: sudo ./scripts/srv6-evpn-2vm.sh vm-a test-be          # BE 检查 + 打流量
#   A、B 各执行: sudo ./scripts/srv6-evpn-2vm.sh <vm-a|vm-b> te
#   A: sudo ./scripts/srv6-evpn-2vm.sh vm-a test-te          # TE 检查 + 打流量 + 故障回退
#   B: sudo ./scripts/srv6-evpn-2vm.sh vm-b test-te          # 反方向（CE2 -> CE1）
#   A、B 各执行: sudo ./scripts/srv6-evpn-2vm.sh <vm-a|vm-b> collect   # 生成证据包
#   结束：sudo ./scripts/srv6-evpn-2vm.sh <vm-a|vm-b> clean
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
ROLE="${1:-}"
STEP="${2:-}"
PEER_IP="${3:-}"
[[ "$ROLE" == vm-a || "$ROLE" == vm-b ]] || { sed -n 2,22p "$0"; exit 2; }
EVID="${ROOT}/build/evidence-2vm-${ROLE}"
mkdir -p "$EVID"
source "$ROOT/scripts/lib-srv6-evpn.sh"
STATE="$EVID/.state"
[[ -f "$STATE" ]] && source "$STATE"
LINK2_MODE="${LINK2_MODE:-gretap}"

if [[ "$ROLE" == vm-a ]]; then NES="pe1 p1"; CE=ce1; else NES="pe2"; CE=ce2; fi
BR2="lbr2${ROLE#vm-}"   # 两个角色用不同网桥名，便于在一台机上模拟（LINK2_MODE=nic + veth）

clean() {
  for n in $NES; do "$ROOT/scripts/stop-ne.sh" "$n" >/dev/null 2>&1; rm -rf "/var/lib/whitebox/$n" "/var/log/whitebox/$n"; done
  ip netns del "$CE" 2>/dev/null
  [[ "$ROLE" == vm-a ]] && ip link del lbr1 2>/dev/null
  ip link del "$BR2" 2>/dev/null; ip link del "l2tun${ROLE#vm-}" 2>/dev/null
}

start_ne() {
  NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_PEER_TAG="$2" \
    NE_PORT_ATTACH=veth-host-peer NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_FACTORY_RESET=1 \
    setsid nohup "$ROOT/scripts/start-ne.sh" routing "$1" >"$EVID/start-$1.log" 2>&1 &
}

link2_tunnel() {
  local local_ip
  local_ip="${LOCAL_IP:-$(ip -o route get "$PEER_IP" 2>/dev/null | grep -o 'src [0-9.]*' | awk '{print $2}')}"
  log "link2 跨机：模式 $LINK2_MODE，本端 $local_ip，对端 $PEER_IP"
  case "$LINK2_MODE" in
    gretap)
      modprobe ip_gre 2>/dev/null
      ip link add "l2tun${ROLE#vm-}" type gretap local "$local_ip" remote "$PEER_IP" ttl 64 nopmtudisc \
        || { bad "建 gretap 失败（内核缺 ip_gre？改用 LINK2_MODE=vxlan 或 nic）"; return 1; } ;;
    vxlan)
      ip link add "l2tun${ROLE#vm-}" type vxlan id 4242 local "$local_ip" remote "$PEER_IP" dstport 4790 \
        || { bad "建 vxlan 失败（改用 LINK2_MODE=gretap 或 nic）"; return 1; } ;;
    nic)
      [[ -n "${LINK2_DEV:-}" ]] || { bad "LINK2_MODE=nic 需要 LINK2_DEV=<直连网卡>"; return 1; }
      ip link set "$LINK2_DEV" master "$BR2" && ip link set "$LINK2_DEV" up
      ok "link2 用直连网卡 $LINK2_DEV"; return 0 ;;
  esac
  local t="l2tun${ROLE#vm-}"
  ip link set "$t" mtu 1600 2>/dev/null || ip link set "$t" mtu 1500
  ip link set "$t" master "$BR2" && ip link set "$t" up && ok "link2 隧道 $t 已接入 $BR2"
}

setup() {
  [[ -n "$PEER_IP" ]] || { echo "setup 需要对端虚机地址"; exit 2; }
  echo "PEER_IP=$PEER_IP" > "$STATE"
  PASS=0; FAIL=0
  clean
  rm -f "$REPORT"
  sysctl -qw net.bridge.bridge-nf-call-iptables=0 net.bridge.bridge-nf-call-ip6tables=0 2>/dev/null
  log "===== [$ROLE] 环境 ====="
  log "$(hostname) $(uname -m) $(uname -r)"
  if [[ "$ROLE" == vm-a ]]; then
    start_ne pe1 a; start_ne p1 p
    for n in pe1 p1; do wait_for 120 "$n 启动" grep -q "started $n" "$EVID/start-$n.log"; done
    ip link add lbr1 type bridge && ip link set lbr1 up
    for x in ge000a ge000p; do ip link set "$x" master lbr1; ip link set "$x" up; done
    ip link add "$BR2" type bridge && ip link set "$BR2" up
    ip link set ge001p master "$BR2"; ip link set ge001p up
    link2_tunnel
    ip netns add ce1; ip link set ge001a netns ce1
    ip netns exec ce1 sh -c 'ip link set lo up; ip link set ge001a up; ip addr add 10.10.1.10/24 dev ge001a; ip route add default via 10.10.1.1'
    cfg_p p1 && ok "P 配置下发"
    cfg_pe pe1 1 10.0.12.1 2001:db8:12::1 3 && ok "PE1 配置下发"
  else
    start_ne pe2 b
    wait_for 120 "pe2 启动" grep -q "started pe2" "$EVID/start-pe2.log"
    ip link add "$BR2" type bridge && ip link set "$BR2" up
    ip link set ge000b master "$BR2"; ip link set ge000b up
    link2_tunnel
    ip netns add ce2; ip link set ge001b netns ce2
    ip netns exec ce2 sh -c 'ip link set lo up; ip link set ge001b up; ip addr add 10.20.1.10/24 dev ge001b; ip route add default via 10.20.1.1'
    cfg_pe pe2 3 10.0.23.3 2001:db8:23::3 1 && ok "PE2 配置下发"
  fi
  log "setup 完成：PASS $PASS FAIL $FAIL"
}

ping_ce() {  # ping_ce <描述> <次数>
  local cnt="$2" ns dst
  if [[ "$ROLE" == vm-a ]]; then ns=ce1; dst=10.20.1.10; else ns=ce2; dst=10.10.1.10; fi
  ip netns exec "$ns" ping -c 2 -W 2 "$dst" >/dev/null 2>&1
  if ip netns exec "$ns" ping -c "$cnt" -i 0.2 -W 2 "$dst" | tee -a "$REPORT" | grep -q " 0% packet loss"; then
    ok "$1：$ns ping $dst ${cnt}/${cnt}"
  else
    bad "$1：$ns ping $dst 丢包"
  fi
}

test_be() {
  local me peer sid_peer seg
  if [[ "$ROLE" == vm-a ]]; then me=pe1; peer=3.3.3.3; else me=pe2; peer=1.1.1.1; fi
  log "===== [$ROLE] BE 检查 ====="
  wait_for 120 "$me IS-IS 邻居 Up" sh -c "timeout 5 vtysh -N $me -c 'show isis neighbor' | grep -q ' Up '"
  wait_for 120 "$me 学到对端 locator" sh -c "timeout 5 vtysh -N $me -c 'show ipv6 route' | grep -Eq 'I>\\* 2001:db8:(a|b)::/64'"
  wait_for 180 "$me BGP EVPN Established" sh -c "timeout 5 vtysh -N $me -c 'show bgp l2vpn evpn summary' | grep -E '^${peer//./\\.} ' | grep -qvE 'Idle|Active|Connect|Open|never'"
  wait_for 120 "$me VRF 路由带 seg6" sh -c "timeout 5 vtysh -N $me -c 'show ip route vrf vpn1' | grep -A1 -E '10\\.(10|20)\\.1\\.0/24' | grep -q seg6"
  seg="$(vty "$me" 'show ip route vrf vpn1' | grep -A1 -E '10\.(10|20)\.1\.0/24 \[' | grep -o 'seg6 [0-9a-f:]*' | head -1 | awk '{print $2}')"
  log "$me 封装用的对端 VPN SID：$seg"
  log "本端 End.DT4：$(dt4_sid "$me")（另一台虚机上用同一命令核对对端 SID，两者应相等）"
  echo "$seg" > "$EVID/peer-sid-used-by-$me.txt"
  dt4_sid "$me" > "$EVID/local-dt4-sid-$me.txt"
  ping_ce "BE" 20
  python3 -m ge_ne.cli --name "$me" -c "display srv6-te steering" | tee -a "$REPORT"
  collect $NES
  mkdir -p "$EVID/be" && mv "$EVID"/state-*.txt "$EVID"/vpp-*.txt "$EVID/be/" 2>/dev/null
}

te() {
  local me ep
  if [[ "$ROLE" == vm-a ]]; then me=pe1; ep=2001:db8:ff::3; else me=pe2; ep=2001:db8:ff::1; fi
  cfg_te "$me" "$ep" && ok "$me TE 配置下发"
}

test_te() {
  local me
  if [[ "$ROLE" == vm-a ]]; then me=pe1; else me=pe2; fi
  log "===== [$ROLE] TE 检查 ====="
  wait_for 60 "$me policy Up" sh -c "python3 -m ge_ne.cli --name $me -c 'display srv6-te policy' | grep -q 'State *: Up'"
  wait_for 60 "$me vpn1 走 TE" sh -c "grep -q '\"path\": \"te\"' /var/run/frr/$me/zebra_vpp.status.json"
  python3 -m ge_ne.cli --name "$me" -c "display srv6-te policy" -c "display srv6-te steering" | tee -a "$REPORT"
  if vpp "$me" show sr policies | grep -q "2001:db8:c::1, "; then ok "$me VPP policy 首段为 P 的 End SID"; else bad "$me VPP policy 段列表不对"; fi
  if [[ "$ROLE" == vm-a ]]; then
    local p0 p1c
    p0="$(lsid_pkts p1 2001:db8:c::1)"
    timeout 10 tcpdump -nn -i ge000p -c 20 -w "$EVID/te-link1.pcap" ip6 >/dev/null 2>&1 &
    local td=$!
    sleep 1
    ping_ce "TE" 20
    wait $td 2>/dev/null
    p1c="$(lsid_pkts p1 2001:db8:c::1)"
    log "P End SID 计数 $p0 -> $p1c"
    (( ${p1c:-0} - ${p0:-0} >= 20 )) && ok "TE：P End SID 计数增加 >=20" || bad "TE：P End SID 计数不足"
    tcpdump -nn -v -r "$EVID/te-link1.pcap" 2>/dev/null | head -30 > "$EVID/te-link1.txt"
    grep -q "> 2001:db8:c::1" "$EVID/te-link1.txt" && ok "TE：抓包外层目的 = P End SID" || bad "TE：抓包未见 P End SID"
    log "===== [$ROLE] TE 故障回退 ====="
    cli p1 "system-view" "isis 1" "undo segment-routing ipv6 locator P" "return"
    wait_for 90 "PE1 回退 BE" sh -c "grep -q '\"path\": \"be\"' /var/run/frr/pe1/zebra_vpp.status.json"
    ping_ce "回退 BE" 10
    cli p1 "system-view" "isis 1" "segment-routing ipv6 locator P" "return"
    wait_for 120 "PE1 回到 TE" sh -c "grep -q '\"path\": \"te\"' /var/run/frr/pe1/zebra_vpp.status.json"
    ping_ce "回到 TE" 10
  else
    ping_ce "TE（CE2->CE1）" 20
  fi
  collect $NES
  mkdir -p "$EVID/te" && mv "$EVID"/state-*.txt "$EVID"/vpp-*.txt "$EVID/te/" 2>/dev/null
}

case "$STEP" in
  setup) setup ;;
  test-be) test_be ;;
  te) te ;;
  test-te) test_te ;;
  collect) collect $NES; evidence_pack "2vm-$ROLE" ;;
  clean) clean; echo cleaned ;;
  *) sed -n 2,22p "$0"; exit 2 ;;
esac
log "[$ROLE $STEP] 累计 PASS $PASS FAIL $FAIL"
# 下一步沿用计数
{ echo "PEER_IP=${PEER_IP:-}"; echo "PASS=$PASS"; echo "FAIL=$FAIL"; } > "$STATE"
[[ $FAIL -eq 0 ]]
