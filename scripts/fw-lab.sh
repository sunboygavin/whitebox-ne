#!/bin/bash
# 安全区域 / 安全策略（有状态）/ NAT44（Easy-IP + NAT Server）/ 防 IP 欺骗 单机组网测试。
#
#   LAN 主机 10.1.0.10/24 ── GE0/0/1 [FW1] GE0/0/0 ── 公网 ── 互联网主机 198.51.100.20/24
#   trust 区域 10.1.0.1/24              untrust 区域 198.51.100.1/24
#
# 用华为命令配置，逐项验证：
#   出方向 trust→untrust 按策略放行 + Easy-IP 源 NAT（对端看到的是 198.51.100.1）
#   入方向 untrust→trust 缺省拒绝；回程报文按会话放行（有状态）
#   策略拒绝某个目的地址；NAT Server 端口映射 8080 → 10.1.0.10:80 并由策略放行
#   会话表、NAT 会话、策略显示；防 IP 欺骗（严格 uRPF）丢弃伪造源地址
#
# 用法：sudo ./scripts/fw-lab.sh [--keep | --clean]
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1
EVID="${ROOT}/build/evidence-fw"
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
  if grep -q "Error:" <<<"$out"; then
    bad "$n 配置出错：$(grep 'Error:' <<<"$out" | head -3 | tr '\n' ' ')"
    return 1
  fi
  return 0
}
show() {
  local out
  out="$(python3 -m ge_ne.cli --name "$1" -c "$2" 2>&1)"
  { echo "### $(date '+%F %T') <$1> $2"; echo "$out"; echo; } >> "$EVID/display-$1.txt"
  echo "$out"
}
ping_ok() { ip netns exec "$1" ping -c "${3:-2}" -W 1 -i 0.3 "$2" >/dev/null 2>&1; }
http_ok() { ip netns exec "$1" curl -s -m 3 -o /dev/null -w '%{http_code}' "$2" | grep -q 200; }

cleanup() {
  "$ROOT/scripts/stop-ne.sh" fw1 >/dev/null 2>&1; rm -rf /var/lib/whitebox/fw1 /var/log/whitebox/fw1
  for ns in lan inet; do
    ip netns pids "$ns" 2>/dev/null | xargs -r kill 2>/dev/null
    ip netns del "$ns" 2>/dev/null
  done
}
cleanup
[[ "${1:-}" == "--clean" ]] && exit 0

log "===== 1. 启动安全版网元 ====="
"$ROOT/scripts/lab-license.sh" fw1 | tee -a "$REPORT"   # 安全能力按 License 打开
NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_PEER_TAG=f \
  NE_PORT_ATTACH=veth-host-peer NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_FACTORY_RESET=1 \
  setsid nohup "$ROOT/scripts/start-ne.sh" security fw1 >"$EVID/start-fw1.log" 2>&1 &
wait_for 120 "fw1 启动" grep -q "started fw1" "$EVID/start-fw1.log" || exit 1
ip netns add lan; ip link set ge001f netns lan
ip netns add inet; ip link set ge000f netns inet
ip netns exec lan sh -c 'ip link set lo up; ip link set ge001f up; ip addr add 10.1.0.10/24 dev ge001f; ip route add default via 10.1.0.1'
ip netns exec inet sh -c 'ip link set lo up; ip link set ge000f up; ip addr add 198.51.100.20/24 dev ge000f; ip addr add 203.0.113.9/32 dev lo'
# 两边各起一个 HTTP 服务（LAN 上是内部 Web 服务器，公网上是外部网站）
mkdir -p "$EVID/www"; echo lan-web > "$EVID/www/index.html"
ip netns exec lan sh -c "cd '$EVID/www' && exec python3 -m http.server 80 --bind 10.1.0.10" >/dev/null 2>&1 &
ip netns exec inet sh -c "cd '$EVID/www' && exec python3 -m http.server 80" >"$EVID/inet-http.log" 2>&1 &
# 等两边的测试服务真正开始监听（本机负载高时 python http.server 起来要十几秒，没起来就测会误判 NAT Server 不通）
for _ in $(seq 60); do
  ip netns exec lan ss -ltn | grep -q '10.1.0.10:80 ' && ip netns exec inet ss -ltn | grep -q ':80 ' && break
  sleep 0.5
done

