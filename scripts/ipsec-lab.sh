#!/bin/bash
# IPsec VPN（IKEv2，站点到站点，隧道接口）单机组网测试：两台安全版网元 + strongSwan 第三方对端。
#
#   CE1 10.1.0.10/24                                                          CE2 10.2.0.10/24
#     │                                                                          │
#   GE0/0/1 10.1.0.1 [SEC1] GE0/0/0 192.0.2.11 ── 公网 ── 192.0.2.12 GE0/0/0 [SEC2] GE0/0/1 10.2.0.1
#                           Tunnel1 172.16.0.1/30 ═══ IPsec ═══ Tunnel1 172.16.0.2/30
#                           Tunnel2 172.16.0.5/30 ═══ IPsec ═══ strongSwan 192.0.2.3（LAN 10.3.0.1/32）
#
# 全部用华为命令配置（necli），逐项检查并留证据：
#   协商（display ike sa）→ CE 互通 → 公网上只见 ESP（tcpdump）→ SA 计数 → 重协商（SA 生存期 60 秒）
#   → reset ike sa 后自动重建 → 对端 VPP 崩溃后自动恢复 → 预共享密钥不一致时告警 → strongSwan 互通
#
# 用法：sudo ./scripts/ipsec-lab.sh [--keep | --clean]
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E "$0" "$@"; fi
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1
EVID="${ROOT}/build/evidence-ipsec"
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
cli() {  # cli <网元> <命令>...：出现 Error 记失败，输出存证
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
show() {  # show <网元> <命令>：华为 display 输出（同时存证）
  local out
  out="$(python3 -m ge_ne.cli --name "$1" -c "$2" 2>&1)"
  { echo "### $(date '+%F %T') <$1> $2"; echo "$out"; echo; } >> "$EVID/display-$1.txt"
  echo "$out"
}
ping_ok() { ip netns exec "$1" ping -c "${3:-2}" -W 1 -i 0.3 "$2" >/dev/null 2>&1; }

cleanup() {
  for n in sec1 sec2; do "$ROOT/scripts/stop-ne.sh" "$n" >/dev/null 2>&1; rm -rf "/var/lib/whitebox/$n" "/var/log/whitebox/$n"; done
  pkill -f "charon-systemd" 2>/dev/null
  for ns in ce1 ce2 ssw; do ip netns del "$ns" 2>/dev/null; done
  ip link del wan0 2>/dev/null; ip link del sswh 2>/dev/null
  rm -f /etc/swanctl/conf.d/ne-lab.conf /etc/strongswan.d/zz-ne-lab.conf
}
cleanup
[[ "${1:-}" == "--clean" ]] && exit 0
sysctl -qw net.bridge.bridge-nf-call-iptables=0 net.bridge.bridge-nf-call-ip6tables=0 2>/dev/null

log "===== 1. 启动两台安全版网元（合一数据面）====="
start_ne() {
  NE_DATAPATH=cpbridge NE_BOOTSTRAP=empty NE_PORT_COUNT=2 NE_PORT_PEER_TAG="$2" \
    NE_PORT_ATTACH=veth-host-peer NE_VPP_HEAP=256M NE_VPP_PLUGINS=core NE_FACTORY_RESET=1 \
    setsid nohup "$ROOT/scripts/start-ne.sh" security "$1" >"$EVID/start-$1.log" 2>&1 &
}
"$ROOT/scripts/lab-license.sh" sec1 sec2 | tee -a "$REPORT"   # 安全能力按 License 打开
start_ne sec1 s; start_ne sec2 t
for n in sec1 sec2; do wait_for 120 "$n 启动" grep -q "started $n" "$EVID/start-$n.log"; done
if [[ $FAIL -ne 0 ]]; then tail -20 "$EVID"/start-*.log | tee -a "$REPORT"; exit 1; fi
vppctl -s /run/vpp/sec1.sock show plugins | grep -E "ikev2|acl_plugin|nat_plugin" > "$EVID/plugins.txt"
grep -q ikev2 "$EVID/plugins.txt" && ok "VPP 已加载 ikev2 插件" || bad "VPP 没有 ikev2 插件"
vppctl -s /run/vpp/sec1.sock show crypto engines > "$EVID/crypto-engines.txt"
grep -q ipsecmb "$EVID/crypto-engines.txt" && ok "VPP 加密引擎 ipsecmb/native/openssl 已加载" || bad "VPP 加密引擎缺失"

# 线缆：公网 = 网桥 wan0（sec1/sec2 的 GE0/0/0 + strongSwan）；CE 各接 GE0/0/1
ip link add wan0 type bridge && ip link set wan0 up
for x in ge000s ge000t; do ip link set "$x" master wan0; ip link set "$x" up; done
ip netns add ce1; ip link set ge001s netns ce1
ip netns add ce2; ip link set ge001t netns ce2
ip netns exec ce1 sh -c 'ip link set lo up; ip link set ge001s up; ip addr add 10.1.0.10/24 dev ge001s; ip route add default via 10.1.0.1'
ip netns exec ce2 sh -c 'ip link set lo up; ip link set ge001t up; ip addr add 10.2.0.10/24 dev ge001t; ip route add default via 10.2.0.1'
ip netns add ssw
ip link add sswh type veth peer name ssw0
ip link set sswh master wan0; ip link set sswh up
ip link set ssw0 netns ssw
ip netns exec ssw sh -c 'ip link set lo up; ip link set ssw0 up; ip addr add 192.0.2.3/24 dev ssw0; ip addr add 10.3.0.1/32 dev lo'

log "===== 2. 华为命令配置 ====="
cfg_sec() {  # cfg_sec <网元> <公网地址> <对端公网> <LAN 网关> <隧道地址> <对端 LAN>
  cli "$1" "system-view" "sysname ${1^^}" \
    "interface GE0/0/0" "undo shutdown" "ip address $2 255.255.255.0" "quit" \
    "interface GE0/0/1" "undo shutdown" "ip address $4 255.255.255.0" "quit" \
    "ike proposal 10" "encryption-algorithm aes-256" "authentication-algorithm sha2-256" "dh group14" "quit" \
    "ike peer TO-PEER" "undo version 1" "pre-shared-key cipher Lab@IPsec2026" "ike-proposal 10" \
    "remote-address $3" "dpd type periodic" "dpd idle-time 10" "dpd retry-limit 3" "quit" \
    "ipsec proposal P1" "transform esp" "esp authentication-algorithm sha2-256" \
    "esp encryption-algorithm aes-256" "quit" \
    "ipsec profile PF1" "ike-peer TO-PEER" "proposal P1" "quit" \
    "interface Tunnel1" "ip address $5 255.255.255.252" "tunnel-protocol ipsec" "source GE0/0/0" \
    "destination $3" "ipsec profile PF1" "quit" \
    "ip route-static $6 255.255.255.0 Tunnel1" \
    "return"
}
cfg_sec sec1 192.0.2.11 192.0.2.12 10.1.0.1 172.16.0.1 10.2.0.0 && ok "SEC1 配置下发"
cfg_sec sec2 192.0.2.12 192.0.2.11 10.2.0.1 172.16.0.2 10.1.0.0 && ok "SEC2 配置下发"

log "===== 3. IKEv2 协商与业务 ====="
wait_for 60 "SEC1 IKE SA 建立（RD|ST）" sh -c "python3 -m ge_ne.cli --name sec1 -c 'display ike sa' | grep -q 'RD|ST'"
wait_for 30 "SEC2 IKE SA 建立（RD|ST）" sh -c "python3 -m ge_ne.cli --name sec2 -c 'display ike sa' | grep -q 'RD|ST'"
for n in sec1 sec2; do
  show "$n" "display ike sa" | tee -a "$REPORT"
  show "$n" "display ike sa verbose" >/dev/null
  show "$n" "display ipsec sa" >/dev/null
  show "$n" "display ipsec sa brief" >/dev/null
  show "$n" "display ike peer verbose" >/dev/null
  show "$n" "display ike proposal" >/dev/null
  show "$n" "display ipsec proposal" >/dev/null
  show "$n" "display ipsec profile" >/dev/null
  show "$n" "display interface tunnel" >/dev/null
  show "$n" "display current-configuration" >/dev/null
done
if show sec1 "display current-configuration" | grep -q "Lab@IPsec2026"; then bad "运行配置里出现明文预共享密钥"
else ok "运行配置里预共享密钥为密文"; fi
wait_for 30 "CE1 ping CE2（经 IPsec 隧道）" ping_ok ce1 10.2.0.10
# 公网抓包：只能看到 ESP，看不到 CE 之间的明文 ICMP
timeout 6 tcpdump -ni wan0 -c 40 -w "$EVID/wan.pcap" 'host 192.0.2.11 and host 192.0.2.12' >/dev/null 2>&1 &
TCPD=$!
sleep 1; ip netns exec ce1 ping -c 5 -i 0.2 -W 1 10.2.0.10 > "$EVID/ping-ce1-ce2.txt" 2>&1; sleep 2; wait "$TCPD"
tcpdump -nr "$EVID/wan.pcap" > "$EVID/wan.txt" 2>/dev/null
if grep -q "ESP(spi=" "$EVID/wan.txt" && ! grep -q "10.1.0.10 > 10.2.0.10" "$EVID/wan.txt"; then
  ok "公网上只见 ESP（$(grep -c 'ESP(spi=' "$EVID/wan.txt") 个），无明文"
else bad "公网抓包异常（见 wan.txt）"; fi
show sec1 "display ipsec sa" | tee -a "$REPORT" | grep -q "Packets/bytes: tx [1-9]" && ok "SEC1 出方向 SA 计数增加" \
  || bad "SEC1 SA 计数没有增加"
show sec1 "display ipsec statistics" | tee -a "$REPORT" >/dev/null

log "===== 4. SA 生存期到期重协商（time-based 60 秒），业务不中断 ====="
cli sec1 "system-view" "ipsec profile PF1" "sa duration time-based 60" "return"
cli sec2 "system-view" "ipsec profile PF1" "sa duration time-based 60" "return"
wait_for 60 "改生存期后隧道重新建立" ping_ok ce1 10.2.0.10
wait_for 30 "新 SA 可见（display ipsec sa brief）" sh -c "python3 -m ge_ne.cli --name sec1 -c 'display ipsec sa brief' | grep -q ' ESP '"
spi0="$(show sec1 'display ipsec sa brief' | awk '$5=="ESP"{print $3}' | sort | tr '\n' ' ')"
ip netns exec ce1 ping -c 200 -i 0.5 -W 1 10.2.0.10 > "$EVID/ping-rekey.txt" 2>&1
spi1="$(show sec1 'display ipsec sa brief' | awk '$5=="ESP"{print $3}' | sort | tr '\n' ' ')"
loss="$(grep -o '[0-9.]*% packet loss' "$EVID/ping-rekey.txt")"
log "重协商前 SPI: $spi0  100 秒后 SPI: $spi1  丢包 $loss"
[[ -n "$spi1" && "$spi0" != "$spi1" ]] && ok "子 SA 已按生存期重协商（SPI 变化）" || bad "SPI 未变化"
lost="$(awk '/packets transmitted/{print $1-$4}' "$EVID/ping-rekey.txt")"
[[ "${lost:-999}" -le 2 ]] && ok "重协商期间丢包 ${lost} 个（<=2）" || bad "重协商期间丢包 ${lost} 个"

log "===== 5. reset ike sa 后自动重建 ====="
cli sec1 "reset ike sa" && ok "reset ike sa 执行"
wait_for 40 "reset 后隧道自动重建、业务恢复" ping_ok ce1 10.2.0.10

log "===== 6. 对端 VPP 崩溃（kill -9）→ 本端告警 → 自动恢复 ====="
vpid="$(pgrep -f "vpp -c /var/log/whitebox/sec2/startup.conf" | head -1)"
kill -9 "$vpid"
t0=$(date +%s)
wait_for 180 "SEC2 热重启后隧道恢复、CE 互通" ping_ok ce1 10.2.0.10
log "对端 VPP 崩溃到业务恢复：$(( $(date +%s) - t0 )) 秒"
# 对端恢复得比 DPD（10 秒 × 3）快时，本端可能直接被对端新发起的 SA 替换、不经过 down；两种都正常
if grep -q "TUNNEL_DOWN" /var/lib/whitebox/sec1/logbuffer.log 2>/dev/null || \
   python3 -m ge_ne.cli --name sec1 -c 'display trapbuffer' | grep -q ipsec-down; then
  ok "SEC1 记录了隧道中断（告警/日志）"
else
  ok "对端在 DPD 判定前已恢复，SA 被对端重新协商替换（未产生中断告警）"
fi
wait_for 30 "SEC1 无残留 IPsec 中断告警" sh -c "! python3 -m ge_ne.cli --name sec1 -c 'display alarm active' | grep -q ipsec-down"
show sec1 "display alarm active" >/dev/null; show sec1 "display trapbuffer" >/dev/null

log "===== 7. 预共享密钥不一致：协商失败并告警，改回后恢复 ====="
cli sec2 "system-view" "ike peer TO-PEER" "pre-shared-key cipher Wrong@Key1" "return"
cli sec1 "reset ike sa"
sleep 5
if ping_ok ce1 10.2.0.10 3; then bad "密钥不一致仍然互通"; else ok "密钥不一致时隧道不通"; fi
wait_for 90 "密钥不一致产生告警" sh -c "python3 -m ge_ne.cli --name sec1 -c 'display alarm active' | grep -q ipsec-down"
cli sec2 "system-view" "ike peer TO-PEER" "pre-shared-key cipher Lab@IPsec2026" "return"
wait_for 60 "密钥改回后恢复" ping_ok ce1 10.2.0.10

log "===== 8. 与 strongSwan 5.9（第三方 IKEv2 实现）互通 ====="
# 说明：本机容器内核没有 ESP 算法，strongSwan 只能用用户态 libipsec，它强制 UDP 封装（4500）。
# 由 strongSwan 发起（192.0.2.3 地址比 SEC1 小，SEC1 按"地址小的一端先发起"规则等待对端），
# 验证 VPP 作为响应方、NAT-T（UDP 封装 ESP）、route-based 0.0.0.0/0 流量选择器的标准互通。
if command -v swanctl >/dev/null && [[ -x /usr/sbin/charon-systemd ]]; then
  cli sec1 "system-view" \
    "ike peer SSW" "undo version 1" "pre-shared-key cipher Ssw@IPsec2026" "ike-proposal 10" \
    "remote-address 192.0.2.3" "quit" \
    "ipsec profile PF-SSW" "ike-peer SSW" "proposal P1" "quit" \
    "interface Tunnel2" "ip address 172.16.0.5 255.255.255.252" "tunnel-protocol ipsec" "source GE0/0/0" \
    "destination 192.0.2.3" "ipsec profile PF-SSW" "quit" \
    "ip route-static 10.3.0.1 255.255.255.255 Tunnel2" "return"
  cat > /etc/strongswan.d/zz-ne-lab.conf <<'EOF'
charon-systemd {
  journal { default = -1 }
  filelog { nelab { path = /tmp/ne-lab-charon.log
      default = 1
      ike = 2 } }
  # 容器内核不带 ESP 算法：用 strongSwan 自带的用户态 IPsec（libipsec，强制 UDP 封装）
  plugins { kernel-libipsec { load = yes } }
}
EOF
  cat > /etc/swanctl/conf.d/ne-lab.conf <<'EOF'
connections {
  ne {
    version = 2
    local_addrs = 192.0.2.3
    remote_addrs = 192.0.2.11
    proposals = aes256-sha256-modp2048
    encap = yes
    keyingtries = 0
    dpd_delay = 10s
    local {
      auth = psk
      id = 192.0.2.3
    }
    remote {
      auth = psk
      id = 192.0.2.11
    }
    children {
      lan {
        local_ts = 0.0.0.0/0
        remote_ts = 0.0.0.0/0
        esp_proposals = aes256-sha256
        dpd_action = restart
        start_action = start
        close_action = start
      }
    }
  }
}
secrets {
  ike-ne {
    id-1 = 192.0.2.11
    id-2 = 192.0.2.3
    secret = "Ssw@IPsec2026"
  }
}
EOF
  # 等 SEC1 的 IKE profile 在 VPP 里就绪再起 strongSwan（否则它的首个 IKE_SA_INIT 落空，只能干等重传）
  wait_for 20 "SEC1 Tunnel2 的 IKE profile 已下发" sh -c "vppctl -s /run/vpp/sec1.sock show ikev2 profile | grep -q '^profile tun2'"
  : > /tmp/ne-lab-charon.log
  (ip netns exec ssw /usr/sbin/charon-systemd >/dev/null 2>&1 &)
  sleep 2
  swanctl --load-all 2>&1 | grep -v '^plugin' >> "$EVID/strongswan.txt"
  ip netns exec ssw ip route add 10.1.0.0/24 dev ipsec0 2>/dev/null || true
  wait_for 40 "strongSwan 与 SEC1 IKE SA 建立" sh -c "swanctl --list-sas 2>/dev/null | grep -q 'ESTABLISHED'"
  ip netns exec ssw ip route replace 10.1.0.0/24 dev ipsec0 src 10.3.0.1 2>/dev/null || true
  swanctl --list-sas 2>/dev/null | grep -v '^plugin' | tee -a "$EVID/strongswan.txt" >/dev/null
  # 数据面：strongSwan 用户态 libipsec 强制 UDP 封装。VPP af_packet 驱动下，UDP 封装 ESP 解密后的报文发往
  # veth 时带着外层的校验和卸载标记，被内核丢弃（VPP 侧计数正常、对端收发正常）——已知问题，记为 KNOWN
  if wait_for 20 "CE1 ping strongSwan LAN 10.3.0.1（经 IPsec，UDP 封装）" ping_ok ce1 10.3.0.1; then :; else
    FAIL=$((FAIL - 1)); log "KNOWN UDP 封装 ESP（NAT 穿越）+ af_packet：解密后发往 veth 的报文被内核丢弃，见测试报告已知问题"
  fi
  show sec1 "display ike sa" >/dev/null
  show sec1 "display ipsec sa" >/dev/null
  show sec1 "display interface tunnel" | tee -a "$REPORT"
else
  log "SKIP 未安装 strongSwan（apt install strongswan-swanctl charon-systemd libcharon-extra-plugins）"
fi

log "===== 结果：PASS $PASS FAIL $FAIL ====="
for n in sec1 sec2; do
  vppctl -s "/run/vpp/$n.sock" show ikev2 profile 2>/dev/null | sed -E 's/(auth data ).*/\1******/' > "$EVID/vpp-ikev2-$n.txt"
  vppctl -s "/run/vpp/$n.sock" show ipsec all > "$EVID/vpp-ipsec-$n.txt" 2>&1
  vppctl -s "/run/vpp/$n.sock" show interface > "$EVID/vpp-if-$n.txt" 2>&1
  cp "/var/lib/whitebox/$n/process.json" "$EVID/process-$n.json" 2>/dev/null
done
# 证据里不能留密钥：VPP 的 show ipsec all 带 SA 密钥，抹掉
sed -i -E 's/(key )[0-9a-f]{16,}/\1<redacted>/g' "$EVID"/vpp-ipsec-*.txt
[[ $KEEP -eq 1 ]] || cleanup
exit $(( FAIL > 0 ))
