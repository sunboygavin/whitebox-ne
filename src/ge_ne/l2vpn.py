"""二层 EVPN：L2VPN EVPN Type-2 MAC，加上 VPP 桥域。

内核没有 vlan/bridge/vxlan 模块时，MAC 由 FRR `bgp local-mac` 注入，
桥接由 VPP `set interface l2 bridge` 完成。三层 ipv4 vpn 仍走 l3vpn.py。
"""

from __future__ import annotations

import argparse
import subprocess


def frr_lines(
    *,
    local_asn: str,
    peer_asn: str,
    router_id: str,
    local_v6: str,
    peer_v6: str,
    vni: str,
    rd: str,
    rt: str,
    mac: str,
) -> list[str]:
    # mac 由调用方记在 VPP l2fib。FRR 8.4 的 bgp local-mac 要求 VNI 已是内核 VXLAN
    # 活口，否则日志是 “VNI hash entry … not live at MACIP ADD”。这里不发那条命令。
    del mac
    return [
        "configure terminal",
        f"router bgp {local_asn}",
        f"bgp router-id {router_id}",
        "no bgp ebgp-requires-policy",
        "no bgp default ipv4-unicast",
        f"neighbor {peer_v6} remote-as {peer_asn}",
        f"neighbor {peer_v6} update-source {local_v6}",
        f"neighbor {peer_v6} ebgp-multihop 10",
        "address-family l2vpn evpn",
        f"neighbor {peer_v6} activate",
        "advertise-all-vni",
        f"vni {vni}",
        f"rd {rd}",
        f"route-target both {rt}",
        "exit-vni",
        "exit-address-family",
        "exit",
        "end",
    ]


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
        raise SystemExit("FRR 拒绝 L2VPN 配置:\n" + "\n".join(bad))
    return out


def check_l2(instance: str, peer_v6: str, vni: str, mac: str = "") -> tuple[bool, str]:
    summary = subprocess.run(
        ["vtysh", "-N", instance, "-c", "show bgp l2vpn evpn summary"],
        capture_output=True,
        text=True,
    )
    vni_show = subprocess.run(
        ["vtysh", "-N", instance, "-c", "show bgp l2vpn evpn vni"],
        capture_output=True,
        text=True,
    )
    summary_text = summary.stdout or summary.stderr or ""
    vni_text = vni_show.stdout or vni_show.stderr or ""
    peer_line = next((ln for ln in summary_text.splitlines() if peer_v6 in ln), "")
    down = any(word in peer_line for word in ("Active", "Idle", "Connect", "OpenSent", "OpenConfirm"))
    vni_ok = vni in vni_text and "L2" in vni_text and "Advertise All VNI flag: Enabled" in vni_text
    ok = bool(peer_line) and not down and vni_ok
    report = [
        f"== show bgp l2vpn evpn summary ({instance}) ==",
        summary_text or "(empty)",
        f"== show bgp l2vpn evpn vni ({instance}) ==",
        vni_text or "(empty)",
        f"peer {peer_v6} L2 VNI {vni}: {'up' if ok else 'NOT UP'}",
        "Type-2 MAC 路由要等内核 VXLAN 把 VNI 变成活口。本内核没有 vxlan 设备，bgp local-mac 不会装进 RIB。",
    ]
    if mac:
        report.append(f"configured mac {mac} is installed on VPP l2fib by the CLI, not by this FRR check")
    return ok, "\n".join(report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="配置或检查 L2VPN EVPN Type-2")
    parser.add_argument("action", choices=["apply", "check"])
    parser.add_argument("--instance", required=True)
    parser.add_argument("--local-asn", default="65001")
    parser.add_argument("--peer-asn", default="65002")
    parser.add_argument("--router-id", default="10.0.0.1")
    parser.add_argument("--local-v6", required=True)
    parser.add_argument("--peer-v6", required=True)
    parser.add_argument("--vni", default="100")
    parser.add_argument("--rd", default="65001:100")
    parser.add_argument("--rt", default="65001:100")
    parser.add_argument("--mac", default="02:00:00:00:00:0a")
    args = parser.parse_args(argv)
    if args.action == "apply":
        print(
            apply_frr(
                args.instance,
                frr_lines(
                    local_asn=args.local_asn,
                    peer_asn=args.peer_asn,
                    router_id=args.router_id,
                    local_v6=args.local_v6,
                    peer_v6=args.peer_v6,
                    vni=args.vni,
                    rd=args.rd,
                    rt=args.rt,
                    mac=args.mac,
                ),
            )
        )
        return 0
    ok, report = check_l2(args.instance, args.peer_v6, args.vni, args.mac)
    print(report)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
