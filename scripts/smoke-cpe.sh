#!/bin/bash
# 在本机真实拉起路由版、安全版（FRR+VPP），并检查华为命令与数据面。
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
REPORT="${ROOT}/build/smoke-report.txt"
mkdir -p "${ROOT}/build"
: > "$REPORT"

log() { echo "$@" | tee -a "$REPORT"; }

wait_ready() {
  local name="$1"
  local i
  for i in $(seq 1 90); do
    if [[ -f "/var/lib/whitebox/${name}/bootstrap.log" || -f "/var/log/whitebox/${name}/bootstrap.log" ]]; then
      return 0
    fi
    if ! kill -0 "$2" 2>/dev/null; then
      log "FAIL ${name} 启动进程已退出"
      return 1
    fi
    sleep 1
  done
  log "FAIL ${name} 等待超时"
  return 1
}

run_profile() {
  local profile="$1"
  local name="cpe-${profile}"
  log "===== start ${name} ====="
  sudo "$ROOT/scripts/stop-ne.sh" "$name" >/dev/null 2>&1 || true
  sudo rm -rf "/var/log/whitebox/${name}" "/var/lib/whitebox/${name}"
  sudo NE_BOOTSTRAP="${NE_BOOTSTRAP:-demo}" "$ROOT/scripts/start-ne.sh" "$profile" "$name" >"${ROOT}/build/${name}.log" 2>&1 &
  local pid=$!
  if ! wait_ready "$name" "$pid"; then
    log "---- ${name} log ----"
    tail -40 "${ROOT}/build/${name}.log" | tee -a "$REPORT"
    return 1
  fi
  # 启动脚本在 bootstrap 失败时会退出，再确认进程还在。
  local i
  for i in $(seq 1 30); do
    if sudo vtysh -N "$name" -c "show version" 2>/dev/null | grep -q FRRouting; then
      break
    fi
    sleep 0.5
  done
  if ! kill -0 "$pid" 2>/dev/null; then
    log "FAIL ${name} 初始配置失败"
    tail -50 "${ROOT}/build/${name}.log" | tee -a "$REPORT"
    return 1
  fi
  log "PASS ${name} 进程存活 pid=${pid}"
  sudo PYTHONPATH="$PYTHONPATH" python3 -m ge_ne.cli --name "$name" \
    -c "display version" \
    -c "display device" \
    -c "display ip interface brief" \
    -c "display current-configuration" \
    -c "display ip routing-table" \
    -c "display srv6 local-sid" \
    -c "display bfd session" \
    -c "display module" \
    > "${ROOT}/build/${name}-cli.txt"
  local rc=$?
  log "necli exit ${rc}"
  if ! grep -q "FRRouting" "${ROOT}/build/${name}-cli.txt"; then
    log "FAIL ${name} display version 没有 FRR"
    return 1
  fi
  if ! grep -q "vpp" "${ROOT}/build/${name}-cli.txt"; then
    log "FAIL ${name} display version 没有 VPP"
    return 1
  fi
  if ! sudo vtysh -N "$name" -c "show ip route" | grep -q "10.9.0.0/24"; then
    log "FAIL ${name} FRR 路由表没有 10.9.0.0/24"
    sudo vtysh -N "$name" -c "show ip route" | tee -a "$REPORT"
    return 1
  fi
  log "PASS ${name} FRR 静态路由"
  if ! sudo vppctl -s "/run/vpp/${name}.sock" show sr localsids | grep -q "DT4"; then
    log "FAIL ${name} VPP 没有 End.DT4"
    sudo vppctl -s "/run/vpp/${name}.sock" show sr localsids | tee -a "$REPORT"
    return 1
  fi
  log "PASS ${name} VPP SRv6 DT4"
  if [[ "$profile" == "routing" ]]; then
    local denied
    denied="$(sudo PYTHONPATH="$PYTHONPATH" python3 -m ge_ne.cli --name "$name" -c "system-view" -c "ipsec proposal 9")"
    if ! grep -q "未启用" <<<"$denied"; then
      log "FAIL 路由版未拒绝 IPsec: $denied"
      return 1
    fi
    log "PASS 路由版 IPsec 关闭"
    if sudo ip netns exec "$name" ip link show ge000p >/dev/null 2>&1; then
      log "FAIL ge000p 仍在网元网络命名空间内"
      return 1
    fi
    if ! ip link show ge000p >/dev/null 2>&1; then
      log "FAIL 宿主机上看不到 ge000p"
      return 1
    fi
    sudo ip addr replace 10.1.1.2/24 dev ge000p
    sudo ip link set ge000p up
    if ! ping -c 1 -W 2 -I ge000p 10.1.1.1 >/tmp/cpe-ping.txt 2>&1; then
      log "FAIL 宿主机经 ge000p 无法到达网元 10.1.1.1"
      cat /tmp/cpe-ping.txt | tee -a "$REPORT"
      return 1
    fi
    log "PASS 宿主机经 ge000p 到达 GE0/0/0"
  else
    if ! sudo vppctl -s "/run/vpp/${name}.sock" show nat66 static mappings | grep -q "2001:db8:10::1"; then
      log "FAIL 安全版 NAT66"
      sudo vppctl -s "/run/vpp/${name}.sock" show nat66 static mappings | tee -a "$REPORT"
      return 1
    fi
    log "PASS 安全版 NAT66"
    if ! sudo vppctl -s "/run/vpp/${name}.sock" show ipsec sa | grep -q "spi"; then
      log "FAIL 安全版 VPP IPsec SA"
      sudo vppctl -s "/run/vpp/${name}.sock" show ipsec sa | tee -a "$REPORT"
      return 1
    fi
    log "PASS 安全版 VPP IPsec SA"
    local zt
    zt="$(sudo ip netns exec "$name" python3 - <<'PY'
import socket
s=socket.create_connection(("127.0.0.1",18443),2)
s.sendall(b"alice 80 any\n")
print(s.recv(64).decode().strip())
s.close()
PY
)"
    if [[ "$zt" != "permit" ]]; then
      log "FAIL 零信任代理返回: $zt"
      return 1
    fi
    log "PASS 零信任代理 permit"
  fi
  if [[ "$profile" == "routing" ]]; then
    log "===== 持久化：save 后重启 ====="
    sudo PYTHONPATH="$PYTHONPATH" python3 -m ge_ne.cli --name "$name" \
      -c "system-view" \
      -c "ip route-static 10.8.0.0 255.255.255.0 10.1.1.2" \
      -c "return" \
      -c "save" | tee -a "$REPORT"
    if ! sudo vtysh -N "$name" -c "show ip route" | grep -q "10.8.0.0/24"; then
      log "FAIL 新增路由没有进 FRR"
      return 1
    fi
    local pw
    pw="$(sudo cat "/var/lib/whitebox/${name}/mgmt.password")"
    local web
    web="$(sudo ip netns exec "$name" python3 - <<PY
