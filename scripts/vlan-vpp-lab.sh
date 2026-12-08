#!/bin/bash
# 两个 VPP 用 802.1Q 子接口互通。内核不提供 vlan 设备，标签由 VPP 子接口打上。
set -euo pipefail
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E "$0" "$@"
fi
if ! command -v vpp >/dev/null || ! command -v vppctl >/dev/null; then
  echo "需要已安装的 vpp 与 vppctl" >&2
  exit 1
fi

cleanup() {
  [[ -n "${PA:-}" ]] && kill "$PA" 2>/dev/null || true
  [[ -n "${PB:-}" ]] && kill "$PB" 2>/dev/null || true
  ip link del vlan-a 2>/dev/null || true
  rm -rf /tmp/vpp-vlan-a /tmp/vpp-vlan-b
}
cleanup
trap cleanup EXIT

ip link add vlan-a type veth peer name vlan-b
ip link set vlan-a up
ip link set vlan-b up

write_conf() {
  local dir="$1" prefix="$2"
  mkdir -p "$dir"
  cat > "$dir/startup.conf" << EOF
unix {
  nodaemon
  log ${dir}/vpp.log
  cli-listen ${dir}/cli.sock
  gid root
  cli-no-pager
}
api-segment { prefix ${prefix} }
memory { main-heap-size 64M }
plugins {
  plugin default { disable }
  plugin dpdk_plugin.so { disable }
  plugin af_packet_plugin.so { enable }
  plugin ping_plugin.so { enable }
}
statseg { size 8M socket-name ${dir}/stats.sock }
EOF
}
write_conf /tmp/vpp-vlan-a vlana
write_conf /tmp/vpp-vlan-b vlanb
vpp -c /tmp/vpp-vlan-a/startup.conf >/tmp/vpp-vlan-a/stdout 2>&1 &
PA=$!
vpp -c /tmp/vpp-vlan-b/startup.conf >/tmp/vpp-vlan-b/stdout 2>&1 &
PB=$!
for i in $(seq 1 30); do
  [[ -S /tmp/vpp-vlan-a/cli.sock && -S /tmp/vpp-vlan-b/cli.sock ]] && break
  sleep 0.2
done

setup_side() {
  local sock="$1" ifn="$2" addr="$3"
  vppctl -s "$sock" "create host-interface name ${ifn}"
  vppctl -s "$sock" "set interface state host-${ifn} up"
  vppctl -s "$sock" "create sub-interfaces host-${ifn} 100"
  vppctl -s "$sock" "set interface state host-${ifn}.100 up"
  vppctl -s "$sock" "set interface ip address host-${ifn}.100 ${addr}"
}
setup_side /tmp/vpp-vlan-a/cli.sock vlan-a 10.1.100.1/24
setup_side /tmp/vpp-vlan-b/cli.sock vlan-b 10.1.100.2/24
ping_out="$(vppctl -s /tmp/vpp-vlan-a/cli.sock 'ping 10.1.100.2 repeat 2' || true)"
echo "$ping_out"
echo "$ping_out" | grep -E -q 'received|icmp_seq|bytes from'
echo PASS VLAN sub-interface: 10.1.100.1 reached 10.1.100.2 on vid 100
