#!/bin/bash
# 跨机 L3VPN over SRv6 依赖内核 SRv6/VRF，默认按 legacy 数据面运行（见 docs/开发说明-FRR与VPP合一.md 当前边界）
# 同一台低内存机器上的两个安全版实例。堆 64M、core 插件、FRR 最小集。
# core 没有 nat/ipsec 插件时，NAT/IPsec 记在引擎里并继续启动；零信任和安全策略仍可用。
# 管理口 A=8787，B=18081。不要占用 8081。内存够且要 VPP NAT/IPsec 时，单实例改 NE_VPP_PLUGINS=full、堆 512M。256M full 会在 l2fib 初始化时 OOM。
set -euo pipefail
if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E "$0" "$@"
fi
if ! docker image inspect whitebox-cpe:latest >/dev/null 2>&1; then
  echo "没有镜像 whitebox-cpe:latest" >&2
  exit 1
fi

up_one() {
  local name="$1" web="$2" bgp="$3" ztna="$4"
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker run -d --name "$name" --restart unless-stopped \
    --cap-add NET_ADMIN --cap-add NET_RAW --cap-add SYS_ADMIN --cap-add IPC_LOCK \
    --device /dev/net/tun \
    -v /var/lib/whitebox:/var/lib/whitebox \
    -e NE_PROFILE=security -e NE_NAME="$name" -e NE_IN_CONTAINER=1 -e NE_DATAPATH="${NE_DATAPATH:-legacy}" \
    -e NE_VPP_HEAP=64M -e NE_VPP_PLUGINS=core -e NE_FRR_MINIMAL=1 -e NE_PORT_COUNT=2 \
    -p "${web}:8080/tcp" -p "${bgp}:179/tcp" -p "${ztna}:18443/tcp" \
    whitebox-cpe:latest
}

echo "启动 cpe-sec-a / cpe-sec-b（安全版，各 64M）"
up_one cpe-sec-a 8787 179 18443
up_one cpe-sec-b 18081 1179 28443
ok=0
for i in $(seq 1 40); do
  if docker exec cpe-sec-a python3 -m ge_ne.cli -c "display version" 2>/dev/null | grep -q "安全版" \
    && docker exec cpe-sec-b python3 -m ge_ne.cli -c "display version" 2>/dev/null | grep -q "安全版"; then
    ok=1
    break
  fi
  sleep 2
done
docker exec cpe-sec-a python3 -m ge_ne.cli -c "display nat" || true
docker exec cpe-sec-b python3 -m ge_ne.cli -c "display ipsec" || true
if [[ "$ok" != 1 ]]; then
  echo FAIL security dual
  docker logs cpe-sec-a 2>&1 | tail -40 || true
  exit 1
fi
echo PASS security dual: both profiles are security, web 8787 and 18081
