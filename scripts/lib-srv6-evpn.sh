#!/bin/bash
# L3EVPN over SRv6（BE / TE）组网测试公共函数。由 srv6-evpn-lab.sh（单机三网元）
# 和 srv6-evpn-2vm.sh（两台虚机）引用，不单独执行。
#
# 拓扑与编址（两种脚本相同）：
#
#   CE1 ── GE0/0/1 [PE1] GE0/0/0 ── GE0/0/0 [P] GE0/0/1 ── GE0/0/0 [PE2] GE0/0/1 ── CE2
#   10.10.1.10/24     link1 10.0.12.0/24           link2 10.0.23.0/24        10.20.1.10/24
#                     2001:db8:12::/64             2001:db8:23::/64
#
#   网元   LoopBack0                   SRv6 locator           AS   作用
#   PE1    1.1.1.1  2001:db8:ff::1     2001:db8:a::/64 (MAIN)  100  VPN vpn1，CE1 接入
#   P      2.2.2.2  2001:db8:ff::2     2001:db8:c::/64 (P)     -    只跑 IS-IS，End SID 2001:db8:c::1
#   PE2    3.3.3.3  2001:db8:ff::3     2001:db8:b::/64 (MAIN)  100  VPN vpn1，CE2 接入
#
#   底层 IS-IS level-2（IPv4 + IPv6），PE1/PE2 之间 iBGP（LoopBack0 IPv4 建会话），只开 l2vpn evpn。
#   VPN vpn1：RD 1.1.1.1:1 / 3.3.3.3:1，RT 100:1（EVPN），Type-5 路由带 SRv6 SID（End.DT4）。
#   BE：PE 直接把 CE 报文封装到对端 VPN SID。
#   TE：颜色 101 的 SRv6-TE policy，段列表 [P 的 End SID 2001:db8:c::1]，VPN SID 追加在末尾。

: "${ROOT:?}"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
EVID="${EVID:-${ROOT}/build/evidence}"
mkdir -p "$EVID"
REPORT="${REPORT:-$EVID/report.txt}"
PASS=${PASS:-0}
FAIL=${FAIL:-0}

log() { echo "$@" | tee -a "$REPORT"; }
ok() { PASS=$((PASS + 1)); log "PASS $*"; }
bad() { FAIL=$((FAIL + 1)); log "FAIL $*"; }
# 华为命令：cli <网元> <命令>...；输出存证，出现 Error: 记失败
cli() {
  local n="$1"; shift
  local a=() c out
  for c in "$@"; do a+=(-c "$c"); done
  out="$(python3 -m ge_ne.cli --name "$n" "${a[@]}" 2>&1)"
  {
    echo "### $(date '+%F %T') $n"
    for c in "$@"; do echo "> $c"; done
    echo "$out"
  } >> "$EVID/cli-$n.log"
  if grep -q "^Error:" <<<"$out"; then
    bad "$n 配置出错：$(grep '^Error:' <<<"$out" | head -3 | tr '\n' ' ')"
    return 1
  fi
  return 0
}
# vppctl 输出带 \r，统一去掉
vpp() { vppctl -s "/run/vpp/$1.sock" "${@:2}" | tr -d '\r'; }
vty() { timeout 10 vtysh -N "$1" -c "$2"; }
# 存证：snap <文件名> <命令...>
snap() { local f="$1"; shift; { echo "### $(date '+%F %T') \$ $*"; "$@" 2>&1; echo; } >> "$EVID/$f"; }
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

