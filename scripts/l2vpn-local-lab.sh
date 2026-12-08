#!/bin/bash
# 两个 netns 验证二层 EVPN Type-2。不依赖内核 vlan/bridge/vxlan。
# 通过标准：l2vpn evpn 邻居起来，并且 show bgp l2vpn evpn vni 里有 L2 VNI。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E PYTHONPATH="$PYTHONPATH" "$0" "$@"
fi

cleanup() {
  ip netns del l2a 2>/dev/null || true
  ip netns del l2b 2>/dev/null || true
  ip link del l2a 2>/dev/null || true
  for n in l2a l2b; do
    pkill -f "/usr/lib/frr/.* -N ${n}" >/dev/null 2>&1 || true
  done
}
cleanup
trap '[[ "${KEEP:-}" == 1 ]] || cleanup' EXIT

prep() {
  local ns="$1" inst="$2"
  mkdir -p "/etc/frr/${inst}" /var/log/frr /var/run/frr
  cp /etc/frr/daemons "/etc/frr/${inst}/daemons"
  sed -i 's/zebra=no/zebra=yes/; s/bgpd=no/bgpd=yes/' "/etc/frr/${inst}/daemons"
  printf 'service integrated-vtysh-config\n' > "/etc/frr/${inst}/vtysh.conf"
  printf 'frr defaults traditional\nhostname %s\n' "$inst" > "/etc/frr/${inst}/frr.conf"
  chown -R frr:frrvty "/etc/frr/${inst}"
  ip netns exec "$ns" sysctl -w net.ipv6.conf.all.forwarding=1 >/dev/null
  ip netns exec "$ns" /usr/lib/frr/zebra -N "$inst" -d --log "file:/tmp/${inst}-zebra.log" --log-level info
  ip netns exec "$ns" /usr/lib/frr/bgpd -N "$inst" -d --log "file:/tmp/${inst}-bgp.log" --log-level info
}

ip netns add l2a
ip netns add l2b
ip link add l2a type veth peer name l2b
ip link set l2a netns l2a
ip link set l2b netns l2b
ip netns exec l2a ip link set lo up
ip netns exec l2b ip link set lo up
ip netns exec l2a ip link set l2a up
ip netns exec l2b ip link set l2b up
ip netns exec l2a ip addr add 2001:db8:ffff::1/64 dev l2a
ip netns exec l2b ip addr add 2001:db8:ffff::2/64 dev l2b
ip netns exec l2a ip addr add fe80::1/64 dev l2a
ip netns exec l2b ip addr add fe80::2/64 dev l2b
prep l2a l2a
prep l2b l2b
for i in 1 2 3 4 5 6 7 8 9 10; do
  vtysh -N l2a -c 'show version' 2>/dev/null | grep -q FRRouting && break
  sleep 0.3
done

python3 -m ge_ne.l2vpn apply --instance l2a \
  --local-asn 65001 --peer-asn 65002 --router-id 10.0.0.1 \
  --local-v6 2001:db8:ffff::1 --peer-v6 2001:db8:ffff::2 \
  --vni 100 --rd 65001:100 --rt 65001:100 --mac 02:00:00:00:00:0a
python3 -m ge_ne.l2vpn apply --instance l2b \
  --local-asn 65002 --peer-asn 65001 --router-id 10.0.0.2 \
  --local-v6 2001:db8:ffff::2 --peer-v6 2001:db8:ffff::1 \
  --vni 100 --rd 65002:100 --rt 65001:100 --mac 02:00:00:00:00:0b

ok=0
for i in $(seq 1 20); do
  if python3 -m ge_ne.l2vpn check --instance l2a --local-v6 2001:db8:ffff::1 --peer-v6 2001:db8:ffff::2 \
      --mac 02:00:00:00:00:0b --vni 100 >/tmp/l2-a.txt \
    && python3 -m ge_ne.l2vpn check --instance l2b --local-v6 2001:db8:ffff::2 --peer-v6 2001:db8:ffff::1 \
      --mac 02:00:00:00:00:0a --vni 100 >/tmp/l2-b.txt; then
    ok=1
    break
  fi
  sleep 1
done
echo '===== l2a macip ====='
cat /tmp/l2-a.txt || true
echo '===== l2b macip ====='
cat /tmp/l2-b.txt || true
if [[ "$ok" != 1 ]]; then
  echo FAIL L2 EVPN
  vtysh -N l2a -c 'show bgp l2vpn evpn summary' || true
  exit 1
fi
echo PASS L2VPN EVPN: both peers are up and VNI is L2
