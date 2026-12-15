#!/usr/bin/env python3
"""打包时生成组件清单 COMPONENTS.json（安装后在 /opt/whitebox-ne/COMPONENTS.json）。

  python3 tools/gen_manifest.py --root <FRR/cpbridge 产物目录 out> --debs <debs 目录> --version "1.0.0 (abc123)" \
      --arch amd64 -o COMPONENTS.json

内容：
  versions  各组件期望版本（wbctl versions / doctor 拿它与本机实际版本比，不配套就报）
  packages  离线包里每个 deb 的包名与版本（install.sh 锁定、回滚时用）
  files     FRR、zebra_vpp、shim、cpbridge 插件等本包装到 /usr 的每个文件的 sha256（wbctl verify 用）
  patches   FRR 打过的补丁
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path


def deb_info(path: Path) -> tuple[str, str]:
    out = subprocess.run(["dpkg-deb", "-f", str(path), "Package", "Version"], capture_output=True, text=True).stdout
    kv = dict(line.split(": ", 1) for line in out.splitlines() if ": " in line)
    return kv.get("Package", path.name), kv.get("Version", "")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="产物目录（解到 / 的那一层）")
    ap.add_argument("--debs", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--arch", required=True)
    ap.add_argument("-o", "--output", required=True)
    a = ap.parse_args()
    root = Path(a.root)
    files = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            files["/" + str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    pkgs = {}
    for d in sorted(Path(a.debs).glob("*.deb")):
        n, v = deb_info(d)
        pkgs[n] = v
    vpp = re.match(r"(\d+\.\d+)", pkgs.get("vpp", "")).group(1) if re.match(r"\d+\.\d+", pkgs.get("vpp", "")) else ""
    frr = ""
    z = root / "usr/lib/frr/zebra"
    if z.exists():
        out = subprocess.run(["strings", str(z)], capture_output=True, text=True).stdout
        m = re.search(r"\b(8\.\d+\.\d+)\b", out)
        frr = m.group(1) if m else ""
    py = re.match(r"(\d+\.\d+)", pkgs.get("python3", "") or pkgs.get("python3-minimal", "") or "")
    snmp = re.match(r"(?:\d+:)?(\d+\.\d+)", pkgs.get("snmpd", ""))
    here = Path(__file__).resolve().parents[1]
    patches = sorted(x.name for x in (here / "src/cpbridge/frr_patches").glob("*.patch"))
    man = {
        "product": "whitebox-ne", "version": a.version, "arch": a.arch,
        "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "versions": {"vpp": vpp, "frr": frr or "8.4.4", "net-snmp": snmp.group(1) if snmp else "",
                     "python": py.group(1) if py else "3.12", "kernel": "5.4"},
        "components": [
            {"name": "VPP", "role": "转发面（FWD）", "upstream": "fd.io", "license": "Apache-2.0", "version": pkgs.get("vpp", "")},
            {"name": "FRRouting", "role": "路由协议（RM、BGP、OSPF、IS-IS、BFD、静态、RIP）", "upstream": "frrouting.org",
             "license": "GPL-2.0-or-later", "version": frr, "patches": patches},
            {"name": "cpbridge", "role": "FRR 与 VPP 合一通道（VPP 插件 + zebra 模块 + 协议进程 shim）",
             "upstream": "本项目", "license": "见仓库", "version": a.version},
            {"name": "Net-SNMP", "role": "SNMP 代理", "upstream": "net-snmp.org", "license": "BSD", "version": pkgs.get("snmpd", "")},
            {"name": "gRPC (python3-grpcio)", "role": "Telemetry dial-out 上报", "upstream": "grpc.io",
             "license": "Apache-2.0", "version": pkgs.get("python3-grpcio", "")},
            {"name": "Paramiko", "role": "SSH / NETCONF 传输", "upstream": "paramiko.org", "license": "LGPL-2.1",
             "version": pkgs.get("python3-paramiko", "")},
            {"name": "whitebox-ne 管理面", "role": "华为命令行、NETCONF、Web、SNMP 对账、守护", "upstream": "本项目",
             "license": "见仓库", "version": a.version},
        ],
        "packages": pkgs,
        "hold": [p for p in pkgs if p.startswith(("vpp", "libvppinfra"))],
        "patches": patches,
        "files": files,
    }
    Path(a.output).write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"manifest: {len(files)} files, {len(pkgs)} debs, vpp {vpp}, frr {frr}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