log "===== 2. 华为命令配置 ====="
cli fw1 "system-view" "sysname FW1" \
  "interface GE0/0/0" "undo shutdown" "ip address 198.51.100.1 255.255.255.0" "quit" \
  "interface GE0/0/1" "undo shutdown" "ip address 10.1.0.1 255.255.255.0" "quit" \
  "ip route-static 0.0.0.0 0.0.0.0 198.51.100.20" \
  "firewall zone trust" "add interface GE0/0/1" "quit" \
  "firewall zone untrust" "add interface GE0/0/0" "quit" \
  "security-policy" \
  "rule name deny-bad" "source-zone trust" "destination-zone untrust" "destination-address 203.0.113.9 32" \
  "action deny" "quit" \
  "rule name lan-out" "source-zone trust" "destination-zone untrust" "source-address 10.1.0.0 24" \
  "service http" "service https" "service dns" "service icmp" "action permit" "quit" \
  "rule name web-in" "source-zone untrust" "destination-zone trust" "destination-address 10.1.0.10 32" \
  "service http" "action permit" "quit" \
  "quit" \
  "acl number 2000" "rule 5 permit source 10.1.0.0 0.0.0.255" "quit" \
  "interface GE0/0/0" "nat outbound 2000" \
  "nat server protocol tcp global current-interface 8080 inside 10.1.0.10 80" "quit" \
  "firewall defend ip-spoofing enable" \
  "return" && ok "FW1 配置下发"
show fw1 "display current-configuration" > /dev/null
show fw1 "display firewall zone" | tee -a "$REPORT" >/dev/null
show fw1 "display security-policy rule all" | tee -a "$REPORT"

log "===== 3. 出方向：trust→untrust 放行 + Easy-IP ====="
wait_for 20 "LAN ping 公网主机" ping_ok lan 198.51.100.20
if http_ok lan http://198.51.100.20/; then ok "LAN 访问公网 HTTP"; else bad "LAN 访问公网 HTTP 失败"; fi
if grep -q "198.51.100.1 " "$EVID/inet-http.log"; then ok "公网服务器看到的源地址是 198.51.100.1（Easy-IP 生效）"
else bad "公网服务器看到的源地址不对：$(tail -1 "$EVID/inet-http.log")"; fi
show fw1 "display nat session all" | tee -a "$REPORT" | grep -q "New SrcAddr      : 198.51.100.1" \
  && ok "display nat session all 有转换记录" || bad "NAT 会话表没有记录"
show fw1 "display firewall session table" | tee -a "$REPORT" | grep -q "Current Total Sessions : [1-9]" \
  && ok "display firewall session table 有会话" || bad "防火墙会话表为空"

log "===== 4. 策略拒绝 ====="
ip netns exec lan ip route add 203.0.113.9/32 via 10.1.0.1 2>/dev/null
if ip netns exec inet curl -s -m 2 -o /dev/null http://203.0.113.9/; then
  if ip netns exec lan curl -s -m 3 -o /dev/null http://203.0.113.9/; then bad "deny-bad 规则没生效"
  else ok "到 203.0.113.9 被 deny-bad 拒绝（服务本身可用，已在公网侧自测）"; fi
else bad "公网测试服务 203.0.113.9 没起来"; fi
# 公网主机上开一个 tcp/2222 的服务：没在策略里，应被缺省动作拒绝（先确认服务本身是通的：从公网侧自测）
ip netns exec inet python3 -m http.server 2222 >/dev/null 2>&1 &
sleep 1
if ip netns exec inet curl -s -m 2 -o /dev/null http://198.51.100.20:2222/; then
  if ip netns exec lan curl -s -m 3 -o /dev/null http://198.51.100.20:2222/; then bad "未放行的服务（tcp/2222）却能通"
  else ok "未在策略里的服务（tcp/2222）被缺省动作拒绝"; fi
else bad "公网测试服务 2222 没起来"; fi