import base64, ssl, urllib.request
pw = open("/var/lib/whitebox/${name}/mgmt.password").read().strip()
req = urllib.request.Request("https://127.0.0.1:8080/api/cli", data=b"display alarm\n", method="POST")
token = base64.b64encode(f"admin:{pw}".encode()).decode()
req.add_header("Authorization", "Basic " + token)
print(urllib.request.urlopen(req, timeout=5, context=ssl._create_unverified_context()).read().decode())
PY
)"
    log "web alarm: ${web}"
    if ! grep -E -q "告警|BFD|Info" <<<"$web"; then
      log "FAIL Web 管理没有返回告警查询结果"
      return 1
    fi
    sudo "$ROOT/scripts/stop-ne.sh" "$name" >>"$REPORT" 2>&1 || true
    sudo NE_BOOTSTRAP="${NE_BOOTSTRAP:-demo}" "$ROOT/scripts/start-ne.sh" "$profile" "$name" >"${ROOT}/build/${name}-restart.log" 2>&1 &
    local pid2=$!
    if ! wait_ready "$name" "$pid2"; then
      tail -40 "${ROOT}/build/${name}-restart.log" | tee -a "$REPORT"
      return 1
    fi
    for i in $(seq 1 30); do
      if sudo vtysh -N "$name" -c "show ip route" 2>/dev/null | grep -q "10.8.0.0/24"; then
        log "PASS 重启后 FRR 仍有 10.8.0.0/24"
        break
      fi
      sleep 0.5
    done
    if ! sudo vtysh -N "$name" -c "show ip route" | grep -q "10.8.0.0/24"; then
      log "FAIL 重启后路由丢失"
      sudo vtysh -N "$name" -c "show ip route" | tee -a "$REPORT"
      return 1
    fi
  fi
  sudo "$ROOT/scripts/stop-ne.sh" "$name" >>"$REPORT" 2>&1 || true
  log "PASS stop ${name}"
  return 0
}

log "unit tests"
if ! python3 -m unittest tests.test_unit -q >>"$REPORT" 2>&1; then
  log "FAIL unit tests"
  cat "$REPORT"
  exit 1
fi
log "PASS unit tests"

fail=0
run_profile routing || fail=1
run_profile security || fail=1
log "smoke exit ${fail}"
exit "$fail"