# ---------------------------------------------------------------- 配置
# cfg_pe <网元> <编号 1|3> <link IPv4> <link IPv6> <对端 PE 编号>
# sysname 取网元名（pe1→PE1 / pe2→PE2），与拓扑编号 id 解耦：id 用于 router-id / LoopBack / locator 编址
cfg_pe() {
  local n="$1" id="$2" v4="$3" v6="$4" peer="$5"
  local loc rd ce_gw sys
  sys="$(printf '%s' "$n" | tr '[:lower:]' '[:upper:]')"
  if [[ "$id" == 1 ]]; then loc="2001:db8:a::"; ce_gw="10.10.1.1"; else loc="2001:db8:b::"; ce_gw="10.20.1.1"; fi
  rd="${id}.${id}.${id}.${id}:1"
  cli "$n" "system-view" "sysname ${sys}" \
    "interface LoopBack0" "ip address ${id}.${id}.${id}.${id} 255.255.255.255" "ipv6 address 2001:db8:ff::${id} 128" "quit" \
    "interface GE0/0/0" "undo shutdown" "ip address ${v4} 255.255.255.0" "ipv6 address ${v6} 64" "quit" \
    "isis 1" "network-entity 49.0001.0000.0000.000${id}.00" "is-level level-2" "cost-style wide" "ipv6 enable topology ipv6" "quit" \
    "interface GE0/0/0" "isis enable 1" "isis ipv6 enable 1" "isis circuit-type p2p" "quit" \
    "interface LoopBack0" "isis enable 1" "isis ipv6 enable 1" "quit" \
    "segment-routing ipv6" "encapsulation source-address 2001:db8:ff::${id}" \
    "locator MAIN ipv6-prefix ${loc} 64 static 16" "quit" "quit" \
    "isis 1" "segment-routing ipv6 locator MAIN" "quit" \
    "ip vpn-instance vpn1" "ipv4-family" "route-distinguisher ${rd}" "vpn-target 100:1 both evpn" "quit" "quit" \
    "interface GE0/0/1" "undo shutdown" "ip binding vpn-instance vpn1" "ip address ${ce_gw} 255.255.255.0" "quit" \
    "bgp 100" "router-id ${id}.${id}.${id}.${id}" \
    "peer ${peer}.${peer}.${peer}.${peer} as-number 100" \
    "peer ${peer}.${peer}.${peer}.${peer} connect-interface LoopBack0" \
    "l2vpn-family evpn" "peer ${peer}.${peer}.${peer}.${peer} enable" \
    "peer ${peer}.${peer}.${peer}.${peer} advertise encap-type srv6" "quit" \
    "ipv4-family vpn-instance vpn1" "import-route direct" "advertise l2vpn evpn" \
    "segment-routing ipv6 locator MAIN evpn" "segment-routing ipv6 best-effort evpn" "quit" "quit" \
    "return"
}

# cfg_p <网元>
cfg_p() {
  local n="$1"
  cli "$n" "system-view" "sysname P" \
    "interface LoopBack0" "ip address 2.2.2.2 255.255.255.255" "ipv6 address 2001:db8:ff::2 128" "quit" \
    "interface GE0/0/0" "undo shutdown" "ip address 10.0.12.2 255.255.255.0" "ipv6 address 2001:db8:12::2 64" "quit" \
    "interface GE0/0/1" "undo shutdown" "ip address 10.0.23.2 255.255.255.0" "ipv6 address 2001:db8:23::2 64" "quit" \
    "isis 1" "network-entity 49.0001.0000.0000.0002.00" "is-level level-2" "cost-style wide" "ipv6 enable topology ipv6" "quit" \
    "interface GE0/0/0" "isis enable 1" "isis ipv6 enable 1" "isis circuit-type p2p" "quit" \
    "interface GE0/0/1" "isis enable 1" "isis ipv6 enable 1" "isis circuit-type p2p" "quit" \
    "interface LoopBack0" "isis enable 1" "isis ipv6 enable 1" "quit" \
    "segment-routing ipv6" "encapsulation source-address 2001:db8:ff::2" \
    "locator P ipv6-prefix 2001:db8:c:: 64 static 16" "opcode ::1 end" "quit" "quit" \
    "isis 1" "segment-routing ipv6 locator P" "quit" \
    "return"
}

# cfg_te <网元> <对端 PE 的 LoopBack0 IPv6>：颜色 101 的 TE policy 经 P，VPN 改为 TE 优先、BE 兜底
cfg_te() {
  local n="$1" ep="$2"
  cli "$n" "system-view" \
    "segment-routing ipv6" "segment-list SL-VIA-P" "index 10 sid ipv6 2001:db8:c::1" "quit" \
    "srv6-te policy TO-PEER endpoint ${ep} color 101" "candidate-path preference 100" \
    "segment-list SL-VIA-P" "quit" "quit" "quit" \
    "route-policy C101 permit node 10" "apply extcommunity color 0:101" "quit" \
    "ip vpn-instance vpn1" "ipv4-family" "import route-policy C101 evpn" "quit" "quit" \
    "bgp 100" "ipv4-family vpn-instance vpn1" "segment-routing ipv6 traffic-engineer evpn" "quit" "quit" \
    "return"
}

