#!/usr/bin/env python3
"""单核转发能力测量：用 VPP 自带的报文生成器（packet-generator）在数据面内部灌包，
测每个功能路径单核每秒能处理多少报文（Mpps），排除网卡/虚拟化 I/O 的影响。

与网元生产配置一致：同一 VPP 版本、同一插件集合（core + ikev2/acl/nat/...）、同样的加密引擎。
每个用例单独起一个 VPP（单线程：主线程兼转发），灌 N 个包计时，取 3 次中位数。

用法：sudo python3 tests/perf_pg.py [--packets 2000000] [--json out.json]
注意：结果是"这颗 CPU 的单核数据面上限"。实际吞吐还取决于网卡驱动（dpdk > af_xdp > af_packet）
和转发核数量（多 worker 近似线性扩展）。
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

SOCK = "/run/vpp/perfpg.sock"


def vpp(*cmd: str) -> str:
    r = subprocess.run(["vppctl", "-s", SOCK, *cmd], capture_output=True, text=True, timeout=60)
    return (r.stdout + r.stderr).replace("\r", "")


def start_vpp(workdir: Path) -> subprocess.Popen:
    os.environ.setdefault("NE_VPP_PLUGINS", "core")
    os.environ.setdefault("NE_VPP_HEAP", "512M")
    from ge_ne.startup import _write_vpp_startup

    conf = _write_vpp_startup(workdir, SOCK, "perfpg", "perfpg", "legacy")
    proc = subprocess.Popen(["vpp", "-c", str(conf)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if "vpp" in vpp("show", "version").lower():
            return proc
        time.sleep(0.2)
    proc.kill()
    raise SystemExit("VPP 起不来")


BASE = [
    "create packet-generator interface pg0",
    "create packet-generator interface pg1",
    "set interface ip address pg0 192.168.0.1/24",
    "set interface ip address pg1 192.168.1.1/24",
    "set interface ip address pg1 2001:db8:1::1/64",
    "set interface state pg0 up",
    "set interface state pg1 up",
    "set ip neighbor pg1 192.168.1.2 02:00:00:00:01:02 static",
    "set ip neighbor pg1 2001:db8:1::2 02:00:00:00:01:02 static",
]


def stream(size: int, packets: int, flows: int = 1024, v6: bool = False) -> str:
    if v6:
        pay = max(0, size - 14 - 40 - 8)
        return (f"packet-generator new {{ name s0 limit {packets} size {size}-{size} worker 0 node ip6-input "
                f"interface pg0 data {{ UDP: 2001:db8:a::1 -> 2001:db8:30::1 UDP: 1000 + {flows - 1} -> 2000 "
                f"incrementing {pay} }} }}")
    pay = max(0, size - 14 - 20 - 8)
    return (f"packet-generator new {{ name s0 limit {packets} size {size}-{size} worker 0 node ip4-input "
            f"interface pg0 data {{ UDP: 10.0.0.1 -> 48.0.0.1 UDP: 1000 + {flows - 1} -> 2000 "
            f"incrementing {pay} }} }}")


CASES = {
    "ipv4-forward": {
        "desc": "IPv4 路由转发（查 FIB + 改写二层）",
        "cfg": ["ip route add 48.0.0.0/8 via 192.168.1.2 pg1"],
    },
    "ipv6-forward": {
        "desc": "IPv6 路由转发（查 IPv6 FIB、跳数减一、改写二层）",
        "v6": True,
        "cfg": ["set interface ip address pg0 2001:db8:a::fe/64",
                "ip route add 2001:db8:30::/48 via 2001:db8:1::2 pg1"],
    },
    "ipv6-forward-1k-routes": {
        "desc": "IPv6 路由转发（FIB 里 1000 条 /64 路由，流量打到最后一条）",
        "v6": True,
        "cfg": ["set interface ip address pg0 2001:db8:a::fe/64"]
        + [f"ip route add 2001:db8:{0x1000 + i:x}::/64 via 2001:db8:1::2 pg1" for i in range(999)]
        + ["ip route add 2001:db8:30::/48 via 2001:db8:1::2 pg1"],
    },
    "srv6-encap": {
        "desc": "SRv6 BE 封装（L3VPN 入口 PE：IPv4 → H.Encaps.Red，外层 IPv6）",
        "cfg": ["set sr encaps source addr 2001:db8:ff::1",
                "ip route add 2001:db8:b::/48 via 2001:db8:1::2 pg1",
                "sr policy add bsid 2001:db8:ffff::99 next 2001:db8:b:0:100:: encap",
                "sr steer l3 48.0.0.0/8 via bsid 2001:db8:ffff::99"],
    },
    "srv6-te-2sid": {
        "desc": "SRv6 TE 封装（两段 SID 列表：P 节点 End + 对端 End.DT4，带 SRH）",
        "cfg": ["set sr encaps source addr 2001:db8:ff::1",
                "ip route add 2001:db8::/32 via 2001:db8:1::2 pg1",
                "sr policy add bsid 2001:db8:ffff::99 next 2001:db8:c::1 next 2001:db8:b:0:100:: encap",
                "sr steer l3 48.0.0.0/8 via bsid 2001:db8:ffff::99"],
    },
    "acl-stateful": {
        "desc": "有状态防火墙（acl-plugin permit+reflect，入方向，命中已建会话）",
        "cfg": ["ip route add 48.0.0.0/8 via 192.168.1.2 pg1",
                "set acl-plugin acl permit+reflect src 10.0.0.0/8 dst 48.0.0.0/8 , deny",
                "set acl-plugin interface pg0 input acl 0"],
    },
    "nat44-ed": {
        "desc": "NAT44-ED 源地址转换（Easy-IP，1024 条会话已建立后）",
        "cfg": ["ip route add 48.0.0.0/8 via 192.168.1.2 pg1",
                "nat44 plugin enable sessions 200000",
                "set interface nat44 out pg1 output-feature",
                "nat44 add interface address pg1"],
    },
    "ipsec-aes-gcm-128": {
        "desc": "IPsec ESP 加密（AES-GCM-128，隧道接口，ipsecmb 引擎）",
        "cfg": ["create ipip tunnel src 192.168.1.1 dst 192.168.1.2",
                "ipsec sa add 10 spi 1001 esp crypto-alg aes-gcm-128 crypto-key 4a506a794f574265564551694d653768",
                "ipsec sa add 20 spi 1002 esp crypto-alg aes-gcm-128 crypto-key 4a506a794f574265564551694d653768",
                "ipsec tunnel protect ipip0 sa-in 20 sa-out 10",
                "set interface unnumbered ipip0 use pg1",
                "set interface state ipip0 up",
                "ip route add 48.0.0.0/8 via ipip0"],
    },
    "ipsec-aes-cbc-sha256": {
        "desc": "IPsec ESP 加密（AES-256-CBC + HMAC-SHA2-256，即本网元缺省 IPsec 提议）",
        "cfg": ["create ipip tunnel src 192.168.1.1 dst 192.168.1.2",
                "ipsec sa add 10 spi 1001 esp crypto-alg aes-cbc-256 crypto-key "
                "4a506a794f574265564551694d6537684a506a794f574265564551694d653768 "
                "integ-alg sha-256-128 integ-key 4a506a794f574265564551694d6537684a506a794f574265564551694d653768",
                "ipsec sa add 20 spi 1002 esp crypto-alg aes-cbc-256 crypto-key "
                "4a506a794f574265564551694d6537684a506a794f574265564551694d653768 "
                "integ-alg sha-256-128 integ-key 4a506a794f574265564551694d6537684a506a794f574265564551694d653768",
                "ipsec tunnel protect ipip0 sa-in 20 sa-out 10",
                "set interface unnumbered ipip0 use pg1",
                "set interface state ipip0 up",
                "ip route add 48.0.0.0/8 via ipip0"],
    },
}


def run_case(name: str, size: int, packets: int, workdir: Path) -> dict:
    proc = start_vpp(workdir)
    try:
        for c in BASE + CASES[name]["cfg"]:
            out = vpp(*c.split())
            if any(w in out.lower() for w in ("unknown", "parse error", "failed")):
                return {"case": name, "size": size, "error": f"{c}: {out.strip()}"}
        # 预热：建好会话/邻接，再正式计时
        v6 = bool(CASES[name].get("v6"))
        out = vpp(*stream(size, 20000, v6=v6).split())
        if "failed" in out.lower() or "parse" in out.lower():
            return {"case": name, "size": size, "error": f"流定义不被接受：{out.strip()}"}
        vpp("packet-generator", "enable-stream", "s0")
        _wait_done()
        vpp("packet-generator", "delete", "s0")
        results = []
        tx_ok = 0
        for _ in range(3):
            vpp("clear", "interfaces")
            vpp(*stream(size, packets, v6=v6).split())
            t0 = time.perf_counter()
            vpp("packet-generator", "enable-stream", "s0")
            _wait_done()
            dt = time.perf_counter() - t0
            vpp("packet-generator", "delete", "s0")
            results.append(packets / dt / 1e6)
            tx_ok = _tx_packets("ipip0" if "ipsec" in name else "pg1")
        if tx_ok < packets * 0.99:
            return {"case": name, "size": size, "error": f"出口只发出 {tx_ok}/{packets} 个报文，结果无效"}
        mpps = statistics.median(results)
        errs = [ln.strip() for ln in vpp("show", "errors").splitlines()
                if ln.strip() and ln.strip()[0].isdigit() and "error" in ln.lower()][:5]
        return {"case": name, "desc": CASES[name]["desc"], "size": size, "packets": packets,
                "mpps": round(mpps, 3), "gbps": round(mpps * size * 8 / 1000, 2),
                "runs": [round(x, 3) for x in results], "tx_last_run": tx_ok, "errors": errs}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _wait_done(timeout: float = 120) -> None:
    end = time.time() + timeout
    while time.time() < end:
        out = vpp("show", "packet-generator")
        if "Yes" not in out:
            return
        time.sleep(0.05)


def _tx_packets(ifname: str) -> int:
    out = vpp("show", "interface", ifname)
    m = re.search(r"tx packets\s+(\d+)", out)
    return int(m.group(1)) if m else 0


def cpu_info() -> dict:
    model = ""
    mhz = ""
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name") and not model:
                model = line.split(":", 1)[1].strip()
            if line.startswith("cpu MHz") and not mhz:
                mhz = line.split(":", 1)[1].strip()
    except OSError:
        pass
    flags = Path("/proc/cpuinfo").read_text() if Path("/proc/cpuinfo").exists() else ""
    return {"model": model, "mhz": mhz, "cores": os.cpu_count(), "arch": platform.machine(),
            "aes-ni": " aes " in flags, "avx2": " avx2 " in flags, "avx512f": " avx512f " in flags}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--packets", type=int, default=2_000_000)
    ap.add_argument("--json", default="")
    ap.add_argument("--cases", default="")
    args = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="perfpg-"))
    info = cpu_info()
    print(f"CPU: {info['model']} ×{info['cores']}  {info['mhz']} MHz  AES-NI={info['aes-ni']} AVX2={info['avx2']}")
    print(f"VPP: {vpp_version()}")
    rows = []
    names = [c for c in CASES if not args.cases or c in args.cases.split(",")]
    for name in names:
        for size in ((64, 512, 1400) if "ipsec" in name else (64, 512)):
            r = run_case(name, size, args.packets, work)
            rows.append(r)
            if "error" in r:
                print(f"{name:<22} {size:>5}B  ERROR {r['error']}")
            else:
                print(f"{name:<22} {size:>5}B  {r['mpps']:>7.3f} Mpps  {r['gbps']:>7.2f} Gbps  runs={r['runs']}")
    if args.json:
        Path(args.json).write_text(json.dumps({"cpu": info, "vpp": vpp_version(), "rows": rows},
                                              ensure_ascii=False, indent=2), encoding="utf-8")


def vpp_version() -> str:
    r = subprocess.run(["vpp", "--version"], capture_output=True, text=True)
    return (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr) else "?"


if __name__ == "__main__":
    main()