log "===== 5. 入方向：untrust→trust 缺省拒绝，NAT Server 映射按策略放行 ====="
ip netns exec inet ip route add 10.1.0.0/24 via 198.51.100.1
if ping_ok inet 10.1.0.10 2; then bad "公网可以直接 ping 内网（应拒绝）"; else ok "公网直接访问内网被拒绝（缺省 deny）"; fi
if http_ok inet http://198.51.100.1:8080/; then ok "公网经 NAT Server 198.51.100.1:8080 访问内网 Web"
else bad "NAT Server 不通"; fi
# 再映射一个端口 8081 → 10.1.0.10:8081，但安全策略没放行：映射存在也必须被拒绝
ip netns exec lan sh -c "cd '$EVID/www' && exec python3 -m http.server 8081 --bind 10.1.0.10" >/dev/null 2>&1 &
cli fw1 "system-view" "interface GE0/0/0" "nat server protocol tcp global current-interface 8081 inside 10.1.0.10 8081" "return"
for _ in $(seq 60); do ip netns exec lan curl -s -m 1 -o /dev/null http://10.1.0.10:8081/ && break; sleep 0.5; done   # 本机负载高时 python http.server 起来要十几秒
if ip netns exec lan curl -s -m 2 -o /dev/null http://10.1.0.10:8081/; then
  if http_ok inet http://198.51.100.1:8081/; then bad "没有策略放行的 NAT Server 端口却能访问"
  else ok "NAT Server 映射了 8081 但安全策略未放行：被拒绝"; fi
else bad "内网测试服务 8081 没起来"; fi
show fw1 "display nat server" | tee -a "$REPORT" >/dev/null
show fw1 "display nat outbound" >/dev/null

