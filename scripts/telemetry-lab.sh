#!/bin/bash
# Telemetry 实网验收：网元按华为静态订阅 gRPC dial-out 上报到采集器；Prometheus /metrics；断线重连；重启后恢复。
#
#   网元 tm1：GE0/0/0 10.81.0.1/24 ── veth ── 宿主机 10.81.0.2（产生真实流量，看计数涨）
#   采集器：宿主机（即网元管理网）127.0.0.1:57000，tools/telemetry_collector.py
# 用法：sudo ./scripts/telemetry-lab.sh [--keep | --clean]
# 需要 python3-grpcio（离线包带）；解释器与 grpcio 不配套时用 NE_PYTHON 指定（如 /usr/bin/python3.12）。
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
PY="${NE_PYTHON:-python3}"
EVID="${ROOT}/build/evidence-telemetry"
[[ "${1:-}" == "--clean" ]] || { rm -rf "$EVID"; mkdir -p "$EVID"; }
REPORT="$EVID/report.txt"
PASS=0
FAIL=0
N=tm1
OUT="$EVID/collector.jsonl"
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
  out="$("$PY" -m ge_ne.cli --name "$N" "${a[@]}" 2>&1)"
  { echo "### $(date '+%F %T')"; for c in "$@"; do echo "> $c"; done; echo "$out"; } >> "$EVID/cli.log"
  echo "$out"
}
collector_start() {
  setsid nohup "$PY" "$ROOT/tools/telemetry_collector.py" --port 57000 --out "$OUT" > "$EVID/collector.log" 2>&1 &
  echo $! > "$EVID/collector.pid"
}
collector_stop() { [[ -f "$EVID/collector.pid" ]] && kill "$(cat "$EVID/collector.pid")" 2>/dev/null; sleep 1; }
# 采集文件里某路径最近一条消息的字段（python 表达式取值）
last_of() {
  "$PY" - "$OUT" "$1" "$2" <<'EOF'
import json, sys
path, sp, expr = sys.argv[1], sys.argv[2], sys.argv[3]
last = None
for ln in open(path, encoding="utf-8"):
    m = json.loads(ln)["telemetry"]
    if m.get("sensor_path") == sp:
        last = m
if last is None:
    sys.exit(1)
rows = [r["content"] for r in json.loads(last["data_str"])["row"]]
print(eval(expr, {"rows": rows, "m": last}))
EOF
}
cleanup() {
  collector_stop
  "$ROOT/scripts/stop-ne.sh" "$N" >/dev/null 2>&1
  rm -rf "/var/lib/whitebox/$N" "/var/log/whitebox/$N"
  ip link del ge000t 2>/dev/null
}
cleanup
[[ "${1:-}" == "--clean" ]] && exit 0

log "===== 1. 起网元、接口、采集器 ====="
env NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_ATTACH=veth-host-peer NE_PORT_PEER_TAG=t \
  NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_MGMT_PASSWORD=Admin@Init2026 NE_FACTORY_RESET=1 NE_MGMT_WEB_PORT=18461 \
  NE_PYTHON="$PY" setsid nohup "$ROOT/scripts/start-ne.sh" routing "$N" > "$EVID/start.log" 2>&1 &
wait_for 120 "$N 启动" grep -q "started $N" "$EVID/start.log"
ip addr add 10.81.0.2/24 dev ge000t 2>/dev/null; ip link set ge000t up
cli "system-view" "sysname TM1" "interface GE0/0/0" "ip address 10.81.0.1 255.255.255.0" "return" >/dev/null
wait_for 20 "宿主机 ping 通网元业务口" ping -c 1 -W 1 10.81.0.1
collector_start
wait_for 15 "采集器监听 57000" grep -q "listening" "$EVID/collector.log"

log "===== 2. 华为写法配置订阅 ====="
out="$(cli "system-view" "telemetry" \
  "sensor-group SG-IF" "sensor-path huawei-ifm:ifm/interfaces/interface/mib-statistics" \
  "sensor-path huawei-ifm:ifm/interfaces/interface/dynamic" "quit" \
  "sensor-group SG-SYS" "sensor-path huawei-devm:devm/cpuInfos/cpuInfo" \
  "sensor-path huawei-devm:devm/memoryInfos/memoryInfo" "sensor-path openconfig-bgp:bgp/neighbors/neighbor/state" "quit" \
  "destination-group DG1" "ipv4-address 127.0.0.1 port 57000 protocol grpc no-tls" "quit" \
  "subscription SUB1" "sensor-group SG-IF sample-interval 1000" "sensor-group SG-SYS sample-interval 2000" \
  "destination-group DG1" "return" "display current-configuration | begin telemetry")"
echo "$out" >> "$REPORT"
grep -q "Error" <<<"$out" && bad "订阅配置出错" || ok "订阅配置下发"
wait_for 30 "订阅连上采集器（display telemetry subscription 显示 CONNECTED）" \
  sh -c "'$PY' -m ge_ne.cli --name $N -c 'display telemetry subscription SUB1' | grep -q 'State: CONNECTED'"
wait_for 20 "采集器收到 5 条采样路径的数据" sh -c "for p in mib-statistics interface/dynamic cpuInfo memoryInfo neighbor/state; do grep -q \"\$p\" '$OUT' || exit 1; done"
cli "display telemetry subscription SUB1" | tee -a "$REPORT" >/dev/null

