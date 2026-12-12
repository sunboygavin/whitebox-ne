#!/usr/bin/env bash
# 实验室用：给本机网元预装安全能力 License（安全业务联调脚本在启动网元前调用）。
# 用法: sudo ./scripts/lab-license.sh <网元名>...
# 生成/复用本机实验室密钥（/etc/whitebox-ne/license-lab/，公钥装到信任目录），按本机 ESN 签发，
# 直接装成 <网元目录>/license/active.lic —— 等同于在网元上 license active 后重启。正式设备用签发方的 License。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[[ $EUID -eq 0 ]] || exec sudo -E "$0" "$@"
for n in "$@"; do
  d="/var/lib/whitebox/$n"
  mkdir -p "$d/license"
  python3 "$ROOT/tools/license_tool.py" lab "$n" >/dev/null
  mv -f "$d/lab-security.lic" "$d/license/active.lic"
  PYTHONPATH="$ROOT/src" python3 -c "
import sys; from ge_ne import license as l
st = l.evaluate('$d'); print('$n', st.status, getattr(st, 'reason', '') or '')
sys.exit(0 if st.status in ('valid', 'grace') else 1)"
done