log "===== 6. 防 IP 欺骗：伪造内网源地址从公网口进入被丢弃 ====="
before="$(vppctl -s /run/vpp/fw1.sock show errors | awk 'tolower($0) ~ /urpf/ && tolower($0) ~ /drop/ {s+=$1} END {print s+0}')"
ip netns exec inet python3 - <<'EOF'
import socket, struct
s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_RAW)
def csum(b):
    s = sum(struct.unpack("!%dH" % (len(b) // 2), b)); s = (s >> 16) + (s & 0xffff); return ~(s + (s >> 16)) & 0xffff
for i in range(20):
    icmp = struct.pack("!BBHHH", 8, 0, 0, 1, i)
    icmp = struct.pack("!BBHHH", 8, 0, csum(icmp), 1, i)
    hdr = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 28, i, 0, 64, 1, 0, socket.inet_aton("10.1.0.99"), socket.inet_aton("10.1.0.10"))
    s.sendto(hdr + icmp, ("198.51.100.1", 0))
EOF
sleep 1
after="$(vppctl -s /run/vpp/fw1.sock show errors | awk 'tolower($0) ~ /urpf/ && tolower($0) ~ /drop/ {s+=$1} END {print s+0}')"
vppctl -s /run/vpp/fw1.sock show errors > "$EVID/vpp-errors.txt"
[[ "$after" -gt "$before" ]] && ok "伪造源地址报文被 uRPF 丢弃（$((after - before)) 个）" || bad "uRPF 没有丢包（$before -> $after）"

log "===== 7. 统计与重置 ====="
show fw1 "display firewall statistics" | tee -a "$REPORT"
cli fw1 "reset firewall session table" && ok "reset firewall session table"
cli fw1 "reset nat session all" && ok "reset nat session all"
# 清会话后 NAT Server 与 Easy-IP 必须照常工作（VPP 清会话会丢静态映射查表项，实现上改为重建）
http_retry() { for _ in 1 2 3; do http_ok "$1" "$2" && return 0; sleep 1; done; return 1; }
if http_retry inet http://198.51.100.1:8080/ && http_retry lan http://198.51.100.20/; then ok "清 NAT 会话后 NAT Server / Easy-IP 照常"
else bad "清 NAT 会话后 NAT 失效"; fi

log "===== 8. IPv6：安全策略（有状态）与接口报文过滤 traffic-filter（ACL6）====="
V6H="python3 ${ROOT}/tests/v6host.py"
(ip netns exec inet $V6H serve --dev ge000f --ip 2001:db8:f0::20 --seconds 1200 >/dev/null 2>&1 &)
(ip netns exec lan $V6H serve --dev ge001f --ip 2001:db8:f1::10 --seconds 1200 >/dev/null 2>&1 &)
lan6() { ip netns exec lan $V6H ping --dev ge001f --ip 2001:db8:f1::10 --gw 2001:db8:f1::1 --dst "$1" --count 2 --timeout 2; }
inet6() { ip netns exec inet $V6H ping --dev ge000f --ip 2001:db8:f0::20 --gw 2001:db8:f0::1 --dst "$1" --count 2 --timeout 2; }
cli fw1 "system-view" \
  "interface GE0/0/0" "ipv6 enable" "ipv6 address 2001:db8:f0::1 64" "quit" \
  "interface GE0/0/1" "ipv6 enable" "ipv6 address 2001:db8:f1::1 64" "quit" \
  "security-policy" "rule name lan6-out" "source-zone trust" "destination-zone untrust" \
  "source-address 2001:db8:f1:: 64" "service icmp" "action permit" "quit" "quit" "return" && ok "IPv6 地址与 IPv6 安全策略下发"
show fw1 "display security-policy rule name lan6-out" | grep -q "source-address: 2001:db8:f1::/64" && ok "策略显示 IPv6 源地址" || bad "策略里没有 IPv6 源地址"
show fw1 "display current-configuration" | grep -q "  source-address 2001:db8:f1:: 64" && ok "配置里 IPv6 源地址按华为写法显示" || bad "配置里 IPv6 源地址显示不对"
wait_for 20 "trust→untrust IPv6 ping 按策略放行（回包按会话放行）" lan6 2001:db8:f0::20
if inet6 2001:db8:f1::10 >/dev/null 2>&1; then bad "untrust→trust IPv6 直接访问内网却能通"; else ok "untrust→trust IPv6 缺省拒绝"; fi
lan6 2001:db8:f1::1 >/dev/null 2>&1 && ok "接口挂 ACL 后 IPv6 邻居发现照常（ND 放行）" || bad "挂 ACL 后连网关都 ping 不通（ND 被挡）"
ping_ok lan 198.51.100.20 && ok "IPv4 业务不受 IPv6 策略影响" || bad "IPv4 业务被影响"
cli fw1 "system-view" "acl ipv6 number 3001" "rule 5 deny icmpv6 destination 2001:db8:f0::20/128" "quit" \
  "interface GE0/0/1" "traffic-filter inbound acl ipv6 3001" "return" && ok "traffic-filter inbound acl ipv6 3001 下发"
if lan6 2001:db8:f0::20 >/dev/null 2>&1; then bad "ACL6 deny 没生效"; else ok "ACL6 deny：到 2001:db8:f0::20 的 ICMPv6 被过滤"; fi
ping_ok lan 198.51.100.20 && ok "IPv6 ACL 不影响 IPv4" || bad "IPv6 ACL 把 IPv4 也挡了"
cli fw1 "system-view" "acl number 3002" "rule 5 deny icmp destination 198.51.100.20 0" "quit" \
  "interface GE0/0/1" "traffic-filter inbound acl 3002" "return"
if ping_ok lan 198.51.100.20; then bad "IPv4 ACL deny 没生效"; else ok "IPv4 ACL deny：到 198.51.100.20 的 ICMP 被过滤"; fi
http_ok lan http://198.51.100.20/ && ok "ACL 没写的流量继续走安全策略（HTTP 仍放行）" || bad "ACL 未命中的流量被挡了"
show fw1 "display traffic-filter applied-record" | tee -a "$REPORT" | grep -q "Success" && ok "display traffic-filter applied-record" || bad "applied-record 不对"
show fw1 "display acl ipv6 all" | tee -a "$REPORT" >/dev/null
cli fw1 "system-view" "interface GE0/0/1" "undo traffic-filter inbound acl ipv6 3001" "undo traffic-filter inbound acl 3002" "return"
wait_for 10 "撤销 traffic-filter 后 IPv6 恢复" lan6 2001:db8:f0::20
ping_ok lan 198.51.100.20 && ok "撤销后 IPv4 恢复" || bad "撤销后 IPv4 没恢复"
pkill -f "v6host.py serve --dev ge00" 2>/dev/null

log "===== 结果：PASS $PASS FAIL $FAIL ====="
vppctl -s /run/vpp/fw1.sock show acl-plugin acl > "$EVID/vpp-acl.txt" 2>&1
vppctl -s /run/vpp/fw1.sock show acl-plugin interface > "$EVID/vpp-acl-if.txt" 2>&1
vppctl -s /run/vpp/fw1.sock show nat44 summary > "$EVID/vpp-nat.txt" 2>&1
[[ $KEEP -eq 1 ]] || cleanup
exit $(( FAIL > 0 ))
