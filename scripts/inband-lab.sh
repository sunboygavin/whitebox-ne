#!/bin/bash
# 带内管理：经业务口（公网 / VPN）SSH 登录网元，网元上 stelnet -i / -vpn-instance 经业务面登录对端。
#
#   管理网：NE1 10.200.0.1（whitebox-host）  NE2 10.200.0.2（命名空间 mg2）
#   业务公网：NE1 GE0/0/0 10.77.0.1 / 2001:db8:77::1 ── 网桥 ibr0 ── NE2 GE0/0/0 10.77.0.2 / 2001:db8:77::2
#                                                          └─ 主机 dh 10.77.0.10
#   业务 VPN cust：NE1 GE0/0/1 10.78.0.1 ── 网桥 ibr1 ── NE2 GE0/0/1 10.78.0.2
#                                              └─ 主机 vh 10.78.0.10
# 用法：sudo ./scripts/inband-lab.sh [--keep | --clean]
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1
EVID="${ROOT}/build/evidence-inband"
[[ "${1:-}" == "--clean" ]] || { rm -rf "$EVID"; mkdir -p "$EVID"; }
REPORT="$EVID/report.txt"
PASS=0
FAIL=0
PW='Huawei@2026'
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
show() { python3 -m ge_ne.cli --name "$1" -c "$2" 2>&1 | tee -a "$EVID/display-$1.txt"; }
# ssh_try <命名空间> <地址> <端口>：用 paramiko 登录并执行 display version，成功返回 0
ssh_try() {
  ip netns exec "$1" python3 - "$2" "$3" "$PW" <<'EOF'
import sys, paramiko
host, port, pw = sys.argv[1], int(sys.argv[2]), sys.argv[3]
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
try:
    c.connect(host, port, "ops", pw, timeout=8, banner_timeout=8, auth_timeout=8, look_for_keys=False, allow_agent=False)
    _, out, _ = c.exec_command("display version", timeout=15)
    text = out.read().decode(errors="replace")
    print(text.splitlines()[0] if text else "")
    sys.exit(0 if "Version" in text else 1)
except Exception as exc:
    print(f"{type(exc).__name__}: {exc}")
    sys.exit(1)
EOF
}

cleanup() {
  for n in nf1 nf2; do "$ROOT/scripts/stop-ne.sh" "$n" >/dev/null 2>&1; rm -rf "/var/lib/whitebox/$n" "/var/log/whitebox/$n"; done
  for ns in mg2 dh vh; do ip netns del "$ns" 2>/dev/null; done
  ip link del mgv1 2>/dev/null; ip link del ibr0 2>/dev/null; ip link del ibr1 2>/dev/null
  ip link del dhh 2>/dev/null; ip link del vhh 2>/dev/null
}
cleanup
[[ "${1:-}" == "--clean" ]] && exit 0
sysctl -qw net.bridge.bridge-nf-call-iptables=0 2>/dev/null

log "===== 1. 两台网元（管理网各自独立）====="
ip netns add mg2; ip link add mgv1 type veth peer name mgv2; ip link set mgv2 netns mg2
# NE1 的管理网就是宿主机命名空间（whitebox-host 指向它）
ip addr add 10.200.0.1/24 dev mgv1; ip link set mgv1 up
ip -n mg2 addr add 10.200.0.2/24 dev mgv2; ip -n mg2 link set mgv2 up; ip -n mg2 link set lo up
common="NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_ATTACH=veth-host-peer NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_MGMT_PASSWORD=Admin@Init2026 NE_FACTORY_RESET=1"
env $common NE_PORT_PEER_TAG=a NE_MGMT_WEB_PORT=18451 setsid nohup "$ROOT/scripts/start-ne.sh" routing nf1 > "$EVID/start-nf1.log" 2>&1 &
sleep 2
env $common NE_PORT_PEER_TAG=b NE_MGMT_WEB_PORT=18452 NE_MGMT_NETNS=mg2 setsid nohup "$ROOT/scripts/start-ne.sh" routing nf2 > "$EVID/start-nf2.log" 2>&1 &
for n in nf1 nf2; do wait_for 120 "$n 启动" grep -q "started $n" "$EVID/start-$n.log"; done
ip link add ibr0 type bridge; ip link set ibr0 up
ip link add ibr1 type bridge; ip link set ibr1 up
for x in ge000a ge000b; do ip link set "$x" master ibr0; ip link set "$x" up; done
for x in ge001a ge001b; do ip link set "$x" master ibr1; ip link set "$x" up; done
ip netns add dh; ip link add dhh type veth peer name dh0; ip link set dhh master ibr0; ip link set dhh up; ip link set dh0 netns dh
ip netns exec dh sh -c 'ip link set lo up; ip link set dh0 up; ip addr add 10.77.0.10/24 dev dh0'
ip netns add vh; ip link add vhh type veth peer name vh0; ip link set vhh master ibr1; ip link set vhh up; ip link set vh0 netns vh
ip netns exec vh sh -c 'ip link set lo up; ip link set vh0 up; ip addr add 10.78.0.10/24 dev vh0'

