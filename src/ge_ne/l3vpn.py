"""EVPN L3VPN / L3VPN over SRv6 BE。

两边各有 VRF、RD/RT 和一条 IPv4 VPN 前缀。传输用 IPv6 邻居，
地址族是 ipv4 vpn，不是 l2vpn evpn。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path


def frr_lines(
    *,
    local_asn: str,
    peer_asn: str,
    router_id: str,
    local_v6: str,
    peer_v6: str,
    locator: str,
    locator_prefix: str,
    vrf: str,
    rd: str,
    rt: str,
    local_prefix: str,
) -> list[str]:
    return [
        "configure terminal",
        "segment-routing",
        "srv6",
        "locators",
        f"locator {locator}",
        f"prefix {locator_prefix}",
        "exit",
        "exit",
        "exit",
        "exit",
        f"router bgp {local_asn}",
        f"bgp router-id {router_id}",
        "no bgp ebgp-requires-policy",
        "no bgp default ipv4-unicast",
        f"neighbor {peer_v6} remote-as {peer_asn}",
        f"neighbor {peer_v6} update-source {local_v6}",
        f"neighbor {peer_v6} ebgp-multihop 10",
        "address-family ipv4 unicast",
        f"network {local_prefix}",
        f"rd vpn export {rd}",
        f"rt vpn both {rt}",
        "sid vpn export auto",
        "label vpn export auto",
        f"nexthop vpn export {local_v6}",
        "export vpn",
        "exit-address-family",
        "address-family ipv4 vpn",
        f"neighbor {peer_v6} activate",
        "exit-address-family",
        "address-family l2vpn evpn",
        f"neighbor {peer_v6} activate",
        "advertise ipv4 unicast",
        "exit-address-family",
        "segment-routing srv6",
        f"locator {locator}",
        "exit",
        "exit",
        f"vrf {vrf}",
        "exit-vrf",
        f"router bgp {local_asn} vrf {vrf}",
        "address-family ipv4 unicast",
        "redistribute connected",
        f"network {local_prefix}",
        "sid vpn export auto",
        f"rd vpn export {rd}",
        f"rt vpn both {rt}",
        "export vpn",
        "import vpn",
        "exit-address-family",
        "exit",
        "end",
    ]


def align_vpp_locator(instance: str, locator_prefix: str) -> str:
    """把 VPP localsid 迁到当前 locator。出厂 SID 停在 2001:db8:a:: 时，对端要改成自己的前缀。"""
    sock = Path(f"/run/vpp/{instance}.sock")
    if not sock.exists():
        return f"vpp socket {sock} 不存在，跳过 localsid 对齐"
    base = locator_prefix.split("/")[0]
    if not base.endswith("::"):
        base = base + "::"

    def vpp(line: str) -> str:
        proc = subprocess.run(["vppctl", "-s", str(sock), line], capture_output=True, text=True)
        return ((proc.stdout or "") + (proc.stderr or "")).strip()

    current = vpp("show sr localsids")
    for addr in re.findall(r"[0-9A-Fa-f:]+:[0-9A-Fa-f:]*", current):
        if addr.startswith(base):
            continue
        vpp(f"sr localsid del address {addr}")
    notes = [vpp(f"sr localsid address {base}d4 behavior end.dt4 0")]
    notes.append(vpp(f"sr localsid address {base}d6 behavior end.dt6 0"))
    notes.append(sync_saved_locator(instance, f"{base}/64"))
    after = vpp("show sr localsids")
    return "\n".join(notes + [after])


def sync_saved_locator(instance: str, locator_prefix: str) -> str:
    """让 display srv6 读到的 state.json 与刚装进 VPP 的 locator 一致。"""
    root = Path("/var/lib/whitebox") / instance
    updated = []
    base = locator_prefix.split("/")[0]
    if not base.endswith("::"):
        base += "::"
    prefix = f"{base}/64"
    for name in ("state.json", "startup-config.json"):
        path = root / name
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        srv6 = data.get("srv6") or {"locator": "MAIN", "prefix": prefix, "opcodes": [], "policies": []}
        srv6["locator"] = srv6.get("locator") or "MAIN"
        srv6["prefix"] = prefix
        opcodes = list(srv6.get("opcodes") or [])
        if not opcodes:
            opcodes = [
                {"opcode": "::d4", "behavior": "end-dt4", "sid": base + "d4", "vpn": ""},
                {"opcode": "::d6", "behavior": "end-dt6", "sid": base + "d6", "vpn": ""},
            ]
        for op in opcodes:
            opcode = op.get("opcode") or ""
            op["sid"] = base + opcode.lstrip(":") if base.endswith("::") else base + opcode
        srv6["opcodes"] = opcodes
        data["srv6"] = srv6
        lines = []
        for line in data.get("applied_cli") or []:
            parts = line.split()
            if len(parts) >= 3 and parts[0] == "prefix" and ":" in parts[1]:
                lines.append(f"prefix {base} 64")
            else:
                lines.append(line)
        if lines:
            data["applied_cli"] = lines
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        updated.append(name)
    if not updated:
        return f"没有 /var/lib/whitebox/{instance} 的状态文件，CLI 下次 display srv6 会从 VPP 读"
    return "CLI locator 已写成 " + prefix + " (" + ", ".join(updated) + ")"


def apply_frr(instance: str, lines: list[str]) -> str:
    proc = subprocess.run(
        ["vtysh", "-N", instance],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        raise SystemExit(out or f"vtysh exit {proc.returncode}")
    bad = [ln for ln in out.splitlines() if "Unknown command" in ln or ln.strip().startswith("% ")]
    if bad:
        raise SystemExit("FRR 拒绝 L3VPN 配置:\n" + "\n".join(bad))
    return out


def check_l3(instance: str, remote_prefix: str, vrf: str) -> tuple[bool, str]:
    vpn = subprocess.run(
        ["vtysh", "-N", instance, "-c", "show bgp ipv4 vpn"],
        capture_output=True,
        text=True,
    )
    vrf_rib = subprocess.run(
        ["vtysh", "-N", instance, "-c", f"show bgp vrf {vrf} ipv4"],
        capture_output=True,
        text=True,
    )
    evpn = subprocess.run(
        ["vtysh", "-N", instance, "-c", "show bgp l2vpn evpn route type prefix"],
        capture_output=True,
        text=True,
    )
    vpn_text = vpn.stdout or ""
    vrf_text = vrf_rib.stdout or ""
    ok = (remote_prefix in vpn_text or remote_prefix in vrf_text) and "sid=" in (vpn_text + vrf_text)
    report = [
        f"== show bgp ipv4 vpn ({instance}) ==",
        vpn_text or vpn.stderr or "(empty)",
        f"== show bgp vrf {vrf} ipv4 ({instance}) ==",
        vrf_text or vrf_rib.stderr or "(empty)",
        f"== show bgp l2vpn evpn route type prefix ({instance}) ==",
        (evpn.stdout or evpn.stderr or "(empty)"),
        f"L3 prefix {remote_prefix}: {'present' if ok else 'MISSING'}",
    ]
    return ok, "\n".join(report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="配置或检查 L3VPN over SRv6 BE")
    parser.add_argument("action", choices=["apply", "check"])
    parser.add_argument("--instance", required=True)
    parser.add_argument("--local-asn", default="65001")
    parser.add_argument("--peer-asn", default="65002")
    parser.add_argument("--router-id", default="10.0.0.1")
    parser.add_argument("--local-v6", required=True)
    parser.add_argument("--peer-v6", required=True)
    parser.add_argument("--locator", default="MAIN")
    parser.add_argument("--locator-prefix", required=True)
    parser.add_argument("--vrf", default="vpn1")
    parser.add_argument("--rd", default="65001:1")
    parser.add_argument("--rt", default="65001:1")
    parser.add_argument("--local-prefix", required=True, help="本端 VRF 宣告的 IPv4 前缀，例如 10.10.1.0/24")
    parser.add_argument("--remote-prefix", default="", help="检查时期望看到的对端前缀")
    args = parser.parse_args(argv)
    if args.action == "apply":
        lines = frr_lines(
            local_asn=args.local_asn,
            peer_asn=args.peer_asn,
            router_id=args.router_id,
            local_v6=args.local_v6,
            peer_v6=args.peer_v6,
            locator=args.locator,
            locator_prefix=args.locator_prefix,
            vrf=args.vrf,
            rd=args.rd,
            rt=args.rt,
            local_prefix=args.local_prefix,
        )
        print(apply_frr(args.instance, lines))
        print(align_vpp_locator(args.instance, args.locator_prefix))
        return 0
    remote = args.remote_prefix or args.local_prefix
    ok, report = check_l3(args.instance, remote, args.vrf)
    print(report)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
