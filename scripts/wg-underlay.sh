#!/bin/bash
# IPv6 underlay，给 SRv6 / BGP L3VPN 用。
# 方向：Bot 主动连跳板。跳板没有到 Bot 内网的路由。两边没有全局 IPv6。
# 跳板安全组已放行 UDP 8887、TCP 8787。UDP 51820 不通，不要用。
# WireGuard：跳板监听 UDP 8887，Bot 主动连 59.110.34.246:8887，隧道内是 IPv6 underlay。
# TCP 8787 留给跳板管理口（HTTPS），不要拿去封装 WireGuard，也不要占用 8081。
#
# 跳板: sudo ./scripts/wg-underlay.sh jump
# Bot:  sudo ./scripts/wg-underlay.sh bot
set -euo pipefail
ROLE="${1:-}"
if [[ "$ROLE" != "jump" && "$ROLE" != "bot" ]]; then
  echo "用法: $0 jump|bot" >&2
  exit 2
fi
WG_PORT="${WG_PORT:-8887}"
WG_TRANSPORT="${WG_TRANSPORT:-udp}"
WG_TCP_PORT="${WG_TCP_PORT:-8787}"
JUMP_ENDPOINT="${JUMP_ENDPOINT:-59.110.34.246}"
WG_DIR="${WG_DIR:-/etc/wireguard}"
install_wg() {
  if command -v wg >/dev/null && command -v wg-quick >/dev/null; then
    return
  fi
  if command -v apt-get >/dev/null; then
    apt-get update && apt-get install -y wireguard-tools
  elif command -v dnf >/dev/null; then
    dnf install -y wireguard-tools
  else
    echo "需要 wireguard-tools" >&2
    exit 1
  fi
}
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E "$0" "$@"
fi
install_wg
mkdir -p "$WG_DIR"
chmod 700 "$WG_DIR"
if [[ ! -f "$WG_DIR/privatekey" ]]; then
  wg genkey | tee "$WG_DIR/privatekey" | wg pubkey > "$WG_DIR/publickey"
  chmod 600 "$WG_DIR/privatekey"
fi
PRIV="$(cat "$WG_DIR/privatekey")"
PUB="$(cat "$WG_DIR/publickey")"
echo "本端 WireGuard 公钥: ${PUB}"
echo "把这行公钥填到对端 $WG_DIR/peer.pub 后再 up。"
if [[ "$ROLE" == "jump" ]]; then
  ADDR="fd00:c::1/64, fe80::1/64"
  PEER_IP="fd00:c::2/128"
  LL="fe80::1/64"
else
  ADDR="fd00:c::2/64, fe80::2/64"
  PEER_IP="fd00:c::1/128"
  LL="fe80::2/64"
  if [[ -z "$JUMP_ENDPOINT" ]]; then
    echo "Bot 必须设置 JUMP_ENDPOINT=跳板公网 IP" >&2
    exit 2
  fi
fi
if [[ ! -f "$WG_DIR/peer.pub" ]]; then
  echo "还没有 $WG_DIR/peer.pub。先交换公钥，再运行本脚本。" >&2
  exit 0
fi
PEER="$(cat "$WG_DIR/peer.pub")"
{
  echo "[Interface]"
  echo "Address = ${ADDR}"
  echo "PrivateKey = ${PRIV}"
  if [[ "$ROLE" == "jump" ]]; then
    echo "ListenPort = ${WG_PORT}"
  fi
  echo
  echo "[Peer]"
  echo "PublicKey = ${PEER}"
  echo "AllowedIPs = ${PEER_IP},2001:db8:a::/64,2001:db8:b::/64"
  if [[ "$ROLE" == "bot" && "$WG_TRANSPORT" == "udp" ]]; then
    echo "Endpoint = ${JUMP_ENDPOINT}:${WG_PORT}"
    echo "PersistentKeepalive = 25"
  fi
  if [[ "$ROLE" == "bot" && "$WG_TRANSPORT" == "tcp" ]]; then
    echo "Endpoint = 127.0.0.1:${WG_PORT}"
    echo "PersistentKeepalive = 25"
  fi
} > "$WG_DIR/wg0.conf"
chmod 600 "$WG_DIR/wg0.conf"
wg-quick down wg0 >/dev/null 2>&1 || true
wg-quick up wg0
# FRR 给 BGP 下一跳选源地址时要求接口有 IPv6 link-local。没有 fe80:: 会 nexthop_set failed。
ip -6 addr replace "$LL" dev wg0
sysctl -w net.ipv6.conf.all.disable_ipv6=0 >/dev/null || true
sysctl -w net.ipv6.conf.default.disable_ipv6=0 >/dev/null || true
sysctl -w net.ipv6.conf.wg0.disable_ipv6=0 >/dev/null || true
if [[ "$WG_TRANSPORT" == "tcp" ]]; then
  if ! command -v socat >/dev/null; then
    apt-get install -y socat || dnf install -y socat
  fi
  pkill -f "socat .*${WG_TCP_PORT}" >/dev/null 2>&1 || true
  if [[ "$ROLE" == "jump" ]]; then
    # Bot 发起 TCP。跳板安全组放行 WG_TCP_PORT/tcp，不要依赖 UDP 51820。
    nohup socat TCP-LISTEN:"${WG_TCP_PORT}",reuseaddr,fork UDP:127.0.0.1:"${WG_PORT}" \
      >/var/log/wg-tcp.log 2>&1 &
    echo "跳板 TCP 封装监听 ${WG_TCP_PORT} -> WireGuard UDP ${WG_PORT}"
  else
    nohup socat UDP-LISTEN:"${WG_PORT}",bind=127.0.0.1,reuseaddr,fork TCP:"${JUMP_ENDPOINT}":"${WG_TCP_PORT}" \
      >/var/log/wg-tcp.log 2>&1 &
    echo "Bot 经 TCP ${JUMP_ENDPOINT}:${WG_TCP_PORT} 连接跳板"
  fi
fi
ip -6 route replace 2001:db8:a::/64 via fd00:c::1 dev wg0 2>/dev/null || true
ip -6 route replace 2001:db8:b::/64 via fd00:c::2 dev wg0 2>/dev/null || true
if [[ "$ROLE" == "jump" ]]; then
  ip -6 route replace 2001:db8:b::/64 via fd00:c::2 dev wg0
else
  ip -6 route replace 2001:db8:a::/64 via fd00:c::1 dev wg0
fi
echo "underlay: $(ip -6 addr show dev wg0 | sed -n 's/.*inet6/inet6/p')"
echo "跳板安全组：放行 ${WG_TRANSPORT} 端口（udp ${WG_PORT} 或 tcp ${WG_TCP_PORT}），方向 Bot -> 跳板。不要开放 8081。"
