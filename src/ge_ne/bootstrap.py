"""出厂最小配置。全部走华为 CLI，路由版与安全版共用前半段。"""

from __future__ import annotations

import os


def lines(profile: str, datapath: str | None = None) -> list[str]:
    # NE_FRR_MINIMAL=1 只起 zebra/staticd/bgpd。ospf/isis/bfd/rip 没有守护进程，
    # 下发会让启动配置失败。静态路由、BGP、VRF、SRv6 仍在。
    minimal = os.environ.get("NE_FRR_MINIMAL") == "1"
    if os.environ.get("NE_BOOTSTRAP") == "empty":
        # 只设设备名，其余由使用者下发（联调脚本、批量开局用）
        return [
            "system-view",
            f"sysname {'CPE-SEC' if profile == 'security' else 'CPE-RT'}",
            "return",
        ]
    cmds = [
        "system-view",
        f"sysname {'CPE-SEC' if profile == 'security' else 'CPE-RT'}",
        "interface GE0/0/0",
        "description WAN-optical-0",
        "undo shutdown",
        "ip address 10.1.1.1 255.255.255.0",
        "ipv6 address 2001:db8:1::1/64",
        "qos car cir 100000 pir 200000",
        "quit",
        "interface GE0/0/1",
        "description LAN-optical-1",
        "undo shutdown",
        "ip address 10.1.2.1 255.255.255.0",
        "ipv6 address 2001:db8:2::1/64",
        "quit",
        "ip route-static 10.9.0.0 255.255.255.0 10.1.1.2",
        "ipv6 route-static 2001:db8:90:: 64 2001:db8:1::2",
    ]
    if not minimal:
        cmds += [
            "ospf 1 router-id 10.0.0.1",
            "area 0.0.0.0",
            "network 10.1.1.0 0.0.0.255",
            "quit",
            "quit",
        ]
    cmds += [
        "bgp 65001",
        "router-id 10.0.0.1",
        "peer 10.1.1.2 as-number 65002",
        "quit",
    ]
    if not minimal:
        cmds += [
            "isis 1",
            "network-entity 49.0001.0000.0000.0001.00",
            "is-level level-2",
            "quit",
            "interface GE0/0/0",
            "isis enable 1",
            "quit",
        ]
    cmds += [
        "vlan 100",
        "description users",
        "quit",
        "interface GE0/0/0.100",
        "dot1q termination vid 100",
        "ip address 10.1.100.1 255.255.255.0",
        "quit",
        "acl 3000",
        "rule 5 permit tcp source 10.1.1.0 0.0.0.255 destination 10.9.0.0 0.0.0.255 destination-port eq 80",
        "quit",
        "ip vpn-instance vpn1",
        "route-distinguisher 65001:1",
        "ipv4-family",
        "quit",
        "quit",
    ]
    if (datapath or os.environ.get("NE_DATAPATH", "cpbridge")) != "legacy":
        # 合一模式：VPN SID 由 BGP 从 locator 动态分配（End.DT4 查 vpn1 的表），
        # 这里只建 locator 和封装源地址
        cmds += [
            "segment-routing ipv6",
            "encapsulation source-address 2001:db8:1::1",
            "locator MAIN ipv6-prefix 2001:db8:a:: 64 static 16",
            "quit",
            "quit",
        ]
    else:
        cmds += [
            "segment-routing ipv6",
            "locator MAIN",
            "prefix 2001:db8:a:: 64",
            "opcode ::d4 end-dt4 vpn-instance vpn1",
            "opcode ::d6 end-dt6 vpn-instance vpn1",
            "quit",
            "quit",
        ]
    if not minimal:
        cmds += [
            "bfd",
            "session wan0 peer 10.1.1.2 interface GE0/0/0",
            "min-tx-interval 100",
            "min-rx-interval 100",
            "detect-multiplier 3",
            "quit",
            "quit",
        ]
    cmds += [
        "apn instance app1 id 1",
        "match destination 10.9.0.10 protocol tcp dest-port 443",
        "quit",
        "ifit instance f1",
        "period 10",
        "flow vpn vpn1 interface GE0/0/0 source 2001:db8:1::10 destination 2001:db8:90::10 protocol 17 source-port 1234 dest-port 5678",
        "quit",
        "telemetry sample-interval 50",
        "snmp-agent sys-info version v2c v3",
        "snmp-agent community read WbRead@2026",
        "info-center loghost 10.1.1.254",
        "ntp-service unicast-server 10.1.1.254",
        "netconf",
        "quit",
        "dns resolve",
        "dns server 8.8.8.8",
        "dhcp enable",
        "ip pool pool1",
        "network 10.1.1.0 mask 255.255.255.0",
        "gateway-list 10.1.1.1",
        "quit",
    ]
    if not minimal:
        cmds.append("rip 1")
    cmds.append("return")
    if profile == "security":
        cmds += [
            "system-view",
            "ike proposal 1",
            "encryption-algorithm aes-256",
            "authentication-algorithm sha2-256",
            "quit",
            "ipsec proposal 1",
            "transform esp",
            "encapsulation-mode tunnel",
            "esp encryption-algorithm aes-gcm-128",
            "quit",
            "ipsec proposal 2",
            "transform esp",
            "encapsulation-mode transport",
            "esp encryption-algorithm aes-cbc-256",
            "quit",
            "ipsec policy p1 10 isakmp",
            "proposal 1",
            "quit",
            "interface GE0/0/0",
            "ipsec policy p1",
            "quit",
            "nat66 static local 2001:db8:10::1 external 2001:db8:20::1",
            "nat64 prefix 64:ff9b:: 96",
            "nat64 pool 198.51.100.10 198.51.100.20",
            "firewall zone trust",
            "add interface GE0/0/1",
            "quit",
            "security-policy",
            "rule name permit-web",
            "source-zone trust",
            "destination-zone untrust",
            "action permit",
            "quit",
            "quit",
            "ztna policy corp",
            "user alice",
            "min-score 60",
            "action permit",
            "quit",
            "ips enable",
            "alg enable",
            "return",
        ]
    return cmds