for n in nf1 nf2; do
  i=${n#nf}
  cli "$n" "system-view" "sysname NE$i" "aaa" \
    "local-user ops password irreversible-cipher $PW" "local-user ops privilege level 15" \
    "local-user ops service-type ssh terminal" "quit" "stelnet server enable" "ssh server port 2422" \
    "ssh user ops authentication-type password" "user-interface vty 0 4" "authentication-mode aaa" \
    "protocol inbound ssh" "quit" \
    "interface GE0/0/0" "ip address 10.77.0.$i 255.255.255.0" "ipv6 enable" "ipv6 address 2001:db8:77::$i 64" "quit" \
    "ip vpn-instance cust" "ipv4-family" "route-distinguisher $i:1" "quit" "quit" \
    "interface GE0/0/1" "ip binding vpn-instance cust" "ip address 10.78.0.$i 255.255.255.0" "return" \
    && ok "NE$i 配置下发"
done
wait_for 20 "业务主机 dh ping NE2 业务地址" ip netns exec dh ping -c 1 -W 1 10.77.0.2

log "===== 2. 缺省：业务口不提供 SSH（与华为 V300R019 以后一致，要配 ssh server-source）====="
out="$(ssh_try dh 10.77.0.2 2422)"; rc=$?; echo "$out" >> "$REPORT"
[[ $rc -ne 0 ]] && ok "未配 server-source：业务口 SSH 不通（$out）" || bad "未配 server-source 业务口却能登录"

log "===== 3. ssh server-source：公网所有业务口 + VPN 接口 ====="
cli nf2 "system-view" "ssh server-source all-interface" "ssh server-source -i GE0/0/1" "return" && ok "NE2 配置 ssh server-source"
wait_for 20 "NE2 带内监听起来（display ssh server status）" sh -c "python3 -m ge_ne.cli --name nf2 -c 'display ssh server status' | grep -q 'In-band listener cust.*running'"
show nf2 "display ssh server status" | tee -a "$REPORT" >/dev/null
wait_for 20 "业务主机经公网业务口 SSH 登录 NE2（10.77.0.2:2422）" ssh_try dh 10.77.0.2 2422
grep -q "ops@10.77.0.10" /var/lib/whitebox/nf2/ssh.log && ok "NE2 登录记录里的来源是业务主机 10.77.0.10" || bad "登录记录没有真实来源地址"
wait_for 20 "VPN 主机经 VPN 接口 SSH 登录 NE2（10.78.0.2:2422）" ssh_try vh 10.78.0.2 2422
ip netns exec vh ip route add 10.77.0.0/24 via 10.78.0.2 2>/dev/null
out="$(ssh_try vh 10.77.0.2 2422)"
[[ $? -ne 0 ]] && ok "VPN 里访问不到公网业务地址（VPN 隔离）" || bad "VPN 里竟能登录公网地址"
python3 -m ge_ne.cli --name nf2 -c "display current-configuration" | grep "server-source" | tee -a "$REPORT" | grep -q "ssh server-source all-interface" \
  && ok "配置显示 ssh server-source" || bad "配置里没有 ssh server-source"

log "===== 4. NE1 上 stelnet 经业务面登录 NE2（-i 公网接口、ipv6 -i、-vpn-instance）====="
NE_PW="$PW" python3 "$ROOT/tests/live_stelnet.py" --ne1 10.200.0.1 --ne2 10.200.0.2 --user ops --port 2422 \
  --src-intf GE0/0/0 --data-ip 10.77.0.2 --data-ip6 2001:db8:77::2 --vpn cust --vpn-ip 10.78.0.2 > "$EVID/live_stelnet.txt" 2>&1
grep -E "^\s*(PASS|FAIL)" "$EVID/live_stelnet.txt" | tee -a "$REPORT"
for item in "经业务接口登录 B" "经业务接口 IPv6 登录 B" "在 VPN 里登录 B"; do
  grep -q "PASS.*$item" "$EVID/live_stelnet.txt" && ok "stelnet：$item" || bad "stelnet：$item"
done
grep -qE "^\s*FAIL" "$EVID/live_stelnet.txt" && bad "live_stelnet 有失败项" || ok "live_stelnet 全部通过"

log "===== 5. 转发面热重启后带内登录恢复 ====="
cli nf2 "save"
pkill -9 -f "vpp -c /var/log/whitebox/nf2/startup.conf"
sleep 5
wait_for 150 "NE2 热重启后业务口 SSH 恢复" ssh_try dh 10.77.0.2 2422
wait_for 60 "NE2 热重启后 VPN 接口 SSH 恢复" ssh_try vh 10.78.0.2 2422

log "===== 6. 撤销 server-source ====="
cli nf2 "system-view" "undo ssh server-source all-interface" "undo ssh server-source -i GE0/0/1" "return"
sleep 4
out="$(ssh_try dh 10.77.0.2 2422)"
[[ $? -ne 0 ]] && ok "撤销后业务口 SSH 不再提供" || bad "撤销后仍能经业务口登录"
python3 -c "
import socket, sys
s = socket.create_connection(('10.200.0.2', 2422), timeout=5)
sys.exit(0 if s.recv(64).startswith(b'SSH-2.0') else 1)" && ok "撤销后管理网 SSH 照常（10.200.0.2:2422）" || bad "撤销后管理网 SSH 不通"

log "===== 结果：PASS $PASS FAIL $FAIL ====="
cp /var/lib/whitebox/nf2/ssh.log "$EVID/nf2-ssh.log" 2>/dev/null
cp /var/lib/whitebox/nf2/inband-*.log "$EVID/" 2>/dev/null
[[ $KEEP -eq 1 ]] || cleanup
exit $(( FAIL > 0 ))