log "===== 3. 数据是真的：接口计数随流量增长、状态、CPU、内存 ====="
sleep 2
rx1="$(last_of huawei-ifm:ifm/interfaces/interface/mib-statistics "[r['ifm']['interfaces']['interface'][0]['mib-statistics']['receive-packet'] for r in rows if r['ifm']['interfaces']['interface'][0]['name']=='GE0/0/0'][0]")"
ping -c 50 -i 0.02 -q 10.81.0.1 >/dev/null
sleep 3
rx2="$(last_of huawei-ifm:ifm/interfaces/interface/mib-statistics "[r['ifm']['interfaces']['interface'][0]['mib-statistics']['receive-packet'] for r in rows if r['ifm']['interfaces']['interface'][0]['name']=='GE0/0/0'][0]")"
log "GE0/0/0 receive-packet: $rx1 -> $rx2"
[[ -n "$rx1" && -n "$rx2" && $((rx2 - rx1)) -ge 50 ]] && ok "ping 50 个包后上报的 receive-packet 增加 $((rx2 - rx1))" || bad "接口计数没随流量增长（$rx1 -> $rx2）"
st="$(last_of huawei-ifm:ifm/interfaces/interface/dynamic "[r['ifm']['interfaces']['interface'][0]['dynamic']['oper-status'] for r in rows if r['ifm']['interfaces']['interface'][0]['name']=='GE0/0/0'][0]")"
[[ "$st" == up ]] && ok "GE0/0/0 oper-status=up" || bad "GE0/0/0 状态不对：$st"
cpu="$(last_of huawei-devm:devm/cpuInfos/cpuInfo "rows[0]['devm']['cpuInfos']['cpuInfo'][0]['systemCpuUsage']")"
[[ "$cpu" =~ ^[0-9]+$ ]] && ok "CPU 占用率 ${cpu}%" || bad "CPU 数据不对：$cpu"
heap="$(last_of huawei-devm:devm/memoryInfos/memoryInfo "rows[0]['devm']['memoryInfos']['memoryInfo'][0]['doMemoryTotal']")"
[[ "${heap:-0}" -gt 0 ]] && ok "转发面主堆 ${heap} KB（取自转发面）" || bad "转发面内存取不到：$heap"
node="$(last_of huawei-devm:devm/cpuInfos/cpuInfo "m['node_id_str']+'|'+m['subscription_id_str']+'|'+str(m['current_period'])")"
[[ "$node" == "TM1|SUB1|2000" ]] && ok "消息头 node/subscription/period 正确（$node）" || bad "消息头不对：$node"
n1="$(grep -c 'mib-statistics' "$OUT")"; sleep 5; n2="$(grep -c 'mib-statistics' "$OUT")"
[[ $((n2 - n1)) -ge 4 && $((n2 - n1)) -le 6 ]] && ok "1000ms 周期：5 秒收到 $((n2 - n1)) 条接口统计" || bad "采样周期不对：5 秒 $((n2 - n1)) 条"

log "===== 4. Prometheus /metrics（管理网 9095）====="
curl -s --max-time 5 http://127.0.0.1:9095/metrics > "$EVID/metrics.txt"
grep -q 'ne_interface_receive_packets_total{interface="GE0/0/0"}' "$EVID/metrics.txt" && ok "/metrics 有接口计数" || bad "/metrics 没有接口计数"
grep -q '^ne_cpu_usage_percent ' "$EVID/metrics.txt" && ok "/metrics 有 CPU" || bad "/metrics 没有 CPU"

log "===== 5. 采集器断开 → 网元重连 ====="
collector_stop
wait_for 30 "采集器停了，订阅状态不再是 CONNECTED" \
  sh -c "! '$PY' -m ge_ne.cli --name $N -c 'display telemetry subscription SUB1' | grep -q 'State: CONNECTED'"
cli "display telemetry subscription SUB1" >> "$REPORT"
c1="$(wc -l < "$OUT")"
collector_start
wait_for 90 "采集器恢复后网元自动重连并继续上报" sh -c "[ \$(wc -l < '$OUT') -gt $c1 ]"

log "===== 6. 保存、重启网元，订阅自动恢复 ====="
cli "save" >/dev/null
"$ROOT/scripts/stop-ne.sh" "$N" >/dev/null 2>&1
env NE_DATAPATH=cpbridge NE_PORT_COUNT=2 NE_PORT_ATTACH=veth-host-peer NE_PORT_PEER_TAG=t NE_VPP_HEAP=256M \
  NE_VPP_PLUGINS=core NE_MGMT_WEB_PORT=18461 NE_PYTHON="$PY" setsid nohup "$ROOT/scripts/start-ne.sh" routing "$N" > "$EVID/start2.log" 2>&1 &
wait_for 120 "$N 重启" grep -q "started $N" "$EVID/start2.log"
c2="$(wc -l < "$OUT")"
wait_for 60 "重启后按启动配置恢复订阅并继续上报" sh -c "[ \$(wc -l < '$OUT') -gt $c2 ]"

log "===== 7. 撤销订阅后停止上报 ====="
cli "system-view" "telemetry" "undo subscription SUB1" "return" >/dev/null
sleep 3; c3="$(wc -l < "$OUT")"; sleep 4; c4="$(wc -l < "$OUT")"
[[ "$c3" == "$c4" ]] && ok "undo subscription 后不再上报" || bad "撤销后仍在上报（$c3 -> $c4）"

log "===== 结果：PASS $PASS FAIL $FAIL ====="
[[ "${1:-}" == "--keep" ]] || cleanup
exit $((FAIL > 0))
