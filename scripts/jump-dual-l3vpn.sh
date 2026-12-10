#!/bin/bash
# 跨机 L3VPN over SRv6 依赖内核 SRv6/VRF，默认按 legacy 数据面运行（见 docs/开发说明-FRR与VPP合一.md 当前边界）
# 在一台 Docker 主机（含约 1.6G 的阿里云跳板）上起两个路由版实例，做三层 EVPN/L3VPN over SRv6。
# 每实例 VPP 堆 64M。管理口 A=8787，B=18081，不使用 8081。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E "$0" "$@"
fi
if ! command -v docker >/dev/null; then
  echo "需要 Docker" >&2
  exit 1
fi

up_one() {
  local name="$1" web="$2" bgp="$3"
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker run -d --name "$name" \
    --cap-add NET_ADMIN --cap-add NET_RAW --cap-add SYS_ADMIN --cap-add IPC_LOCK \
    --device /dev/net/tun \
    -e NE_PROFILE=routing -e NE_NAME="$name" -e NE_IN_CONTAINER=1 -e NE_DATAPATH="${NE_DATAPATH:-legacy}" \
    -e NE_VPP_HEAP=64M -e NE_VPP_PLUGINS=core -e NE_FRR_MINIMAL=1 -e NE_PORT_COUNT=2 \
    -p "${web}:8080/tcp" -p "${bgp}:179/tcp" \
    whitebox-cpe:latest
}

echo "启动 cpe-a / cpe-b（各 64M 堆，routing）"
up_one cpe-a 8787 179
up_one cpe-b 18081 1179

for i in $(seq 1 40); do
  if docker exec cpe-a vtysh -N cpe-a -c "show version" 2>/dev/null | grep -q FRRouting \
    && docker exec cpe-b vtysh -N cpe-b -c "show version" 2>/dev/null | grep -q FRRouting; then
    break
  fi
  sleep 2
done

pida="$(docker inspect -f '{{.State.Pid}}' cpe-a)"
pidb="$(docker inspect -f '{{.State.Pid}}' cpe-b)"
mkdir -p /var/run/netns
ln -sfn "/proc/${pida}/ns/net" /var/run/netns/cpe-a
ln -sfn "/proc/${pidb}/ns/net" /var/run/netns/cpe-b
ip link del l3a 2>/dev/null || true
ip link add l3a type veth peer name l3b
ip link set l3a netns cpe-a
ip link set l3b netns cpe-b
ip netns exec cpe-a ip link set l3a up
ip netns exec cpe-b ip link set l3b up
ip netns exec cpe-a ip addr add 2001:db8:ffff::1/64 dev l3a
ip netns exec cpe-b ip addr add 2001:db8:ffff::2/64 dev l3b
ip netns exec cpe-a ip addr add fe80::1/64 dev l3a || true
ip netns exec cpe-b ip addr add fe80::2/64 dev l3b || true
ip netns exec cpe-a ip route replace 10.10.1.0/24 dev lo
ip netns exec cpe-b ip route replace 10.20.1.0/24 dev lo
ip netns exec cpe-a ip -6 route replace 2001:db8:b::/64 via 2001:db8:ffff::2
ip netns exec cpe-b ip -6 route replace 2001:db8:a::/64 via 2001:db8:ffff::1
ip netns exec cpe-a sysctl -w net.ipv6.conf.all.forwarding=1 >/dev/null
ip netns exec cpe-b sysctl -w net.ipv6.conf.all.forwarding=1 >/dev/null

docker exec cpe-a python3 -m ge_ne.l3vpn apply --instance cpe-a \
  --local-asn 65001 --peer-asn 65002 --router-id 10.0.0.1 \
  --local-v6 2001:db8:ffff::1 --peer-v6 2001:db8:ffff::2 \
  --locator-prefix 2001:db8:a::/64 --rd 65001:1 --rt 65001:1 \
  --local-prefix 10.10.1.0/24
docker exec cpe-b python3 -m ge_ne.l3vpn apply --instance cpe-b \
  --local-asn 65002 --peer-asn 65001 --router-id 10.0.0.2 \
  --local-v6 2001:db8:ffff::2 --peer-v6 2001:db8:ffff::1 \
  --locator-prefix 2001:db8:b::/64 --rd 65002:1 --rt 65001:1 \
  --local-prefix 10.20.1.0/24

ok=0
for i in $(seq 1 25); do
  if docker exec cpe-a python3 -m ge_ne.l3vpn check --instance cpe-a \
      --local-v6 2001:db8:ffff::1 --peer-v6 2001:db8:ffff::2 \
      --locator-prefix 2001:db8:a::/64 --local-prefix 10.10.1.0/24 \
      --remote-prefix 10.20.1.0/24 >/tmp/dual-a.txt \
    && docker exec cpe-b python3 -m ge_ne.l3vpn check --instance cpe-b \
      --local-v6 2001:db8:ffff::2 --peer-v6 2001:db8:ffff::1 \
      --locator-prefix 2001:db8:b::/64 --local-prefix 10.20.1.0/24 \
      --remote-prefix 10.10.1.0/24 >/tmp/dual-b.txt; then
    ok=1
    break
  fi
  sleep 1
done
echo '===== cpe-a ipv4 vpn ====='
cat /tmp/dual-a.txt || true
echo '===== cpe-b ipv4 vpn ====='
cat /tmp/dual-b.txt || true
echo '===== localsid ====='
docker exec cpe-a vppctl -s /run/vpp/cpe-a.sock show sr localsids | head -20 || true
docker exec cpe-b vppctl -s /run/vpp/cpe-b.sock show sr localsids | head -20 || true
if [[ "$ok" != 1 ]]; then
  echo FAIL dual L3VPN
  docker exec cpe-a vtysh -N cpe-a -c 'show bgp summary' || true
  exit 1
fi
echo PASS dual L3VPN over SRv6: both nodes learned the peer IPv4 VPN prefix with sid