# ---------------------------------------------------------------- 证据
# collect <网元>... ：控制面 + 数据面全量快照
collect() {
  local n
  for n in "$@"; do
    snap "state-$n.txt" python3 -m ge_ne.cli --name "$n" -c "display current-configuration"
    snap "state-$n.txt" vtysh -N "$n" -c "show running-config"
    snap "state-$n.txt" vtysh -N "$n" -c "show isis neighbor"
    snap "state-$n.txt" vtysh -N "$n" -c "show ipv6 route"
    snap "state-$n.txt" vtysh -N "$n" -c "show ip route"
    snap "state-$n.txt" vtysh -N "$n" -c "show bgp l2vpn evpn summary"
    snap "state-$n.txt" vtysh -N "$n" -c "show bgp l2vpn evpn route detail type prefix"
    snap "state-$n.txt" vtysh -N "$n" -c "show bgp l2vpn evpn route type prefix json"
    snap "state-$n.txt" vtysh -N "$n" -c "show bgp vrf vpn1 ipv4 unicast detail"
    snap "state-$n.txt" vtysh -N "$n" -c "show ip route vrf vpn1"
    snap "state-$n.txt" vtysh -N "$n" -c "show ip route vrf vpn1 json"
    snap "state-$n.txt" vtysh -N "$n" -c "show segment-routing srv6 locator detail"
    snap "state-$n.txt" vtysh -N "$n" -c "show vrf"
    snap "state-$n.txt" cat "/var/run/frr/$n/zebra_vpp.conf"
    snap "state-$n.txt" cat "/var/run/frr/$n/zebra_vpp.status.json"
    snap "vpp-$n.txt" vppctl -s "/run/vpp/$n.sock" show sr localsids
    snap "vpp-$n.txt" vppctl -s "/run/vpp/$n.sock" show sr policies
    snap "vpp-$n.txt" vppctl -s "/run/vpp/$n.sock" show sr steering-policies
    snap "vpp-$n.txt" vppctl -s "/run/vpp/$n.sock" show sr encaps source addr
    snap "vpp-$n.txt" vppctl -s "/run/vpp/$n.sock" show ip fib table 1001
    snap "vpp-$n.txt" vppctl -s "/run/vpp/$n.sock" show ip6 fib table 0
    snap "vpp-$n.txt" vppctl -s "/run/vpp/$n.sock" show interface
    snap "vpp-$n.txt" vppctl -s "/run/vpp/$n.sock" show interface addr
    snap "vpp-$n.txt" vppctl -s "/run/vpp/$n.sock" show cpbridge
    snap "vpp-$n.txt" vppctl -s "/run/vpp/$n.sock" show errors
    # 进程是否齐全、有没有守护进程崩溃过（核查时看这两项）
    snap "proc-$n.txt" pgrep -a -f " -N $n "
    snap "proc-$n.txt" grep -l "Received signal" /var/log/whitebox/"$n"/*.log
    # 守护进程日志原文一并带走（脚本结束清理时会删 /var/log/whitebox/<网元>）
    mkdir -p "$EVID/logs-$n" && cp /var/log/whitebox/"$n"/*.log "$EVID/logs-$n/" 2>/dev/null
  done
}

# localsid 计数：lsid_pkts <网元> <SID>（Good traffic 包数）
lsid_pkts() {
  vppctl -s "/run/vpp/$1.sock" show sr localsids | tr -d '\r' | awk -v sid="$2/128" '
    $1=="Address:" {cur=$2} cur==sid && /Good traffic/ {gsub(/\[/,""); print $3; exit}'
}

# BGP 给本端 VRF 分配的 SID（VPP 里 End.DT4 的地址）
dt4_sid() {
  vppctl -s "/run/vpp/$1.sock" show sr localsids | tr -d '\r' | awk '
    $1=="Address:" {a=$2} /DT4/ {sub("/128","",a); print a; exit}'
}

# 证据包：evidence_pack <标签>
evidence_pack() {
  local tag="$1" out
  {
    echo "host: $(hostname)  arch: $(uname -m)  kernel: $(uname -r)"
    echo "time: $(date -Is)"
    echo "git:  $(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo n/a)  $(cat "$ROOT/VERSION" 2>/dev/null)"
    echo "vpp:  $(command vpp --version 2>&1 | head -1)"
    echo "frr:  $(/usr/lib/frr/zebra -v 2>/dev/null | head -1)"
    echo "result: PASS $PASS FAIL $FAIL"
  } > "$EVID/env.txt"
  (cd "$EVID" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS 2>/dev/null)
  out="${ROOT}/build/evidence-${tag}-$(hostname)-$(date +%Y%m%d-%H%M%S).tar.gz"
  tar -C "$(dirname "$EVID")" -czf "$out" "$(basename "$EVID")"
  log "证据包：$out"
}
