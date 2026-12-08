#!/bin/bash
# 在一台机器上用两个 netns 验证三层：VRF 前缀经 BGP ipv4 vpn 学到对端。
# 这是 L3VPN over SRv6 的控制面验收，不是二层 MAC EVPN。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E PYTHONPATH="$PYTHONPATH" "$0" "$@"
fi

cleanup() {
  ip netns del l3a 2>/dev/null || true
  ip netns del l3b 2>/dev/null || true
  for n in l3probe cpe-a cpe-b; do
    pkill -f "/usr/lib/frr/.* -N ${n}" >/dev/null 2>&1 || true
  done
}
cleanup
trap '[[ "${KEEP:-}" == 1 ]] || cleanup' EXIT

prep() {
  local ns="$1" inst="$2"
  mkdir -p "/etc/frr/${inst}" /var/log/frr /var/run/frr
  cp /etc/frr/daemons "/etc/frr/${inst}/daemons"
  sed -i 's/bgpd=no/bgpd=yes/' "/etc/frr/${inst}/daemons"
  printf 'service integrated-vtysh-config\n' > "/etc/frr/${inst}/vtysh.conf"
  printf 'frr defaults traditional\nhostname %s\n' "$inst" > "/etc/frr/${inst}/frr.conf"
  chown -R frr:frrvty "/etc/frr/${inst}"
  ip netns exec "$ns" sysctl -w net.ipv6.conf.all.forwarding=1 >/dev/null
  ip netns exec "$ns" /usr/lib/frr/zebra -N "$inst" -d --log "file:/tmp/${inst}-zebra.log" --log-level info
  ip netns exec "$ns" /usr/lib/frr/bgpd -N "$inst" -d --log "file:/tmp/${inst}-bgp.log" --log-level info
}

ip netns add l3a
ip netns add l3b
ip link add l3a type veth peer name l3b
ip link set l3a netns l3a
ip link set l3b netns l3b
ip netns exec l3a ip link set lo up
ip netns exec l3b ip link set lo up
ip netns exec l3a ip link set l3a up
ip netns exec l3b ip link set l3b up
ip netns exec l3a ip addr add 2001:db8:ffff::1/64 dev l3a
ip netns exec l3b ip addr add 2001:db8:ffff::2/64 dev l3b
ip netns exec l3a ip addr add fe80::1/64 dev l3a
ip netns exec l3b ip addr add fe80::2/64 dev l3b
ip netns exec l3a ip route replace 10.10.1.0/24 dev lo
ip netns exec l3b ip route replace 10.20.1.0/24 dev lo
ip netns exec l3a ip link add vpn1 type vrf table 10 >/dev/null 2>&1 || true
ip netns exec l3b ip link add vpn1 type vrf table 20 >/dev/null 2>&1 || true
ip netns exec l3a ip link set vpn1 up >/dev/null 2>&1 || true
ip netns exec l3b ip link set vpn1 up >/dev/null 2>&1 || true
ip netns exec l3a ip -6 route add 2001:db8:b::/64 via 2001:db8:ffff::2
ip netns exec l3b ip -6 route add 2001:db8:a::/64 via 2001:db8:ffff::1
prep l3a cpe-a
prep l3b cpe-b
for i in 1 2 3 4 5 6 7 8 9 10; do
  vtysh -N cpe-a -c 'show version' 2>/dev/null | grep -q FRRouting && break
  sleep 0.3
done

python3 -m ge_ne.l3vpn apply --instance cpe-a \
  --local-asn 65001 --peer-asn 65002 --router-id 10.0.0.1 \
  --local-v6 2001:db8:ffff::1 --peer-v6 2001:db8:ffff::2 \
  --locator-prefix 2001:db8:a::/64 --rd 65001:1 --rt 65001:1 \
  --local-prefix 10.10.1.0/24
python3 -m ge_ne.l3vpn apply --instance cpe-b \
  --local-asn 65002 --peer-asn 65001 --router-id 10.0.0.2 \
  --local-v6 2001:db8:ffff::2 --peer-v6 2001:db8:ffff::1 \
  --locator-prefix 2001:db8:b::/64 --rd 65002:1 --rt 65001:1 \
  --local-prefix 10.20.1.0/24

ok=0
for i in $(seq 1 25); do
  if python3 -m ge_ne.l3vpn check --instance cpe-a \
      --local-v6 2001:db8:ffff::1 --peer-v6 2001:db8:ffff::2 \
      --locator-prefix 2001:db8:a::/64 --local-prefix 10.10.1.0/24 \
      --remote-prefix 10.20.1.0/24 >/tmp/l3-a.txt \
    && python3 -m ge_ne.l3vpn check --instance cpe-b \
      --local-v6 2001:db8:ffff::2 --peer-v6 2001:db8:ffff::1 \
      --locator-prefix 2001:db8:b::/64 --local-prefix 10.20.1.0/24 \
      --remote-prefix 10.10.1.0/24 >/tmp/l3-b.txt; then
    ok=1
    break
  fi
  sleep 1
done
echo '===== cpe-a ====='
cat /tmp/l3-a.txt
echo '===== cpe-b ====='
cat /tmp/l3-b.txt
if [[ "$ok" != 1 ]]; then
  echo FAIL L3VPN prefix not learned
  vtysh -N cpe-a -c 'show bgp summary' || true
  exit 1
fi
echo PASS L3VPN ipv4 vpn prefixes learned both ways
exit 0
