# 华为命令 - FRR 全量对照（自动生成）

本文件由 `tools/gen_cmd_doc.py` 从运行时命令表 `src/ge_ne/data/frr_cli.json` 生成，命令表由 `tools/gen_frr_cli.py` 从 FRR 8.4.4 源码的全部命令定义生成。不要手改。

- 产品运行的守护进程里的 FRR 命令定义：3290 条（含各节点重复安装）
- 映射为华为命令的定义：2439 条，展开后的华为命令：10727 条
- 其中 86 条尾部参数组合过多，华为写法里显示为 `<TEXT>`：前面的关键字照常 `?`/Tab，后面的参数按 FRR 原语法写，由 FRR 校验

规则见《华为命令参考》第二章。表中“华为写法”给出最短的一种展开，`+N` 表示还有 N 种写法（可选参数、多选一），在设备上用 `?` 逐级查看。


## 用户视图 / 任意视图（display、reset）

共 329 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `reset bfd peer <TEXT>` | +1 | `clear bfd [vrf <NAME$vrfname>] peer <WORD$label¦<A.B.C.D¦X:X::X:X>$peer [{multihop¦local-address <A.B.C.D¦X:X::X:X>$local¦interface IFNAME$ifname}]> counters` | bfdd |
| `display bfd peer <TEXT>` | +1 | `show bfd [vrf NAME$vrf_name] peer <WORD$label¦<A.B.C.D¦X:X::X:X>$peer [{multihop¦local-address <A.B.C.D¦X:X::X:X>$local¦interface IFNAME$ifname}]> [json]` | bfdd |
| `display bfd peers brief` | +3 | `show bfd [vrf <NAME$vrfname>] peers brief [json]` | bfdd |
| `display bfd peers` | +3 | `show bfd [vrf NAME] peers [json]` | bfdd |
| `display bfd peers counters` | +3 | `show bfd [vrf NAME] peers counters [json]` | bfdd |
| `reset bgp view <STRING> ipv6 multicast prefix <PREFIX6>` | +5 | `clear [ip] bgp <view¦vrf> VIEWVRFNAME ipv6 <unicast¦multicast¦vpn> prefix X:X::X:X/M` | bgpd |
| `reset bgp ipv6 multicast prefix <PREFIX6>` | +2 | `clear [ip] bgp ipv6 <unicast¦multicast¦vpn> prefix X:X::X:X/M` | bgpd |
| `reset configuration transactions oldest <1-100>` |  | `clear configuration transactions oldest (1-100)$n` | lib |
| `reset evpn dup-addr vni <1-16777215>` | +4 | `clear evpn dup-addr vni <all$vni_all ¦(1-16777215)$vni [mac X:X:X:X:X:X ¦ ip <A.B.C.D¦X:X::X:X>]>` | zebra |
| `reset bgp <TEXT>` | +2 | `clear [ip] bgp [<view¦vrf> VIEWVRFNAME] [<ipv4¦ipv6¦l2vpn> [<unicast¦multicast¦vpn¦labeled-unicast¦flowspec¦evpn>]] <*¦A.B.C.D$neighbor¦X:X::X:X$neighbor¦WORD$neighbor¦(1-4294967295)¦external¦peer-group PGNAME> [<soft [<in¦out>]¦in [prefix-filter]¦out¦message-stats>]` | bgpd |
| `reset bgp dampening <A.B.C.D>` |  | `clear ip bgp dampening A.B.C.D` | bgpd |
| `reset bgp dampening <A.B.C.D> <A.B.C.D>` |  | `clear ip bgp dampening A.B.C.D A.B.C.D` | bgpd |
| `reset bgp dampening` |  | `clear ip bgp dampening` | bgpd |
| `reset bgp dampening <PREFIX4>` |  | `clear ip bgp dampening A.B.C.D/M` | bgpd |
| `reset bgp prefix <PREFIX4>` | +2 | `clear [ip] bgp [<view¦vrf> VIEWVRFNAME] prefix A.B.C.D/M` | bgpd |
| `reset ospf interface` | +3 | `clear ip ospf [vrf NAME] interface [IFNAME]` | ospfd |
| `reset ospf peer` | +3 | `clear ip ospf [(1-65535)]$instance neighbor [A.B.C.D$nbr_id]` | ospfd |
| `reset ospf process` | +1 | `clear ip ospf [(1-65535)]$instance process` | ospfd |
| `reset ip ip-prefix` | +2 | `clear ip prefix-list [WORD [A.B.C.D/M$prefix]]` | lib |
| `reset ip rip` | +1 | `clear ip rip [vrf WORD]` | ripd |
| `reset ospfv3 interface` | +3 | `clear ipv6 ospf6 [vrf NAME] interface [IFNAME]` | ospf6d |
| `reset ospfv3 auth-counters interface` | +3 | `clear ipv6 ospf6 [vrf VRF] auth-counters interface [IFNAME]` | ospf6d |
| `reset ip ipv6-prefix` | +2 | `clear ipv6 prefix-list [WORD [X:X::X:X/M$prefix]]` | lib |
| `reset ipv6 ripng` | +1 | `clear ipv6 ripng [vrf WORD]` | ripngd |
| `reset openfabric peer <STRING>` | +2 | `clear openfabric [vrf <NAME¦all>] neighbor WORD` | isisd |
| `reset isis peer <STRING>` | +2 | `clear isis [vrf <NAME¦all>] neighbor WORD` | isisd |
| `reset openfabric peer` | +2 | `clear openfabric [vrf <NAME¦all>] neighbor` | isisd |
| `reset isis peer` | +2 | `clear isis [vrf <NAME¦all>] neighbor` | isisd |
| `reset ospfv3 process` | +1 | `clear ipv6 ospf6 process [vrf NAME$name]` | ospf6d |
| `reset thread cpu` | +1 | `clear thread cpu [FILTER]` | lib |
| `reset vnc mac * virtual-network-identifier * *` | +3 | `clear vnc mac <*¦X:X:X:X:X:X> virtual-network-identifier <*¦(1-4294967295)> *` | bgpd |
| `reset vnc mac * virtual-network-identifier * prefix *` | +11 | `clear vnc mac <*¦X:X:X:X:X:X> virtual-network-identifier <*¦(1-4294967295)> prefix <*¦A.B.C.D/M¦X:X::X:X/M>` | bgpd |
| `reset vnc mac * virtual-network-identifier * un *` | +11 | `clear vnc mac <*¦X:X:X:X:X:X> virtual-network-identifier <*¦(1-4294967295)> un <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc mac * virtual-network-identifier * un * prefix *` | +35 | `clear vnc mac <*¦X:X:X:X:X:X> virtual-network-identifier <*¦(1-4294967295)> un <*¦A.B.C.D¦X:X::X:X> prefix <*¦A.B.C.D/M¦X:X::X:X/M>` | bgpd |
| `reset vnc mac * virtual-network-identifier * un * vn *` | +35 | `clear vnc mac <*¦X:X:X:X:X:X> virtual-network-identifier <*¦(1-4294967295)> un <*¦A.B.C.D¦X:X::X:X> vn <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc mac * virtual-network-identifier * un * vn * prefix <TEXT>` | +35 | `clear vnc mac <*¦X:X:X:X:X:X> virtual-network-identifier <*¦(1-4294967295)> un <*¦A.B.C.D¦X:X::X:X> vn <*¦A.B.C.D¦X:X::X:X> prefix <*¦A.B.C.D/M¦X:X::X:X/M> prefix <*¦A.B.C.D/M¦X:X::X:X/M>` | bgpd |
| `reset vnc mac * virtual-network-identifier * vn *` | +11 | `clear vnc mac <*¦X:X:X:X:X:X> virtual-network-identifier <*¦(1-4294967295)> vn <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc mac * virtual-network-identifier * vn * prefix *` | +35 | `clear vnc mac <*¦X:X:X:X:X:X> virtual-network-identifier <*¦(1-4294967295)> vn <*¦A.B.C.D¦X:X::X:X> prefix <*¦A.B.C.D/M¦X:X::X:X/M>` | bgpd |
| `reset vnc mac * virtual-network-identifier * vn * un *` | +35 | `clear vnc mac <*¦X:X:X:X:X:X> virtual-network-identifier <*¦(1-4294967295)> vn <*¦A.B.C.D¦X:X::X:X> un <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc mac * virtual-network-identifier * vn * un * prefix <TEXT>` | +35 | `clear vnc mac <*¦X:X:X:X:X:X> virtual-network-identifier <*¦(1-4294967295)> vn <*¦A.B.C.D¦X:X::X:X> un <*¦A.B.C.D¦X:X::X:X> prefix <*¦A.B.C.D/M¦X:X::X:X/M>` | bgpd |
| `reset vnc nve *` |  | `clear vnc nve *` | bgpd |
| `reset vnc nve un *` | +2 | `clear vnc nve un <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc nve un * vn *` | +8 | `clear vnc nve un <*¦A.B.C.D¦X:X::X:X> vn <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc nve vn *` | +2 | `clear vnc nve vn <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc nve vn * un *` | +8 | `clear vnc nve vn <*¦A.B.C.D¦X:X::X:X> un <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc prefix * *` | +2 | `clear vnc prefix <*¦A.B.C.D/M¦X:X::X:X/M> *` | bgpd |
| `reset vnc prefix * un *` | +8 | `clear vnc prefix <*¦A.B.C.D/M¦X:X::X:X/M> un <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc prefix * un * vn *` | +26 | `clear vnc prefix <*¦A.B.C.D/M¦X:X::X:X/M> un <*¦A.B.C.D¦X:X::X:X> vn <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc prefix * vn *` | +8 | `clear vnc prefix <*¦A.B.C.D/M¦X:X::X:X/M> vn <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vnc prefix * vn * un *` | +26 | `clear vnc prefix <*¦A.B.C.D/M¦X:X::X:X/M> vn <*¦A.B.C.D¦X:X::X:X> un <*¦A.B.C.D¦X:X::X:X>` | bgpd |
| `reset vpn-instance <STRING> all` |  | `clear vrf NAME all` | bgpd |
| `reset vpn-instance <STRING>` | +5 | `clear vrf NAME [prefix <A.B.C.D/M¦X:X::X:X/M>] [rd ASN:NN_OR_IP-ADDRESS]` | bgpd |
| `reset fpm counters` |  | `clear fpm counters` | zebra |
| `reset route-policy counters` | +1 | `clear route-map counters [WORD]` | lib |
| `display route-policy` | +3 | `show route-map [WORD] [json]` | lib |
| `display route-map-unused` |  | `show route-map-unused` | lib |
| `display bfd distributed` |  | `show bfd distributed` | bfdd |
| `display bgp ipv4 vpn rd <STRING> <PREFIX4>` | +15 | `show bgp <ipv4¦ipv6> vpn rd <ASN:NN_OR_IP-ADDRESS:NN¦all> <A.B.C.D/M¦X:X::X:X/M> [json]` | bgpd |
| `display bgp as-path-access-list` | +1 | `show bgp as-path-access-list [json]` | bgpd |
| `display bgp as-path-access-list <STRING>` | +1 | `show bgp as-path-access-list AS_PATH_FILTER_NAME [json]` | bgpd |
| `display bgp community-list <1-500> detail` | +1 | `show bgp community-list <(1-500)¦COMMUNITY_LIST_NAME> detail` | bgpd |
| `display bgp community-list` |  | `show bgp community-list` | bgpd |
| `display bgp evpn import-rt` |  | `show bgp evpn import-rt` | bgpd |
| `display bgp evpn route` | +9 | `show bgp evpn route [detail] [type <macip¦2¦multicast¦3>]` | bgpd |
| `display bgp evpn route rd <STRING>` | +4 | `show bgp evpn route rd ASN:NN_OR_IP-ADDRESS:NN [type <macip¦2¦multicast¦3>]` | bgpd |
| `display bgp evpn route rd <STRING> mac <STRING>` | +1 | `show bgp evpn route rd ASN:NN_OR_IP-ADDRESS:NN mac WORD [ip WORD]` | bgpd |
| `display bgp evpn route vni all` | +3 | `show bgp evpn route vni all [detail] [vtep A.B.C.D]` | bgpd |
| `display bgp evpn route vni <1-16777215>` | +5 | `show bgp evpn route vni (1-16777215) [<type <macip¦2¦multicast¦3> ¦ vtep A.B.C.D>]` | bgpd |
| `display bgp evpn route vni <1-16777215> mac <STRING>` | +1 | `show bgp evpn route vni (1-16777215) mac WORD [ip WORD]` | bgpd |
| `display bgp evpn route vni <1-16777215> multicast <A.B.C.D>` |  | `show bgp evpn route vni (1-16777215) multicast A.B.C.D` | bgpd |
| `display bgp evpn summary` | +1 | `show bgp evpn summary [json]` | bgpd |
| `display bgp evpn vni` | +1 | `show bgp evpn vni [(1-16777215)]` | bgpd |
| `display bgp extcommunity-list <1-500> detail` | +1 | `show bgp extcommunity-list <(1-500)¦EXTCOMMUNITY_LIST_NAME> detail` | bgpd |
| `display bgp extcommunity-list` |  | `show bgp extcommunity-list` | bgpd |
| `display bgp view all update-groups` | +1 | `show [ip] bgp <view¦vrf> all update-groups` | bgpd |
| `display bgp view <STRING> update-groups statistics` | +1 | `show [ip] bgp <view¦vrf> VIEWVRFNAME update-groups statistics` | bgpd |
| `display bgp ipv4 vpn all` | +11 | `show bgp <ipv4¦ipv6> vpn all [rd <ASN:NN_OR_IP-ADDRESS:NN¦all>] [json]` | bgpd |
| `display bgp ipv4 vpn rd <STRING>` | +7 | `show bgp <ipv4¦ipv6> vpn rd <ASN:NN_OR_IP-ADDRESS:NN¦all> [json]` | bgpd |
| `display bgp l2vpn evpn community <STRING>` | +7 | `show bgp l2vpn evpn <community AA:NN¦large-community AA:BB:CC> [exact-match] [json]` | bgpd |
| `display bgp l2vpn evpn es` | +5 | `show bgp l2vpn evpn es [NAME$esi_str¦detail$detail] [json$uj]` | bgpd |
| `display bgp l2vpn evpn es-evi` | +7 | `show bgp l2vpn evpn es-evi [vni (1-16777215)$vni] [json$uj] [detail$detail]` | bgpd |
| `display bgp l2vpn evpn es-vrf` | +3 | `show bgp l2vpn evpn es-vrf [NAME$esi_str] [json$uj]` | bgpd |
| `display bgp l2vpn evpn import-rt` | +1 | `show bgp l2vpn evpn import-rt [json]` | bgpd |
| `display bgp l2vpn evpn next-hops` | +1 | `show bgp l2vpn evpn next-hops [json$uj]` | bgpd |
| `display bgp l2vpn evpn route` | +43 | `show bgp l2vpn evpn route [detail] [type <ead¦1¦macip¦2¦multicast¦3¦es¦4¦prefix¦5>] [json]` | bgpd |
| `display bgp l2vpn evpn route esi <STRING>` | +1 | `show bgp l2vpn evpn route esi ESI [json]` | bgpd |
| `display bgp l2vpn evpn route mac-ip-evi-es` | +5 | `show bgp l2vpn evpn route mac-ip-evi-es [NAME$esi_str¦detail$detail] [json$uj]` | bgpd |
| `display bgp l2vpn evpn route mac-ip-global-es` | +5 | `show bgp l2vpn evpn route mac-ip-global-es [NAME$esi_str¦detail$detail] [json$uj]` | bgpd |
| `display bgp l2vpn evpn <A.B.C.D>` | +7 | `show bgp l2vpn evpn <A.B.C.D¦A.B.C.D/M¦X:X::X:X¦X:X::X:X/M> [json]` | bgpd |
| `display bgp l2vpn evpn route rd <STRING>` | +43 | `show bgp l2vpn evpn route rd <ASN:NN_OR_IP-ADDRESS:NN¦all> [type <ead¦1¦macip¦2¦multicast¦3¦es¦4¦prefix¦5>] [json]` | bgpd |
| `display bgp l2vpn evpn route rd <STRING> mac <STRING>` | +7 | `show bgp l2vpn evpn route rd <ASN:NN_OR_IP-ADDRESS:NN¦all> mac WORD [ip WORD] [json]` | bgpd |
| `display bgp l2vpn evpn route vni all` | +7 | `show bgp l2vpn evpn route vni all [detail] [vtep A.B.C.D] [json]` | bgpd |
| `display bgp l2vpn evpn route vni <1-16777215>` | +15 | `show bgp l2vpn evpn route vni (1-16777215) [<type <ead¦1¦macip¦2¦multicast¦3> ¦ vtep A.B.C.D>] [json]` | bgpd |
| `display bgp l2vpn evpn route vni <1-16777215> mac <STRING>` | +3 | `show bgp l2vpn evpn route vni (1-16777215) mac WORD [ip WORD] [json]` | bgpd |
| `display bgp l2vpn evpn route vni <1-16777215> multicast <A.B.C.D>` | +1 | `show bgp l2vpn evpn route vni (1-16777215) multicast A.B.C.D [json]` | bgpd |
| `display bgp l2vpn evpn summary <TEXT>` | +41 | `show bgp [vrf VRFNAME] l2vpn evpn summary [established¦failed] [<neighbor <A.B.C.D¦X:X::X:X¦WORD>¦remote-as <(1-4294967295)¦internal¦external>>] [terse] [wide] [json]` | bgpd |
| `display bgp l2vpn evpn update-groups` |  | `show [ip] bgp l2vpn evpn update-groups` | bgpd |
| `display bgp l2vpn evpn vni` | +3 | `show bgp l2vpn evpn vni [(1-16777215)] [json]` | bgpd |
| `display bgp l2vpn evpn vni remote-ip-hash` |  | `show bgp l2vpn evpn vni remote-ip-hash` | bgpd |
| `display bgp l2vpn evpn vni-svi-hash` |  | `show bgp l2vpn evpn vni-svi-hash` | bgpd |
| `display bgp l2vpn evpn vrf-import-rt` | +1 | `show bgp l2vpn evpn vrf-import-rt [json]` | bgpd |
| `display bgp labelpool chunks` | +1 | `show bgp labelpool chunks [json]` | bgpd |
| `display bgp labelpool inuse` | +1 | `show bgp labelpool inuse [json]` | bgpd |
| `display bgp labelpool ledger` | +1 | `show bgp labelpool ledger [json]` | bgpd |
| `display bgp labelpool requests` | +1 | `show bgp labelpool requests [json]` | bgpd |
| `display bgp labelpool summary` | +1 | `show bgp labelpool summary [json]` | bgpd |
| `display bgp large-community-list <1-500> detail` | +1 | `show bgp large-community-list <(1-500)¦LCOMMUNITY_LIST_NAME> detail` | bgpd |
| `display bgp large-community-list` |  | `show bgp large-community-list` | bgpd |
| `display bgp listeners` |  | `show bgp listeners` | bgpd |
| `display bgp mac hash` |  | `show bgp mac hash` | bgpd |
| `display bgp martian next-hop` | +2 | `show bgp [<view¦vrf> VIEWVRFNAME] martian next-hop` | bgpd |
| `display bgp memory` |  | `show [ip] bgp memory` | bgpd |
| `display bgp peerhash` |  | `show bgp peerhash` | bgpd |
| `display bgp segment-routing srv6` |  | `show bgp segment-routing srv6` | bgpd |
| `display bgp update-groups statistics` |  | `show [ip] bgp update-groups statistics` | bgpd |
| `display bgp views` |  | `show [ip] bgp views` | bgpd |
| `display bgp vpn-instance <STRING> vni` | +1 | `show bgp vrf VRFNAME vni [json]` | bgpd |
| `display bgp vrfs` | +1 | `show [ip] bgp vrfs [json]` | bgpd |
| `display bmp` |  | `show bmp` | bgpd |
| `display commandtree` | +1 | `show commandtree [permutations]` | lib |
| `display isis database` | +23 | `show isis [vrf <NAME¦all>] database [detail] [WORD] [json]` | isisd |
| `display evpn access-vlan` | +5 | `show evpn access-vlan [(1-4094)$vid ¦ detail$detail] [json$json]` | zebra |
| `display evpn es` | +5 | `show evpn es [NAME$esi_str¦detail$detail] [json$json]` | zebra |
| `display evpn es-evi` | +7 | `show evpn es-evi [vni (1-16777215)$vni] [detail$detail] [json$json]` | zebra |
| `display evpn` | +1 | `show evpn [json]` | zebra |
| `display evpn l2-nh` | +1 | `show evpn l2-nh [json$json]` | zebra |
| `display evpn mac vni all` | +1 | `show evpn mac vni all [json]` | zebra |
| `display evpn mac vni all duplicate` | +1 | `show evpn mac vni all duplicate [json]` | zebra |
| `display evpn mac vni all detail` | +1 | `show evpn mac vni all detail [json]` | zebra |
| `display evpn mac vni all vtep <A.B.C.D>` | +1 | `show evpn mac vni all vtep A.B.C.D [json]` | zebra |
| `display evpn mac vni <1-16777215>` | +1 | `show evpn mac vni (1-16777215)[json]` | zebra |
| `display evpn mac vni <1-16777215> duplicate` | +1 | `show evpn mac vni (1-16777215) duplicate [json]` | zebra |
| `display evpn mac vni <1-16777215> mac <STRING>` | +1 | `show evpn mac vni (1-16777215) mac WORD [json]` | zebra |
| `display evpn mac vni <1-16777215> vtep <A.B.C.D>` | +1 | `show evpn mac vni (1-16777215) vtep A.B.C.D[json]` | zebra |
| `display evpn arp-cache vni all` | +1 | `show evpn arp-cache vni all [json]` | zebra |
| `display evpn arp-cache vni all duplicate` | +1 | `show evpn arp-cache vni all duplicate [json]` | zebra |
| `display evpn arp-cache vni all detail` | +1 | `show evpn arp-cache vni all detail [json]` | zebra |
| `display evpn arp-cache vni <1-16777215>` | +1 | `show evpn arp-cache vni (1-16777215)[json]` | zebra |
| `display evpn arp-cache vni <STRING>` | +1 | `show evpn arp-cache vni (1-16777215)duplicate [json]` | zebra |
| `display evpn arp-cache vni <1-16777215> ip <STRING>` | +1 | `show evpn arp-cache vni (1-16777215) ip WORD [json]` | zebra |
| `display evpn arp-cache vni <1-16777215> vtep <A.B.C.D>` | +1 | `show evpn arp-cache vni (1-16777215) vtep A.B.C.D [json]` | zebra |
| `display evpn next-hops vni all` | +1 | `show evpn next-hops vni all [json]` | zebra |
| `display evpn next-hops vni <1-16777215>` | +1 | `show evpn next-hops vni (1-16777215)[json]` | zebra |
| `display evpn next-hops vni <1-16777215> ip <STRING>` | +1 | `show evpn next-hops vni (1-16777215) ip WORD [json]` | zebra |
| `display evpn rmac vni all` | +1 | `show evpn rmac vni all [json]` | zebra |
| `display evpn rmac vni <1-16777215>` | +1 | `show evpn rmac vni (1-16777215)[json]` | zebra |
| `display evpn rmac vni <1-16777215> mac <STRING>` | +1 | `show evpn rmac vni (1-16777215) mac WORD [json]` | zebra |
| `display evpn vni` | +1 | `show evpn vni [json]` | zebra |
| `display evpn vni detail` | +1 | `show evpn vni detail [json]` | zebra |
| `display evpn vni <1-16777215>` | +1 | `show evpn vni (1-16777215)[json]` | zebra |
| `display frr` |  | `show frr` | zebra |
| `display isis hostname` | +2 | `show isis [vrf <NAME¦all>] hostname` | isisd |
| `display interface vpn-instance <STRING>` | +3 | `show interface vrf NAME$vrf_name [brief$brief] [json$uj]` | zebra |
| `display interface description vpn-instance <STRING>` |  | `show interface description vrf NAME` | zebra |
| `display interface description` | +1 | `show interface description [vrf all]` | zebra |
| `display interface <IFNAME>` | +3 | `show interface IFNAME$ifname [vrf all] [json$uj]` | zebra |
| `display interface <IFNAME> vpn-instance <STRING>` | +1 | `show interface IFNAME$ifname vrf NAME$vrf_name [json$uj]` | zebra |
| `display interface nexthop-group` | +1 | `show interface [IFNAME$if_name] nexthop-group` | zebra |
| `display interface` | +7 | `show interface [vrf all] [brief$brief] [json$uj]` | zebra |
| `display ip acl` | +1 | `show ip access-list [json]` | lib |
| `display ip acl <STRING>` | +1 | `show ip access-list ACCESSLIST4_NAME [json]` | lib |
| `display ip as-path-access-list` | +1 | `show ip as-path-access-list [json]` | bgpd |
| `display ip as-path-access-list <STRING>` | +1 | `show ip as-path-access-list AS_PATH_FILTER_NAME [json]` | bgpd |
| `display bgp <TEXT>` | +2 | `show [ip] bgp [<view¦vrf> VIEWVRFNAME] [<ipv4¦ipv6> [<unicast¦multicast¦vpn¦labeled-unicast¦flowspec>]] statistics [json]` | bgpd |
| `display bgp attribute-info` |  | `show [ip] bgp attribute-info` | bgpd |
| `display bgp community-info` |  | `show [ip] bgp community-info` | bgpd |
| `display bgp l2vpn evpn rd <STRING> overlay` | +1 | `show [ip] bgp l2vpn evpn rd <ASN:NN_OR_IP-ADDRESS:NN¦all> overlay` | bgpd |
| `display bgp detail` | +17 | `show [ip] bgp [<view¦vrf> VIEWVRFNAME] [<ipv4¦ipv6> flowspec] detail [json]` | bgpd |
| `display bgp import-check-table` | +5 | `show [ip] bgp [<view¦vrf> VIEWVRFNAME] import-check-table [detail]` | bgpd |
| `display bgp view all <TEXT>` | +1 | `show [ip] bgp <view¦vrf> all [<ipv4¦ipv6> [<unicast¦multicast¦vpn¦labeled-unicast¦flowspec>]] [json$uj ¦ wide$wide]` | bgpd |
| `display bgp view all nexthop` | +1 | `show [ip] bgp <view¦vrf> all nexthop` | bgpd |
| `display bgp update-groups <TEXT>` | +20 | `show [ip]$ip bgp [<view¦vrf> VIEWVRFNAME$vrf] [<ipv4¦ipv6>$afi <unicast¦multicast¦vpn>$safi] update-groups [SUBGROUP-ID]$sgid <advertise-queue¦advertised-routes¦packet-queue>$rtq` | bgpd |
| `display bgp l2vpn evpn all overlay` | +1 | `show [ip] bgp l2vpn evpn all overlay [json]` | bgpd |
| `display bgp l2vpn evpn all tags` |  | `show [ip] bgp l2vpn evpn all tags` | bgpd |
| `display bgp l2vpn evpn` | +1 | `show [ip] bgp l2vpn evpn [json]` | bgpd |
| `display bgp l2vpn evpn neighbors <A.B.C.D> advertised-routes` | +5 | `show [ip] bgp l2vpn evpn neighbors <A.B.C.D¦X:X::X:X¦WORD> advertised-routes [json]` | bgpd |
| `display bgp l2vpn evpn neighbors <A.B.C.D> routes` | +5 | `show [ip] bgp l2vpn evpn neighbors <A.B.C.D¦X:X::X:X¦WORD> routes [json]` | bgpd |
| `display bgp l2vpn evpn rd <STRING>` | +3 | `show [ip] bgp l2vpn evpn rd <ASN:NN_OR_IP-ADDRESS:NN¦all> [json]` | bgpd |
| `display bgp l2vpn evpn rd <STRING> neighbors <A.B.C.D> advertised-routes` | +11 | `show [ip] bgp l2vpn evpn rd <ASN:NN_OR_IP-ADDRESS:NN¦all> neighbors <A.B.C.D¦X:X::X:X¦WORD> advertised-routes [json]` | bgpd |
| `display bgp l2vpn evpn rd <STRING> neighbors <A.B.C.D> routes` | +11 | `show [ip] bgp l2vpn evpn rd <ASN:NN_OR_IP-ADDRESS:NN¦all> neighbors <A.B.C.D¦X:X::X:X¦WORD> routes [json]` | bgpd |
| `display bgp l2vpn evpn rd <STRING> tags` | +1 | `show [ip] bgp l2vpn evpn rd <ASN:NN_OR_IP-ADDRESS:NN¦all> tags` | bgpd |
| `display bgp l2vpn evpn statistics` | +5 | `show [ip] bgp [<view¦vrf> VIEWVRFNAME] l2vpn evpn statistics [json]` | bgpd |
| `display bgp large-community-info` |  | `show ip bgp large-community-info` | bgpd |
| `display bgp neighbors <TEXT>` | +14 | `show [ip] bgp [<view¦vrf> VIEWVRFNAME] [<ipv4¦ipv6> [unicast]] neighbors <A.B.C.D¦X:X::X:X¦WORD> received prefix-filter [json]` | bgpd |
| `display bgp neighbors graceful-restart` | +23 | `show bgp [<ipv4¦ipv6>] neighbors [<A.B.C.D¦X:X::X:X¦WORD>] graceful-restart [json]` | bgpd |
| `display bgp nexthop` | +17 | `show [ip] bgp [<view¦vrf> VIEWVRFNAME] nexthop [<A.B.C.D¦X:X::X:X>] [detail]` | bgpd |
| `display bgp paths` | +3 | `show [ip] bgp [<unicast¦multicast¦vpn>] paths` | bgpd |
| `display bgp peer-group` | +11 | `show [ip] bgp [<view¦vrf> VIEWVRFNAME] peer-group [PGNAME] [json]` | bgpd |
| `display bgp statistics-all` | +5 | `show [ip] bgp [<view¦vrf> VIEWVRFNAME] statistics-all [json]` | bgpd |
| `display ip forwarding` |  | `show ip forwarding` | zebra |
| `display ip import-check <TEXT>` | +27 | `show <ip$ipv4¦ipv6$ipv6> <nht¦import-check>$type [<A.B.C.D¦X:X::X:X>$addr¦vrf NAME$vrf_name [<A.B.C.D¦X:X::X:X>$addr]¦vrf all$vrf_all] [mrib$mrib]` | zebra |
| `display ospf border-routers` | +2 | `show ip ospf [vrf <NAME¦all>] border-routers` | ospfd |
| `display ospf` | +5 | `show ip ospf [vrf <NAME¦all>] [json]` | ospfd |
| `display ospf database <TEXT>` | +2 | `show ip ospf [vrf <NAME¦all>] database [<asbr-summary¦external¦network¦router¦summary¦nssa-external¦opaque-link¦opaque-area¦opaque-as> [A.B.C.D [<self-originate¦adv-router A.B.C.D>]]] [json]` | ospfd |
| `display ospf database max-age` | +11 | `show ip ospf [vrf <NAME¦all>] database <max-age¦self-originate> [json]` | ospfd |
| `display ospf database asbr-summary <TEXT>` | +26 | `show ip ospf [vrf <NAME¦all>] database <asbr-summary¦external¦network¦router¦summary¦nssa-external¦opaque-link¦opaque-area¦opaque-as> <adv-router A.B.C.D¦self-originate> [json]` | ospfd |
| `display ospf summary-address` | +11 | `show ip ospf [vrf <NAME¦all>] summary-address [detail] [json]` | ospfd |
| `display ospf graceful-restart helper` | +11 | `show ip ospf [vrf <NAME¦all>] graceful-restart helper [detail] [json]` | ospfd |
| `display ospf <1-65535> border-routers` |  | `show ip ospf (1-65535) border-routers` | ospfd |
| `display ospf <1-65535>` | +1 | `show ip ospf (1-65535) [json]` | ospfd |
| `display ospf <1-65535> database <TEXT>` | +36 | `show ip ospf (1-65535) database [<asbr-summary¦external¦network¦router¦summary¦nssa-external¦opaque-link¦opaque-area¦opaque-as> [A.B.C.D [<self-originate¦adv-router A.B.C.D>]]] [json]` | ospfd |
| `display ospf <1-65535> database max-age` | +3 | `show ip ospf (1-65535) database <max-age¦self-originate> [json]` | ospfd |
| `display ospf <1-65535> database asbr-summary self-originate` | +35 | `show ip ospf (1-65535) database <asbr-summary¦external¦network¦router¦summary¦nssa-external¦opaque-link¦opaque-area¦opaque-as> <adv-router A.B.C.D¦self-originate> [json]` | ospfd |
| `display ospf <1-65535> interface` | +3 | `show ip ospf (1-65535) interface [INTERFACE] [json]` | ospfd |
| `display ospf <1-65535> peer all` | +1 | `show ip ospf (1-65535) neighbor all [json]` | ospfd |
| `display ospf <1-65535> peer` | +1 | `show ip ospf (1-65535) neighbor [json]` | ospfd |
| `display ospf <1-65535> peer detail all` | +1 | `show ip ospf (1-65535) neighbor detail all [json]` | ospfd |
| `display ospf <1-65535> peer detail` | +1 | `show ip ospf (1-65535) neighbor detail [json]` | ospfd |
| `display ospf <1-65535> peer <A.B.C.D>` | +3 | `show ip ospf (1-65535)$instance neighbor A.B.C.D$router_id [detail$detail] [json$json]` | ospfd |
| `display ospf <1-65535> peer <IFNAME>` | +1 | `show ip ospf (1-65535) neighbor IFNAME [json]` | ospfd |
| `display ospf <1-65535> peer <IFNAME> detail` | +1 | `show ip ospf (1-65535) neighbor IFNAME detail [json]` | ospfd |
| `display ospf <1-65535> reachable-routers` |  | `show ip ospf (1-65535) reachable-routers` | ospfd |
| `display ospf <1-65535> route` |  | `show ip ospf (1-65535) route` | ospfd |
| `display ospf interface` | +11 | `show ip ospf [vrf <NAME¦all>] interface [INTERFACE] [json]` | ospfd |
| `display ospf interface traffic` | +11 | `show ip ospf [vrf <NAME¦all>] interface traffic [INTERFACE] [json]` | ospfd |
| `display ospf mpls ldp-sync` | +5 | `show ip ospf mpls ldp-sync [interface <INTERFACE¦all>] [json]` | ospfd |
| `display ospf mpls-te database` | +23 | `show ip ospf mpls-te database [<vertex [<self-originate¦adv-router A.B.C.D>]¦edge [A.B.C.D]¦subnet [A.B.C.D/M]>] [verbose¦json]` | ospfd |
| `display ospf mpls-te interface` | +5 | `show ip ospf [vrf <NAME¦all>] mpls-te interface [INTERFACE]` | ospfd |
| `display ospf mpls-te router` |  | `show ip ospf mpls-te router` | ospfd |
| `display ospf peer all` | +5 | `show ip ospf [vrf <NAME¦all>] neighbor all [json]` | ospfd |
| `display ospf peer` | +5 | `show ip ospf [vrf <NAME¦all>] neighbor [json]` | ospfd |
| `display ospf peer detail all` | +5 | `show ip ospf [vrf <NAME¦all>] neighbor detail all [json]` | ospfd |
| `display ospf peer detail` | +5 | `show ip ospf [vrf <NAME¦all>] neighbor detail [json]` | ospfd |
| `display ospf peer <A.B.C.D>` | +3 | `show ip ospf neighbor A.B.C.D$router_id [detail$detail] [json$json]` | ospfd |
| `display ospf peer <IFNAME>` | +3 | `show ip ospf [vrf <NAME>] neighbor IFNAME [json]` | ospfd |
| `display ospf peer <IFNAME> detail` | +1 | `show ip ospf neighbor IFNAME detail [json]` | ospfd |
| `display ospf reachable-routers` | +2 | `show ip ospf [vrf <NAME¦all>] reachable-routers` | ospfd |
| `display ospf route` | +5 | `show ip ospf [vrf <NAME¦all>] route [json]` | ospfd |
| `display ospf router-info` |  | `show ip ospf router-info` | ospfd |
| `display ospf router-info pce` |  | `show ip ospf router-info pce` | ospfd |
| `display ospf database segment-routing` | +5 | `show ip ospf database segment-routing [adv-router A.B.C.D¦self-originate] [json]` | ospfd |
| `display ospf vrfs` | +1 | `show ip ospf vrfs [json]` | ospfd |
| `display ip ip-prefix` | +5 | `show ip prefix-list [WORD [seq$dseq (1-4294967295)$arg]] [json$uj]` | lib |
| `display ip ip-prefix detail` | +3 | `show ip prefix-list detail [WORD$prefix_list] [json$uj]` | lib |
| `display ip ip-prefix <STRING> <PREFIX4>` | +2 | `show ip prefix-list WORD A.B.C.D/M$prefix [longer$dl¦first-match$dfm]` | lib |
| `display ip ip-prefix summary` | +3 | `show ip prefix-list summary [WORD$prefix_list] [json$uj]` | lib |
| `display ip protocol` | +2 | `show ip protocol [vrf <NAME$vrf_name¦all$vrf_all>]` | zebra |
| `display ip nht route-policy` | +2 | `show ip nht route-map [vrf <NAME$vrf_name¦all$vrf_all>]` | zebra |
| `display rip` | +1 | `show ip rip [vrf NAME]` | ripd |
| `display rip status` | +1 | `show ip rip [vrf NAME] status` | ripd |
| `display router-id` | +5 | `show [ip¦ipv6] router-id [vrf NAME]` | zebra |
| `display ip rpf <A.B.C.D>` |  | `show ip rpf A.B.C.D` | zebra |
| `display ip rpf` | +1 | `show ip rpf [json]` | zebra |
| `display ipv6 acl` | +1 | `show ipv6 access-list [json]` | lib |
| `display ipv6 acl <STRING>` | +1 | `show ipv6 access-list ACCESSLIST6_NAME [json]` | lib |
| `display ipv6 forwarding` |  | `show ipv6 forwarding` | zebra |
| `display ipv6 nd ra-interfaces` | +2 | `show ipv6 nd ra-interfaces [vrf<NAME$vrf_name¦all$vrf_all>]` | zebra |
| `display ospfv3 area <A.B.C.D> spf tree` | +2 | `show ipv6 ospf6 [vrf <NAME¦all>] area A.B.C.D spf tree` | ospf6d |
| `display ospfv3 border-routers` | +8 | `show ipv6 ospf6 [vrf <NAME¦all>] border-routers [<A.B.C.D¦detail>]` | ospf6d |
| `display ospfv3` | +5 | `show ipv6 ospf6 [vrf <NAME¦all>] [json]` | ospf6d |
| `display ospfv3 database adv-router <A.B.C.D> linkstate-id <A.B.C.D>` | +23 | `show ipv6 ospf6 [vrf <NAME¦all>] database adv-router A.B.C.D linkstate-id A.B.C.D [<detail¦dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database aggr adv-router <A.B.C.D>` | +2 | `show ipv6 ospf6 [vrf <NAME¦all>] database aggr adv-router A.B.C.D` | ospf6d |
| `display ospfv3 database` | +23 | `show ipv6 ospf6 [vrf <NAME¦all>] database [<detail¦dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database * <A.B.C.D>` | +47 | `show ipv6 ospf6 [vrf <NAME¦all>] database <*¦linkstate-id> A.B.C.D [<detail¦dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database * <A.B.C.D> <A.B.C.D>` | +23 | `show ipv6 ospf6 [vrf <NAME¦all>] database * A.B.C.D A.B.C.D [<detail¦dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database * * <A.B.C.D> detail` | +35 | `show ipv6 ospf6 [vrf <NAME¦all>] database <*¦adv-router> * A.B.C.D <detail¦dump¦internal> [json]` | ospf6d |
| `display ospfv3 database self-originated` | +23 | `show ipv6 ospf6 [vrf <NAME¦all>] database self-originated [<detail¦dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database as-external adv-router <A.B.C.D> linkstate-id <A.B.C.D> <TEXT>` | +26 | `show ipv6 ospf6 [vrf <NAME¦all>] database <router¦network¦inter-prefix¦inter-router¦as-external¦group-membership¦type-7¦link¦intra-prefix> adv-router A.B.C.D linkstate-id A.B.C.D [<dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database as-external <TEXT>` | +26 | `show ipv6 ospf6 [vrf <NAME¦all>] database <router¦network¦inter-prefix¦inter-router¦as-external¦group-membership¦type-7¦link¦intra-prefix> [<detail¦dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database as-external linkstate-id <A.B.C.D> <TEXT>` | +26 | `show ipv6 ospf6 [vrf <NAME¦all>] database <router¦network¦inter-prefix¦inter-router¦as-external¦group-membership¦type-7¦link¦intra-prefix> linkstate-id A.B.C.D [<detail¦dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database as-external <A.B.C.D> <A.B.C.D> <TEXT>` | +26 | `show ipv6 ospf6 [vrf <NAME¦all>] database <router¦network¦inter-prefix¦inter-router¦as-external¦group-membership¦type-7¦link¦intra-prefix> A.B.C.D A.B.C.D [<dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database as-external <A.B.C.D> self-originated <TEXT>` | +26 | `show ipv6 ospf6 [vrf <NAME¦all>] database <router¦network¦inter-prefix¦inter-router¦as-external¦group-membership¦type-7¦link¦intra-prefix> A.B.C.D self-originated [<detail¦dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database as-external self-originated <TEXT>` | +26 | `show ipv6 ospf6 [vrf <NAME¦all>] database <router¦network¦inter-prefix¦inter-router¦as-external¦group-membership¦type-7¦link¦intra-prefix> self-originated [<detail¦dump¦internal>] [json]` | ospf6d |
| `display ospfv3 database as-external self-originated linkstate-id <A.B.C.D> <TEXT>` | +26 | `show ipv6 ospf6 [vrf <NAME¦all>] database <router¦network¦inter-prefix¦inter-router¦as-external¦group-membership¦type-7¦link¦intra-prefix> self-originated linkstate-id A.B.C.D [<detail¦dump¦internal>] [json]` | ospf6d |
| `display ospfv3 summary-address` | +11 | `show ipv6 ospf6 [vrf <NAME¦all>] summary-address [detail$detail] [json]` | ospf6d |
| `display ospfv3 graceful-restart helper` | +3 | `show ipv6 ospf6 graceful-restart helper [detail] [json]` | ospf6d |
| `display ospfv3 interface` | +11 | `show ipv6 ospf6 [vrf <NAME¦all>] interface [IFNAME] [json]` | ospf6d |
| `display ospfv3 interface <IFNAME> prefix` | +47 | `show ipv6 ospf6 [vrf <NAME¦all>] interface IFNAME prefix [< detail ¦<X:X::X:X¦X:X::X:X/M> [<match¦detail>] >] [json]` | ospf6d |
| `display ospfv3 interface prefix` | +47 | `show ipv6 ospf6 [vrf <NAME¦all>] interface prefix [< detail ¦<X:X::X:X¦X:X::X:X/M> [<match¦detail>] >] [json]` | ospf6d |
| `display ospfv3 interface traffic` | +11 | `show ipv6 ospf6 [vrf <NAME¦all>] interface traffic [IFNAME] [json]` | ospf6d |
| `display ospfv3 linkstate router <A.B.C.D>` | +5 | `show ipv6 ospf6 [vrf <NAME¦all>] linkstate <router A.B.C.D¦network A.B.C.D A.B.C.D>` | ospf6d |
| `display ospfv3 linkstate detail` | +2 | `show ipv6 ospf6 [vrf <NAME¦all>] linkstate detail` | ospf6d |
| `display ospfv3 peer` | +17 | `show ipv6 ospf6 [vrf <NAME¦all>] neighbor [<detail¦drchoice>] [json]` | ospf6d |
| `display ospfv3 peer <A.B.C.D>` | +5 | `show ipv6 ospf6 [vrf <NAME¦all>] neighbor A.B.C.D [json]` | ospf6d |
| `display ospfv3 import-route` | +5 | `show ipv6 ospf6 [vrf <NAME¦all>] redistribute [json]` | ospf6d |
| `display ospfv3 route <TEXT>` | +26 | `show ipv6 ospf6 [vrf <NAME¦all>] route [<intra-area¦inter-area¦external-1¦external-2¦X:X::X:X¦X:X::X:X/M¦detail¦summary>] [json]` | ospf6d |
| `display ospfv3 route <PREFIX6> if-match` | +11 | `show ipv6 ospf6 [vrf <NAME¦all>] route X:X::X:X/M <match¦longer> [json]` | ospf6d |
| `display ospfv3 route <PREFIX6> if-match detail` | +5 | `show ipv6 ospf6 [vrf <NAME¦all>] route X:X::X:X/M match detail [json]` | ospf6d |
| `display ospfv3 route external-1 detail` | +23 | `show ipv6 ospf6 [vrf <NAME¦all>] route <intra-area¦inter-area¦external-1¦external-2> detail [json]` | ospf6d |
| `display ospfv3 simulate spf-tree <A.B.C.D> area <A.B.C.D>` | +2 | `show ipv6 ospf6 [vrf <NAME¦all>] simulate spf-tree A.B.C.D area A.B.C.D` | ospf6d |
| `display ospfv3 spf tree` | +5 | `show ipv6 ospf6 [vrf <NAME¦all>] spf tree [json]` | ospf6d |
| `display ospfv3 vrfs` | +1 | `show ipv6 ospf6 vrfs [json]` | ospf6d |
| `display ip ipv6-prefix` | +5 | `show ipv6 prefix-list [WORD [seq$dseq (1-4294967295)$arg]] [json$uj]` | lib |
| `display ip ipv6-prefix detail` | +3 | `show ipv6 prefix-list detail [WORD$prefix-list] [json$uj]` | lib |
| `display ip ipv6-prefix <STRING> <PREFIX6>` | +2 | `show ipv6 prefix-list WORD X:X::X:X/M$prefix [longer$dl¦first-match$dfm]` | lib |
| `display ip ipv6-prefix summary` | +3 | `show ipv6 prefix-list summary [WORD$prefix-list] [json$uj]` | lib |
| `display ipv6 protocol` | +2 | `show ipv6 protocol [vrf <NAME$vrf_name¦all$vrf_all>]` | zebra |
| `display ipv6 nht route-policy` | +2 | `show ipv6 nht route-map [vrf <NAME$vrf_name¦all$vrf_all>]` | zebra |
| `display ripng` | +1 | `show ipv6 ripng [vrf NAME]` | ripngd |
| `display ripng status` | +1 | `show ipv6 ripng [vrf NAME] status` | ripngd |
| `display isis fast-reroute summary` | +8 | `show isis [vrf <NAME¦all>] fast-reroute summary [<level-1¦level-2>]` | isisd |
| `display isis interface <STRING>` | +5 | `show isis [vrf <NAME¦all>] interface WORD [json]` | isisd |
| `display isis interface` | +5 | `show isis [vrf <NAME¦all>] interface [json]` | isisd |
| `display isis interface detail` | +5 | `show isis [vrf <NAME¦all>] interface detail [json]` | isisd |
| `display isis mpls ldp-sync` | +2 | `show isis mpls ldp-sync [interface <INTERFACE¦all>]` | isisd |
| `display isis mpls-te database <TEXT>` | +26 | `show isis [vrf <NAME¦all>] mpls-te database [<vertex [WORD]¦edge [A.B.C.D¦X:X::X:X]¦subnet [A.B.C.D/M¦X:X::X:X/M]>] [detail¦json]` | isisd |
| `display isis mpls-te interface` | +1 | `show isis mpls-te interface [INTERFACE]` | isisd |
| `display isis mpls-te router` | +2 | `show isis [vrf <NAME¦all>] mpls-te router` | isisd |
| `display isis peer <STRING>` | +5 | `show isis [vrf <NAME¦all>] neighbor WORD [json]` | isisd |
| `display isis peer` | +5 | `show isis [vrf <NAME¦all>] neighbor [json]` | isisd |
| `display isis peer detail` | +5 | `show isis [vrf <NAME¦all>] neighbor detail [json]` | isisd |
| `display isis route` | +26 | `show isis [vrf <NAME¦all>] route [<level-1¦level-2>] [<prefix-sid¦backup>]` | isisd |
| `display isis spf-delay-ietf` | +2 | `show isis [vrf <NAME¦all>] spf-delay-ietf` | isisd |
| `display isis summary` | +5 | `show isis [vrf <NAME¦all>] summary [json]` | isisd |
| `display isis topology` | +8 | `show isis [vrf <NAME¦all>] topology [<level-1¦level-2>]` | isisd |
| `display mac acl` |  | `show mac access-list` | lib |
| `display mac acl <STRING>` |  | `show mac access-list ACCESSLIST_MAC_NAME` | lib |
| `display mpls fec` | +2 | `show mpls fec [<A.B.C.D/M¦X:X::X:X/M>]` | zebra |
| `display mpls status` |  | `show mpls status` | zebra |
| `display mpls table` | +1 | `show mpls table [json]` | zebra |
| `display mpls table <16-1048575>` | +1 | `show mpls table (16-1048575) [json]` | zebra |
| `display ip neigh` |  | `show ip neigh` | zebra |
| `display nexthop-group rib` | +45 | `show nexthop-group rib <(0-4294967295)$id¦[singleton <ip$v4¦ipv6$v6>] [<kernel¦zebra¦bgp¦sharp>$type_str] [vrf <NAME$vrf_name¦all$vrf_all>]>` | zebra |
| `display ospfv3 zebra` | +1 | `show ipv6 ospf6 zebra [json]` | ospf6d |
| `display mpls pseudowires` |  | `show mpls pseudowires` | zebra |
| `display mpls pseudowires detail` | +1 | `show mpls pseudowires detail [json]$json` | zebra |
| `display ip ro` | +1 | `show <ip$ipv4¦ipv6$ipv6> ro` | zebra |
| `display <TEXT>` |  | `show < ip$ipv4 <fib$fib¦route> [table <(1-4294967295)$table¦all$table_all>] [vrf <NAME$vrf_name¦all$vrf_all>] [{ tag (1-4294967295) ¦A.B.C.D/M$prefix longer-prefixes ¦supernets-only$supernets_only }] [< <kernel¦connected¦static¦rip¦ospf¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric>$type_str ¦ospf$type_str (1-65535)$ospf_instance_id >] ¦ipv6$ipv6 <fib$fib¦route> [table <(1-4294967295)$table¦all$table_all>] [vrf <NAME$vrf_name¦all$vrf_all>] [{ tag (1-4294967295) ¦X:X::X:X/M$prefix longer-prefixes }] [<kernel¦connected¦static¦ripng¦ospf6¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric>$type_str] > [<json$json¦nexthop-group$ng>]` | zebra |
| `display ip fib <A.B.C.D> <TEXT>` | +47 | `show < ip$ipv4 <fib$fib¦route> [vrf <NAME$vrf_name¦all$vrf_all>] < A.B.C.D$address ¦A.B.C.D/M$prefix > ¦ipv6$ipv6 <fib$fib¦route> [vrf <NAME$vrf_name¦all$vrf_all>] < X:X::X:X$address ¦X:X::X:X/M$prefix > > [json$json] [nexthop-group$ng]` | zebra |
| `display route-policy <STRING> prefix-table` |  | `show route-map RMAP_NAME prefix-table` | lib |
| `display ip routing-table summary` | +47 | `show <ip$ipv4¦ipv6$ipv6> route [vrf <NAME$vrf_name¦all$vrf_all>] summary [table (1-4294967295)$table_id] [prefix$prefix] [json]` | zebra |
| `display ip zebra route dump` | +3 | `show <ip¦ipv6> zebra route dump [vrf VRFNAME]` | zebra |
| `display isis segment-routing node` |  | `show isis segment-routing node` | isisd |
| `display segment-routing srv6 locator` | +1 | `show segment-routing srv6 locator [json]` | zebra |
| `display segment-routing srv6 locator <STRING> detail` | +1 | `show segment-routing srv6 locator NAME detail [json]` | zebra |
| `display version` |  | `show version` | lib |
| `display vpn-instance` |  | `show vrf` | zebra |
| `display vpn-instance vni` | +1 | `show vrf vni [json]` | zebra |
| `reset vnc counters` |  | `clear vnc counters` | bgpd |

## 系统视图 [CPE]

共 214 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `acl <STRING> deny <PREFIX4>` | +11 | `access-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action <A.B.C.D/M$prefix [exact-match$exact]¦any>` | lib |
| `acl <STRING> deny ip any any` | +35 | `access-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action ip <A.B.C.D$src A.B.C.D$src_mask¦host A.B.C.D$src¦any> <A.B.C.D$dst A.B.C.D$dst_mask¦host A.B.C.D$dst¦any>` | lib |
| `acl <STRING> remark <TEXT>` |  | `access-list WORD$name remark LINE...` | lib |
| `acl <STRING> deny <A.B.C.D>` | +11 | `access-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action <[host] A.B.C.D$host¦A.B.C.D$host A.B.C.D$mask>` | lib |
| `allow-reserved-ranges` |  | `allow-reserved-ranges` | lib |
| `zebra nexthop resolve-via-backup` | +1 | `[no] zebra nexthop resolve-via-backup` | zebra |
| `undo bfd` |  | `no bfd` | bfdd |
| `debug bfd distributed` | +1 | `[no] debug bfd distributed` | bfdd |
| `debug bfd network` | +1 | `[no] debug bfd network` | bfdd |
| `debug bfd peer` | +1 | `[no] debug bfd peer` | bfdd |
| `debug bfd zebra` | +1 | `[no] debug bfd zebra` | bfdd |
| `bfd` |  | `bfd` | bfdd |
| `ip as-path-filter <STRING> deny <TEXT>` | +3 | `bgp as-path access-list AS_PATH_FILTER_NAME [seq (0-4294967295)] <deny¦permit> LINE...` | bgpd |
| `bgp community alias <STRING> <STRING>` | +1 | `[no$no] bgp community alias WORD$community ALIAS_NAME$alias_name` | bgpd |
| `ip community-filter <100-500> deny <TEXT>` | +7 | `bgp community-list <(100-500)¦expanded COMMUNITY_LIST_NAME> [seq (0-4294967295)] <deny¦permit> AA:NN...` | bgpd |
| `ip community-filter <1-99> deny <TEXT>` | +7 | `bgp community-list <(1-99)¦standard COMMUNITY_LIST_NAME> [seq (0-4294967295)] <deny¦permit> AA:NN...` | bgpd |
| `ip extcommunity-filter <100-500> deny <TEXT>` | +7 | `bgp extcommunity-list <(100-500)¦expanded EXTCOMMUNITY_LIST_NAME> [seq (0-4294967295)] <deny¦permit> LINE...` | bgpd |
| `ip extcommunity-filter <1-99> deny <TEXT>` | +7 | `bgp extcommunity-list <(1-99)¦standard EXTCOMMUNITY_LIST_NAME> [seq (0-4294967295)] <deny¦permit> AA:NN...` | bgpd |
| `bgp suppress-fib-pending` | +1 | `[no] bgp suppress-fib-pending` | bgpd |
| `bgp update-delay <0-3600>` | +1 | `bgp update-delay (0-3600)$delay [(1-3600)$wait]` | bgpd |
| `bgp graceful-shutdown` |  | `bgp graceful-shutdown` | bgpd |
| `ip large-community-filter <100-500> deny <TEXT>` | +3 | `bgp large-community-list (100-500) [seq (0-4294967295)] <deny¦permit> LINE...` | bgpd |
| `ip large-community-filter expanded <STRING> deny <TEXT>` | +3 | `bgp large-community-list expanded LCOMMUNITY_LIST_NAME [seq (0-4294967295)] <deny¦permit> LINE...` | bgpd |
| `ip large-community-filter standard <STRING> deny <TEXT>` | +3 | `bgp large-community-list standard LCOMMUNITY_LIST_NAME [seq (0-4294967295)] <deny¦permit> AA:BB:CC...` | bgpd |
| `ip large-community-filter <1-99> deny <TEXT>` | +3 | `bgp large-community-list (1-99) [seq (0-4294967295)] <deny¦permit> AA:BB:CC...` | bgpd |
| `bgp local-mac vni <1-16777215> mac <STRING> seq <0-4294967295>` |  | `bgp local-mac vni (1-16777215) mac WORD seq (0-4294967295)` | bgpd |
| `bgp no-rib` |  | `bgp no-rib` | bgpd |
| `bgp session-dscp <0-63>` |  | `bgp session-dscp (0-63)$dscp` | bgpd |
| `bgp route-policy delay-timer <0-600>` |  | `bgp route-map delay-timer (0-600)` | bgpd |
| `configuration database max-transactions <1-100>` |  | `configuration database max-transactions (1-100)$max` | lib |
| `configuration load file <STRING>` | +11 | `configuration load < file [<json$json¦xml$xml> [translate WORD$translator_family]] FILENAME$filename ¦transaction (1-4294967295)$tid > [replace$replace]` | lib |
| `log error-category` | +1 | `[no] log error-category` | lib |
| `log unique-id` | +1 | `[no] log unique-id` | lib |
| `debug all` | +1 | `[no] debug all` | lib |
| `debug bgp bfd` | +1 | `[no] debug bgp bfd` | bgpd |
| `debug bgp evpn mh es` | +3 | `[no$no] debug bgp evpn mh <es$es¦route$rt>` | bgpd |
| `debug memstats-at-exit` | +1 | `[no] debug memstats-at-exit` | lib |
| `debug northbound` | +23 | `[no] debug northbound [< callbacks$cbs [{configuration$cbs_cfg¦state$cbs_state¦rpc$cbs_rpc}] ¦notifications$notifications ¦events$events ¦libyang$libyang >]` | lib |
| `debug ospf6 graceful-restart` | +1 | `[no$no] debug ospf6 graceful-restart` | ospf6d |
| `debug ospf6 lsa aggregation` | +1 | `[no] debug ospf6 lsa aggregation` | ospf6d |
| `debug ospf6 lsa all` | +1 | `[no$no] debug ospf6 lsa all` | ospf6d |
| `debug ospf6 route all` | +9 | `[no$no] debug ospf6 route <all¦table¦intra-area¦inter-area¦memory>` | ospf6d |
| `debug ospf bfd` | +1 | `[no] debug ospf bfd` | ospfd |
| `debug ospf graceful-restart` | +1 | `[no$no] debug ospf graceful-restart` | ospfd |
| `debug resolver` | +1 | `[no] debug resolver` | lib |
| `debug static` | +7 | `[no] debug static [{events$events¦route$route}]` | staticd |
| `debug unique-id <STRING> backtrace` | +1 | `[no] debug unique-id UID backtrace` | lib |
| `debug zebra dplane dpdk` | +3 | `[no$no] debug zebra dplane dpdk [detailed$detail]` | zebra |
| `debug zebra evpn mh es` | +7 | `[no$no] debug zebra evpn mh <es$es¦mac$mac¦neigh$neigh¦nh$nh>` | zebra |
| `debug zebra mlag` | +1 | `[no$no] debug zebra mlag` | zebra |
| `debug zebra neigh` | +1 | `[no$no] debug zebra neigh` | zebra |
| `debug zebra nexthop` | +3 | `[no$no] debug zebra nexthop [detail$detail]` | zebra |
| `debug zebra pseudowires` | +1 | `[no] debug zebra pseudowires` | zebra |
| `vni <1-16777215>` | +1 | `vni (1-16777215)[prefix-routes-only]` | zebra |
| `domainname <STRING>` |  | `domainname WORD` | lib |
| `dump bgp all <STRING>` | +9 | `dump bgp <all¦all-et¦updates¦updates-et¦routes-mrt> PATH [INTERVAL]` | bgpd |
| `XFRR_end_configuration` |  | `XFRR_end_configuration` | lib |
| `evpn mh mac-holdtime <0-86400>` | +1 | `[no$no] evpn mh mac-holdtime (0-86400)$duration` | zebra |
| `evpn mh neigh-holdtime <0-86400>` | +1 | `[no$no] evpn mh neigh-holdtime (0-86400)$duration` | zebra |
| `evpn mh redirect-off` | +1 | `[no$no] evpn mh redirect-off` | zebra |
| `evpn mh startup-delay(0-3600)` | +1 | `[no] evpn mh startup-delay(0-3600)$duration` | zebra |
| `hostname <STRING>` |  | `hostname WORD` | lib |
| `interface <IFNAME>` | +1 | `interface IFNAME [vrf NAME$vrf_name]` | lib |
| `ip forwarding` |  | `ip forwarding` | zebra |
| `ip mroute <PREFIX4> <A.B.C.D>` | +7 | `[no] ip mroute A.B.C.D/M$prefix <A.B.C.D$gate¦INTERFACE$ifname> [(1-255)$distance]` | staticd |
| `ip multicast rpf-lookup-mode longer-prefix` | +4 | `ip multicast rpf-lookup-mode <urib-only¦mrib-only¦mrib-then-urib¦lower-distance¦longer-prefix>` | zebra |
| `ip nht resolve-via-default` |  | `ip nht resolve-via-default` | zebra |
| `ip ip-prefix <STRING> deny <PREFIX4>` | +19 | `ip prefix-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action <any¦A.B.C.D/M$prefix [{ge (0-32)$ge¦le (0-32)$le}]>` | lib |
| `ip ip-prefix <STRING> description <TEXT>` |  | `ip prefix-list WORD$name description LINE...` | lib |
| `ip protocol any route-policy <STRING>` | +13 | `ip protocol <kernel¦connected¦static¦rip¦ospf¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto route-map ROUTE-MAP$rmap` | zebra |
| `ip nht any route-policy <STRING>` | +13 | `ip nht <kernel¦connected¦static¦rip¦ospf¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto route-map ROUTE-MAP$rmap` | zebra |
| `ip route-static <PREFIX4> <A.B.C.D> <IFNAME> <TEXT>` | +7 | `[no] ip route <A.B.C.D/M$prefix¦A.B.C.D$prefix A.B.C.D$mask> A.B.C.D$gate <INTERFACE¦Null0>$ifname [{ tag (1-4294967295) ¦(1-255)$distance ¦vrf NAME ¦label WORD ¦table (1-4294967295) ¦nexthop-vrf NAME ¦onlink$onlink ¦color (1-4294967295) }]` | staticd |
| `ip route-static <PREFIX4> blackhole <TEXT>` | +7 | `[no] ip route <A.B.C.D/M$prefix¦A.B.C.D$prefix A.B.C.D$mask> <reject¦blackhole>$flag [{ tag (1-4294967295) ¦(1-255)$distance ¦vrf NAME ¦label WORD ¦table (1-4294967295) }]` | staticd |
| `ip route-static <PREFIX4> <A.B.C.D> <TEXT>` | +11 | `[no] ip route <A.B.C.D/M$prefix¦A.B.C.D$prefix A.B.C.D$mask> <A.B.C.D$gate¦<INTERFACE¦Null0>$ifname> [{ tag (1-4294967295) ¦(1-255)$distance ¦vrf NAME ¦label WORD ¦table (1-4294967295) ¦nexthop-vrf NAME ¦color (1-4294967295) }]` | staticd |
| `ip router-id <A.B.C.D> vpn-instance <STRING>` |  | `ip router-id A.B.C.D vrf NAME` | zebra |
| `ip router-id <A.B.C.D>` |  | `ip router-id A.B.C.D` | zebra |
| `ip table range <1-4294967295> <1-4294967295>` | +1 | `[no] ip table range (1-4294967295) (1-4294967295)` | zebra |
| `ip import-table <1-252>` | +3 | `ip import-table (1-252) [distance (1-255)] [route-map RMAP_NAME]` | zebra |
| `ipv6 acl <STRING> deny <PREFIX6>` | +11 | `ipv6 access-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action <X:X::X:X/M$prefix [exact-match$exact]¦any>` | lib |
| `ipv6 acl <STRING> remark <TEXT>` |  | `ipv6 access-list WORD$name remark LINE...` | lib |
| `ipv6 forwarding` |  | `ipv6 forwarding` | zebra |
| `ipv6 nht resolve-via-default` |  | `ipv6 nht resolve-via-default` | zebra |
| `ip ipv6-prefix <STRING> deny <PREFIX6>` | +19 | `ipv6 prefix-list WORD$name [seq (1-4294967295)] <deny¦permit>$action <any¦X:X::X:X/M$prefix [{ge (0-128)$ge¦le (0-128)$le}]>` | lib |
| `ip ipv6-prefix <STRING> description <TEXT>` |  | `ipv6 prefix-list WORD$name description LINE...` | lib |
| `ipv6 protocol any route-policy <STRING>` | +12 | `ipv6 protocol <kernel¦connected¦static¦ripng¦ospf6¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto route-map ROUTE-MAP$rmap` | zebra |
| `ipv6 nht any route-policy <STRING>` | +12 | `ipv6 nht <kernel¦connected¦static¦ripng¦ospf6¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto route-map ROUTE-MAP$rmap` | zebra |
| `ipv6 route-static <PREFIX6> <X:X::X:X> <IFNAME> <TEXT>` | +7 | `[no] ipv6 route X:X::X:X/M$prefix [from X:X::X:X/M] X:X::X:X$gate <INTERFACE¦Null0>$ifname [{ tag (1-4294967295) ¦(1-255)$distance ¦vrf NAME ¦label WORD ¦table (1-4294967295) ¦nexthop-vrf NAME ¦onlink$onlink ¦color (1-4294967295) }]` | staticd |
| `ipv6 route-static <PREFIX6> blackhole <TEXT>` | +7 | `[no] ipv6 route X:X::X:X/M$prefix [from X:X::X:X/M] <reject¦blackhole>$flag [{ tag (1-4294967295) ¦(1-255)$distance ¦vrf NAME ¦label WORD ¦table (1-4294967295) }]` | staticd |
| `ipv6 route-static <PREFIX6> <IFNAME> <TEXT>` | +11 | `[no] ipv6 route X:X::X:X/M$prefix [from X:X::X:X/M] <X:X::X:X$gate¦<INTERFACE¦Null0>$ifname> [{ tag (1-4294967295) ¦(1-255)$distance ¦vrf NAME ¦label WORD ¦table (1-4294967295) ¦nexthop-vrf NAME ¦color (1-4294967295) }]` | staticd |
| `ipv6 router-id <X:X::X:X> vpn-instance <STRING>` |  | `ipv6 router-id X:X::X:X vrf NAME` | zebra |
| `ipv6 router-id <X:X::X:X>` |  | `ipv6 router-id X:X::X:X` | zebra |
| `key chain <STRING>` |  | `key chain WORD` | lib |
| `log commands` | +1 | `[no] log commands` | lib |
| `log filter-text <STRING>` | +1 | `[no] log filter-text WORD$filter` | lib |
| `log immediate-mode` | +1 | `[no] log immediate-mode` | lib |
| `mac acl <STRING> deny <STRING>` | +7 | `mac access-list ACCESSLIST_MAC_NAME$name [seq (1-4294967295)$seq] <deny¦permit>$action <X:X:X:X:X:X$mac¦any>` | lib |
| `mac acl <STRING> remark <TEXT>` |  | `mac access-list ACCESSLIST_MAC_NAME$name remark LINE...` | lib |
| `mpls label bind <PREFIX4> <16-1048575>` | +5 | `mpls label bind <A.B.C.D/M¦X:X::X:X/M> <(16-1048575)¦implicit-null¦explicit-null>` | zebra |
| `mpls label global-block <16-1048575> <16-1048575>` |  | `mpls label global-block (16-1048575) (16-1048575)` | zebra |
| `mpls lsp <16-1048575> <A.B.C.D> <16-1048575>` | +5 | `mpls lsp (16-1048575) <A.B.C.D¦X:X::X:X> <(16-1048575)¦explicit-null¦implicit-null>` | zebra |
| `nexthop-group <STRING>` |  | `nexthop-group NHGNAME` | lib |
| `zebra nexthop kernel enable` | +1 | `[no] zebra nexthop kernel enable` | zebra |
| `undo acl <STRING>` |  | `no access-list WORD$name` | lib |
| `undo acl <STRING> deny <PREFIX4>` | +11 | `no access-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action <A.B.C.D/M$prefix [exact-match$exact]¦any>` | lib |
| `undo acl <STRING> deny ip any any` | +35 | `no access-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action ip <A.B.C.D$src A.B.C.D$src_mask¦host A.B.C.D$src¦any> <A.B.C.D$dst A.B.C.D$dst_mask¦host A.B.C.D$dst¦any>` | lib |
| `undo acl <STRING> remark` |  | `no access-list WORD$name remark` | lib |
| `undo acl <STRING> remark <TEXT>` |  | `no access-list WORD$name remark LINE...` | lib |
| `undo acl <STRING> deny <A.B.C.D>` | +11 | `no access-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action <[host] A.B.C.D$host¦A.B.C.D$host A.B.C.D$mask>` | lib |
| `undo allow-reserved-ranges` |  | `no allow-reserved-ranges` | lib |
| `undo ip as-path-filter <STRING>` |  | `no bgp as-path access-list AS_PATH_FILTER_NAME` | bgpd |
| `undo ip as-path-filter <STRING> deny <TEXT>` | +3 | `no bgp as-path access-list AS_PATH_FILTER_NAME [seq (0-4294967295)] <deny¦permit> LINE...` | bgpd |
| `undo ip community-filter <100-500> deny <TEXT>` | +7 | `no bgp community-list <(100-500)¦expanded COMMUNITY_LIST_NAME> [seq (0-4294967295)] <deny¦permit> AA:NN...` | bgpd |
| `undo ip community-filter <100-500>` | +1 | `no bgp community-list <(100-500)¦expanded COMMUNITY_LIST_NAME>` | bgpd |
| `undo ip community-filter <1-99> deny <TEXT>` | +7 | `no bgp community-list <(1-99)¦standard COMMUNITY_LIST_NAME> [seq (0-4294967295)] <deny¦permit> AA:NN...` | bgpd |
| `undo ip community-filter <1-99>` | +1 | `no bgp community-list <(1-99)¦standard COMMUNITY_LIST_NAME>` | bgpd |
| `undo ip extcommunity-filter <100-500> deny <TEXT>` | +7 | `no bgp extcommunity-list <(100-500)¦expanded EXTCOMMUNITY_LIST_NAME> [seq (0-4294967295)] <deny¦permit> LINE...` | bgpd |
| `undo ip extcommunity-filter <100-500>` | +1 | `no bgp extcommunity-list <(100-500)¦expanded EXTCOMMUNITY_LIST_NAME>` | bgpd |
| `undo ip extcommunity-filter <1-99> deny <TEXT>` | +7 | `no bgp extcommunity-list <(1-99)¦standard EXTCOMMUNITY_LIST_NAME> [seq (0-4294967295)] <deny¦permit> AA:NN...` | bgpd |
| `undo ip extcommunity-filter <1-99>` | +1 | `no bgp extcommunity-list <(1-99)¦standard EXTCOMMUNITY_LIST_NAME>` | bgpd |
| `undo bgp update-delay` | +2 | `no bgp update-delay [(0-3600) [(1-3600)]]` | bgpd |
| `undo bgp graceful-shutdown` |  | `no bgp graceful-shutdown` | bgpd |
| `undo ip large-community-filter <1-99>` | +2 | `no bgp large-community-list <(1-99)¦(100-500)¦LCOMMUNITY_LIST_NAME>` | bgpd |
| `undo ip large-community-filter <100-500> deny <TEXT>` | +3 | `no bgp large-community-list (100-500) [seq (0-4294967295)] <deny¦permit> LINE...` | bgpd |
| `undo ip large-community-filter expanded <STRING>` |  | `no bgp large-community-list expanded LCOMMUNITY_LIST_NAME` | bgpd |
| `undo ip large-community-filter expanded <STRING> deny <TEXT>` | +3 | `no bgp large-community-list expanded LCOMMUNITY_LIST_NAME [seq (0-4294967295)] <deny¦permit> LINE...` | bgpd |
| `undo ip large-community-filter standard <STRING>` |  | `no bgp large-community-list standard LCOMMUNITY_LIST_NAME` | bgpd |
| `undo ip large-community-filter standard <STRING> deny <TEXT>` | +3 | `no bgp large-community-list standard LCOMMUNITY_LIST_NAME [seq (0-4294967295)] <deny¦permit> AA:AA:NN...` | bgpd |
| `undo ip large-community-filter <1-99> deny <TEXT>` | +3 | `no bgp large-community-list (1-99) [seq (0-4294967295)] <deny¦permit> AA:AA:NN...` | bgpd |
| `undo bgp local-mac vni <1-16777215> mac <STRING>` |  | `no bgp local-mac vni (1-16777215) mac WORD` | bgpd |
| `undo bgp no-rib` |  | `no bgp no-rib` | bgpd |
| `bgp send-extra-data zebra` | +1 | `[no] bgp send-extra-data zebra` | bgpd |
| `undo bgp session-dscp` | +1 | `no bgp session-dscp [(0-63)]` | bgpd |
| `undo bgp route-policy delay-timer` | +1 | `no bgp route-map delay-timer [(0-600)]` | bgpd |
| `undo vni <1-16777215>` | +1 | `no vni (1-16777215)[prefix-routes-only]` | zebra |
| `undo domainname` | +1 | `no domainname [DOMAINNAME]` | lib |
| `undo dump bgp all` | +14 | `no dump bgp <all¦all-et¦updates¦updates-et¦routes-mrt> [PATH [INTERVAL]]` | bgpd |
| `undo hostname` | +1 | `no hostname [HOSTNAME]` | lib |
| `undo interface <IFNAME>` | +1 | `no interface IFNAME [vrf NAME$vrf_name]` | lib |
| `undo ip forwarding` |  | `no ip forwarding` | zebra |
| `undo ip multicast rpf-lookup-mode` | +5 | `no ip multicast rpf-lookup-mode [<urib-only¦mrib-only¦mrib-then-urib¦lower-distance¦longer-prefix>]` | zebra |
| `undo ip nht resolve-via-default` |  | `no ip nht resolve-via-default` | zebra |
| `undo ip ip-prefix <STRING>` |  | `no ip prefix-list WORD$name` | lib |
| `undo ip ip-prefix <STRING> deny <PREFIX4>` | +19 | `no ip prefix-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action <any¦A.B.C.D/M$prefix [{ge (0-32)¦le (0-32)}]>` | lib |
| `undo ip ip-prefix <STRING> description` |  | `no ip prefix-list WORD$name description` | lib |
| `undo ip ip-prefix <STRING> description <TEXT>` |  | `no ip prefix-list WORD$name description LINE...` | lib |
| `undo ip ip-prefix <STRING> seq <1-4294967295>` |  | `no ip prefix-list WORD$name seq (1-4294967295)$seq` | lib |
| `undo ip protocol any` | +27 | `no ip protocol <kernel¦connected¦static¦rip¦ospf¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto [route-map ROUTE-MAP$rmap]` | zebra |
| `undo ip nht any route-policy` | +27 | `no ip nht <kernel¦connected¦static¦rip¦ospf¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto route-map [ROUTE-MAP$rmap]` | zebra |
| `undo ip router-id` | +1 | `no ip router-id [A.B.C.D vrf NAME]` | zebra |
| `undo ip router-id <A.B.C.D>` |  | `no ip router-id [A.B.C.D]` | zebra |
| `undo ip import-table <1-252>` | +3 | `no ip import-table (1-252) [distance (1-255)] [route-map NAME]` | zebra |
| `undo ipv6 acl <STRING>` |  | `no ipv6 access-list WORD$name` | lib |
| `undo ipv6 acl <STRING> deny <PREFIX6>` | +11 | `no ipv6 access-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action <X:X::X:X/M$prefix [exact-match$exact]¦any>` | lib |
| `undo ipv6 acl <STRING> remark` |  | `no ipv6 access-list WORD$name remark` | lib |
| `undo ipv6 acl <STRING> remark <TEXT>` |  | `no ipv6 access-list ACCESSLIST6_NAME$name remark LINE...` | lib |
| `undo ipv6 forwarding` |  | `no ipv6 forwarding` | zebra |
| `undo ipv6 nht resolve-via-default` |  | `no ipv6 nht resolve-via-default` | zebra |
| `undo ip ipv6-prefix <STRING>` |  | `no ipv6 prefix-list WORD$name` | lib |
| `undo ip ipv6-prefix <STRING> deny <PREFIX6>` | +19 | `no ipv6 prefix-list WORD$name [seq (1-4294967295)$seq] <deny¦permit>$action <any¦X:X::X:X/M$prefix [{ge (0-128)$ge¦le (0-128)$le}]>` | lib |
| `undo ip ipv6-prefix <STRING> description` |  | `no ipv6 prefix-list WORD$name description` | lib |
| `undo ip ipv6-prefix <STRING> description <TEXT>` |  | `no ipv6 prefix-list WORD$name description LINE...` | lib |
| `undo ip ipv6-prefix <STRING> seq <1-4294967295>` |  | `no ipv6 prefix-list WORD$name seq (1-4294967295)$seq` | lib |
| `undo ipv6 protocol any` | +25 | `no ipv6 protocol <kernel¦connected¦static¦ripng¦ospf6¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto [route-map ROUTE-MAP$rmap]` | zebra |
| `undo ipv6 nht any` | +25 | `no ipv6 nht <kernel¦connected¦static¦ripng¦ospf6¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto [route-map ROUTE-MAP$rmap]` | zebra |
| `undo ipv6 router-id` | +1 | `no ipv6 router-id [X:X::X:X vrf NAME]` | zebra |
| `undo ipv6 router-id <X:X::X:X>` |  | `no ipv6 router-id [X:X::X:X]` | zebra |
| `undo key chain <STRING>` |  | `no key chain WORD` | lib |
| `undo mac acl <STRING>` |  | `no mac access-list ACCESSLIST_MAC_NAME$name` | lib |
| `undo mac acl <STRING> deny <STRING>` | +7 | `no mac access-list ACCESSLIST_MAC_NAME$name [seq (1-4294967295)$seq] <deny¦permit>$action <X:X:X:X:X:X$mac¦any>` | lib |
| `undo mac acl <STRING> remark` |  | `no mac access-list ACCESSLIST_MAC_NAME$name remark` | lib |
| `undo mac acl <STRING> remark <TEXT>` |  | `no mac access-list ACCESSLIST_MAC_NAME$name remark LINE...` | lib |
| `undo mpls label bind <PREFIX4>` | +5 | `no mpls label bind <A.B.C.D/M¦X:X::X:X/M> [<(16-1048575)¦implicit-null>]` | zebra |
| `undo mpls label global-block` | +1 | `no mpls label global-block [(16-1048575) (16-1048575)]` | zebra |
| `undo mpls lsp <16-1048575>` |  | `no mpls lsp (16-1048575)` | zebra |
| `undo mpls lsp <16-1048575> <A.B.C.D>` | +1 | `no mpls lsp (16-1048575) <A.B.C.D¦X:X::X:X>` | zebra |
| `undo mpls lsp <16-1048575> <A.B.C.D> <16-1048575>` | +5 | `no mpls lsp (16-1048575) <A.B.C.D¦X:X::X:X> <(16-1048575)¦explicit-null¦implicit-null>` | zebra |
| `undo nexthop-group <STRING>` |  | `no nexthop-group NHGNAME` | lib |
| `undo pseudowire <IFNAME>` |  | `no pseudowire IFNAME` | zebra |
| `undo route-policy <STRING>` |  | `no route-map RMAP_NAME$name` | lib |
| `undo route-policy <STRING> deny <1-65535>` | +1 | `no route-map RMAP_NAME$name <deny¦permit>$action (1-65535)$sequence` | lib |
| `undo bgp` | +3 | `no router bgp [(1-4294967295)$instasn [<view¦vrf> VIEWVRFNAME]]` | bgpd |
| `undo router-id` | +1 | `no router-id [A.B.C.D vrf NAME]` | zebra |
| `undo router-id <A.B.C.D>` |  | `no router-id [A.B.C.D]` | zebra |
| `undo isis <STRING>` | +1 | `no router isis WORD$tag [vrf NAME$vrf_name]` | isisd |
| `undo router openfabric <STRING>` |  | `no router openfabric WORD` | isisd |
| `undo ospfv3` | +1 | `no router ospf6 [vrf NAME]` | ospf6d |
| `undo ospf` | +3 | `no router ospf [{(1-65535)¦vrf NAME}]` | ospfd |
| `undo rip` | +1 | `no router rip [vrf NAME]` | ripd |
| `undo ripng` | +1 | `no router ripng [vrf NAME]` | ripngd |
| `undo vpn-instance <STRING>` |  | `no vrf NAME` | lib |
| `pbr nexthop-resolve` | +1 | `[no$no] pbr nexthop-resolve` | zebra |
| `zebra nexthop proto only` | +1 | `[no] zebra nexthop proto only` | zebra |
| `pseudowire <IFNAME>` |  | `pseudowire IFNAME` | zebra |
| `ip nht hide-backup-events` | +1 | `[no] ip nht hide-backup-events` | zebra |
| `route-policy <STRING> deny <1-65535>` | +1 | `route-map RMAP_NAME$name <deny¦permit>$action (1-65535)$sequence` | lib |
| `route-policy <STRING> optimization` | +1 | `[no] route-map RMAP_NAME$name optimization` | lib |
| `bgp` | +3 | `router bgp [(1-4294967295)$instasn [<view¦vrf> VIEWVRFNAME]]` | bgpd |
| `router-id <A.B.C.D> vpn-instance <STRING>` |  | `router-id A.B.C.D vrf NAME` | zebra |
| `router-id <A.B.C.D>` |  | `router-id A.B.C.D` | zebra |
| `isis <STRING>` | +1 | `router isis WORD$tag [vrf NAME$vrf_name]` | isisd |
| `router openfabric <STRING>` |  | `router openfabric WORD` | isisd |
| `ospfv3` | +1 | `router ospf6 [vrf NAME]` | ospf6d |
| `ospf` | +3 | `router ospf [{(1-65535)¦vrf NAME}]` | ospfd |
| `rip` | +1 | `router rip [vrf NAME]` | ripd |
| `ripng` | +1 | `router ripng [vrf NAME]` | ripngd |
| `segment-routing` |  | `segment-routing` | zebra |
| `service cputime-stats` | +1 | `[no] service cputime-stats` | lib |
| `service cputime-warning <1-4294967295>` | +1 | `[no] service cputime-warning (1-4294967295)` | lib |
| `service walltime-warning <1-4294967295>` | +1 | `[no] service walltime-warning (1-4294967295)` | lib |
| `XFRR_start_configuration` |  | `XFRR_start_configuration` | lib |
| `vpn-instance <STRING>` |  | `vrf NAME` | lib |
| `yang module-translator load <STRING>` |  | `yang module-translator load FILENAME$filename` | lib |
| `yang module-translator unload <STRING>` |  | `yang module-translator unload WORD$translator_family` | lib |
| `zebra nexthop-group keep <1-3600>` | +1 | `[no] zebra nexthop-group keep (1-3600)` | zebra |

## 接口视图 [CPE-GE0/0/0]

共 221 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `bandwidth <1-100000>` |  | `bandwidth (1-100000)` | zebra |
| `openfabric topology ipv4-mgmt` | +6 | `openfabric topology <standard¦ipv4-mgmt¦ipv6-unicast¦ipv4-multicast¦ipv6-multicast¦ipv6-mgmt¦ipv6-dstsrc>` | isisd |
| `isis topology ipv4-mgmt` | +15 | `[no] isis topology<standard¦ipv4-unicast¦ipv4-mgmt¦ipv6-unicast¦ipv4-multicast¦ipv6-multicast¦ipv6-mgmt¦ipv6-dstsrc>$topology` | isisd |
| `openfabric csnp-interval <1-600>` |  | `openfabric csnp-interval (1-600)` | isisd |
| `isis csnp-interval <1-600>` | +2 | `isis csnp-interval (1-600)$intv [level-1¦level-2]$level` | isisd |
| `description <TEXT>` |  | `description LINE...` | lib |
| `ipv6 router openfabric <STRING>` |  | `ipv6 router openfabric WORD` | isisd |
| `isis ipv6 enable <STRING>` |  | `ipv6 router isis WORD$tag` | isisd |
| `isis ipv6 enable <STRING> vpn-instance <STRING>` |  | `ipv6 router isis WORD$tag vrf NAME$vrf_name` | isisd |
| `ip address <PREFIX4>` |  | `ip address A.B.C.D/M` | zebra |
| `ip address <PREFIX4> label <TEXT>` |  | `ip address A.B.C.D/M label LINE` | zebra |
| `ip address <A.B.C.D> peer <PREFIX4>` |  | `ip address A.B.C.D peer A.B.C.D/M` | zebra |
| `ip irdp address <A.B.C.D> preference <0-2147483647>` |  | `ip irdp address A.B.C.D preference (0-2147483647)` | zebra |
| `ip irdp broadcast` |  | `ip irdp broadcast` | zebra |
| `ip irdp debug disable` |  | `ip irdp debug disable` | zebra |
| `ip irdp debug messages` |  | `ip irdp debug messages` | zebra |
| `ip irdp debug misc` |  | `ip irdp debug misc` | zebra |
| `ip irdp debug packet` |  | `ip irdp debug packet` | zebra |
| `ip irdp holdtime <0-9000>` |  | `ip irdp holdtime (0-9000)` | zebra |
| `ip irdp maxadvertinterval <4-1800>` |  | `ip irdp maxadvertinterval (4-1800)` | zebra |
| `ip irdp minadvertinterval <3-1800>` |  | `ip irdp minadvertinterval (3-1800)` | zebra |
| `ip irdp multicast` |  | `ip irdp multicast` | zebra |
| `ip irdp preference <0-2147483647>` |  | `ip irdp preference (0-2147483647)` | zebra |
| `ip irdp shutdown` |  | `ip irdp shutdown` | zebra |
| `ospf area <0-4294967295>` | +7 | `ip ospf [(1-65535)] area <A.B.C.D¦(0-4294967295)> [A.B.C.D]` | ospfd |
| `ospf authentication` | +1 | `ip ospf authentication [A.B.C.D]` | ospfd |
| `ospf authentication message-digest` | +3 | `ip ospf authentication <null¦message-digest> [A.B.C.D]` | ospfd |
| `ospf authentication-key <STRING>` | +1 | `ip ospf authentication-key AUTH_KEY [A.B.C.D]` | ospfd |
| `ospf bfd` |  | `ip ospf bfd` | ospfd |
| `ospf bfd <2-255> <50-60000> <50-60000>` |  | `ip ospf bfd (2-255) (50-60000) (50-60000)` | ospfd |
| `ospf bfd profile <STRING>` |  | `ip ospf bfd profile BFDPROF` | ospfd |
| `ospf cost <1-65535>` | +1 | `ip ospf cost (1-65535) [A.B.C.D]` | ospfd |
| `ospf dead-interval <1-65535>` | +1 | `ip ospf dead-interval (1-65535) [A.B.C.D]` | ospfd |
| `ospf dead-interval minimal hello-multiplier <1-10>` | +1 | `ip ospf dead-interval minimal hello-multiplier (1-10) [A.B.C.D]` | ospfd |
| `ospf hello-interval <1-65535>` | +1 | `ip ospf hello-interval (1-65535) [A.B.C.D]` | ospfd |
| `ospf message-digest-key <1-255> md5 <STRING>` | +1 | `ip ospf message-digest-key (1-255) md5 KEY [A.B.C.D]` | ospfd |
| `ospf mtu-ignore` | +1 | `ip ospf mtu-ignore [A.B.C.D]` | ospfd |
| `ospf network broadcast` | +4 | `ip ospf network <broadcast¦non-broadcast¦point-to-multipoint¦point-to-point [dmvpn]>` | ospfd |
| `ospf passive` | +1 | `ip ospf passive [A.B.C.D]` | ospfd |
| `ospf priority <0-255>` | +1 | `ip ospf priority (0-255) [A.B.C.D]` | ospfd |
| `ospf retransmit-interval <1-65535>` | +1 | `ip ospf retransmit-interval (1-65535) [A.B.C.D]` | ospfd |
| `ospf transmit-delay <1-65535>` | +1 | `ip ospf transmit-delay (1-65535) [A.B.C.D]` | ospfd |
| `ip rip authentication key-chain <TEXT>` |  | `ip rip authentication key-chain LINE$keychain` | ripd |
| `ip rip authentication mode md5` | +3 | `ip rip authentication mode <md5$mode [auth-length <rfc¦old-ripd>$auth_length]¦text$mode>` | ripd |
| `ip rip authentication string <TEXT>` |  | `ip rip authentication string LINE$password` | ripd |
| `ip rip receive version` | +4 | `ip rip receive version <{1$v1¦2$v2}¦none>` | ripd |
| `ip rip send version` | +4 | `ip rip send version <{1$v1¦2$v2}¦none>` | ripd |
| `ip rip split-horizon` | +3 | `[no] ip rip split-horizon [poisoned-reverse$poisoned_reverse]` | ripd |
| `ip rip v2-broadcast` | +1 | `[no] ip rip v2-broadcast` | ripd |
| `ip router openfabric <STRING>` |  | `ip router openfabric WORD` | isisd |
| `isis enable <STRING>` |  | `ip router isis WORD$tag` | isisd |
| `isis enable <STRING> vpn-instance <STRING>` |  | `ip router isis WORD$tag vrf NAME$vrf_name` | isisd |
| `ipv6 address <PREFIX6>` |  | `ipv6 address X:X::X:X/M` | zebra |
| `ipv6 nd adv-interval-option` |  | `ipv6 nd adv-interval-option` | zebra |
| `ipv6 nd dnssl <STRING>` | +2 | `ipv6 nd dnssl SUFFIX [<(0-4294967295)¦infinite>]` | zebra |
| `ipv6 nd home-agent-config-flag` |  | `ipv6 nd home-agent-config-flag` | zebra |
| `ipv6 nd home-agent-lifetime <0-65520>` |  | `ipv6 nd home-agent-lifetime (0-65520)` | zebra |
| `ipv6 nd home-agent-preference <0-65535>` |  | `ipv6 nd home-agent-preference (0-65535)` | zebra |
| `ipv6 nd managed-config-flag` |  | `ipv6 nd managed-config-flag` | zebra |
| `ipv6 nd mtu <1-65535>` |  | `ipv6 nd mtu (1-65535)` | zebra |
| `ipv6 nd other-config-flag` |  | `ipv6 nd other-config-flag` | zebra |
| `ipv6 nd prefix <PREFIX6>` | +29 | `ipv6 nd prefix X:X::X:X/M [<(0-4294967295)¦infinite> <(0-4294967295)¦infinite>] [<router-address¦off-link [no-autoconfig]¦no-autoconfig [off-link]>]` | zebra |
| `ipv6 nd ra-fast-retrans` |  | `ipv6 nd ra-fast-retrans` | zebra |
| `ipv6 nd ra-hop-limit <0-255>` |  | `ipv6 nd ra-hop-limit (0-255)$hopcount` | zebra |
| `ipv6 nd ra-interval <1-1800>` |  | `ipv6 nd ra-interval (1-1800)` | zebra |
| `ipv6 nd ra-interval msec <70-1800000>` |  | `ipv6 nd ra-interval msec (70-1800000)` | zebra |
| `ipv6 nd ra-lifetime <0-9000>` |  | `ipv6 nd ra-lifetime (0-9000)` | zebra |
| `ipv6 nd ra-retrans-interval <0-4294967295>` |  | `ipv6 nd ra-retrans-interval (0-4294967295)$interval` | zebra |
| `ipv6 nd rdnss <X:X::X:X>` | +2 | `ipv6 nd rdnss X:X::X:X [<(0-4294967295)¦infinite>]` | zebra |
| `ipv6 nd reachable-time <1-3600000>` |  | `ipv6 nd reachable-time (1-3600000)` | zebra |
| `ipv6 nd router-preference high` | +2 | `ipv6 nd router-preference <high¦medium¦low>` | zebra |
| `ipv6 nd suppress-ra` |  | `ipv6 nd suppress-ra` | zebra |
| `ospfv3 advertise ip-prefix <STRING>` |  | `ipv6 ospf6 advertise prefix-list WORD` | ospf6d |
| `ospfv3 area <0-4294967295>` | +1 | `ipv6 ospf6 area <A.B.C.D¦(0-4294967295)>` | ospf6d |
| `ospfv3 bfd` | +1 | `ipv6 ospf6 bfd [profile BFDPROF]` | ospf6d |
| `ospfv3 bfd <2-255> <50-60000> <50-60000>` |  | `ipv6 ospf6 bfd (2-255) (50-60000) (50-60000)` | ospf6d |
| `ospfv3 cost <1-65535>` |  | `ipv6 ospf6 cost (1-65535)` | ospf6d |
| `ospfv3 dead-interval <1-65535>` |  | `ipv6 ospf6 dead-interval (1-65535)` | ospf6d |
| `ospfv3 hello-interval <1-65535>` |  | `ipv6 ospf6 hello-interval (1-65535)` | ospf6d |
| `ospfv3 ifmtu <1-65535>` |  | `ipv6 ospf6 ifmtu (1-65535)` | ospf6d |
| `ospfv3 instance-id <0-255>` |  | `ipv6 ospf6 instance-id (0-255)` | ospf6d |
| `ospfv3 authentication key-id <1-65535> hash-algo hmac-sha-1 key <STRING>` | +4 | `ipv6 ospf6 authentication key-id (1-65535) hash-algo <md5¦hmac-sha-1¦hmac-sha-256¦hmac-sha-384¦hmac-sha-512> key WORD` | ospf6d |
| `ospfv3 authentication keychain <STRING>` |  | `ipv6 ospf6 authentication keychain KEYCHAIN_NAME` | ospf6d |
| `ospfv3 mtu-ignore` |  | `ipv6 ospf6 mtu-ignore` | ospf6d |
| `ospfv3 network broadcast` | +1 | `ipv6 ospf6 network <broadcast¦point-to-point>` | ospf6d |
| `ospfv3 passive` |  | `ipv6 ospf6 passive` | ospf6d |
| `ospfv3 priority <0-255>` |  | `ipv6 ospf6 priority (0-255)` | ospf6d |
| `ospfv3 retransmit-interval <1-65535>` |  | `ipv6 ospf6 retransmit-interval (1-65535)` | ospf6d |
| `ospfv3 transmit-delay <1-3600>` |  | `ipv6 ospf6 transmit-delay (1-3600)` | ospf6d |
| `ipv6 ripng split-horizon` | +3 | `[no] ipv6 ripng split-horizon [poisoned-reverse$poisoned_reverse]` | ripngd |
| `openfabric bfd` |  | `openfabric bfd` | isisd |
| `isis bfd` | +1 | `[no] isis bfd` | isisd |
| `isis bfd profile <STRING>` | +1 | `[no] isis bfd profile BFDPROF$profile` | isisd |
| `isis circuit-type level-1` | +2 | `isis circuit-type <level-1¦level-1-2¦level-2-only>$type` | isisd |
| `openfabric hello-interval <1-600>` |  | `openfabric hello-interval (1-600)` | isisd |
| `isis hello-interval <1-600>` | +2 | `isis hello-interval [level-1¦level-2]$level (1-600)$intv` | isisd |
| `openfabric hello-multiplier <2-100>` |  | `openfabric hello-multiplier (2-100)` | isisd |
| `isis hello-multiplier <2-100>` | +2 | `isis hello-multiplier [level-1¦level-2]$level (2-100)$mult` | isisd |
| `isis hello padding` | +1 | `[no] isis hello padding` | isisd |
| `isis fast-reroute lfa` | +5 | `[no] isis fast-reroute lfa [level-1¦level-2]$level` | isisd |
| `isis fast-reroute lfa exclude interface <IFNAME>` | +5 | `[no] isis fast-reroute lfa [level-1¦level-2]$level exclude interface IFNAME$ifname` | isisd |
| `openfabric metric <0-16777215>` |  | `openfabric metric (0-16777215)` | isisd |
| `isis metric <0-16777215>` | +2 | `isis metric [level-1¦level-2]$level (0-16777215)$met` | isisd |
| `isis mpls ldp-sync` | +1 | `[no] isis mpls ldp-sync` | isisd |
| `isis mpls ldp-sync holddown <0-10000>` |  | `isis mpls ldp-sync holddown (0-10000)` | isisd |
| `isis circuit-type p2p` | +1 | `[no] isis network point-to-point` | isisd |
| `openfabric passive` |  | `openfabric passive` | isisd |
| `isis passive` | +1 | `[no] isis passive` | isisd |
| `openfabric password md5 <STRING>` | +1 | `openfabric password <md5¦clear> WORD` | isisd |
| `isis password md5 <STRING>` | +1 | `isis password <md5¦clear>$type WORD$pwd` | isisd |
| `isis priority <0-127>` | +2 | `isis priority (0-127)$prio [level-1¦level-2]$level` | isisd |
| `isis fast-reroute remote-lfa tunnel mpls-ldp` | +5 | `[no] isis fast-reroute remote-lfa tunnel mpls-ldp [level-1¦level-2]$level` | isisd |
| `isis fast-reroute remote-lfa maximum-metric <1-16777215>` | +5 | `[no] isis fast-reroute remote-lfa maximum-metric (1-16777215)$metric [level-1¦level-2]$level` | isisd |
| `isis three-way-handshake` | +1 | `[no] isis three-way-handshake` | isisd |
| `isis fast-reroute ti-lfa` | +17 | `[no] isis fast-reroute ti-lfa [level-1¦level-2]$level [node-protection$node_protection [link-fallback$link_fallback]]` | isisd |
| `link-params` |  | `link-params` | zebra |
| `link-detect` |  | `link-detect` | zebra |
| `mpls bgp forwarding` | +1 | `[no$no] mpls bgp forwarding` | bgpd |
| `mpls enable` | +1 | `[no] mpls enable` | zebra |
| `ospf mpls ldp-sync` |  | `ip ospf mpls ldp-sync` | ospfd |
| `ospf mpls ldp-sync holddown <0-10000>` |  | `ip ospf mpls ldp-sync holddown (0-10000)` | ospfd |
| `multicast` |  | `multicast` | zebra |
| `undo bandwidth` | +1 | `no bandwidth [(1-100000)]` | zebra |
| `undo openfabric topology ipv4-mgmt` | +6 | `no openfabric topology <standard¦ipv4-mgmt¦ipv6-unicast¦ipv4-multicast¦ipv6-multicast¦ipv6-mgmt¦ipv6-dstsrc>` | isisd |
| `undo openfabric csnp-interval` | +1 | `no openfabric csnp-interval [(1-600)]` | isisd |
| `undo isis csnp-interval` | +5 | `no isis csnp-interval [(1-600)] [level-1¦level-2]$level` | isisd |
| `undo description` |  | `no description` | lib |
| `undo ip address <PREFIX4>` |  | `no ip address A.B.C.D/M` | zebra |
| `undo ip address <PREFIX4> label <TEXT>` |  | `no ip address A.B.C.D/M label LINE` | zebra |
| `undo ip address <A.B.C.D> peer <PREFIX4>` |  | `no ip address A.B.C.D peer A.B.C.D/M` | zebra |
| `undo ip irdp address <A.B.C.D> preference <0-2147483647>` |  | `no ip irdp address A.B.C.D preference (0-2147483647)` | zebra |
| `undo ip irdp` |  | `no ip irdp` | zebra |
| `undo ip irdp shutdown` |  | `no ip irdp shutdown` | zebra |
| `undo ospf area` | +9 | `no ip ospf [(1-65535)] area [<A.B.C.D¦(0-4294967295)> [A.B.C.D]]` | ospfd |
| `undo ospf authentication` | +1 | `no ip ospf authentication [A.B.C.D]` | ospfd |
| `undo ospf authentication message-digest` | +3 | `no ip ospf authentication <null¦message-digest> [A.B.C.D]` | ospfd |
| `undo ospf authentication-key` | +2 | `no ip ospf authentication-key [AUTH_KEY [A.B.C.D]]` | ospfd |
| `undo ospf bfd` |  | `no ip ospf bfd` | ospfd |
| `undo ospf bfd profile` | +1 | `no ip ospf bfd profile [BFDPROF]` | ospfd |
| `undo ospf cost` | +3 | `no ip ospf cost [(1-65535)] [A.B.C.D]` | ospfd |
| `undo ospf dead-interval` | +4 | `no ip ospf dead-interval [<(1-65535)¦minimal hello-multiplier (1-10)> [A.B.C.D]]` | ospfd |
| `undo ospf hello-interval` | +2 | `no ip ospf hello-interval [(1-65535) [A.B.C.D]]` | ospfd |
| `undo ospf message-digest-key <1-255>` | +3 | `no ip ospf message-digest-key (1-255) [md5 KEY] [A.B.C.D]` | ospfd |
| `undo ospf mtu-ignore` | +1 | `no ip ospf mtu-ignore [A.B.C.D]` | ospfd |
| `undo ospf network` | +4 | `no ip ospf network [<broadcast¦non-broadcast¦point-to-multipoint¦point-to-point>]` | ospfd |
| `undo ospf passive` | +1 | `no ip ospf passive [A.B.C.D]` | ospfd |
| `undo ospf priority` | +2 | `no ip ospf priority [(0-255) [A.B.C.D]]` | ospfd |
| `undo ospf retransmit-interval` | +3 | `no ip ospf retransmit-interval [(1-65535)] [A.B.C.D]` | ospfd |
| `undo ospf transmit-delay` | +3 | `no ip ospf transmit-delay [(1-65535)] [A.B.C.D]` | ospfd |
| `undo ip rip authentication key-chain` | +1 | `no ip rip authentication key-chain [LINE]` | ripd |
| `undo ip rip authentication mode` | +4 | `no ip rip authentication mode [<md5 [auth-length <rfc¦old-ripd>]¦text>]` | ripd |
| `undo ip rip authentication string` | +1 | `no ip rip authentication string [LINE]` | ripd |
| `undo ip rip receive version` | +4 | `no ip rip receive version [<{1¦2}¦none>]` | ripd |
| `undo ip rip send version` | +4 | `no ip rip send version [<{1¦2}¦none>]` | ripd |
| `undo ip router openfabric <STRING>` | +1 | `no <ip¦ipv6> router openfabric WORD` | isisd |
| `undo isis enable` | +3 | `no <ip¦ipv6>$ip router isis [WORD]$tag` | isisd |
| `undo isis enable <STRING> vpn-instance <STRING>` | +1 | `no <ip¦ipv6>$ip router isis WORD$tag vrf NAME$vrf_name` | isisd |
| `undo ipv6 address <PREFIX6>` |  | `no ipv6 address X:X::X:X/M` | zebra |
| `undo ipv6 nd adv-interval-option` |  | `no ipv6 nd adv-interval-option` | zebra |
| `undo ipv6 nd dnssl <STRING>` | +2 | `no ipv6 nd dnssl SUFFIX [<(0-4294967295)¦infinite>]` | zebra |
| `undo ipv6 nd home-agent-config-flag` |  | `no ipv6 nd home-agent-config-flag` | zebra |
| `undo ipv6 nd home-agent-lifetime` | +1 | `no ipv6 nd home-agent-lifetime [(0-65520)]` | zebra |
| `undo ipv6 nd home-agent-preference` | +1 | `no ipv6 nd home-agent-preference [(0-65535)]` | zebra |
| `undo ipv6 nd managed-config-flag` |  | `no ipv6 nd managed-config-flag` | zebra |
| `undo ipv6 nd mtu` | +1 | `no ipv6 nd mtu [(1-65535)]` | zebra |
| `undo ipv6 nd other-config-flag` |  | `no ipv6 nd other-config-flag` | zebra |
| `undo ipv6 nd prefix <PREFIX6>` | +29 | `no ipv6 nd prefix X:X::X:X/M [<(0-4294967295)¦infinite> <(0-4294967295)¦infinite>] [<router-address¦off-link [no-autoconfig]¦no-autoconfig [off-link]>]` | zebra |
| `undo ipv6 nd ra-fast-retrans` |  | `no ipv6 nd ra-fast-retrans` | zebra |
| `undo ipv6 nd ra-hop-limit` | +1 | `no ipv6 nd ra-hop-limit [(0-255)]` | zebra |
| `undo ipv6 nd ra-interval` | +2 | `no ipv6 nd ra-interval [<(1-1800)¦msec (1-1800000)>]` | zebra |
| `undo ipv6 nd ra-lifetime` | +1 | `no ipv6 nd ra-lifetime [(0-9000)]` | zebra |
| `undo ipv6 nd ra-retrans-interval` | +1 | `no ipv6 nd ra-retrans-interval [(0-4294967295)]` | zebra |
| `undo ipv6 nd rdnss <X:X::X:X>` | +2 | `no ipv6 nd rdnss X:X::X:X [<(0-4294967295)¦infinite>]` | zebra |
| `undo ipv6 nd reachable-time` | +1 | `no ipv6 nd reachable-time [(1-3600000)]` | zebra |
| `undo ipv6 nd router-preference` | +3 | `no ipv6 nd router-preference [<high¦medium¦low>]` | zebra |
| `undo ipv6 nd suppress-ra` |  | `no ipv6 nd suppress-ra` | zebra |
| `undo ospfv3 advertise ip-prefix` | +1 | `no ipv6 ospf6 advertise prefix-list [WORD]` | ospf6d |
| `undo ospfv3 area` | +2 | `no ipv6 ospf6 area [<A.B.C.D¦(0-4294967295)>]` | ospf6d |
| `undo ospfv3 bfd` |  | `no ipv6 ospf6 bfd` | ospf6d |
| `undo ospfv3 bfd profile` | +1 | `no ipv6 ospf6 bfd profile [BFDPROF]` | ospf6d |
| `undo ospfv3 cost` | +1 | `no ipv6 ospf6 cost [(1-65535)]` | ospf6d |
| `undo ospfv3 dead-interval` | +1 | `no ipv6 ospf6 dead-interval [(1-65535)]` | ospf6d |
| `undo ospfv3 hello-interval` | +1 | `no ipv6 ospf6 hello-interval [(1-65535)]` | ospf6d |
| `undo ospfv3 ifmtu` | +1 | `no ipv6 ospf6 ifmtu [(1-65535)]` | ospf6d |
| `undo ospfv3 instance-id` | +1 | `no ipv6 ospf6 instance-id [(0-255)]` | ospf6d |
| `undo ospfv3 authentication key-id` | +5 | `no ipv6 ospf6 authentication key-id [(1-65535) hash-algo <md5¦hmac-sha-1¦hmac-sha-256¦hmac-sha-384¦hmac-sha-512> key WORD]` | ospf6d |
| `undo ospfv3 authentication keychain` | +1 | `no ipv6 ospf6 authentication keychain [KEYCHAIN_NAME]` | ospf6d |
| `undo ospfv3 mtu-ignore` |  | `no ipv6 ospf6 mtu-ignore` | ospf6d |
| `undo ospfv3 network` | +2 | `no ipv6 ospf6 network [<broadcast¦point-to-point>]` | ospf6d |
| `undo ospfv3 passive` |  | `no ipv6 ospf6 passive` | ospf6d |
| `undo ospfv3 priority` | +1 | `no ipv6 ospf6 priority [(0-255)]` | ospf6d |
| `undo ospfv3 retransmit-interval` | +1 | `no ipv6 ospf6 retransmit-interval [(1-65535)]` | ospf6d |
| `undo ospfv3 transmit-delay` | +1 | `no ipv6 ospf6 transmit-delay [(1-3600)]` | ospf6d |
| `undo openfabric bfd` |  | `no openfabric bfd` | isisd |
| `undo isis circuit-type` | +3 | `no isis circuit-type [level-1¦level-1-2¦level-2-only]` | isisd |
| `undo openfabric hello-interval` | +1 | `no openfabric hello-interval [(1-600)]` | isisd |
| `undo isis hello-interval` | +5 | `no isis hello-interval [level-1¦level-2]$level [(1-600)]` | isisd |
| `undo openfabric hello-multiplier` | +1 | `no openfabric hello-multiplier [(2-100)]` | isisd |
| `undo isis hello-multiplier` | +5 | `no isis hello-multiplier [level-1¦level-2]$level [(2-100)]` | isisd |
| `undo openfabric metric` | +1 | `no openfabric metric [(0-16777215)]` | isisd |
| `undo isis metric` | +5 | `no isis metric [level-1¦level-2]$level [(0-16777215)]` | isisd |
| `undo isis mpls ldp-sync holddown` | +1 | `no isis mpls ldp-sync holddown [<(1-10000)>]` | isisd |
| `undo openfabric passive` |  | `no openfabric passive` | isisd |
| `undo openfabric password` | +2 | `no openfabric password [<md5¦clear> WORD]` | isisd |
| `undo isis password` | +2 | `no isis password [<md5¦clear> WORD]` | isisd |
| `undo isis priority` | +5 | `no isis priority [(0-127)] [level-1¦level-2]$level` | isisd |
| `undo link-detect` |  | `no link-detect` | zebra |
| `undo ospf mpls ldp-sync` |  | `no ip ospf mpls ldp-sync` | ospfd |
| `undo ospf mpls ldp-sync holddown` | +1 | `no ip ospf mpls ldp-sync holddown [<(1-10000)>]` | ospfd |
| `undo multicast` |  | `no multicast` | zebra |
| `undo openfabric psnp-interval` | +1 | `no openfabric psnp-interval [(1-120)]` | isisd |
| `undo isis psnp-interval` | +5 | `no isis psnp-interval [(1-120)] [level-1¦level-2]$level` | isisd |
| `undo shutdown` |  | `no shutdown` | zebra |
| `openfabric psnp-interval <1-120>` |  | `openfabric psnp-interval (1-120)` | isisd |
| `isis psnp-interval <1-120>` | +2 | `isis psnp-interval (1-120)$intv [level-1¦level-2]$level` | isisd |
| `shutdown` |  | `shutdown` | zebra |
| `evpn mh bypass` | +1 | `[no] evpn mh bypass` | zebra |
| `evpn mh es-id` | +5 | `[no$no] evpn mh es-id [(1-16777215)$es_lid ¦ NAME$esi_str]` | zebra |
| `evpn mh es-df-pref` | +3 | `[no$no] evpn mh es-df-pref [(1-65535)$df_pref]` | zebra |
| `evpn mh es-sys-mac` | +3 | `[no$no] evpn mh es-sys-mac [X:X:X:X:X:X$mac]` | zebra |
| `evpn mh uplink` | +1 | `[no] evpn mh uplink` | zebra |

## VPN 实例视图 [CPE-vpn-instance-X]

共 29 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `ip nht resolve-via-default` |  | `ip nht resolve-via-default` | zebra |
| `ip protocol any route-policy <STRING>` | +13 | `ip protocol <kernel¦connected¦static¦rip¦ospf¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto route-map ROUTE-MAP$rmap` | zebra |
| `ip nht any route-policy <STRING>` | +13 | `ip nht <kernel¦connected¦static¦rip¦ospf¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto route-map ROUTE-MAP$rmap` | zebra |
| `ip route-static <PREFIX4> <A.B.C.D> <IFNAME> <TEXT>` | +7 | `[no] ip route <A.B.C.D/M$prefix¦A.B.C.D$prefix A.B.C.D$mask> A.B.C.D$gate <INTERFACE¦Null0>$ifname [{ tag (1-4294967295) ¦(1-255)$distance ¦label WORD ¦table (1-4294967295) ¦nexthop-vrf NAME ¦onlink$onlink ¦color (1-4294967295) }]` | staticd |
| `ip route-static <PREFIX4> blackhole <TEXT>` | +7 | `[no] ip route <A.B.C.D/M$prefix¦A.B.C.D$prefix A.B.C.D$mask> <reject¦blackhole>$flag [{ tag (1-4294967295) ¦(1-255)$distance ¦label WORD ¦table (1-4294967295) }]` | staticd |
| `ip route-static <PREFIX4> <A.B.C.D> <TEXT>` | +11 | `[no] ip route <A.B.C.D/M$prefix¦A.B.C.D$prefix A.B.C.D$mask> <A.B.C.D$gate¦<INTERFACE¦Null0>$ifname> [{ tag (1-4294967295) ¦(1-255)$distance ¦label WORD ¦table (1-4294967295) ¦nexthop-vrf NAME ¦color (1-4294967295) }]` | staticd |
| `ip router-id <A.B.C.D>` |  | `ip router-id A.B.C.D` | zebra |
| `ip table range <1-4294967295> <1-4294967295>` | +1 | `[no] ip table range (1-4294967295) (1-4294967295)` | zebra |
| `ipv6 nht resolve-via-default` |  | `ipv6 nht resolve-via-default` | zebra |
| `ipv6 protocol any route-policy <STRING>` | +12 | `ipv6 protocol <kernel¦connected¦static¦ripng¦ospf6¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto route-map ROUTE-MAP$rmap` | zebra |
| `ipv6 nht any route-policy <STRING>` | +12 | `ipv6 nht <kernel¦connected¦static¦ripng¦ospf6¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto route-map ROUTE-MAP$rmap` | zebra |
| `ipv6 route-static <PREFIX6> <X:X::X:X> <IFNAME> <TEXT>` | +7 | `[no] ipv6 route X:X::X:X/M$prefix [from X:X::X:X/M] X:X::X:X$gate <INTERFACE¦Null0>$ifname [{ tag (1-4294967295) ¦(1-255)$distance ¦label WORD ¦table (1-4294967295) ¦nexthop-vrf NAME ¦onlink$onlink ¦color (1-4294967295) }]` | staticd |
| `ipv6 route-static <PREFIX6> blackhole <TEXT>` | +7 | `[no] ipv6 route X:X::X:X/M$prefix [from X:X::X:X/M] <reject¦blackhole>$flag [{ tag (1-4294967295) ¦(1-255)$distance ¦label WORD ¦table (1-4294967295) }]` | staticd |
| `ipv6 route-static <PREFIX6> <IFNAME> <TEXT>` | +11 | `[no] ipv6 route X:X::X:X/M$prefix [from X:X::X:X/M] <X:X::X:X$gate¦<INTERFACE¦Null0>$ifname> [{ tag (1-4294967295) ¦(1-255)$distance ¦label WORD ¦table (1-4294967295) ¦nexthop-vrf NAME ¦color (1-4294967295) }]` | staticd |
| `ipv6 router-id <X:X::X:X>` |  | `ipv6 router-id X:X::X:X` | zebra |
| `undo ip nht resolve-via-default` |  | `no ip nht resolve-via-default` | zebra |
| `undo ip protocol any` | +27 | `no ip protocol <kernel¦connected¦static¦rip¦ospf¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto [route-map ROUTE-MAP$rmap]` | zebra |
| `undo ip nht any route-policy` | +27 | `no ip nht <kernel¦connected¦static¦rip¦ospf¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto route-map [ROUTE-MAP$rmap]` | zebra |
| `undo ip router-id` | +1 | `no ip router-id [A.B.C.D]` | zebra |
| `undo ipv6 nht resolve-via-default` |  | `no ipv6 nht resolve-via-default` | zebra |
| `undo ipv6 protocol any` | +25 | `no ipv6 protocol <kernel¦connected¦static¦ripng¦ospf6¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto [route-map ROUTE-MAP$rmap]` | zebra |
| `undo ipv6 nht any` | +25 | `no ipv6 nht <kernel¦connected¦static¦ripng¦ospf6¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric¦any> $proto [route-map ROUTE-MAP$rmap]` | zebra |
| `undo ipv6 router-id` | +1 | `no ipv6 router-id [X:X::X:X]` | zebra |
| `undo router-id` | +1 | `no router-id [A.B.C.D]` | zebra |
| `undo netns` | +1 | `no netns [NAME]` | zebra |
| `undo vni <1-16777215>` | +1 | `no vni (1-16777215)[prefix-routes-only]` | zebra |
| `router-id <A.B.C.D>` |  | `router-id A.B.C.D` | zebra |
| `netns <STRING>` |  | `netns NAME$netns_name` | zebra |
| `vni <1-16777215>` | +1 | `vni (1-16777215)[prefix-routes-only]` | zebra |

## BGP 视图 [CPE-bgp]

共 300 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `l2vpn-family evpn` |  | `address-family l2vpn evpn` | bgpd |
| `address-family ipv4` | +5 | `address-family ipv4 [<unicast¦multicast¦vpn¦labeled-unicast¦flowspec>]` | bgpd |
| `address-family ipv6` | +5 | `address-family ipv6 [<unicast¦multicast¦vpn¦labeled-unicast¦flowspec>]` | bgpd |
| `aggregate-address <PREFIX4> <TEXT>` | +3 | `[no] aggregate-address <A.B.C.D/M$prefix¦A.B.C.D$addr A.B.C.D$mask> [{as-set$as_set_s¦summary-only$summary_only¦route-map RMAP_NAME$rmap_name¦origin <egp¦igp¦incomplete>$origin_s¦matching-MED-only$match_med¦suppress-map RMAP_NAME$suppress_map}]` | bgpd |
| `bgp hard-administrative-reset` | +1 | `[no$no] bgp hard-administrative-reset` | bgpd |
| `bgp allow-martian-nexthop` | +1 | `[no]$no bgp allow-martian-nexthop` | bgpd |
| `bgp always-compare-med` |  | `bgp always-compare-med` | bgpd |
| `bgp bestpath as-path confed` |  | `bgp bestpath as-path confed` | bgpd |
| `bgp bestpath as-path ignore` |  | `bgp bestpath as-path ignore` | bgpd |
| `bgp bestpath as-path multipath-relax` | +2 | `bgp bestpath as-path multipath-relax [<as-set¦no-as-set>]` | bgpd |
| `bgp bestpath bandwidth default-weight-for-missing` | +2 | `bgp bestpath bandwidth <ignore¦skip-missing¦default-weight-for-missing>$bw_cfg` | bgpd |
| `bgp bestpath compare-routerid` |  | `bgp bestpath compare-routerid` | bgpd |
| `bgp bestpath med confed` | +3 | `bgp bestpath med <confed [missing-as-worst]¦missing-as-worst [confed]>` | bgpd |
| `bgp bestpath peer-type multipath-relax` |  | `bgp bestpath peer-type multipath-relax` | bgpd |
| `bgp client-to-client reflection` |  | `bgp client-to-client reflection` | bgpd |
| `bgp cluster-id <1-4294967295>` | +1 | `bgp cluster-id <A.B.C.D¦(1-4294967295)>` | bgpd |
| `coalesce-time <0-4294967295>` |  | `coalesce-time (0-4294967295)` | bgpd |
| `bgp conditional-advertisement timer <5-240>` | +1 | `[no$no] bgp conditional-advertisement timer (5-240)$period` | bgpd |
| `bgp confederation identifier <1-4294967295>` |  | `bgp confederation identifier (1-4294967295)` | bgpd |
| `bgp confederation peers <TEXT>` |  | `bgp confederation peers (1-4294967295)...` | bgpd |
| `bgp dampening` | +2 | `bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `undo bgp dampening` | +2 | `no bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `bgp default ipv4-flowspec` | +21 | `[no] bgp default <ipv4-unicast¦ipv4-multicast¦ipv4-vpn¦ipv4-labeled-unicast¦ipv4-flowspec¦ipv6-unicast¦ipv6-multicast¦ipv6-vpn¦ipv6-labeled-unicast¦ipv6-flowspec¦l2vpn-evpn>$afi_safi` | bgpd |
| `bgp default local-preference <0-4294967295>` |  | `bgp default local-preference (0-4294967295)` | bgpd |
| `bgp default show-hostname` |  | `bgp default show-hostname` | bgpd |
| `bgp default show-nexthop-hostname` |  | `bgp default show-nexthop-hostname` | bgpd |
| `bgp default shutdown` | +1 | `[no] bgp default shutdown` | bgpd |
| `bgp default subgroup-pkt-queue-max <20-100>` |  | `bgp default subgroup-pkt-queue-max (20-100)` | bgpd |
| `bgp deterministic-med` |  | `bgp deterministic-med` | bgpd |
| `bgp disable-ebgp-connected-route-check` |  | `bgp disable-ebgp-connected-route-check` | bgpd |
| `preference bgp <1-255> <1-255> <1-255>` |  | `distance bgp (1-255) (1-255) (1-255)` | bgpd |
| `preference <1-255> <PREFIX4> <STRING>` |  | `distance (1-255) A.B.C.D/M WORD` | bgpd |
| `preference <1-255> <PREFIX4>` |  | `distance (1-255) A.B.C.D/M` | bgpd |
| `bgp ebgp-requires-policy` |  | `bgp ebgp-requires-policy` | bgpd |
| `bgp fast-convergence` |  | `bgp fast-convergence` | bgpd |
| `bgp fast-external-failover` |  | `bgp fast-external-failover` | bgpd |
| `bgp graceful-restart` |  | `bgp graceful-restart` | bgpd |
| `bgp graceful-restart-disable` |  | `bgp graceful-restart-disable` | bgpd |
| `bgp graceful-restart disable-eor` |  | `bgp graceful-restart disable-eor` | bgpd |
| `bgp graceful-restart notification` | +1 | `[no$no] bgp graceful-restart notification` | bgpd |
| `bgp graceful-restart preserve-fw-state` |  | `bgp graceful-restart preserve-fw-state` | bgpd |
| `bgp graceful-restart restart-time <0-4095>` |  | `bgp graceful-restart restart-time (0-4095)` | bgpd |
| `bgp graceful-restart rib-stale-time <1-3600>` |  | `bgp graceful-restart rib-stale-time (1-3600)` | bgpd |
| `bgp graceful-restart select-defer-time <0-3600>` |  | `bgp graceful-restart select-defer-time (0-3600)` | bgpd |
| `bgp graceful-restart stalepath-time <1-4095>` |  | `bgp graceful-restart stalepath-time (1-4095)` | bgpd |
| `bgp graceful-shutdown` |  | `bgp graceful-shutdown` | bgpd |
| `bgp listen limit <1-65535>` |  | `bgp listen limit (1-65535)` | bgpd |
| `bgp listen range <PREFIX4> peer-group <STRING>` | +1 | `bgp listen range <A.B.C.D/M¦X:X::X:X/M> peer-group PGNAME` | bgpd |
| `bgp long-lived-graceful-restart stale-time <1-4294967295>` |  | `bgp long-lived-graceful-restart stale-time (1-4294967295)` | bgpd |
| `bgp log-neighbor-changes` |  | `bgp log-neighbor-changes` | bgpd |
| `bgp max-med administrative` |  | `bgp max-med administrative` | bgpd |
| `bgp max-med administrative <0-4294967295>` |  | `bgp max-med administrative (0-4294967295)` | bgpd |
| `bgp max-med on-startup <5-86400>` | +1 | `bgp max-med on-startup (5-86400) [(0-4294967295)]` | bgpd |
| `maximum-paths <1-64>` |  | `maximum-paths (1-64)` | bgpd |
| `maximum-paths ibgp <1-64> equal-cluster-length` |  | `maximum-paths ibgp (1-64) equal-cluster-length` | bgpd |
| `maximum-paths ibgp <1-64>` |  | `maximum-paths ibgp (1-64)` | bgpd |
| `bgp minimum-holdtime <1-65535>` |  | `bgp minimum-holdtime (1-65535)` | bgpd |
| `peer <A.B.C.D> graceful-restart-disable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> graceful-restart-disable` | bgpd |
| `peer <A.B.C.D> graceful-restart-helper` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> graceful-restart-helper` | bgpd |
| `peer <A.B.C.D> graceful-restart` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> graceful-restart` | bgpd |
| `network <A.B.C.D> <TEXT>` | +5 | `[no] network <A.B.C.D/M$prefix¦A.B.C.D$address [mask A.B.C.D$netmask]> [{route-map RMAP_NAME$map_name¦label-index (0-1048560)$label_index¦ backdoor$backdoor}]` | bgpd |
| `bgp network import-check` |  | `bgp network import-check` | bgpd |
| `bgp network import-check exact` |  | `bgp network import-check exact` | bgpd |
| `import-route babel` | +12 | `redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric>` | bgpd |
| `import-route babel metric <0-4294967295>` | +12 | `redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> metric (0-4294967295)` | bgpd |
| `import-route babel metric <0-4294967295> route-policy <STRING>` | +12 | `redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> metric (0-4294967295) route-map RMAP_NAME` | bgpd |
| `import-route ospf <1-65535>` | +1 | `redistribute <ospf¦table> (1-65535)` | bgpd |
| `import-route ospf <1-65535> metric <0-4294967295>` | +1 | `redistribute <ospf¦table> (1-65535) metric (0-4294967295)` | bgpd |
| `import-route ospf <1-65535> metric <0-4294967295> route-policy <STRING>` | +1 | `redistribute <ospf¦table> (1-65535) metric (0-4294967295) route-map RMAP_NAME` | bgpd |
| `import-route ospf <1-65535> route-policy <STRING>` | +1 | `redistribute <ospf¦table> (1-65535) route-map RMAP_NAME` | bgpd |
| `import-route ospf <1-65535> route-policy <STRING> metric <0-4294967295>` | +1 | `redistribute <ospf¦table> (1-65535) route-map RMAP_NAME metric (0-4294967295)` | bgpd |
| `import-route babel route-policy <STRING>` | +12 | `redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> route-map RMAP_NAME` | bgpd |
| `import-route babel route-policy <STRING> metric <0-4294967295>` | +12 | `redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> route-map RMAP_NAME metric (0-4294967295)` | bgpd |
| `bgp reject-as-sets` |  | `bgp reject-as-sets` | bgpd |
| `router-id <A.B.C.D>` |  | `bgp router-id A.B.C.D` | bgpd |
| `read-quanta <1-10>` | +1 | `[no] read-quanta (1-10)$quanta` | bgpd |
| `bgp route-reflector allow-outbound-policy` |  | `bgp route-reflector allow-outbound-policy` | bgpd |
| `segment-routing srv6` |  | `segment-routing srv6` | bgpd |
| `bgp route-policy delay-timer <0-600>` |  | `bgp route-map delay-timer (0-600)` | bgpd |
| `bgp shutdown` |  | `bgp shutdown` | bgpd |
| `bgp shutdown message <TEXT>` |  | `bgp shutdown message MSG...` | bgpd |
| `bgp suppress-duplicates` |  | `bgp suppress-duplicates` | bgpd |
| `bgp suppress-fib-pending` | +1 | `[no] bgp suppress-fib-pending` | bgpd |
| `table-map <STRING>` |  | `table-map WORD` | bgpd |
| `timer bgp <0-65535> <0-65535>` |  | `timers bgp (0-65535) (0-65535)` | bgpd |
| `update-delay <0-3600>` | +1 | `update-delay (0-3600)$delay [(1-3600)$wait]` | bgpd |
| `write-quanta <1-64>` | +1 | `[no] write-quanta (1-64)$quanta` | bgpd |
| `bmp mirror buffer-limit <0-4294967294>` |  | `bmp mirror buffer-limit (0-4294967294)` | bgpd |
| `bmp targets <STRING>` |  | `bmp targets BMPTARGETS` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> addpath-tx-all-paths` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `peer <A.B.C.D> advertisement-interval <0-600>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> advertisement-interval (0-600)` | bgpd |
| `peer <A.B.C.D> advertise-map <STRING> exist-map <STRING>` | +11 | `[no$no] neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor advertise-map RMAP_NAME$advertise_str <exist-map¦non-exist-map>$exist RMAP_NAME$condition_str` | bgpd |
| `peer <A.B.C.D> allow-as-loop` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `peer <A.B.C.D> as-override` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `peer <A.B.C.D> sender-as-path-loop-detection` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor sender-as-path-loop-detection` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> bfd check-control-plane-failure` | +5 | `[no] neighbor <A.B.C.D¦X:X::X:X¦WORD> bfd check-control-plane-failure` | bgpd |
| `peer <A.B.C.D> bfd` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> bfd` | bgpd |
| `peer <A.B.C.D> bfd <2-255> <50-60000> <50-60000>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> bfd (2-255) (50-60000) (50-60000)` | bgpd |
| `peer <A.B.C.D> bfd profile <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> bfd profile BFDPROF` | bgpd |
| `peer <A.B.C.D> capability dynamic` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> capability dynamic` | bgpd |
| `peer <A.B.C.D> capability extended-nexthop` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> capability extended-nexthop` | bgpd |
| `peer <A.B.C.D> capability orf ip-prefix both` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `peer <A.B.C.D> default-route-advertise` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate` | bgpd |
| `peer <A.B.C.D> default-route-advertise route-policy <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate route-map RMAP_NAME` | bgpd |
| `peer <A.B.C.D> description <TEXT>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> description LINE...` | bgpd |
| `peer <A.B.C.D> disable-connected-check` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> <disable-connected-check¦enforce-multihop>` | bgpd |
| `peer <A.B.C.D> disable-link-bw-encoding-ieee` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-link-bw-encoding-ieee` | bgpd |
| `peer <A.B.C.D> distribute-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> dont-capability-negotiate` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> dont-capability-negotiate` | bgpd |
| `peer <A.B.C.D> ebgp-max-hop` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> ebgp-multihop` | bgpd |
| `peer <A.B.C.D> ebgp-max-hop <1-255>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> ebgp-multihop (1-255)` | bgpd |
| `peer <A.B.C.D> enforce-first-as` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> enforce-first-as` | bgpd |
| `peer <A.B.C.D> extended-optional-parameters` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> extended-optional-parameters` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> interface <STRING>` | +1 | `neighbor <A.B.C.D¦X:X::X:X> interface WORD` | bgpd |
| `peer <STRING> interface` | +1 | `neighbor WORD interface [peer-group PGNAME]` | bgpd |
| `peer <STRING> interface as-number <1-4294967295>` | +2 | `neighbor WORD interface remote-as <(1-4294967295)¦internal¦external>` | bgpd |
| `peer <STRING> interface v6only` | +1 | `neighbor WORD interface v6only [peer-group PGNAME]` | bgpd |
| `peer <STRING> interface v6only as-number <1-4294967295>` | +2 | `neighbor WORD interface v6only remote-as <(1-4294967295)¦internal¦external>` | bgpd |
| `peer <A.B.C.D> local-as <1-4294967295>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> local-as (1-4294967295)` | bgpd |
| `peer <A.B.C.D> local-as <1-4294967295> no-prepend` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> local-as (1-4294967295) no-prepend` | bgpd |
| `peer <A.B.C.D> local-as <1-4294967295> no-prepend replace-as` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> local-as (1-4294967295) no-prepend replace-as` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) [force]` | bgpd |
| `peer <A.B.C.D> maximum-prefix-out <1-4294967295>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out (1-4294967295)` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) warning-only [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) warning-only [force]` | bgpd |
| `peer <A.B.C.D> next-hop-local all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `peer <A.B.C.D> next-hop-local force` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `peer <A.B.C.D> next-hop-local` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `peer <A.B.C.D> override-capability` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> override-capability` | bgpd |
| `peer <A.B.C.D> passive` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> passive` | bgpd |
| `peer <A.B.C.D> password <TEXT>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> password LINE` | bgpd |
| `peer <STRING> peer-group` |  | `neighbor WORD peer-group` | bgpd |
| `peer <A.B.C.D> port <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> port (0-65535)` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> as-number <1-4294967295>` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remote-as <(1-4294967295)¦internal¦external>` | bgpd |
| `peer <A.B.C.D> remove-private-AS all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `peer <A.B.C.D> local-role customer` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> local-role <provider¦rs-server¦rs-client¦customer¦peer>` | bgpd |
| `peer <A.B.C.D> local-role customer strict-mode` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> local-role <provider¦rs-server¦rs-client¦customer¦peer> strict-mode` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> advertise-community` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `peer <A.B.C.D> advertise-community all` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `peer <A.B.C.D> peer-group <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `peer <A.B.C.D> shutdown` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> shutdown` | bgpd |
| `peer <A.B.C.D> shutdown message <TEXT>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> shutdown message MSG...` | bgpd |
| `peer <A.B.C.D> shutdown rtt <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> shutdown rtt (1-65535) [count (1-255)]` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `peer <A.B.C.D> solo` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> solo` | bgpd |
| `peer <A.B.C.D> strict-capability-match` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> strict-capability-match` | bgpd |
| `peer <A.B.C.D> tcp-mss <1-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> tcp-mss (1-65535)` | bgpd |
| `peer <A.B.C.D> timer <0-65535> <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> timers (0-65535) (0-65535)` | bgpd |
| `peer <A.B.C.D> timer connect <1-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> timers connect (1-65535)` | bgpd |
| `peer <A.B.C.D> timer delayopen <1-240>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor timers delayopen (1-240)$interval` | bgpd |
| `peer <A.B.C.D> ttl-security hops <1-254>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> ttl-security hops (1-254)` | bgpd |
| `peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `peer <A.B.C.D> connect-interface <A.B.C.D>` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> update-source <A.B.C.D¦X:X::X:X¦WORD>` | bgpd |
| `peer <A.B.C.D> weight <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> weight (0-65535)` | bgpd |
| `undo auto-summary` |  | `no auto-summary` | bgpd |
| `undo bgp always-compare-med` |  | `no bgp always-compare-med` | bgpd |
| `undo bgp bestpath as-path confed` |  | `no bgp bestpath as-path confed` | bgpd |
| `undo bgp bestpath as-path ignore` |  | `no bgp bestpath as-path ignore` | bgpd |
| `undo bgp bestpath as-path multipath-relax` | +2 | `no bgp bestpath as-path multipath-relax [<as-set¦no-as-set>]` | bgpd |
| `undo bgp bestpath bandwidth` | +3 | `no bgp bestpath bandwidth [<ignore¦skip-missing¦default-weight-for-missing>$bw_cfg]` | bgpd |
| `undo bgp bestpath compare-routerid` |  | `no bgp bestpath compare-routerid` | bgpd |
| `undo bgp bestpath med confed` | +3 | `no bgp bestpath med <confed [missing-as-worst]¦missing-as-worst [confed]>` | bgpd |
| `undo bgp bestpath peer-type multipath-relax` |  | `no bgp bestpath peer-type multipath-relax` | bgpd |
| `undo bgp client-to-client reflection` |  | `no bgp client-to-client reflection` | bgpd |
| `undo bgp cluster-id` | +2 | `no bgp cluster-id [<A.B.C.D¦(1-4294967295)>]` | bgpd |
| `undo coalesce-time <0-4294967295>` |  | `no coalesce-time (0-4294967295)` | bgpd |
| `undo bgp confederation identifier` | +1 | `no bgp confederation identifier [(1-4294967295)]` | bgpd |
| `undo bgp confederation peers <TEXT>` |  | `no bgp confederation peers (1-4294967295)...` | bgpd |
| `undo bgp default local-preference` | +1 | `no bgp default local-preference [(0-4294967295)]` | bgpd |
| `undo bgp default show-hostname` |  | `no bgp default show-hostname` | bgpd |
| `undo bgp default show-nexthop-hostname` |  | `no bgp default show-nexthop-hostname` | bgpd |
| `undo bgp default subgroup-pkt-queue-max` | +1 | `no bgp default subgroup-pkt-queue-max [(20-100)]` | bgpd |
| `undo bgp deterministic-med` |  | `no bgp deterministic-med` | bgpd |
| `undo bgp disable-ebgp-connected-route-check` |  | `no bgp disable-ebgp-connected-route-check` | bgpd |
| `undo preference bgp` | +1 | `no distance bgp [(1-255) (1-255) (1-255)]` | bgpd |
| `undo preference <1-255> <PREFIX4> <STRING>` |  | `no distance (1-255) A.B.C.D/M WORD` | bgpd |
| `undo preference <1-255> <PREFIX4>` |  | `no distance (1-255) A.B.C.D/M` | bgpd |
| `undo bgp ebgp-requires-policy` |  | `no bgp ebgp-requires-policy` | bgpd |
| `undo rd` |  | `no rd` | bgpd |
| `undo bgp fast-convergence` |  | `no bgp fast-convergence` | bgpd |
| `undo bgp fast-external-failover` |  | `no bgp fast-external-failover` | bgpd |
| `undo bgp graceful-restart` |  | `no bgp graceful-restart` | bgpd |
| `undo bgp graceful-restart-disable` |  | `no bgp graceful-restart-disable` | bgpd |
| `undo bgp graceful-restart disable-eor` |  | `no bgp graceful-restart disable-eor` | bgpd |
| `undo bgp graceful-restart preserve-fw-state` |  | `no bgp graceful-restart preserve-fw-state` | bgpd |
| `undo bgp graceful-restart restart-time` | +1 | `no bgp graceful-restart restart-time [(0-4095)]` | bgpd |
| `undo bgp graceful-restart rib-stale-time` | +1 | `no bgp graceful-restart rib-stale-time [(1-3600)]` | bgpd |
| `undo bgp graceful-restart select-defer-time` | +1 | `no bgp graceful-restart select-defer-time [(0-3600)]` | bgpd |
| `undo bgp graceful-restart stalepath-time` | +1 | `no bgp graceful-restart stalepath-time [(1-4095)]` | bgpd |
| `undo bgp graceful-shutdown` |  | `no bgp graceful-shutdown` | bgpd |
| `undo bgp listen limit` | +1 | `no bgp listen limit [(1-65535)]` | bgpd |
| `undo bgp listen range <PREFIX4> peer-group <STRING>` | +1 | `no bgp listen range <A.B.C.D/M¦X:X::X:X/M> peer-group PGNAME` | bgpd |
| `undo bgp long-lived-graceful-restart stale-time` | +1 | `no bgp long-lived-graceful-restart stale-time [(1-4294967295)]` | bgpd |
| `undo bgp log-neighbor-changes` |  | `no bgp log-neighbor-changes` | bgpd |
| `undo bgp max-med administrative` | +1 | `no bgp max-med administrative [(0-4294967295)]` | bgpd |
| `undo bgp max-med on-startup` | +2 | `no bgp max-med on-startup [(5-86400) [(0-4294967295)]]` | bgpd |
| `undo maximum-paths` | +1 | `no maximum-paths [(1-64)]` | bgpd |
| `undo maximum-paths ibgp` | +2 | `no maximum-paths ibgp [(1-64) [equal-cluster-length]]` | bgpd |
| `undo bgp minimum-holdtime` | +1 | `no bgp minimum-holdtime [(1-65535)]` | bgpd |
| `undo peer <A.B.C.D> graceful-restart-disable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> graceful-restart-disable` | bgpd |
| `undo peer <A.B.C.D> graceful-restart-helper` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> graceful-restart-helper` | bgpd |
| `undo peer <A.B.C.D> graceful-restart` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> graceful-restart` | bgpd |
| `undo bgp network import-check` |  | `no bgp network import-check` | bgpd |
| `undo import-route babel <TEXT>` | +12 | `no redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> [{metric (0-4294967295)¦route-map RMAP_NAME}]` | bgpd |
| `undo import-route ospf <1-65535>` | +7 | `no redistribute <ospf¦table> (1-65535) [{metric (0-4294967295)¦route-map RMAP_NAME}]` | bgpd |
| `undo bgp reject-as-sets` |  | `no bgp reject-as-sets` | bgpd |
| `undo router-id` | +1 | `no bgp router-id [A.B.C.D]` | bgpd |
| `undo bgp route-reflector allow-outbound-policy` |  | `no bgp route-reflector allow-outbound-policy` | bgpd |
| `undo segment-routing srv6` |  | `no segment-routing srv6` | bgpd |
| `undo bgp route-policy delay-timer` | +1 | `no bgp route-map delay-timer [(0-600)]` | bgpd |
| `undo bgp shutdown` |  | `no bgp shutdown` | bgpd |
| `undo bgp shutdown message <TEXT>` |  | `no bgp shutdown message MSG...` | bgpd |
| `undo bgp suppress-duplicates` |  | `no bgp suppress-duplicates` | bgpd |
| `undo table-map <STRING>` |  | `no table-map WORD` | bgpd |
| `undo timer bgp` | +1 | `no timers bgp [(0-65535) (0-65535)]` | bgpd |
| `undo update-delay` | +2 | `no update-delay [(0-3600) [(1-3600)]]` | bgpd |
| `undo bmp mirror buffer-limit` | +1 | `no bmp mirror buffer-limit [(0-4294967294)]` | bgpd |
| `undo bmp targets <STRING>` |  | `no bmp targets BMPTARGETS` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-all-paths` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `undo peer <A.B.C.D> advertisement-interval` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> advertisement-interval [(0-600)]` | bgpd |
| `undo peer <A.B.C.D> allow-as-loop` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `undo peer <A.B.C.D> as-override` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `undo peer <A.B.C.D> sender-as-path-loop-detection` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor sender-as-path-loop-detection` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> bfd` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> bfd` | bgpd |
| `undo peer <A.B.C.D> bfd profile` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> bfd profile [BFDPROF]` | bgpd |
| `undo peer <A.B.C.D> capability dynamic` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> capability dynamic` | bgpd |
| `undo peer <A.B.C.D> capability extended-nexthop` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> capability extended-nexthop` | bgpd |
| `undo peer <A.B.C.D> capability orf ip-prefix both` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `undo peer <A.B.C.D>` | +8 | `no neighbor <WORD¦<A.B.C.D¦X:X::X:X> [remote-as <(1-4294967295)¦internal¦external>]>` | bgpd |
| `undo peer <A.B.C.D> default-route-advertise` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate [route-map RMAP_NAME]` | bgpd |
| `undo peer <A.B.C.D> description` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> description` | bgpd |
| `undo peer <A.B.C.D> description <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> description LINE...` | bgpd |
| `undo peer <A.B.C.D> disable-connected-check` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> <disable-connected-check¦enforce-multihop>` | bgpd |
| `undo peer <A.B.C.D> disable-link-bw-encoding-ieee` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-link-bw-encoding-ieee` | bgpd |
| `undo peer <A.B.C.D> distribute-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> dont-capability-negotiate` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> dont-capability-negotiate` | bgpd |
| `undo peer <A.B.C.D> ebgp-max-hop` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> ebgp-multihop [(1-255)]` | bgpd |
| `undo peer <A.B.C.D> enforce-first-as` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> enforce-first-as` | bgpd |
| `undo peer <A.B.C.D> extended-optional-parameters` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> extended-optional-parameters` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> interface <STRING>` | +1 | `no neighbor <A.B.C.D¦X:X::X:X> interface WORD` | bgpd |
| `undo peer <STRING> interface` | +15 | `no neighbor WORD interface [v6only] [peer-group PGNAME] [remote-as <(1-4294967295)¦internal¦external>]` | bgpd |
| `undo peer <STRING> as-number <1-4294967295>` | +2 | `no neighbor WORD remote-as <(1-4294967295)¦internal¦external>` | bgpd |
| `undo peer <A.B.C.D> local-as` | +11 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> local-as [(1-4294967295) [no-prepend [replace-as]]]` | bgpd |
| `undo peer <A.B.C.D> route-limit <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix [(1-4294967295) [(1-100)] [restart (1-65535)] [warning-only] [force]]` | bgpd |
| `undo peer <A.B.C.D> maximum-prefix-out` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out [(1-4294967295)]` | bgpd |
| `undo peer <A.B.C.D> next-hop-local all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `undo peer <A.B.C.D> next-hop-local force` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `undo peer <A.B.C.D> next-hop-local` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `undo peer <A.B.C.D> override-capability` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> override-capability` | bgpd |
| `undo peer <A.B.C.D> passive` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> passive` | bgpd |
| `undo peer <A.B.C.D> password` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> password [LINE]` | bgpd |
| `undo peer <STRING> peer-group` |  | `no neighbor WORD peer-group` | bgpd |
| `undo peer <A.B.C.D> port` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> port [(0-65535)]` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `undo peer <A.B.C.D> local-role customer` | +29 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> local-role <provider¦rs-server¦rs-client¦customer¦peer> [strict-mode]` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> advertise-community` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `undo peer <A.B.C.D> advertise-community all` | +14 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `undo peer <A.B.C.D> peer-group <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `undo peer <A.B.C.D> shutdown` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> shutdown` | bgpd |
| `undo peer <A.B.C.D> shutdown message <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> shutdown message MSG...` | bgpd |
| `undo peer <A.B.C.D> shutdown rtt` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> shutdown rtt [(1-65535) [count (1-255)]]` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> solo` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> solo` | bgpd |
| `undo peer <A.B.C.D> strict-capability-match` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> strict-capability-match` | bgpd |
| `undo peer <A.B.C.D> tcp-mss` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> tcp-mss [(1-65535)]` | bgpd |
| `undo peer <A.B.C.D> timer` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> timers [(0-65535) (0-65535)]` | bgpd |
| `undo peer <A.B.C.D> timer connect` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> timers connect [(1-65535)]` | bgpd |
| `undo peer <A.B.C.D> timer delayopen` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor timers delayopen [(0-65535)]` | bgpd |
| `undo peer <A.B.C.D> ttl-security hops <1-254>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> ttl-security hops (1-254)` | bgpd |
| `undo peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `undo peer <A.B.C.D> connect-interface` | +11 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> update-source [<A.B.C.D¦X:X::X:X¦WORD>]` | bgpd |
| `undo peer <A.B.C.D> weight` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> weight [(0-65535)]` | bgpd |
| `undo synchronization` |  | `no synchronization` | bgpd |
| `undo vrf-policy <STRING>` |  | `no vrf-policy NAME` | bgpd |
| `vrf-policy <STRING>` |  | `vrf-policy NAME` | bgpd |

## BGP IPv4 单播 / VPN 实例地址族视图（ipv4-family unicast | vpn-instance X）

共 113 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `import vpn-instance route-policy <STRING>` |  | `import vrf route-map RMAP$rmap_str` | bgpd |
| `label vpn export <0-1048575>` | +3 | `[no] label vpn export <(0-1048575)$label_val¦auto$label_auto>` | bgpd |
| `nexthop vpn export` | +5 | `[no] nexthop vpn export [<A.B.C.D¦X:X::X:X>$nexthop_su]` | bgpd |
| `undo import vpn-instance route-policy` | +1 | `no import vrf route-map [RMAP$rmap_str]` | bgpd |
| `undo label vpn export` |  | `no label vpn export` | bgpd |
| `undo rd vpn export` |  | `no rd vpn export` | bgpd |
| `undo route-policy vpn export` | +1 | `no route-map vpn <import¦export>$direction_str` | bgpd |
| `undo route-target vpn both` | +5 | `no <rt¦route-target> vpn <import¦export¦both>$direction_str` | bgpd |
| `rd vpn export <STRING>` | +1 | `[no] rd vpn export ASN:NN_OR_IP-ADDRESS:NN$rd_str` | bgpd |
| `route-policy vpn export <STRING>` | +3 | `[no] route-map vpn <import¦export>$direction_str RMAP$rmap_str` | bgpd |
| `route-target redirect import <TEXT>` | +7 | `[no] <rt¦route-target¦route-target6¦rt6> redirect import RTLIST...` | bgpd |
| `route-target vpn both <TEXT>` | +11 | `[no] <rt¦route-target> vpn <import¦export¦both>$direction_str RTLIST...` | bgpd |
| `sid vpn export <1-255>` | +3 | `[no] sid vpn export <(1-255)$sid_idx¦auto$sid_auto>` | bgpd |
| `aggregate-address <PREFIX4> <TEXT>` | +3 | `[no] aggregate-address <A.B.C.D/M$prefix¦A.B.C.D$addr A.B.C.D$mask> [{as-set$as_set_s¦summary-only$summary_only¦route-map RMAP_NAME$rmap_name¦origin <egp¦igp¦incomplete>$origin_s¦matching-MED-only$match_med¦suppress-map RMAP_NAME$suppress_map}]` | bgpd |
| `bgp dampening` | +2 | `bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `undo bgp dampening` | +2 | `no bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `preference bgp <1-255> <1-255> <1-255>` |  | `distance bgp (1-255) (1-255) (1-255)` | bgpd |
| `preference <1-255> <PREFIX4> <STRING>` |  | `distance (1-255) A.B.C.D/M WORD` | bgpd |
| `preference <1-255> <PREFIX4>` |  | `distance (1-255) A.B.C.D/M` | bgpd |
| `export vpn` | +3 | `[no] <import¦export>$direction_str vpn` | bgpd |
| `import vpn-instance <STRING>` | +1 | `[no] import vrf VIEWVRFNAME$import_name` | bgpd |
| `maximum-paths <1-64>` |  | `maximum-paths (1-64)` | bgpd |
| `maximum-paths ibgp <1-64> equal-cluster-length` |  | `maximum-paths ibgp (1-64) equal-cluster-length` | bgpd |
| `maximum-paths ibgp <1-64>` |  | `maximum-paths ibgp (1-64)` | bgpd |
| `network <A.B.C.D> <TEXT>` | +5 | `[no] network <A.B.C.D/M$prefix¦A.B.C.D$address [mask A.B.C.D$netmask]> [{route-map RMAP_NAME$map_name¦label-index (0-1048560)$label_index¦ backdoor$backdoor}]` | bgpd |
| `import-route babel` | +12 | `redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric>` | bgpd |
| `import-route babel metric <0-4294967295>` | +12 | `redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> metric (0-4294967295)` | bgpd |
| `import-route babel metric <0-4294967295> route-policy <STRING>` | +12 | `redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> metric (0-4294967295) route-map RMAP_NAME` | bgpd |
| `import-route ospf <1-65535>` | +1 | `redistribute <ospf¦table> (1-65535)` | bgpd |
| `import-route ospf <1-65535> metric <0-4294967295>` | +1 | `redistribute <ospf¦table> (1-65535) metric (0-4294967295)` | bgpd |
| `import-route ospf <1-65535> metric <0-4294967295> route-policy <STRING>` | +1 | `redistribute <ospf¦table> (1-65535) metric (0-4294967295) route-map RMAP_NAME` | bgpd |
| `import-route ospf <1-65535> route-policy <STRING>` | +1 | `redistribute <ospf¦table> (1-65535) route-map RMAP_NAME` | bgpd |
| `import-route ospf <1-65535> route-policy <STRING> metric <0-4294967295>` | +1 | `redistribute <ospf¦table> (1-65535) route-map RMAP_NAME metric (0-4294967295)` | bgpd |
| `import-route babel route-policy <STRING>` | +12 | `redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> route-map RMAP_NAME` | bgpd |
| `import-route babel route-policy <STRING> metric <0-4294967295>` | +12 | `redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> route-map RMAP_NAME metric (0-4294967295)` | bgpd |
| `table-map <STRING>` |  | `table-map WORD` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> addpath-tx-all-paths` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `peer <A.B.C.D> advertise-map <STRING> exist-map <STRING>` | +11 | `[no$no] neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor advertise-map RMAP_NAME$advertise_str <exist-map¦non-exist-map>$exist RMAP_NAME$condition_str` | bgpd |
| `peer <A.B.C.D> allow-as-loop` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `peer <A.B.C.D> as-override` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> capability orf ip-prefix both` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `peer <A.B.C.D> default-route-advertise` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate` | bgpd |
| `peer <A.B.C.D> default-route-advertise route-policy <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate route-map RMAP_NAME` | bgpd |
| `peer <A.B.C.D> disable-addpath-rx` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `peer <A.B.C.D> distribute-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) [force]` | bgpd |
| `peer <A.B.C.D> maximum-prefix-out <1-4294967295>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out (1-4294967295)` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) warning-only [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) warning-only [force]` | bgpd |
| `peer <A.B.C.D> next-hop-local all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `peer <A.B.C.D> next-hop-local` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `peer <A.B.C.D> next-hop-local force` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> remove-private-AS all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> advertise-community` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `peer <A.B.C.D> advertise-community all` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `peer <A.B.C.D> peer-group <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `peer <A.B.C.D> soo <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo ASN:NN_OR_IP-ADDRESS:NN$soo` | bgpd |
| `peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `peer <A.B.C.D> weight <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> weight (0-65535)` | bgpd |
| `undo preference bgp` | +1 | `no distance bgp [(1-255) (1-255) (1-255)]` | bgpd |
| `undo preference <1-255> <PREFIX4> <STRING>` |  | `no distance (1-255) A.B.C.D/M WORD` | bgpd |
| `undo preference <1-255> <PREFIX4>` |  | `no distance (1-255) A.B.C.D/M` | bgpd |
| `undo maximum-paths` | +1 | `no maximum-paths [(1-64)]` | bgpd |
| `undo maximum-paths ibgp` | +2 | `no maximum-paths ibgp [(1-64) [equal-cluster-length]]` | bgpd |
| `undo import-route babel <TEXT>` | +12 | `no redistribute <kernel¦connected¦static¦rip¦ospf¦isis¦eigrp¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> [{metric (0-4294967295)¦route-map RMAP_NAME}]` | bgpd |
| `undo import-route ospf <1-65535>` | +7 | `no redistribute <ospf¦table> (1-65535) [{metric (0-4294967295)¦route-map RMAP_NAME}]` | bgpd |
| `undo table-map <STRING>` |  | `no table-map WORD` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-all-paths` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `undo peer <A.B.C.D> allow-as-loop` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `undo peer <A.B.C.D> as-override` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> capability orf ip-prefix both` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `undo peer <A.B.C.D> default-route-advertise` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate [route-map RMAP_NAME]` | bgpd |
| `undo peer <A.B.C.D> disable-addpath-rx` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `undo peer <A.B.C.D> distribute-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> route-limit <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix [(1-4294967295) [(1-100)] [restart (1-65535)] [warning-only] [force]]` | bgpd |
| `undo peer <A.B.C.D> maximum-prefix-out` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out [(1-4294967295)]` | bgpd |
| `undo peer <A.B.C.D> next-hop-local all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `undo peer <A.B.C.D> next-hop-local` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `undo peer <A.B.C.D> next-hop-local force` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> advertise-community` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `undo peer <A.B.C.D> advertise-community all` | +14 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `undo peer <A.B.C.D> peer-group <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> soo` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo [ASN:NN_OR_IP-ADDRESS:NN$soo]` | bgpd |
| `undo peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `undo peer <A.B.C.D> weight` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> weight [(0-65535)]` | bgpd |

## BGP IPv6 单播地址族视图（ipv6-family unicast）

共 109 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `import vpn-instance route-policy <STRING>` |  | `import vrf route-map RMAP$rmap_str` | bgpd |
| `label vpn export <0-1048575>` | +3 | `[no] label vpn export <(0-1048575)$label_val¦auto$label_auto>` | bgpd |
| `nexthop vpn export` | +5 | `[no] nexthop vpn export [<A.B.C.D¦X:X::X:X>$nexthop_su]` | bgpd |
| `undo import vpn-instance route-policy` | +1 | `no import vrf route-map [RMAP$rmap_str]` | bgpd |
| `undo label vpn export` |  | `no label vpn export` | bgpd |
| `undo rd vpn export` |  | `no rd vpn export` | bgpd |
| `undo route-policy vpn export` | +1 | `no route-map vpn <import¦export>$direction_str` | bgpd |
| `undo route-target vpn both` | +5 | `no <rt¦route-target> vpn <import¦export¦both>$direction_str` | bgpd |
| `rd vpn export <STRING>` | +1 | `[no] rd vpn export ASN:NN_OR_IP-ADDRESS:NN$rd_str` | bgpd |
| `route-policy vpn export <STRING>` | +3 | `[no] route-map vpn <import¦export>$direction_str RMAP$rmap_str` | bgpd |
| `route-target redirect import <TEXT>` | +7 | `[no] <rt¦route-target¦route-target6¦rt6> redirect import RTLIST...` | bgpd |
| `route-target vpn both <TEXT>` | +11 | `[no] <rt¦route-target> vpn <import¦export¦both>$direction_str RTLIST...` | bgpd |
| `sid vpn export <1-255>` | +3 | `[no] sid vpn export <(1-255)$sid_idx¦auto$sid_auto>` | bgpd |
| `aggregate-address <PREFIX6> <TEXT>` | +1 | `[no] aggregate-address X:X::X:X/M$prefix [{as-set$as_set_s¦summary-only$summary_only¦route-map RMAP_NAME$rmap_name¦origin <egp¦igp¦incomplete>$origin_s¦matching-MED-only$match_med¦suppress-map RMAP_NAME$suppress_map}]` | bgpd |
| `bgp dampening` | +2 | `bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `undo bgp dampening` | +2 | `no bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `preference bgp <1-255> <1-255> <1-255>` |  | `distance bgp (1-255) (1-255) (1-255)` | bgpd |
| `export vpn` | +3 | `[no] <import¦export>$direction_str vpn` | bgpd |
| `import vpn-instance <STRING>` | +1 | `[no] import vrf VIEWVRFNAME$import_name` | bgpd |
| `maximum-paths <1-64>` |  | `maximum-paths (1-64)` | bgpd |
| `maximum-paths ibgp <1-64> equal-cluster-length` |  | `maximum-paths ibgp (1-64) equal-cluster-length` | bgpd |
| `maximum-paths ibgp <1-64>` |  | `maximum-paths ibgp (1-64)` | bgpd |
| `import-route babel` | +11 | `redistribute <kernel¦connected¦static¦ripng¦ospf6¦isis¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric>` | bgpd |
| `import-route babel metric <0-4294967295>` | +11 | `redistribute <kernel¦connected¦static¦ripng¦ospf6¦isis¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> metric (0-4294967295)` | bgpd |
| `import-route babel metric <0-4294967295> route-policy <STRING>` | +11 | `redistribute <kernel¦connected¦static¦ripng¦ospf6¦isis¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> metric (0-4294967295) route-map RMAP_NAME` | bgpd |
| `import-route babel route-policy <STRING>` | +11 | `redistribute <kernel¦connected¦static¦ripng¦ospf6¦isis¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> route-map RMAP_NAME` | bgpd |
| `import-route babel route-policy <STRING> metric <0-4294967295>` | +11 | `redistribute <kernel¦connected¦static¦ripng¦ospf6¦isis¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> route-map RMAP_NAME metric (0-4294967295)` | bgpd |
| `table-map <STRING>` |  | `table-map WORD` | bgpd |
| `preference <1-255> <PREFIX6> <STRING>` |  | `distance (1-255) X:X::X:X/M WORD` | bgpd |
| `preference <1-255> <PREFIX6>` |  | `distance (1-255) X:X::X:X/M` | bgpd |
| `network <PREFIX6>` | +7 | `[no] network X:X::X:X/M$prefix [{route-map RMAP_NAME$map_name¦label-index (0-1048560)$label_index}]` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> addpath-tx-all-paths` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `peer <A.B.C.D> advertise-map <STRING> exist-map <STRING>` | +11 | `[no$no] neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor advertise-map RMAP_NAME$advertise_str <exist-map¦non-exist-map>$exist RMAP_NAME$condition_str` | bgpd |
| `peer <A.B.C.D> allow-as-loop` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `peer <A.B.C.D> as-override` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> capability orf ip-prefix both` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `peer <A.B.C.D> default-route-advertise` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate` | bgpd |
| `peer <A.B.C.D> default-route-advertise route-policy <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate route-map RMAP_NAME` | bgpd |
| `peer <A.B.C.D> disable-addpath-rx` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `peer <A.B.C.D> distribute-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) [force]` | bgpd |
| `peer <A.B.C.D> maximum-prefix-out <1-4294967295>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out (1-4294967295)` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) warning-only [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) warning-only [force]` | bgpd |
| `peer <A.B.C.D> nexthop-local unchanged` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> nexthop-local unchanged` | bgpd |
| `peer <A.B.C.D> next-hop-local all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `peer <A.B.C.D> next-hop-local` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `peer <A.B.C.D> next-hop-local force` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> remove-private-AS all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> advertise-community` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `peer <A.B.C.D> advertise-community all` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `peer <A.B.C.D> peer-group <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `peer <A.B.C.D> soo <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo ASN:NN_OR_IP-ADDRESS:NN$soo` | bgpd |
| `peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `peer <A.B.C.D> weight <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> weight (0-65535)` | bgpd |
| `undo preference bgp` | +1 | `no distance bgp [(1-255) (1-255) (1-255)]` | bgpd |
| `undo maximum-paths` | +1 | `no maximum-paths [(1-64)]` | bgpd |
| `undo maximum-paths ibgp` | +2 | `no maximum-paths ibgp [(1-64) [equal-cluster-length]]` | bgpd |
| `undo import-route babel <TEXT>` | +11 | `no redistribute <kernel¦connected¦static¦ripng¦ospf6¦isis¦nhrp¦table¦vnc¦vnc-direct¦babel¦openfabric> [{metric (0-4294967295)¦route-map RMAP_NAME}]` | bgpd |
| `undo table-map <STRING>` |  | `no table-map WORD` | bgpd |
| `undo preference <1-255> <PREFIX6> <STRING>` |  | `no distance (1-255) X:X::X:X/M WORD` | bgpd |
| `undo preference <1-255> <PREFIX6>` |  | `no distance (1-255) X:X::X:X/M` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-all-paths` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `undo peer <A.B.C.D> allow-as-loop` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `undo peer <A.B.C.D> as-override` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> capability orf ip-prefix both` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `undo peer <A.B.C.D> default-route-advertise` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate [route-map RMAP_NAME]` | bgpd |
| `undo peer <A.B.C.D> disable-addpath-rx` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `undo peer <A.B.C.D> distribute-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> route-limit <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix [(1-4294967295) [(1-100)] [restart (1-65535)] [warning-only] [force]]` | bgpd |
| `undo peer <A.B.C.D> maximum-prefix-out` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out [(1-4294967295)]` | bgpd |
| `undo peer <A.B.C.D> nexthop-local unchanged` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> nexthop-local unchanged` | bgpd |
| `undo peer <A.B.C.D> next-hop-local all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `undo peer <A.B.C.D> next-hop-local` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `undo peer <A.B.C.D> next-hop-local force` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> advertise-community` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `undo peer <A.B.C.D> advertise-community all` | +14 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `undo peer <A.B.C.D> peer-group <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> soo` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo [ASN:NN_OR_IP-ADDRESS:NN$soo]` | bgpd |
| `undo peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `undo peer <A.B.C.D> weight` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> weight [(0-65535)]` | bgpd |

## BGP VPNv4 地址族视图（ipv4-family vpnv4）

共 68 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `bgp retain route-target all` | +1 | `[no$no] bgp retain route-target all` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> addpath-tx-all-paths` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `peer <A.B.C.D> advertise-map <STRING> exist-map <STRING>` | +11 | `[no$no] neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor advertise-map RMAP_NAME$advertise_str <exist-map¦non-exist-map>$exist RMAP_NAME$condition_str` | bgpd |
| `peer <A.B.C.D> allow-as-loop` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `peer <A.B.C.D> as-override` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> disable-addpath-rx` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `peer <A.B.C.D> distribute-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) [force]` | bgpd |
| `peer <A.B.C.D> maximum-prefix-out <1-4294967295>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out (1-4294967295)` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) warning-only [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) warning-only [force]` | bgpd |
| `peer <A.B.C.D> next-hop-local all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `peer <A.B.C.D> next-hop-local` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `peer <A.B.C.D> next-hop-local force` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> remove-private-AS all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> advertise-community` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `peer <A.B.C.D> advertise-community all` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `peer <A.B.C.D> peer-group <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `peer <A.B.C.D> soo <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo ASN:NN_OR_IP-ADDRESS:NN$soo` | bgpd |
| `peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `peer <A.B.C.D> weight <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> weight (0-65535)` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-all-paths` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `undo peer <A.B.C.D> allow-as-loop` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `undo peer <A.B.C.D> as-override` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> disable-addpath-rx` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `undo peer <A.B.C.D> distribute-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> route-limit <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix [(1-4294967295) [(1-100)] [restart (1-65535)] [warning-only] [force]]` | bgpd |
| `undo peer <A.B.C.D> maximum-prefix-out` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out [(1-4294967295)]` | bgpd |
| `undo peer <A.B.C.D> next-hop-local all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `undo peer <A.B.C.D> next-hop-local` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `undo peer <A.B.C.D> next-hop-local force` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> advertise-community` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `undo peer <A.B.C.D> advertise-community all` | +14 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `undo peer <A.B.C.D> peer-group <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> soo` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo [ASN:NN_OR_IP-ADDRESS:NN$soo]` | bgpd |
| `undo peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `undo peer <A.B.C.D> weight` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> weight [(0-65535)]` | bgpd |
| `undo network <PREFIX4> rd <STRING> label <0-1048575>` | +1 | `no network A.B.C.D/M rd ASN:NN_OR_IP-ADDRESS:NN <tag¦label> (0-1048575)` | bgpd |
| `network <PREFIX4> rd <STRING> label <0-1048575>` | +1 | `network A.B.C.D/M rd ASN:NN_OR_IP-ADDRESS:NN <tag¦label> (0-1048575)` | bgpd |
| `network <PREFIX4> rd <STRING> label <0-1048575> route-policy <STRING>` | +1 | `network A.B.C.D/M rd ASN:NN_OR_IP-ADDRESS:NN <tag¦label> (0-1048575) route-map RMAP_NAME` | bgpd |

## BGP VPNv6 地址族视图（ipv6-family vpnv6）

共 67 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `bgp retain route-target all` | +1 | `[no$no] bgp retain route-target all` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> addpath-tx-all-paths` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `peer <A.B.C.D> advertise-map <STRING> exist-map <STRING>` | +11 | `[no$no] neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor advertise-map RMAP_NAME$advertise_str <exist-map¦non-exist-map>$exist RMAP_NAME$condition_str` | bgpd |
| `peer <A.B.C.D> allow-as-loop` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `peer <A.B.C.D> as-override` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> disable-addpath-rx` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `peer <A.B.C.D> distribute-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) [force]` | bgpd |
| `peer <A.B.C.D> maximum-prefix-out <1-4294967295>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out (1-4294967295)` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) warning-only [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) warning-only [force]` | bgpd |
| `peer <A.B.C.D> next-hop-local all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `peer <A.B.C.D> next-hop-local` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `peer <A.B.C.D> next-hop-local force` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> remove-private-AS all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> advertise-community` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `peer <A.B.C.D> advertise-community all` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `peer <A.B.C.D> peer-group <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `peer <A.B.C.D> soo <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo ASN:NN_OR_IP-ADDRESS:NN$soo` | bgpd |
| `peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `peer <A.B.C.D> weight <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> weight (0-65535)` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-all-paths` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `undo peer <A.B.C.D> allow-as-loop` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `undo peer <A.B.C.D> as-override` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> disable-addpath-rx` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `undo peer <A.B.C.D> distribute-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> route-limit <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix [(1-4294967295) [(1-100)] [restart (1-65535)] [warning-only] [force]]` | bgpd |
| `undo peer <A.B.C.D> maximum-prefix-out` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out [(1-4294967295)]` | bgpd |
| `undo peer <A.B.C.D> next-hop-local all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `undo peer <A.B.C.D> next-hop-local` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `undo peer <A.B.C.D> next-hop-local force` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> advertise-community` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `undo peer <A.B.C.D> advertise-community all` | +14 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `undo peer <A.B.C.D> peer-group <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> soo` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo [ASN:NN_OR_IP-ADDRESS:NN$soo]` | bgpd |
| `undo peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `undo peer <A.B.C.D> weight` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> weight [(0-65535)]` | bgpd |
| `undo network <PREFIX6> rd <STRING> label <0-1048575>` | +1 | `no network X:X::X:X/M rd ASN:NN_OR_IP-ADDRESS:NN <tag¦label> (0-1048575)` | bgpd |
| `network <PREFIX6> rd <STRING> label <0-1048575>` | +3 | `network X:X::X:X/M rd ASN:NN_OR_IP-ADDRESS:NN <tag¦label> (0-1048575) [route-map RMAP_NAME]` | bgpd |

## BGP EVPN 地址族视图（l2vpn-family evpn）

共 54 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `advertise-all-vni` |  | `advertise-all-vni` | bgpd |
| `autort rfc8365-compatible` |  | `autort rfc8365-compatible` | bgpd |
| `advertise-default-gw` |  | `advertise-default-gw` | bgpd |
| `advertise-pip` | +5 | `[no$no] advertise-pip [ip <A.B.C.D> [mac <X:X:X:X:X:X¦X:X:X:X:X:X/M>]]` | bgpd |
| `advertise-svi-ip` | +1 | `[no$no] advertise-svi-ip` | bgpd |
| `advertise ipv4 multicast` | +23 | `advertise <ipv4¦ipv6><unicast¦multicast¦vpn> [gateway-ip] [route-map RMAP_NAME]` | bgpd |
| `default-route-advertise ipv4` | +1 | `default-originate <ipv4 ¦ ipv6>` | bgpd |
| `ead-es-frag evi-limit <1-1000>` | +1 | `[no$no] ead-es-frag evi-limit (1-1000)$limit` | bgpd |
| `ead-es-route-target export <STRING>` |  | `ead-es-route-target export RT` | bgpd |
| `disable-ead-evi-rx` | +1 | `[no$no] disable-ead-evi-rx` | bgpd |
| `disable-ead-evi-tx` | +1 | `[no$no] disable-ead-evi-tx` | bgpd |
| `enable-resolve-overlay-index` | +1 | `[no$no] enable-resolve-overlay-index` | bgpd |
| `encapsulation srv6` | +1 | `[no] encapsulation srv6` | bgpd |
| `flooding disable` | +3 | `[no$no] flooding <disable$disable¦head-end-replication$her>` | bgpd |
| `use-es-l3nhg` | +1 | `[no$no] use-es-l3nhg` | bgpd |
| `vni <1-16777215>` |  | `vni (1-16777215)` | bgpd |
| `rd <STRING>` |  | `rd ASN:NN_OR_IP-ADDRESS:NN` | bgpd |
| `route-target both <STRING>` | +2 | `route-target <both¦import¦export> RT` | bgpd |
| `dup-addr-detection freeze <30-3600>` | +1 | `dup-addr-detection freeze <permanent ¦(30-3600)$freeze_time_val>` | bgpd |
| `dup-addr-detection` | +1 | `dup-addr-detection [max-moves (2-1000)$max_moves_val time (2-1800)$time_val]` | bgpd |
| `network <PREFIX4> rd <STRING> ethtag <STRING> label <STRING> esi <STRING> gwip <A.B.C.D> routermac <STRING>` | +7 | `network <A.B.C.D/M¦X:X::X:X/M> rd ASN:NN_OR_IP-ADDRESS:NN ethtag WORD label WORD esi WORD gwip <A.B.C.D¦X:X::X:X> routermac WORD [route-map RMAP_NAME]` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> allow-as-loop` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> next-hop-local` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `peer <A.B.C.D> next-hop-local force` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `peer <A.B.C.D> soo <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo ASN:NN_OR_IP-ADDRESS:NN$soo` | bgpd |
| `undo advertise-all-vni` |  | `no advertise-all-vni` | bgpd |
| `undo autort rfc8365-compatible` |  | `no autort rfc8365-compatible` | bgpd |
| `undo advertise-default-gw` |  | `no advertise-default-gw` | bgpd |
| `undo advertise ipv4 multicast` | +5 | `no advertise <ipv4¦ipv6><unicast¦multicast¦vpn>` | bgpd |
| `undo default-route-advertise ipv4` | +1 | `no default-originate <ipv4 ¦ ipv6>` | bgpd |
| `undo ead-es-route-target export <STRING>` |  | `no ead-es-route-target export RT` | bgpd |
| `undo vni <1-16777215>` |  | `no vni (1-16777215)` | bgpd |
| `undo rd <STRING>` |  | `no rd ASN:NN_OR_IP-ADDRESS:NN` | bgpd |
| `undo route-target both <STRING>` | +2 | `no route-target <both¦import¦export> RT` | bgpd |
| `undo dup-addr-detection` | +3 | `no dup-addr-detection [max-moves (2-1000)$max_moves_val time (2-1800)$time_val ¦ freeze <permanent$permanent_val ¦ (30-3600)$freeze_time_val>]` | bgpd |
| `undo network <PREFIX4> rd <STRING> ethtag <STRING> label <STRING> esi <STRING> gwip <A.B.C.D>` | +3 | `no network <A.B.C.D/M¦X:X::X:X/M> rd ASN:NN_OR_IP-ADDRESS:NN ethtag WORD label WORD esi WORD gwip <A.B.C.D¦X:X::X:X>` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> allow-as-loop` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> next-hop-local` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `undo peer <A.B.C.D> next-hop-local force` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> soo` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo [ASN:NN_OR_IP-ADDRESS:NN$soo]` | bgpd |
| `test es <STRING>` | +3 | `[no$no] test es NAME$esi_str [state NAME$state_str]` | bgpd |
| `test es <STRING> vni <1-16777215>` | +1 | `[no$no] test es NAME$esi_str vni (1-16777215)$vni` | bgpd |

## BGP IPv4 组播地址族

共 81 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `aggregate-address <PREFIX4> <TEXT>` | +3 | `[no] aggregate-address <A.B.C.D/M$prefix¦A.B.C.D$addr A.B.C.D$mask> [{as-set$as_set_s¦summary-only$summary_only¦route-map RMAP_NAME$rmap_name¦origin <egp¦igp¦incomplete>$origin_s¦matching-MED-only$match_med¦suppress-map RMAP_NAME$suppress_map}]` | bgpd |
| `bgp dampening` | +2 | `bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `undo bgp dampening` | +2 | `no bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `preference bgp <1-255> <1-255> <1-255>` |  | `distance bgp (1-255) (1-255) (1-255)` | bgpd |
| `preference <1-255> <PREFIX4> <STRING>` |  | `distance (1-255) A.B.C.D/M WORD` | bgpd |
| `preference <1-255> <PREFIX4>` |  | `distance (1-255) A.B.C.D/M` | bgpd |
| `network <A.B.C.D> <TEXT>` | +5 | `[no] network <A.B.C.D/M$prefix¦A.B.C.D$address [mask A.B.C.D$netmask]> [{route-map RMAP_NAME$map_name¦label-index (0-1048560)$label_index¦ backdoor$backdoor}]` | bgpd |
| `table-map <STRING>` |  | `table-map WORD` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> addpath-tx-all-paths` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `peer <A.B.C.D> advertise-map <STRING> exist-map <STRING>` | +11 | `[no$no] neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor advertise-map RMAP_NAME$advertise_str <exist-map¦non-exist-map>$exist RMAP_NAME$condition_str` | bgpd |
| `peer <A.B.C.D> allow-as-loop` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `peer <A.B.C.D> as-override` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> capability orf ip-prefix both` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `peer <A.B.C.D> default-route-advertise` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate` | bgpd |
| `peer <A.B.C.D> default-route-advertise route-policy <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate route-map RMAP_NAME` | bgpd |
| `peer <A.B.C.D> disable-addpath-rx` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `peer <A.B.C.D> distribute-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) [force]` | bgpd |
| `peer <A.B.C.D> maximum-prefix-out <1-4294967295>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out (1-4294967295)` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) warning-only [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) warning-only [force]` | bgpd |
| `peer <A.B.C.D> next-hop-local all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `peer <A.B.C.D> next-hop-local` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `peer <A.B.C.D> next-hop-local force` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> remove-private-AS all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> advertise-community` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `peer <A.B.C.D> advertise-community all` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `peer <A.B.C.D> peer-group <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `peer <A.B.C.D> soo <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo ASN:NN_OR_IP-ADDRESS:NN$soo` | bgpd |
| `peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `peer <A.B.C.D> weight <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> weight (0-65535)` | bgpd |
| `undo preference bgp` | +1 | `no distance bgp [(1-255) (1-255) (1-255)]` | bgpd |
| `undo preference <1-255> <PREFIX4> <STRING>` |  | `no distance (1-255) A.B.C.D/M WORD` | bgpd |
| `undo preference <1-255> <PREFIX4>` |  | `no distance (1-255) A.B.C.D/M` | bgpd |
| `undo table-map <STRING>` |  | `no table-map WORD` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-all-paths` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `undo peer <A.B.C.D> allow-as-loop` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `undo peer <A.B.C.D> as-override` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> capability orf ip-prefix both` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `undo peer <A.B.C.D> default-route-advertise` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate [route-map RMAP_NAME]` | bgpd |
| `undo peer <A.B.C.D> disable-addpath-rx` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `undo peer <A.B.C.D> distribute-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> route-limit <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix [(1-4294967295) [(1-100)] [restart (1-65535)] [warning-only] [force]]` | bgpd |
| `undo peer <A.B.C.D> maximum-prefix-out` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out [(1-4294967295)]` | bgpd |
| `undo peer <A.B.C.D> next-hop-local all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `undo peer <A.B.C.D> next-hop-local` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `undo peer <A.B.C.D> next-hop-local force` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> advertise-community` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `undo peer <A.B.C.D> advertise-community all` | +14 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `undo peer <A.B.C.D> peer-group <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> soo` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo [ASN:NN_OR_IP-ADDRESS:NN$soo]` | bgpd |
| `undo peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `undo peer <A.B.C.D> weight` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> weight [(0-65535)]` | bgpd |

## BGP IPv6 组播地址族

共 78 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `bgp dampening` | +2 | `bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `undo bgp dampening` | +2 | `no bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `preference bgp <1-255> <1-255> <1-255>` |  | `distance bgp (1-255) (1-255) (1-255)` | bgpd |
| `preference <1-255> <PREFIX6> <STRING>` |  | `distance (1-255) X:X::X:X/M WORD` | bgpd |
| `preference <1-255> <PREFIX6>` |  | `distance (1-255) X:X::X:X/M` | bgpd |
| `network <PREFIX6>` | +7 | `[no] network X:X::X:X/M$prefix [{route-map RMAP_NAME$map_name¦label-index (0-1048560)$label_index}]` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> addpath-tx-all-paths` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `peer <A.B.C.D> advertise-map <STRING> exist-map <STRING>` | +11 | `[no$no] neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor advertise-map RMAP_NAME$advertise_str <exist-map¦non-exist-map>$exist RMAP_NAME$condition_str` | bgpd |
| `peer <A.B.C.D> allow-as-loop` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `peer <A.B.C.D> as-override` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> capability orf ip-prefix both` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `peer <A.B.C.D> default-route-advertise` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate` | bgpd |
| `peer <A.B.C.D> default-route-advertise route-policy <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate route-map RMAP_NAME` | bgpd |
| `peer <A.B.C.D> disable-addpath-rx` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `peer <A.B.C.D> distribute-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) [force]` | bgpd |
| `peer <A.B.C.D> maximum-prefix-out <1-4294967295>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out (1-4294967295)` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) warning-only [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) warning-only [force]` | bgpd |
| `peer <A.B.C.D> next-hop-local all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `peer <A.B.C.D> next-hop-local` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `peer <A.B.C.D> next-hop-local force` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> remove-private-AS all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> advertise-community` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `peer <A.B.C.D> advertise-community all` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `peer <A.B.C.D> peer-group <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `peer <A.B.C.D> soo <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo ASN:NN_OR_IP-ADDRESS:NN$soo` | bgpd |
| `peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `peer <A.B.C.D> weight <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> weight (0-65535)` | bgpd |
| `undo preference bgp` | +1 | `no distance bgp [(1-255) (1-255) (1-255)]` | bgpd |
| `undo preference <1-255> <PREFIX6> <STRING>` |  | `no distance (1-255) X:X::X:X/M WORD` | bgpd |
| `undo preference <1-255> <PREFIX6>` |  | `no distance (1-255) X:X::X:X/M` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-all-paths` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `undo peer <A.B.C.D> allow-as-loop` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `undo peer <A.B.C.D> as-override` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> capability orf ip-prefix both` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `undo peer <A.B.C.D> default-route-advertise` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate [route-map RMAP_NAME]` | bgpd |
| `undo peer <A.B.C.D> disable-addpath-rx` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `undo peer <A.B.C.D> distribute-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> route-limit <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix [(1-4294967295) [(1-100)] [restart (1-65535)] [warning-only] [force]]` | bgpd |
| `undo peer <A.B.C.D> maximum-prefix-out` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out [(1-4294967295)]` | bgpd |
| `undo peer <A.B.C.D> next-hop-local all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `undo peer <A.B.C.D> next-hop-local` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `undo peer <A.B.C.D> next-hop-local force` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> advertise-community` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `undo peer <A.B.C.D> advertise-community all` | +14 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `undo peer <A.B.C.D> peer-group <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> soo` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo [ASN:NN_OR_IP-ADDRESS:NN$soo]` | bgpd |
| `undo peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `undo peer <A.B.C.D> weight` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> weight [(0-65535)]` | bgpd |

## BGP IPv4 标签单播地址族

共 76 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `aggregate-address <PREFIX4> <TEXT>` | +3 | `[no] aggregate-address <A.B.C.D/M$prefix¦A.B.C.D$addr A.B.C.D$mask> [{as-set$as_set_s¦summary-only$summary_only¦route-map RMAP_NAME$rmap_name¦origin <egp¦igp¦incomplete>$origin_s¦matching-MED-only$match_med¦suppress-map RMAP_NAME$suppress_map}]` | bgpd |
| `bgp dampening` | +2 | `bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `undo bgp dampening` | +2 | `no bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `maximum-paths <1-64>` |  | `maximum-paths (1-64)` | bgpd |
| `maximum-paths ibgp <1-64> equal-cluster-length` |  | `maximum-paths ibgp (1-64) equal-cluster-length` | bgpd |
| `maximum-paths ibgp <1-64>` |  | `maximum-paths ibgp (1-64)` | bgpd |
| `network <A.B.C.D> <TEXT>` | +5 | `[no] network <A.B.C.D/M$prefix¦A.B.C.D$address [mask A.B.C.D$netmask]> [{route-map RMAP_NAME$map_name¦label-index (0-1048560)$label_index¦ backdoor$backdoor}]` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> addpath-tx-all-paths` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `peer <A.B.C.D> advertise-map <STRING> exist-map <STRING>` | +11 | `[no$no] neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor advertise-map RMAP_NAME$advertise_str <exist-map¦non-exist-map>$exist RMAP_NAME$condition_str` | bgpd |
| `peer <A.B.C.D> allow-as-loop` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `peer <A.B.C.D> as-override` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> capability orf ip-prefix both` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `peer <A.B.C.D> default-route-advertise` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate` | bgpd |
| `peer <A.B.C.D> default-route-advertise route-policy <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate route-map RMAP_NAME` | bgpd |
| `peer <A.B.C.D> disable-addpath-rx` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `peer <A.B.C.D> distribute-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) [force]` | bgpd |
| `peer <A.B.C.D> maximum-prefix-out <1-4294967295>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out (1-4294967295)` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) warning-only [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) warning-only [force]` | bgpd |
| `peer <A.B.C.D> next-hop-local all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `peer <A.B.C.D> next-hop-local` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `peer <A.B.C.D> next-hop-local force` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> remove-private-AS all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> advertise-community` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `peer <A.B.C.D> advertise-community all` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `peer <A.B.C.D> soo <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo ASN:NN_OR_IP-ADDRESS:NN$soo` | bgpd |
| `peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `peer <A.B.C.D> weight <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> weight (0-65535)` | bgpd |
| `undo maximum-paths` | +1 | `no maximum-paths [(1-64)]` | bgpd |
| `undo maximum-paths ibgp` | +2 | `no maximum-paths ibgp [(1-64) [equal-cluster-length]]` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-all-paths` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `undo peer <A.B.C.D> allow-as-loop` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `undo peer <A.B.C.D> as-override` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> capability orf ip-prefix both` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `undo peer <A.B.C.D> default-route-advertise` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate [route-map RMAP_NAME]` | bgpd |
| `undo peer <A.B.C.D> disable-addpath-rx` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `undo peer <A.B.C.D> distribute-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> route-limit <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix [(1-4294967295) [(1-100)] [restart (1-65535)] [warning-only] [force]]` | bgpd |
| `undo peer <A.B.C.D> maximum-prefix-out` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out [(1-4294967295)]` | bgpd |
| `undo peer <A.B.C.D> next-hop-local all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `undo peer <A.B.C.D> next-hop-local` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `undo peer <A.B.C.D> next-hop-local force` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> advertise-community` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `undo peer <A.B.C.D> advertise-community all` | +14 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> soo` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo [ASN:NN_OR_IP-ADDRESS:NN$soo]` | bgpd |
| `undo peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `undo peer <A.B.C.D> weight` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> weight [(0-65535)]` | bgpd |

## BGP IPv6 标签单播地址族

共 78 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `aggregate-address <PREFIX6> <TEXT>` | +1 | `[no] aggregate-address X:X::X:X/M$prefix [{as-set$as_set_s¦summary-only$summary_only¦route-map RMAP_NAME$rmap_name¦origin <egp¦igp¦incomplete>$origin_s¦matching-MED-only$match_med¦suppress-map RMAP_NAME$suppress_map}]` | bgpd |
| `bgp dampening` | +2 | `bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `undo bgp dampening` | +2 | `no bgp dampening [(1-45) [(1-20000) (1-50000) (1-255)]]` | bgpd |
| `maximum-paths <1-64>` |  | `maximum-paths (1-64)` | bgpd |
| `maximum-paths ibgp <1-64> equal-cluster-length` |  | `maximum-paths ibgp (1-64) equal-cluster-length` | bgpd |
| `maximum-paths ibgp <1-64>` |  | `maximum-paths ibgp (1-64)` | bgpd |
| `network <PREFIX6>` | +7 | `[no] network X:X::X:X/M$prefix [{route-map RMAP_NAME$map_name¦label-index (0-1048560)$label_index}]` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> addpath-tx-all-paths` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `peer <A.B.C.D> advertise-map <STRING> exist-map <STRING>` | +11 | `[no$no] neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor advertise-map RMAP_NAME$advertise_str <exist-map¦non-exist-map>$exist RMAP_NAME$condition_str` | bgpd |
| `peer <A.B.C.D> allow-as-loop` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `peer <A.B.C.D> as-override` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> capability orf ip-prefix both` | +8 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `peer <A.B.C.D> default-route-advertise` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate` | bgpd |
| `peer <A.B.C.D> default-route-advertise route-policy <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate route-map RMAP_NAME` | bgpd |
| `peer <A.B.C.D> disable-addpath-rx` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `peer <A.B.C.D> distribute-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) [force]` | bgpd |
| `peer <A.B.C.D> maximum-prefix-out <1-4294967295>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out (1-4294967295)` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> restart <1-65535>` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) restart (1-65535) [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> <1-100> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) (1-100) warning-only [force]` | bgpd |
| `peer <A.B.C.D> route-limit <1-4294967295> warning-only` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix (1-4294967295) warning-only [force]` | bgpd |
| `peer <A.B.C.D> next-hop-local all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `peer <A.B.C.D> next-hop-local` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `peer <A.B.C.D> next-hop-local force` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> remove-private-AS all` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> advertise-community` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `peer <A.B.C.D> advertise-community all` | +14 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `peer <A.B.C.D> peer-group <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `peer <A.B.C.D> soo <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo ASN:NN_OR_IP-ADDRESS:NN$soo` | bgpd |
| `peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `peer <A.B.C.D> weight <0-65535>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> weight (0-65535)` | bgpd |
| `undo maximum-paths` | +1 | `no maximum-paths [(1-64)]` | bgpd |
| `undo maximum-paths ibgp` | +2 | `no maximum-paths ibgp [(1-64) [equal-cluster-length]]` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-all-paths` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-all-paths` | bgpd |
| `undo peer <A.B.C.D> addpath-tx-bestpath-per-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> addpath-tx-bestpath-per-AS` | bgpd |
| `undo peer <A.B.C.D> allow-as-loop` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> allowas-in [<(1-10)¦origin>]` | bgpd |
| `undo peer <A.B.C.D> as-override` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> as-override` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> capability orf ip-prefix both` | +8 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> capability orf prefix-list <both¦send¦receive>` | bgpd |
| `undo peer <A.B.C.D> default-route-advertise` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> default-originate [route-map RMAP_NAME]` | bgpd |
| `undo peer <A.B.C.D> disable-addpath-rx` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> disable-addpath-rx` | bgpd |
| `undo peer <A.B.C.D> distribute-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> distribute-list ACCESSLIST_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> route-limit <TEXT>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix [(1-4294967295) [(1-100)] [restart (1-65535)] [warning-only] [force]]` | bgpd |
| `undo peer <A.B.C.D> maximum-prefix-out` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> maximum-prefix-out [(1-4294967295)]` | bgpd |
| `undo peer <A.B.C.D> next-hop-local all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self all` | bgpd |
| `undo peer <A.B.C.D> next-hop-local` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self` | bgpd |
| `undo peer <A.B.C.D> next-hop-local force` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> next-hop-self force` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS all replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS all replace-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS` | bgpd |
| `undo peer <A.B.C.D> remove-private-AS replace-AS` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> remove-private-AS replace-AS` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> advertise-community` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community` | bgpd |
| `undo peer <A.B.C.D> advertise-community all` | +14 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> send-community <both¦all¦extended¦standard¦large>` | bgpd |
| `undo peer <A.B.C.D> peer-group <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> soo` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD>$neighbor soo [ASN:NN_OR_IP-ADDRESS:NN$soo]` | bgpd |
| `undo peer <A.B.C.D> unsuppress-map <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> unsuppress-map WORD` | bgpd |
| `undo peer <A.B.C.D> weight` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> weight [(0-65535)]` | bgpd |

## BGP IPv4 Flowspec 地址族

共 19 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `local-install <IFNAME>` | +1 | `[no] local-install INTERFACE` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> peer-group <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> peer-group <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |

## BGP IPv6 Flowspec 地址族

共 19 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `local-install <IFNAME>` | +1 | `[no] local-install INTERFACE` | bgpd |
| `peer <A.B.C.D> enable` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `peer <A.B.C.D> attribute-unchanged` | +23 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `peer <A.B.C.D> filter-list <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `peer <A.B.C.D> route-policy <STRING> export` | +5 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `peer <A.B.C.D> reflect-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `peer <A.B.C.D> route-server-client` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `peer <A.B.C.D> peer-group <STRING>` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `peer <A.B.C.D> keep-all-routes` | +2 | `neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |
| `undo peer <A.B.C.D> enable` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> activate` | bgpd |
| `undo peer <A.B.C.D> attribute-unchanged` | +23 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> attribute-unchanged [{as-path¦next-hop¦med}]` | bgpd |
| `undo peer <A.B.C.D> filter-list <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> filter-list AS_PATH_FILTER_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> ip-prefix <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> prefix-list WORD <in¦out>` | bgpd |
| `undo peer <A.B.C.D> route-policy <STRING> export` | +5 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-map RMAP_NAME <in¦out>` | bgpd |
| `undo peer <A.B.C.D> reflect-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-reflector-client` | bgpd |
| `undo peer <A.B.C.D> route-server-client` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> route-server-client` | bgpd |
| `undo peer <A.B.C.D> peer-group <STRING>` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> peer-group PGNAME` | bgpd |
| `undo peer <A.B.C.D> keep-all-routes` | +2 | `no neighbor <A.B.C.D¦X:X::X:X¦WORD> soft-reconfiguration inbound` | bgpd |

## BGP segment-routing srv6

共 2 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `locator <STRING>` |  | `locator NAME$name` | bgpd |
| `undo locator <STRING>` |  | `no locator NAME$name` | bgpd |

## OSPF 视图 [CPE-ospf-1]（区域相关命令在区域视图里可省去 area <id>）

共 143 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `capability opaque` |  | `capability opaque` | ospfd |
| `graceful-restart` | +1 | `graceful-restart [grace-period (1-1800)$grace_period]` | ospfd |
| `undo capability opaque` |  | `no capability opaque` | ospfd |
| `undo graceful-restart` | +1 | `no graceful-restart [grace-period (1-1800)]` | ospfd |
| `undo ospf abr-type cisco` | +3 | `no ospf abr-type <cisco¦ibm¦shortcut¦standard>` | ospfd |
| `undo area <0-4294967295> authentication` | +1 | `no area <A.B.C.D¦(0-4294967295)> authentication` | ospfd |
| `undo area <0-4294967295> default-cost <0-16777215>` | +1 | `no area <A.B.C.D¦(0-4294967295)> default-cost (0-16777215)` | ospfd |
| `undo area <0-4294967295> export-list <STRING>` | +1 | `no area <A.B.C.D¦(0-4294967295)> export-list ACCESSLIST4_NAME` | ospfd |
| `undo area <0-4294967295> filter-list prefix <STRING> export` | +3 | `no area <A.B.C.D¦(0-4294967295)> filter-list prefix PREFIXLIST_NAME <in¦out>` | ospfd |
| `undo area <0-4294967295> import-list <STRING>` | +1 | `no area <A.B.C.D¦(0-4294967295)> import-list ACCESSLIST4_NAME` | ospfd |
| `undo area <0-4294967295> nssa` | +7 | `no area <A.B.C.D¦(0-4294967295)> nssa [<translate-candidate¦translate-never¦translate-always>]` | ospfd |
| `undo area <0-4294967295> nssa no-summary` | +1 | `no area <A.B.C.D¦(0-4294967295)> nssa no-summary` | ospfd |
| `undo area <0-4294967295> nssa suppress-fa` | +1 | `no area <A.B.C.D¦(0-4294967295)> nssa suppress-fa` | ospfd |
| `undo area <0-4294967295> range <PREFIX4>` | +9 | `no area <A.B.C.D¦(0-4294967295)> range A.B.C.D/M [<cost (0-16777215)¦advertise [cost (0-16777215)]¦not-advertise>]` | ospfd |
| `undo area <0-4294967295> range <PREFIX4> substitute <PREFIX4>` | +1 | `no area <A.B.C.D¦(0-4294967295)> range A.B.C.D/M substitute A.B.C.D/M` | ospfd |
| `undo area <0-4294967295> shortcut disable` | +3 | `no area <A.B.C.D¦(0-4294967295)> shortcut <enable¦disable>` | ospfd |
| `undo area <0-4294967295> stub` | +1 | `no area <A.B.C.D¦(0-4294967295)> stub` | ospfd |
| `undo area <0-4294967295> stub no-summary` | +1 | `no area <A.B.C.D¦(0-4294967295)> stub no-summary` | ospfd |
| `undo area <0-4294967295> virtual-link <A.B.C.D>` | +23 | `no area <A.B.C.D¦(0-4294967295)> virtual-link A.B.C.D [authentication [<message-digest¦null>]] [<message-digest-key (1-255) md5 KEY¦authentication-key AUTH_KEY>]` | ospfd |
| `undo area <0-4294967295> virtual-link <A.B.C.D> dead-interval <1-65535>` | +29 | `no area <A.B.C.D¦(0-4294967295)> virtual-link A.B.C.D {hello-interval (1-65535)¦retransmit-interval (1-65535)¦transmit-delay (1-65535)¦dead-interval (1-65535)}` | ospfd |
| `undo auto-cost reference-bandwidth` | +1 | `no auto-cost reference-bandwidth [(1-4294967)]` | ospfd |
| `undo compatible rfc1583` |  | `no compatible rfc1583` | ospfd |
| `undo default-information originate` | +15 | `no default-information originate [{always¦metric (0-16777214)¦metric-type (1-2)¦route-map RMAP_NAME}]` | ospfd |
| `undo default-metric` | +1 | `no default-metric [(0-16777214)]` | ospfd |
| `undo preference <1-255>` |  | `no distance (1-255)` | ospfd |
| `undo preference ospf` | +26 | `no distance ospf [{intra-area [(1-255)]¦inter-area [(1-255)]¦external [(1-255)]}]` | ospfd |
| `undo distribute-list <STRING> export babel` | +11 | `no distribute-list ACCESSLIST4_NAME out <kernel¦connected¦static¦rip¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric>` | ospfd |
| `undo summary-address <PREFIX4>` | +1 | `no summary-address A.B.C.D/M [tag (1-4294967295)]` | ospfd |
| `undo summary-address <PREFIX4> no-advertise` |  | `no summary-address A.B.C.D/M no-advertise` | ospfd |
| `undo graceful-restart helper enable` | +1 | `no graceful-restart helper enable [A.B.C.D$address]` | ospfd |
| `undo graceful-restart helper strict-lsa-checking` |  | `no graceful-restart helper strict-lsa-checking` | ospfd |
| `undo graceful-restart helper planned-only` |  | `no graceful-restart helper planned-only` | ospfd |
| `undo graceful-restart helper supported-grace-time <10-1800>` |  | `no graceful-restart helper supported-grace-time (10-1800)$interval` | ospfd |
| `undo max-metric router-lsa administrative` |  | `no max-metric router-lsa administrative` | ospfd |
| `undo max-metric router-lsa on-shutdown` | +1 | `no max-metric router-lsa on-shutdown [(5-100)]` | ospfd |
| `undo max-metric router-lsa on-startup` | +1 | `no max-metric router-lsa on-startup [(5-86400)]` | ospfd |
| `undo maximum-paths` |  | `no maximum-paths` | ospfd |
| `undo mpls-te` | +1 | `no mpls-te [on]` | ospfd |
| `undo mpls-te export` |  | `no mpls-te export` | ospfd |
| `undo mpls-te inter-as` |  | `no mpls-te inter-as` | ospfd |
| `undo peer <A.B.C.D>` | +2 | `no neighbor A.B.C.D [priority (0-255) [poll-interval (1-65525)]]` | ospfd |
| `undo peer <A.B.C.D> poll-interval <1-65535>` | +1 | `no neighbor A.B.C.D poll-interval (1-65535) [priority (0-255)]` | ospfd |
| `undo network <PREFIX4> area <0-4294967295>` | +1 | `no network A.B.C.D/M area <A.B.C.D¦(0-4294967295)>` | ospfd |
| `undo ospf opaque-lsa` |  | `no ospf opaque-lsa` | ospfd |
| `undo silent-interface <IFNAME>` | +1 | `no passive-interface IFNAME [A.B.C.D]` | ospfd |
| `undo silent-interface default` |  | `no passive-interface default` | ospfd |
| `undo proactive-arp` |  | `no proactive-arp` | ospfd |
| `undo import-route ospf <1-65535>` | +15 | `no redistribute <ospf¦table> (1-65535) [{metric (0-16777214)¦metric-type (1-2)¦route-map RMAP_NAME}]` | ospfd |
| `undo import-route babel <TEXT>` | +11 | `no redistribute <kernel¦connected¦static¦rip¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric> [{metric (0-16777214)¦metric-type (1-2)¦route-map RMAP_NAME}]` | ospfd |
| `undo refresh timer` | +1 | `no refresh timer [(10-1800)]` | ospfd |
| `undo ospf rfc1583compatibility` |  | `no ospf rfc1583compatibility` | ospfd |
| `undo aggregation timer` |  | `no aggregation timer` | ospfd |
| `undo ospf router-id` | +1 | `no ospf router-id [A.B.C.D]` | ospfd |
| `undo segment-routing` | +1 | `no segment-routing [on]` | ospfd |
| `undo fast-reroute ti-lfa` | +1 | `no fast-reroute ti-lfa [node-protection]` | ospfd |
| `undo timer lsa min-arrival` | +1 | `no timers lsa min-arrival [(0-600000)]` | ospfd |
| `undo timer throttle lsa all` | +1 | `no timers throttle lsa all [(0-5000)]` | ospfd |
| `undo timer throttle spf` | +1 | `no timers throttle spf [(0-600000)(0-600000)(0-600000)]` | ospfd |
| `undo ospf write-multiplier <1-100>` |  | `no ospf write-multiplier (1-100)` | ospfd |
| `undo pce address` | +1 | `no pce address [A.B.C.D]` | ospfd |
| `undo pce flag` |  | `no pce flag` | ospfd |
| `undo pce domain as <0-65535>` |  | `no pce domain as (0-65535)` | ospfd |
| `undo pce peer as <0-65535>` |  | `no pce neighbor as (0-65535)` | ospfd |
| `undo pce scope` | +1 | `no pce scope [BITPATTERN]` | ospfd |
| `undo router-info` |  | `no router-info` | ospfd |
| `undo segment-routing global-block` | +1 | `no segment-routing global-block [(16-1048575) (16-1048575) local-block (16-1048575) (16-1048575)]` | ospfd |
| `undo segment-routing node-msd` | +1 | `no segment-routing node-msd [(1-16)]` | ospfd |
| `undo segment-routing prefix <PREFIX4>` | +3 | `no segment-routing prefix A.B.C.D/M [index (0-65535)¦no-php-flag¦explicit-null]` | ospfd |
| `ospf abr-type cisco` | +3 | `ospf abr-type <cisco¦ibm¦shortcut¦standard>` | ospfd |
| `area <0-4294967295> authentication` | +1 | `area <A.B.C.D¦(0-4294967295)> authentication` | ospfd |
| `area <0-4294967295> authentication message-digest` | +3 | `[no] area <A.B.C.D¦(0-4294967295)> authentication message-digest` | ospfd |
| `area <0-4294967295> default-cost <0-16777215>` | +1 | `area <A.B.C.D¦(0-4294967295)> default-cost (0-16777215)` | ospfd |
| `area <0-4294967295> export-list <STRING>` | +1 | `area <A.B.C.D¦(0-4294967295)> export-list ACCESSLIST4_NAME` | ospfd |
| `area <0-4294967295> filter-list prefix <STRING> export` | +3 | `area <A.B.C.D¦(0-4294967295)> filter-list prefix PREFIXLIST_NAME <in¦out>` | ospfd |
| `area <0-4294967295> import-list <STRING>` | +1 | `area <A.B.C.D¦(0-4294967295)> import-list ACCESSLIST4_NAME` | ospfd |
| `area <0-4294967295> nssa` | +1 | `area <A.B.C.D¦(0-4294967295)> nssa` | ospfd |
| `area <0-4294967295> nssa no-summary` | +1 | `area <A.B.C.D¦(0-4294967295)> nssa no-summary` | ospfd |
| `area <0-4294967295> nssa suppress-fa` | +1 | `area <A.B.C.D¦(0-4294967295)> nssa suppress-fa` | ospfd |
| `area <0-4294967295> nssa translate-always` | +5 | `area <A.B.C.D¦(0-4294967295)> nssa <translate-candidate¦translate-never¦translate-always>` | ospfd |
| `area <0-4294967295> range <PREFIX4>` | +5 | `area <A.B.C.D¦(0-4294967295)> range A.B.C.D/M [advertise [cost (0-16777215)]]` | ospfd |
| `area <0-4294967295> range <PREFIX4> cost <0-16777215>` | +5 | `area <A.B.C.D¦(0-4294967295)> range A.B.C.D/M {cost (0-16777215)¦substitute A.B.C.D/M}` | ospfd |
| `area <0-4294967295> range <PREFIX4> not-advertise` | +1 | `area <A.B.C.D¦(0-4294967295)> range A.B.C.D/M not-advertise` | ospfd |
| `area <0-4294967295> shortcut default` | +5 | `area <A.B.C.D¦(0-4294967295)> shortcut <default¦enable¦disable>` | ospfd |
| `area <0-4294967295> stub` | +1 | `area <A.B.C.D¦(0-4294967295)> stub` | ospfd |
| `area <0-4294967295> stub no-summary` | +1 | `area <A.B.C.D¦(0-4294967295)> stub no-summary` | ospfd |
| `area <0-4294967295> virtual-link <A.B.C.D>` | +23 | `area <A.B.C.D¦(0-4294967295)> virtual-link A.B.C.D [authentication [<message-digest¦null>]] [<message-digest-key (1-255) md5 KEY¦authentication-key AUTH_KEY>]` | ospfd |
| `area <0-4294967295> virtual-link <A.B.C.D> dead-interval <1-65535>` | +29 | `area <A.B.C.D¦(0-4294967295)> virtual-link A.B.C.D {hello-interval (1-65535)¦retransmit-interval (1-65535)¦transmit-delay (1-65535)¦dead-interval (1-65535)}` | ospfd |
| `auto-cost reference-bandwidth <1-4294967>` |  | `auto-cost reference-bandwidth (1-4294967)` | ospfd |
| `compatible rfc1583` |  | `compatible rfc1583` | ospfd |
| `default-information originate` | +15 | `default-information originate [{always¦metric (0-16777214)¦metric-type (1-2)¦route-map RMAP_NAME}]` | ospfd |
| `default-metric <0-16777214>` |  | `default-metric (0-16777214)` | ospfd |
| `preference <1-255>` |  | `distance (1-255)` | ospfd |
| `preference ospf` | +7 | `distance ospf {intra-area (1-255)¦inter-area (1-255)¦external (1-255)}` | ospfd |
| `distribute-list <STRING> export babel` | +11 | `distribute-list ACCESSLIST4_NAME out <kernel¦connected¦static¦rip¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric>` | ospfd |
| `summary-address <PREFIX4>` | +1 | `summary-address A.B.C.D/M [tag (1-4294967295)]` | ospfd |
| `summary-address <PREFIX4> no-advertise` |  | `summary-address A.B.C.D/M no-advertise` | ospfd |
| `graceful-restart helper enable` | +1 | `graceful-restart helper enable [A.B.C.D$address]` | ospfd |
| `graceful-restart helper strict-lsa-checking` |  | `graceful-restart helper strict-lsa-checking` | ospfd |
| `graceful-restart helper planned-only` |  | `graceful-restart helper planned-only` | ospfd |
| `graceful-restart helper supported-grace-time <10-1800>` |  | `graceful-restart helper supported-grace-time (10-1800)$interval` | ospfd |
| `log-adjacency-changes` |  | `log-adjacency-changes` | ospfd |
| `log-adjacency-changes detail` |  | `log-adjacency-changes detail` | ospfd |
| `ospf lsa-refresh` | +3 | `[no$no] ospf lsa-refresh [(120-1800)]$value` | ospfd |
| `max-metric router-lsa administrative` |  | `max-metric router-lsa administrative` | ospfd |
| `max-metric router-lsa on-shutdown <5-100>` |  | `max-metric router-lsa on-shutdown (5-100)` | ospfd |
| `max-metric router-lsa on-startup <5-86400>` |  | `max-metric router-lsa on-startup (5-86400)` | ospfd |
| `maximum-paths <1-64>` |  | `maximum-paths (1-64)` | ospfd |
| `ospf maxage-delay` | +3 | `[no$no] ospf maxage-delay [(0-60)]$value` | ospfd |
| `mpls-te export` |  | `mpls-te export` | ospfd |
| `mpls-te inter-as area <0-4294967295>` | +1 | `mpls-te inter-as area <A.B.C.D¦(0-4294967295)>` | ospfd |
| `mpls-te inter-as as` |  | `mpls-te inter-as as` | ospfd |
| `mpls-te on` |  | `mpls-te on` | ospfd |
| `mpls-te router-address <A.B.C.D>` |  | `mpls-te router-address A.B.C.D` | ospfd |
| `peer <A.B.C.D>` | +2 | `neighbor A.B.C.D [priority (0-255) [poll-interval (1-65535)]]` | ospfd |
| `peer <A.B.C.D> poll-interval <1-65535>` | +1 | `neighbor A.B.C.D poll-interval (1-65535) [priority (0-255)]` | ospfd |
| `network <PREFIX4> area <0-4294967295>` | +1 | `network A.B.C.D/M area <A.B.C.D¦(0-4294967295)>` | ospfd |
| `ospf opaque-lsa` |  | `ospf opaque-lsa` | ospfd |
| `silent-interface <IFNAME>` | +1 | `passive-interface IFNAME [A.B.C.D]` | ospfd |
| `silent-interface default` |  | `passive-interface default` | ospfd |
| `proactive-arp` |  | `proactive-arp` | ospfd |
| `import-route ospf <1-65535>` | +15 | `redistribute <ospf¦table> (1-65535) [{metric (0-16777214)¦metric-type (1-2)¦route-map RMAP_NAME}]` | ospfd |
| `import-route babel <TEXT>` | +11 | `redistribute <kernel¦connected¦static¦rip¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric> [{metric (0-16777214)¦metric-type (1-2)¦route-map RMAP_NAME}]` | ospfd |
| `refresh timer <10-1800>` |  | `refresh timer (10-1800)` | ospfd |
| `ospf rfc1583compatibility` |  | `ospf rfc1583compatibility` | ospfd |
| `aggregation timer <5-1800>` |  | `aggregation timer (5-1800)` | ospfd |
| `ospf router-id <A.B.C.D>` |  | `ospf router-id A.B.C.D` | ospfd |
| `router-id <A.B.C.D>` |  | `router-id A.B.C.D` | ospfd |
| `ospf send-extra-data zebra` | +1 | `[no] ospf send-extra-data zebra` | ospfd |
| `segment-routing on` |  | `segment-routing on` | ospfd |
| `fast-reroute ti-lfa` | +1 | `fast-reroute ti-lfa [node-protection]` | ospfd |
| `timer lsa min-arrival <0-600000>` |  | `timers lsa min-arrival (0-600000)` | ospfd |
| `timer throttle lsa all <0-5000>` |  | `timers throttle lsa all (0-5000)` | ospfd |
| `timer throttle spf <0-600000> <0-600000> <0-600000>` |  | `timers throttle spf (0-600000) (0-600000) (0-600000)` | ospfd |
| `ospf write-multiplier <1-100>` |  | `ospf write-multiplier (1-100)` | ospfd |
| `pce address <A.B.C.D>` |  | `pce address A.B.C.D` | ospfd |
| `pce flag <STRING>` |  | `pce flag BITPATTERN` | ospfd |
| `pce domain as <0-65535>` |  | `pce domain as (0-65535)` | ospfd |
| `pce peer as <0-65535>` |  | `pce neighbor as (0-65535)` | ospfd |
| `pce scope <STRING>` |  | `pce scope BITPATTERN` | ospfd |
| `router-info area` | +2 | `router-info <as¦area [A.B.C.D]>` | ospfd |
| `segment-routing global-block <16-1048575> <16-1048575>` | +1 | `segment-routing global-block (16-1048575) (16-1048575) [local-block (16-1048575) (16-1048575)]` | ospfd |
| `segment-routing node-msd <1-16>` |  | `segment-routing node-msd (1-16)` | ospfd |
| `segment-routing prefix <PREFIX4> index <0-65535>` | +2 | `segment-routing prefix A.B.C.D/M index (0-65535) [no-php-flag¦explicit-null]` | ospfd |

## OSPFv3 视图（ospfv3）

共 57 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `area <0-4294967295> export-list <STRING>` | +1 | `area <A.B.C.D¦(0-4294967295)> export-list ACCESSLIST6_NAME` | ospf6d |
| `area <0-4294967295> filter-list prefix <STRING> export` | +3 | `area <A.B.C.D¦(0-4294967295)> filter-list prefix PREFIXLIST_NAME <in¦out>` | ospf6d |
| `area <0-4294967295> import-list <STRING>` | +1 | `area <A.B.C.D¦(0-4294967295)> import-list ACCESSLIST6_NAME` | ospf6d |
| `area <0-4294967295> nssa range <PREFIX6>` | +5 | `area <A.B.C.D¦(0-4294967295)>$area nssa range X:X::X:X/M$prefix [<not-advertise$not_adv¦cost (0-16777215)$cost>]` | ospf6d |
| `area <0-4294967295> range <PREFIX6>` | +7 | `area <A.B.C.D¦(0-4294967295)> range X:X::X:X/M [<advertise¦not-advertise¦cost (0-16777215)>]` | ospf6d |
| `auto-cost reference-bandwidth <1-4294967>` |  | `auto-cost reference-bandwidth (1-4294967)` | ospf6d |
| `undo area <0-4294967295> export-list <STRING>` | +1 | `no area <A.B.C.D¦(0-4294967295)> export-list ACCESSLIST6_NAME` | ospf6d |
| `undo area <0-4294967295> filter-list prefix <STRING> export` | +3 | `no area <A.B.C.D¦(0-4294967295)> filter-list prefix PREFIXLIST_NAME <in¦out>` | ospf6d |
| `undo area <0-4294967295> import-list <STRING>` | +1 | `no area <A.B.C.D¦(0-4294967295)> import-list ACCESSLIST6_NAME` | ospf6d |
| `undo area <0-4294967295> nssa range <PREFIX6>` | +5 | `no area <A.B.C.D¦(0-4294967295)>$area nssa range X:X::X:X/M$prefix [<not-advertise¦cost (0-16777215)>]` | ospf6d |
| `undo area <0-4294967295> range <PREFIX6>` | +7 | `no area <A.B.C.D¦(0-4294967295)> range X:X::X:X/M [<advertise¦not-advertise¦cost (0-16777215)>]` | ospf6d |
| `undo auto-cost reference-bandwidth` | +1 | `no auto-cost reference-bandwidth [(1-4294967)]` | ospf6d |
| `undo area <0-4294967295> nssa` | +19 | `no area <A.B.C.D¦(0-4294967295)>$area_str nssa [{ default-information-originate [{metric (0-16777214)¦metric-type (1-2)}] ¦no-summary }]` | ospf6d |
| `undo area <0-4294967295> stub` | +1 | `no area <A.B.C.D¦(0-4294967295)> stub` | ospf6d |
| `undo area <0-4294967295> stub no-summary` | +1 | `no area <A.B.C.D¦(0-4294967295)> stub no-summary` | ospf6d |
| `undo default-information originate` | +15 | `no default-information originate [{always¦metric (0-16777214)¦metric-type (1-2)¦route-map RMAP_NAME}]` | ospf6d |
| `undo preference <1-255>` |  | `no distance (1-255)` | ospf6d |
| `undo preference ospf6` | +26 | `no distance ospf6 [{intra-area [(1-255)]¦inter-area [(1-255)]¦external [(1-255)]}]` | ospf6d |
| `undo summary-address <PREFIX6>` | +7 | `no summary-address X:X::X:X/M$prefix [tag (1-4294967295)] [{metric (0-16777215) ¦ metric-type (1-2)}]` | ospf6d |
| `undo summary-address <PREFIX6> no-advertise` |  | `no summary-address X:X::X:X/M$prefix no-advertise` | ospf6d |
| `undo graceful-restart helper lsa-check-disable` |  | `no graceful-restart helper lsa-check-disable` | ospf6d |
| `undo graceful-restart helper planned-only` |  | `no graceful-restart helper planned-only` | ospf6d |
| `undo graceful-restart helper supported-grace-time <10-1800>` |  | `no graceful-restart helper supported-grace-time (10-1800)$interval` | ospf6d |
| `undo interface <IFNAME> area <0-4294967295>` | +1 | `no interface IFNAME area <A.B.C.D¦(0-4294967295)>` | ospf6d |
| `undo maximum-paths` | +1 | `no maximum-paths [(1-64)]` | ospf6d |
| `undo import-route babel <TEXT>` | +10 | `no redistribute <kernel¦connected¦static¦ripng¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric>[{metric (0-16777214)¦metric-type (1-2)¦route-map RMAP_NAME}]` | ospf6d |
| `undo aggregation timer` | +1 | `no aggregation timer [5-1800]` | ospf6d |
| `undo ospf6 router-id` | +1 | `no ospf6 router-id [A.B.C.D]` | ospf6d |
| `undo stub-router administrative` |  | `no stub-router administrative` | ospf6d |
| `undo timer lsa min-arrival` | +1 | `no timers lsa min-arrival [(0-600000)]` | ospf6d |
| `undo timer throttle spf` | +1 | `no timers throttle spf [(0-600000) (0-600000) (0-600000)]` | ospf6d |
| `area <0-4294967295> nssa` | +19 | `area <A.B.C.D¦(0-4294967295)>$area_str nssa [{ default-information-originate$dflt_originate [{metric (0-16777214)$mval¦metric-type (1-2)$mtype}] ¦no-summary$no_summary }]` | ospf6d |
| `area <0-4294967295> stub` | +1 | `area <A.B.C.D¦(0-4294967295)> stub` | ospf6d |
| `area <0-4294967295> stub no-summary` | +1 | `area <A.B.C.D¦(0-4294967295)> stub no-summary` | ospf6d |
| `default-information originate` | +15 | `default-information originate [{always$always¦metric (0-16777214)$mval¦metric-type (1-2)$mtype¦route-map RMAP_NAME$rtmap}]` | ospf6d |
| `preference <1-255>` |  | `distance (1-255)` | ospf6d |
| `preference ospf6` | +7 | `distance ospf6 {intra-area (1-255)¦inter-area (1-255)¦external (1-255)}` | ospf6d |
| `summary-address <PREFIX6>` | +7 | `summary-address X:X::X:X/M$prefix [tag (1-4294967295)] [{metric (0-16777215) ¦ metric-type (1-2)$mtype}]` | ospf6d |
| `summary-address <PREFIX6> no-advertise` |  | `summary-address X:X::X:X/M$prefix no-advertise` | ospf6d |
| `undo graceful-restart helper enable` | +1 | `no graceful-restart helper enable [A.B.C.D$rtr_id]` | ospf6d |
| `graceful-restart helper lsa-check-disable` |  | `graceful-restart helper lsa-check-disable` | ospf6d |
| `graceful-restart helper enable` | +1 | `graceful-restart helper enable [A.B.C.D$rtr_id]` | ospf6d |
| `graceful-restart helper planned-only` |  | `graceful-restart helper planned-only` | ospf6d |
| `graceful-restart helper supported-grace-time <10-1800>` |  | `graceful-restart helper supported-grace-time (10-1800)$interval` | ospf6d |
| `graceful-restart` | +1 | `graceful-restart [grace-period (1-1800)$grace_period]` | ospf6d |
| `interface <IFNAME> area <0-4294967295>` | +1 | `interface IFNAME area <A.B.C.D¦(0-4294967295)>` | ospf6d |
| `log-adjacency-changes` |  | `log-adjacency-changes` | ospf6d |
| `log-adjacency-changes detail` |  | `log-adjacency-changes detail` | ospf6d |
| `maximum-paths <1-64>` |  | `maximum-paths (1-64)` | ospf6d |
| `undo graceful-restart` | +1 | `no graceful-restart [period (1-1800)]` | ospf6d |
| `import-route babel <TEXT>` | +10 | `redistribute <kernel¦connected¦static¦ripng¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric>[{metric (0-16777214)¦metric-type (1-2)$metric_type¦route-map RMAP_NAME$rmap_str}]` | ospf6d |
| `aggregation timer <5-1800>` |  | `aggregation timer (5-1800)` | ospf6d |
| `ospf6 router-id <A.B.C.D>` |  | `ospf6 router-id A.B.C.D` | ospf6d |
| `ospf6 send-extra-data zebra` | +1 | `[no] ospf6 send-extra-data zebra` | ospf6d |
| `stub-router administrative` |  | `stub-router administrative` | ospf6d |
| `timer lsa min-arrival <0-600000>` |  | `timers lsa min-arrival (0-600000)` | ospf6d |
| `timer throttle spf <0-600000> <0-600000> <0-600000>` |  | `timers throttle spf (0-600000) (0-600000) (0-600000)` | ospf6d |

## IS-IS 视图 [CPE-isis-1]

共 55 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `lsp-mtu <128-4352>` |  | `lsp-mtu (128-4352)$val` | isisd |
| `area-password md5 <STRING>` | +5 | `area-password <clear¦md5>$pwd_type WORD$pwd [authenticate snp <send-only¦validate>$snp]` | isisd |
| `purge-originator` | +1 | `[no] purge-originator` | isisd |
| `attached-bit receive ignore` | +1 | `[no] attached-bit receive ignore` | isisd |
| `attached-bit send` | +1 | `[no] attached-bit send` | isisd |
| `domain-password md5 <STRING>` | +5 | `domain-password <clear¦md5>$pwd_type WORD$pwd [authenticate snp <send-only¦validate>$snp]` | isisd |
| `hostname dynamic` | +1 | `[no] hostname dynamic` | isisd |
| `is-level level-1` | +2 | `is-type <level-1¦level-1-2¦level-2-only>$level` | isisd |
| `default-information originate ipv4 level-1 <TEXT>` | +15 | `[no] default-information originate <ipv4¦ipv6>$ip <level-1¦level-2>$level [always]$always [{metric (0-16777215)$metric¦route-map RMAP_NAME$rmap}]` | isisd |
| `fast-reroute load-sharing disable` | +5 | `[no] fast-reroute load-sharing disable [<level-1¦level-2>$level]` | isisd |
| `fast-reroute priority-limit critical` | +17 | `[no] fast-reroute priority-limit <critical¦high¦medium>$priority [<level-1¦level-2>$level]` | isisd |
| `fast-reroute lfa tiebreaker downstream index <1-255>` | +17 | `[no] fast-reroute lfa tiebreaker <downstream¦lowest-backup-metric¦node-protecting>$type index (1-255)$index [<level-1¦level-2>$level]` | isisd |
| `fast-reroute remote-lfa ip-prefix <STRING>` | +2 | `fast-reroute remote-lfa prefix-list WORD$plist [<level-1¦level-2>$level]` | isisd |
| `mpls-te export` |  | `mpls-te export` | isisd |
| `mpls-te inter-as` | +7 | `[no] mpls-te inter-as [level-1¦level-1-2¦level-2-only]` | isisd |
| `mpls-te on` |  | `mpls-te on` | isisd |
| `mpls-te router-address <A.B.C.D>` |  | `mpls-te router-address A.B.C.D` | isisd |
| `mpls-te router-address ipv6 <X:X::X:X>` |  | `mpls-te router-address ipv6 X:X::X:X` | isisd |
| `import-route ospfv3 <TEXT>` | +45 | `[no] redistribute <ipv4$ip <kernel¦connected¦static¦rip¦ospf¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric>$proto¦ipv6$ip <kernel¦connected¦static¦ripng¦ospf6¦bgp¦nhrp¦table¦vnc¦babel¦openfabric>$proto> <level-1¦level-2>$level[{metric (0-16777215)¦route-map RMAP_NAME$route_map}]` | isisd |
| `segment-routing on` |  | `segment-routing on` | isisd |
| `segment-routing global-block <16-1048575> <16-1048575>` | +1 | `segment-routing global-block (16-1048575)$gb_lower_bound (16-1048575)$gb_upper_bound [local-block (16-1048575)$lb_lower_bound (16-1048575)$lb_upper_bound]` | isisd |
| `segment-routing node-msd <1-16>` |  | `segment-routing node-msd (1-16)$msd` | isisd |
| `segment-routing prefix <PREFIX4> absolute <16-1048575>` | +23 | `segment-routing prefix <A.B.C.D/M¦X:X::X:X/M>$prefix <absolute$sid_type (16-1048575)$sid_value¦index$sid_type (0-65535)$sid_value> [<no-php-flag¦explicit-null>$lh_behavior] [n-flag-clear$n_flag_clear]` | isisd |
| `topology ipv4-mgmt` | +31 | `[no] topology <standard¦ipv4-unicast¦ipv4-mgmt¦ipv6-unicast¦ipv4-multicast¦ipv6-multicast¦ipv6-mgmt¦ipv6-dstsrc>$topology [overload]$overload` | isisd |
| `log-adjacency-changes` | +1 | `[no] log-adjacency-changes` | isisd |
| `lsp-gen-interval <1-120>` | +2 | `lsp-gen-interval [level-1¦level-2]$level (1-120)$val` | isisd |
| `lsp-refresh-interval <1-65235>` | +2 | `lsp-refresh-interval [level-1¦level-2]$level (1-65235)$val` | isisd |
| `lsp-timers gen-interval <1-120> refresh-interval <1-65235> max-lifetime <350-65535>` | +2 | `lsp-timers [level-1¦level-2]$level gen-interval (1-120)$gen refresh-interval (1-65235)$refresh max-lifetime (350-65535)$lifetime` | isisd |
| `max-lsp-lifetime <350-65535>` | +2 | `max-lsp-lifetime [level-1¦level-2]$level (350-65535)$val` | isisd |
| `cost-style narrow` | +2 | `metric-style <narrow¦transition¦wide>$style` | isisd |
| `network-entity <STRING>` | +1 | `[no] net WORD` | isisd |
| `undo lsp-mtu` | +1 | `no lsp-mtu [(128-4352)]` | isisd |
| `undo area-password` | +1 | `no <area-password¦domain-password>$cmd` | isisd |
| `undo is-level` | +3 | `no is-type [<level-1¦level-1-2¦level-2-only>]` | isisd |
| `undo fast-reroute remote-lfa ip-prefix` | +5 | `no fast-reroute remote-lfa prefix-list [WORD] [<level-1¦level-2>$level]` | isisd |
| `undo mpls-te export` |  | `no mpls-te export` | isisd |
| `undo mpls-te` | +1 | `no mpls-te [on]` | isisd |
| `undo mpls-te router-address` | +1 | `no mpls-te router-address [A.B.C.D]` | isisd |
| `undo mpls-te router-address ipv6` | +1 | `no mpls-te router-address ipv6 [X:X::X:X]` | isisd |
| `undo segment-routing` | +1 | `no segment-routing [on]` | isisd |
| `undo segment-routing global-block` | +1 | `no segment-routing global-block [(16-1048575) (16-1048575) local-block (16-1048575) (16-1048575)]` | isisd |
| `undo segment-routing node-msd` | +1 | `no segment-routing node-msd [(1-16)]` | isisd |
| `undo segment-routing prefix <PREFIX4>` | +27 | `no segment-routing prefix <A.B.C.D/M¦X:X::X:X/M>$prefix [<absolute$sid_type (16-1048575)¦index (0-65535)> [<no-php-flag¦explicit-null>]] [n-flag-clear]` | isisd |
| `undo lsp-gen-interval` | +5 | `no lsp-gen-interval [level-1¦level-2]$level [(1-120)]` | isisd |
| `undo lsp-refresh-interval` | +5 | `no lsp-refresh-interval [level-1¦level-2]$level [(1-65235)]` | isisd |
| `undo lsp-timers` | +5 | `no lsp-timers [level-1¦level-2]$level [gen-interval (1-120) refresh-interval (1-65235) max-lifetime (350-65535)]` | isisd |
| `undo max-lsp-lifetime` | +5 | `no max-lsp-lifetime [level-1¦level-2]$level [(350-65535)]` | isisd |
| `undo cost-style` | +3 | `no metric-style [narrow¦transition¦wide]` | isisd |
| `undo spf-delay-ietf` | +1 | `no spf-delay-ietf [init-delay (0-60000) short-delay (0-60000) long-delay (0-60000) holddown (0-60000) time-to-learn (0-60000)]` | isisd |
| `undo spf-interval` | +5 | `no spf-interval [level-1¦level-2]$level [(1-120)]` | isisd |
| `undo spf prefix-priority critical` | +5 | `no spf prefix-priority <critical¦high¦medium>$priority [ACCESSLIST_NAME]` | isisd |
| `set-overload-bit` | +1 | `[no] set-overload-bit` | isisd |
| `spf-delay-ietf init-delay <0-60000> short-delay <0-60000> long-delay <0-60000> holddown <0-60000> time-to-learn <0-60000>` |  | `spf-delay-ietf init-delay (0-60000) short-delay (0-60000) long-delay (0-60000) holddown (0-60000) time-to-learn (0-60000)` | isisd |
| `spf-interval <1-120>` | +2 | `spf-interval [level-1¦level-2]$level (1-120)$val` | isisd |
| `spf prefix-priority critical <STRING>` | +2 | `spf prefix-priority <critical¦high¦medium>$priority ACCESSLIST_NAME$acl_name` | isisd |

## RIP 视图

共 23 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `route-policy <STRING> export <IFNAME>` | +1 | `route-map RMAP_NAME <in¦out> IFNAME` | lib |
| `undo route-policy <STRING> export <IFNAME>` | +1 | `no route-map ROUTEMAP_NAME <in¦out> IFNAME` | lib |
| `undo default-metric` | +1 | `no default-metric [(1-16)]` | ripd |
| `undo preference` | +1 | `no distance [(1-255)]` | ripd |
| `undo timer basic` | +1 | `no timers basic [(5-2147483647) (5-2147483647) (5-2147483647)]` | ripd |
| `undo version` | +1 | `no version [(1-2)]` | ripd |
| `allow-ecmp` | +1 | `[no] allow-ecmp` | ripd |
| `default-information originate` | +1 | `[no] default-information originate` | ripd |
| `default-metric <1-16>` |  | `default-metric (1-16)` | ripd |
| `preference <1-255>` |  | `distance (1-255)` | ripd |
| `preference <1-255> <PREFIX4>` | +3 | `[no] distance (1-255) A.B.C.D/M$prefix [WORD$acl]` | ripd |
| `distribute-list <STRING> export` | +7 | `distribute-list [prefix] ACCESSLIST4_NAME <in¦out> [WORD]` | ripd |
| `peer <A.B.C.D>` | +1 | `[no] neighbor A.B.C.D` | ripd |
| `network <STRING>` | +1 | `[no] network WORD` | ripd |
| `network <PREFIX4>` | +1 | `[no] network A.B.C.D/M` | ripd |
| `undo distribute-list <STRING> export` | +7 | `no distribute-list [prefix] ACCESSLIST4_NAME <in¦out> [WORD]` | ripd |
| `offset-list <STRING> export <0-16>` | +7 | `[no] offset-list ACCESSLIST4_NAME$acl <in¦out>$direction (0-16)$metric [IFNAME]` | ripd |
| `silent-interface default` | +1 | `[no] passive-interface default` | ripd |
| `silent-interface <IFNAME>` | +1 | `[no] passive-interface IFNAME` | ripd |
| `import-route babel <TEXT>` | +23 | `[no] redistribute <kernel¦connected¦static¦ospf¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric>$protocol [{metric (0-16)¦route-map RMAP_NAME$route_map}]` | ripd |
| `route <PREFIX4>` | +1 | `[no] route A.B.C.D/M` | ripd |
| `timer basic <5-2147483647> <5-2147483647> <5-2147483647>` |  | `timers basic (5-2147483647)$update (5-2147483647)$timeout (5-2147483647)$garbage` | ripd |
| `version <1-2>` |  | `version (1-2)` | ripd |

## RIPng 视图

共 15 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `undo default-metric` | +1 | `no default-metric [(1-16)]` | ripngd |
| `undo timer basic` | +1 | `no timers basic [(1-65535) (1-65535) (1-65535)]` | ripngd |
| `aggregate-address <PREFIX6>` | +1 | `[no] aggregate-address X:X::X:X/M` | ripngd |
| `allow-ecmp` | +1 | `[no] allow-ecmp` | ripngd |
| `default-information originate` | +1 | `[no] default-information originate` | ripngd |
| `default-metric <1-16>` |  | `default-metric (1-16)` | ripngd |
| `ipv6 distribute-list <STRING> export` | +7 | `ipv6 distribute-list [prefix] ACCESSLIST6_NAME <in¦out> [WORD]` | ripngd |
| `network <STRING>` | +1 | `[no] network WORD` | ripngd |
| `network <PREFIX6>` | +1 | `[no] network X:X::X:X/M` | ripngd |
| `undo ipv6 distribute-list <STRING> export` | +7 | `no ipv6 distribute-list [prefix] ACCESSLIST6_NAME <in¦out> [WORD]` | ripngd |
| `offset-list <STRING> export <0-16>` | +7 | `[no] offset-list ACCESSLIST6_NAME$acl <in¦out>$direction (0-16)$metric [IFNAME]` | ripngd |
| `silent-interface <IFNAME>` | +1 | `[no] passive-interface IFNAME` | ripngd |
| `import-route babel <TEXT>` | +21 | `[no] redistribute <kernel¦connected¦static¦ospf6¦isis¦bgp¦nhrp¦table¦vnc¦babel¦openfabric>$protocol [{metric (0-16)¦route-map RMAP_NAME$route_map}]` | ripngd |
| `route <PREFIX6>` | +1 | `[no] route X:X::X:X/M` | ripngd |
| `timer basic <1-65535> <1-65535> <1-65535>` |  | `timers basic (1-65535)$update (1-65535)$timeout (1-65535)$garbage` | ripngd |

## 路由策略视图 [CPE-route-policy]

共 171 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `if-match alias <STRING>` |  | `match alias ALIAS_NAME` | bgpd |
| `if-match as-path <STRING>` |  | `match as-path AS_PATH_FILTER_NAME` | bgpd |
| `if-match community <1-99>` | +5 | `match community <(1-99)¦(100-500)¦COMMUNITY_LIST_NAME> [exact-match]` | bgpd |
| `if-match extcommunity <1-99>` | +2 | `match extcommunity <(1-99)¦(100-500)¦EXTCOMMUNITY_LIST_NAME>` | bgpd |
| `if-match evpn default-route` |  | `match evpn default-route` | bgpd |
| `if-match evpn rd <STRING>` |  | `match evpn rd ASN:NN_OR_IP-ADDRESS:NN` | bgpd |
| `if-match evpn route-type 1` | +9 | `match evpn route-type <ead¦1¦macip¦2¦multicast¦3¦es¦4¦prefix¦5>` | bgpd |
| `if-match evpn vni <1-16777215>` |  | `match evpn vni (1-16777215)` | bgpd |
| `if-match interface <IFNAME>` |  | `match interface IFNAME` | lib |
| `if-match ip address <STRING>` |  | `match ip address ACCESSLIST4_NAME$name` | lib |
| `if-match ip address prefix-len <0-32>` |  | `match ip address prefix-len (0-32)$length` | zebra |
| `if-match ip-prefix <STRING>` |  | `match ip address prefix-list PREFIXLIST_NAME$name` | lib |
| `if-match ip next-hop <STRING>` |  | `match ip next-hop ACCESSLIST4_NAME$name` | lib |
| `if-match ip next-hop ip-prefix <STRING>` |  | `match ip next-hop prefix-list PREFIXLIST_NAME$name` | lib |
| `if-match ip next-hop type blackhole` |  | `match ip next-hop type <blackhole>$type` | lib |
| `if-match ip next-hop prefix-len <0-32>` |  | `match ip next-hop prefix-len (0-32)$length` | zebra |
| `if-match ip route-source <STRING>` |  | `match ip route-source ACCESSLIST4_NAME` | bgpd |
| `if-match ip route-source ip-prefix <STRING>` |  | `match ip route-source prefix-list PREFIXLIST_NAME` | bgpd |
| `if-match ip next-hop address <A.B.C.D>` |  | `match ip next-hop address A.B.C.D` | bgpd |
| `if-match ipv6 address <STRING>` |  | `match ipv6 address ACCESSLIST6_NAME$name` | lib |
| `if-match ipv6 address prefix-len <0-128>` |  | `match ipv6 address prefix-len (0-128)$length` | zebra |
| `if-match ipv6 address prefix-list <STRING>` |  | `match ipv6 address prefix-list PREFIXLIST_NAME$name` | lib |
| `if-match ipv6 next-hop address <X:X::X:X>` |  | `match ipv6 next-hop address X:X::X:X` | bgpd |
| `if-match ipv6 next-hop <STRING>` |  | `match ipv6 next-hop ACCESSLIST6_NAME` | bgpd |
| `if-match ipv6 next-hop <X:X::X:X>` |  | `match ipv6 next-hop X:X::X:X` | bgpd |
| `if-match ipv6 next-hop ip-prefix <STRING>` |  | `match ipv6 next-hop prefix-list PREFIXLIST_NAME` | bgpd |
| `if-match ipv6 next-hop type blackhole` |  | `match ipv6 next-hop type <blackhole>$type` | lib |
| `if-match large-community <1-99>` | +5 | `match large-community <(1-99)¦(100-500)¦LCOMMUNITY_LIST_NAME> [exact-match]` | bgpd |
| `if-match local-preference <0-4294967295>` |  | `match local-preference (0-4294967295)` | bgpd |
| `if-match mac address <STRING>` |  | `match mac address ACCESSLIST_MAC_NAME` | bgpd |
| `if-match metric <0-4294967295>` |  | `match metric (0-4294967295)$metric` | lib |
| `if-match origin egp` | +2 | `match origin <egp¦igp¦incomplete>` | bgpd |
| `if-match peer <A.B.C.D>` | +2 | `match peer <A.B.C.D$addrv4¦X:X::X:X$addrv6¦WORD$intf>` | bgpd |
| `if-match peer local` |  | `match peer local` | bgpd |
| `if-match probability <0-100>` |  | `match probability (0-100)` | bgpd |
| `if-match rpki-extcommunity invalid` | +5 | `[no$no] match rpki-extcommunity <valid¦invalid¦notfound>` | bgpd |
| `if-match source-instance <0-255>` |  | `match source-instance (0-255)$instance` | zebra |
| `if-match source-protocol babel` | +14 | `match source-protocol <kernel¦connected¦static¦rip¦ripng¦ospf¦ospf6¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric>$proto` | zebra |
| `if-match tag <1-4294967295>` |  | `match tag (1-4294967295)$tag` | lib |
| `if-match source-vrf <STRING>` |  | `match source-vrf NAME$vrf_name` | bgpd |
| `undo if-match alias` | +1 | `no match alias [ALIAS_NAME]` | bgpd |
| `undo if-match as-path` | +1 | `no match as-path [AS_PATH_FILTER_NAME]` | bgpd |
| `undo if-match community` | +6 | `no match community [<(1-99)¦(100-500)¦COMMUNITY_LIST_NAME> [exact-match]]` | bgpd |
| `undo if-match extcommunity` | +3 | `no match extcommunity [<(1-99)¦(100-500)¦EXTCOMMUNITY_LIST_NAME>]` | bgpd |
| `undo if-match evpn default-route` |  | `no match evpn default-route` | bgpd |
| `undo if-match evpn rd <STRING>` |  | `no match evpn rd ASN:NN_OR_IP-ADDRESS:NN` | bgpd |
| `undo if-match evpn route-type 1` | +9 | `no match evpn route-type <ead¦1¦macip¦2¦multicast¦3¦es¦4¦prefix¦5>` | bgpd |
| `undo if-match evpn vni <1-16777215>` |  | `no match evpn vni (1-16777215)` | bgpd |
| `undo if-match interface` | +1 | `no match interface [IFNAME]` | lib |
| `undo if-match ip address` | +1 | `no match ip address [ACCESSLIST4_NAME]` | lib |
| `undo if-match ip address prefix-len` | +1 | `no match ip address prefix-len [(0-32)]` | zebra |
| `undo if-match ip-prefix` | +1 | `no match ip address prefix-list [PREFIXLIST_NAME]` | lib |
| `undo if-match ip next-hop` | +1 | `no match ip next-hop [ACCESSLIST4_NAME]` | lib |
| `undo if-match ip next-hop ip-prefix` | +1 | `no match ip next-hop prefix-list [PREFIXLIST_NAME]` | lib |
| `undo if-match ip next-hop type` | +1 | `no match ip next-hop type [<blackhole>]` | lib |
| `undo if-match ip next-hop prefix-len` | +1 | `no match ip next-hop prefix-len [(0-32)]` | zebra |
| `undo if-match ip route-source` | +1 | `no match ip route-source [ACCESSLIST4_NAME]` | bgpd |
| `undo if-match ip route-source ip-prefix` | +1 | `no match ip route-source prefix-list [PREFIXLIST_NAME]` | bgpd |
| `undo if-match ip next-hop address` | +1 | `no match ip next-hop address [A.B.C.D]` | bgpd |
| `undo if-match ipv6 address` | +1 | `no match ipv6 address [ACCESSLIST6_NAME]` | lib |
| `undo if-match ipv6 address prefix-len` | +1 | `no match ipv6 address prefix-len [(0-128)]` | zebra |
| `undo if-match ipv6 address prefix-list` | +1 | `no match ipv6 address prefix-list [PREFIXLIST_NAME]` | lib |
| `undo if-match ipv6 next-hop address <X:X::X:X>` |  | `no match ipv6 next-hop address X:X::X:X` | bgpd |
| `undo if-match ipv6 next-hop` | +1 | `no match ipv6 next-hop [ACCESSLIST6_NAME]` | bgpd |
| `undo if-match ipv6 next-hop <X:X::X:X>` |  | `no match ipv6 next-hop X:X::X:X` | bgpd |
| `undo if-match ipv6 next-hop ip-prefix` | +1 | `no match ipv6 next-hop prefix-list [PREFIXLIST_NAME]` | bgpd |
| `undo if-match ipv6 next-hop type` | +1 | `no match ipv6 next-hop type [<blackhole>]` | lib |
| `undo if-match large-community` | +6 | `no match large-community [<(1-99)¦(100-500)¦LCOMMUNITY_LIST_NAME> [exact-match]]` | bgpd |
| `undo if-match local-preference` | +1 | `no match local-preference [(0-4294967295)]` | bgpd |
| `undo if-match mac address <STRING>` |  | `no match mac address ACCESSLIST_MAC_NAME` | bgpd |
| `undo if-match metric` | +1 | `no match metric [(0-4294967295)]` | lib |
| `undo if-match origin` | +3 | `no match origin [<egp¦igp¦incomplete>]` | bgpd |
| `undo if-match peer` | +4 | `no match peer [<local¦A.B.C.D¦X:X::X:X¦WORD>]` | bgpd |
| `undo if-match probability` | +1 | `no match probability [(1-99)]` | bgpd |
| `undo if-match source-instance` | +1 | `no match source-instance [(0-255)]` | zebra |
| `undo if-match source-protocol` | +15 | `no match source-protocol [<kernel¦connected¦static¦rip¦ripng¦ospf¦ospf6¦isis¦bgp¦eigrp¦nhrp¦table¦vnc¦babel¦openfabric>]` | zebra |
| `undo if-match tag` | +1 | `no match tag [(1-4294967295)]` | lib |
| `undo if-match source-vrf <STRING>` |  | `no match source-vrf NAME$vrf_name` | bgpd |
| `undo call` | +1 | `no call [NAME]` | lib |
| `undo continue` | +1 | `no continue [(1-65535)]` | lib |
| `undo description` |  | `no description` | lib |
| `undo on-match goto` |  | `no on-match goto` | lib |
| `undo on-match next` |  | `no on-match next` | lib |
| `undo apply aggregator as` | +1 | `no set aggregator as [(1-4294967295) A.B.C.D]` | bgpd |
| `undo apply as-path exclude` |  | `no set as-path exclude` | bgpd |
| `undo apply as-path exclude <TEXT>` |  | `no set as-path exclude (1-4294967295)...` | bgpd |
| `undo apply as-path` | +1 | `no set as-path prepend [(1-4294967295)]` | bgpd |
| `undo apply as-path last-as` | +1 | `no set as-path prepend last-as [(1-10)]` | bgpd |
| `undo apply as-path replace` | +2 | `no set as-path replace [<any¦(1-4294967295)>]` | bgpd |
| `undo apply atomic-aggregate` |  | `no set atomic-aggregate` | bgpd |
| `undo apply community <TEXT>` |  | `no set community AA:NN...` | bgpd |
| `undo apply comm-list` | +3 | `no set comm-list [<(1-99)¦(100-500)¦COMMUNITY_LIST_NAME> delete]` | bgpd |
| `undo apply community` |  | `no set community` | bgpd |
| `undo apply preference` | +1 | `no set distance [(0-255)]` | bgpd |
| `undo apply extcommunity bandwidth <1-25600>` | +5 | `no set extcommunity bandwidth <(1-25600)¦cumulative¦num-multipaths> [non-transitive]` | bgpd |
| `undo apply extcommunity bandwidth` |  | `no set extcommunity bandwidth` | bgpd |
| `undo apply extcommunity none` |  | `no set extcommunity none` | bgpd |
| `undo apply extcommunity rt <TEXT>` |  | `no set extcommunity rt ASN:NN_OR_IP-ADDRESS:NN...` | bgpd |
| `undo apply extcommunity rt` |  | `no set extcommunity rt` | bgpd |
| `undo apply extcommunity soo <TEXT>` |  | `no set extcommunity soo ASN:NN_OR_IP-ADDRESS:NN...` | bgpd |
| `undo apply extcommunity soo` |  | `no set extcommunity soo` | bgpd |
| `undo apply evpn gateway-ip ipv4 <A.B.C.D>` |  | `no set evpn gateway-ip ipv4 A.B.C.D` | bgpd |
| `undo apply evpn gateway-ip ipv6 <X:X::X:X>` |  | `no set evpn gateway-ip ipv6 X:X::X:X` | bgpd |
| `undo apply ip next-hop` | +1 | `no set ip next-hop [A.B.C.D]` | lib |
| `undo apply ipv6 next-hop global <X:X::X:X>` |  | `no set ipv6 next-hop global X:X::X:X` | bgpd |
| `undo apply ipv6 next-hop local` | +1 | `no set ipv6 next-hop local [X:X::X:X]` | lib |
| `undo apply ipv6 next-hop peer-address` |  | `no set ipv6 next-hop peer-address` | bgpd |
| `undo apply ipv6 next-hop prefer-global` |  | `no set ipv6 next-hop prefer-global` | bgpd |
| `undo apply ipv4 vpn next-hop` | +5 | `no set <ipv4¦ipv6> vpn next-hop [<A.B.C.D¦X:X::X:X>]` | bgpd |
| `undo apply label-index` | +1 | `no set label-index [(0-1048560)]` | bgpd |
| `undo apply large-community <TEXT>` |  | `no set large-community AA:BB:CC...` | bgpd |
| `undo apply large-community` |  | `no set large-community` | bgpd |
| `undo apply large-community none` |  | `no set large-community none` | bgpd |
| `undo apply large-comm-list <1-99>` | +5 | `no set large-comm-list <(1-99)¦(100-500)¦LCOMMUNITY_LIST_NAME> [delete]` | bgpd |
| `undo apply large-comm-list` |  | `no set large-comm-list` | bgpd |
| `undo apply local-preference` | +1 | `no set local-preference [WORD]` | bgpd |
| `undo apply cost` | +1 | `no set metric [OPTVAL]` | lib |
| `undo apply metric-type` | +2 | `no set metric-type [<type-1¦type-2>]` | ospfd |
| `undo apply origin` | +3 | `no set origin [<egp¦igp¦incomplete>]` | bgpd |
| `undo apply originator-id` | +1 | `no set originator-id [A.B.C.D]` | bgpd |
| `undo apply src` | +2 | `no set src [<A.B.C.D¦X:X::X:X>]` | zebra |
| `undo apply sr-te color` | +1 | `no set sr-te color [(1-4294967295)]` | lib |
| `undo apply table` |  | `no set table` | bgpd |
| `undo apply tag` | +1 | `no set tag [(1-4294967295)]` | lib |
| `undo apply preferred-value` | +1 | `no set weight [(0-4294967295)]` | bgpd |
| `undo apply forwarding-address` | +1 | `no set forwarding-address [X:X::X:X]` | ospf6d |
| `apply forwarding-address <X:X::X:X>` |  | `set forwarding-address X:X::X:X` | ospf6d |
| `apply metric-type type-1` | +1 | `set metric-type <type-1¦type-2>` | ospf6d |
| `call <STRING>` |  | `call WORD$name` | lib |
| `continue <1-65535>` |  | `continue (1-65535)$rm_num` | lib |
| `description <TEXT>` |  | `description LINE...` | lib |
| `on-match goto <1-65535>` |  | `on-match goto (1-65535)$rm_num` | lib |
| `on-match next` |  | `on-match next` | lib |
| `apply aggregator as <1-4294967295> <A.B.C.D>` |  | `set aggregator as (1-4294967295) A.B.C.D` | bgpd |
| `apply as-path exclude <TEXT>` |  | `set as-path exclude (1-4294967295)...` | bgpd |
| `apply as-path <TEXT>` |  | `set as-path prepend (1-4294967295)...` | bgpd |
| `apply as-path last-as <1-10>` |  | `set as-path prepend last-as (1-10)` | bgpd |
| `apply as-path replace <1-4294967295>` | +1 | `set as-path replace <any¦(1-4294967295)>$replace` | bgpd |
| `apply atomic-aggregate` |  | `set atomic-aggregate` | bgpd |
| `apply community <TEXT>` |  | `set community AA:NN...` | bgpd |
| `apply comm-list <1-99> delete` | +2 | `set comm-list <(1-99)¦(100-500)¦COMMUNITY_LIST_NAME> delete` | bgpd |
| `apply community none` |  | `set community none` | bgpd |
| `apply preference <0-255>` |  | `set distance (0-255)` | bgpd |
| `apply extcommunity bandwidth <1-25600>` | +5 | `set extcommunity bandwidth <(1-25600)¦cumulative¦num-multipaths> [non-transitive]` | bgpd |
| `apply extcommunity none` |  | `set extcommunity none` | bgpd |
| `apply extcommunity rt <TEXT>` |  | `set extcommunity rt ASN:NN_OR_IP-ADDRESS:NN...` | bgpd |
| `apply extcommunity soo <TEXT>` |  | `set extcommunity soo ASN:NN_OR_IP-ADDRESS:NN...` | bgpd |
| `apply evpn gateway-ip ipv4 <A.B.C.D>` |  | `set evpn gateway-ip ipv4 A.B.C.D` | bgpd |
| `apply evpn gateway-ip ipv6 <X:X::X:X>` |  | `set evpn gateway-ip ipv6 X:X::X:X` | bgpd |
| `apply ip next-hop <A.B.C.D>` |  | `set ip next-hop A.B.C.D$addr` | lib |
| `apply ip next-hop peer-address` | +1 | `[no] set ip next-hop peer-address` | bgpd |
| `apply ip next-hop unchanged` | +1 | `[no] set ip next-hop unchanged` | bgpd |
| `apply ipv6 next-hop global <X:X::X:X>` |  | `set ipv6 next-hop global X:X::X:X` | bgpd |
| `apply ipv6 next-hop local <X:X::X:X>` |  | `set ipv6 next-hop local X:X::X:X$addr` | lib |
| `apply ipv6 next-hop peer-address` |  | `set ipv6 next-hop peer-address` | bgpd |
| `apply ipv6 next-hop prefer-global` |  | `set ipv6 next-hop prefer-global` | bgpd |
| `apply ipv4 vpn next-hop <A.B.C.D>` | +3 | `set <ipv4¦ipv6> vpn next-hop <A.B.C.D$addrv4¦X:X::X:X$addrv6>` | bgpd |
| `apply l3vpn next-hop encapsulation gre` | +1 | `[no] set l3vpn next-hop encapsulation gre` | bgpd |
| `apply label-index <0-1048560>` |  | `set label-index (0-1048560)` | bgpd |
| `apply large-community <TEXT>` |  | `set large-community AA:BB:CC...` | bgpd |
| `apply large-comm-list <1-99> delete` | +2 | `set large-comm-list <(1-99)¦(100-500)¦LCOMMUNITY_LIST_NAME> delete` | bgpd |
| `apply large-community none` |  | `set large-community none` | bgpd |
| `apply local-preference <STRING>` |  | `set local-preference WORD` | bgpd |
| `apply cost +rtt` | +3 | `set metric <(-4294967295-4294967295)$metric¦rtt$rtt¦+rtt$artt¦-rtt$srtt>` | lib |
| `apply origin egp` | +2 | `set origin <egp¦igp¦incomplete>` | bgpd |
| `apply originator-id <A.B.C.D>` |  | `set originator-id A.B.C.D` | bgpd |
| `apply src <A.B.C.D>` | +1 | `set src <A.B.C.D$addrv4¦X:X::X:X$addrv6>` | zebra |
| `apply sr-te color <1-4294967295>` |  | `set sr-te color (1-4294967295)` | lib |
| `apply table <1-4294967295>` |  | `set table (1-4294967295)` | bgpd |
| `apply tag <1-4294967295>` |  | `set tag (1-4294967295)$tag` | lib |
| `apply preferred-value <0-4294967295>` |  | `set weight (0-4294967295)` | bgpd |

## BFD 视图

共 4 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `undo peer <A.B.C.D> <TEXT>` | +1 | `no peer <A.B.C.D¦X:X::X:X> [{multihop$multihop¦local-address <A.B.C.D¦X:X::X:X>¦interface IFNAME$ifname¦vrf NAME}]` | bfdd |
| `peer <A.B.C.D> <TEXT>` | +1 | `peer <A.B.C.D¦X:X::X:X> [{multihop$multihop¦local-address <A.B.C.D¦X:X::X:X>¦interface IFNAME$ifname¦vrf NAME}]` | bfdd |
| `profile <STRING>` |  | `profile BFDPROF$name` | bfdd |
| `undo profile <STRING>` |  | `no profile BFDPROF$name` | bfdd |

## BFD 会话视图

共 9 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `echo-mode` | +1 | `[no] echo-mode` | bfdd |
| `minimum-ttl <1-254>` | +1 | `[no] minimum-ttl (1-254)$ttl` | bfdd |
| `detect-multiplier <2-255>` |  | `detect-multiplier (2-255)$multiplier` | bfdd |
| `passive-mode` | +1 | `[no] passive-mode` | bfdd |
| `profile <STRING>` | +1 | `[no] profile BFDPROF$pname` | bfdd |
| `receive-interval <10-60000>` |  | `receive-interval (10-60000)$interval` | bfdd |
| `shutdown` | +1 | `[no] shutdown` | bfdd |
| `transmit-interval <10-60000>` |  | `transmit-interval (10-60000)$interval` | bfdd |
| `undo minimum-ttl` |  | `no minimum-ttl` | bfdd |

## BFD 模板视图

共 8 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `echo-mode` | +1 | `[no] echo-mode` | bfdd |
| `minimum-ttl <1-254>` | +1 | `[no] minimum-ttl (1-254)$ttl` | bfdd |
| `detect-multiplier <2-255>` |  | `detect-multiplier (2-255)$multiplier` | bfdd |
| `passive-mode` | +1 | `[no] passive-mode` | bfdd |
| `receive-interval <10-60000>` |  | `receive-interval (10-60000)$interval` | bfdd |
| `shutdown` | +1 | `[no] shutdown` | bfdd |
| `transmit-interval <10-60000>` |  | `transmit-interval (10-60000)$interval` | bfdd |
| `undo minimum-ttl` |  | `no minimum-ttl` | bfdd |

## Key chain 视图

共 4 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `key chain <STRING>` |  | `key chain WORD` | lib |
| `key <0-2147483647>` |  | `key (0-2147483647)` | lib |
| `undo key chain <STRING>` |  | `no key chain WORD` | lib |
| `undo key <0-2147483647>` |  | `no key (0-2147483647)` | lib |

## Key 视图

共 26 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `accept-lifetime <STRING> <1-31> <STRING> <1993-2035> <STRING> <1-31> <STRING> <1993-2035>` |  | `accept-lifetime HH:MM:SS (1-31) MONTH (1993-2035) HH:MM:SS (1-31) MONTH (1993-2035)` | lib |
| `accept-lifetime <STRING> <1-31> <STRING> <1993-2035> <STRING> <STRING> <1-31> <1993-2035>` |  | `accept-lifetime HH:MM:SS (1-31) MONTH (1993-2035) HH:MM:SS MONTH (1-31) (1993-2035)` | lib |
| `accept-lifetime <STRING> <1-31> <STRING> <1993-2035> duration <1-2147483646>` |  | `accept-lifetime HH:MM:SS (1-31) MONTH (1993-2035) duration (1-2147483646)` | lib |
| `accept-lifetime <STRING> <STRING> <1-31> <1993-2035> duration <1-2147483646>` |  | `accept-lifetime HH:MM:SS MONTH (1-31) (1993-2035) duration (1-2147483646)` | lib |
| `accept-lifetime <STRING> <1-31> <STRING> <1993-2035> infinite` |  | `accept-lifetime HH:MM:SS (1-31) MONTH (1993-2035) infinite` | lib |
| `accept-lifetime <STRING> <STRING> <1-31> <1993-2035> infinite` |  | `accept-lifetime HH:MM:SS MONTH (1-31) (1993-2035) infinite` | lib |
| `accept-lifetime <STRING> <STRING> <1-31> <1993-2035> <STRING> <1-31> <STRING> <1993-2035>` |  | `accept-lifetime HH:MM:SS MONTH (1-31) (1993-2035) HH:MM:SS (1-31) MONTH (1993-2035)` | lib |
| `accept-lifetime <STRING> <STRING> <1-31> <1993-2035> <STRING> <STRING> <1-31> <1993-2035>` |  | `accept-lifetime HH:MM:SS MONTH (1-31) (1993-2035) HH:MM:SS MONTH (1-31) (1993-2035)` | lib |
| `cryptographic-algorithm hmac-sha-1` | +4 | `cryptographic-algorithm <md5¦hmac-sha-1¦hmac-sha-256¦hmac-sha-384¦hmac-sha-512>` | lib |
| `key chain <STRING>` |  | `key chain WORD` | lib |
| `key <0-2147483647>` |  | `key (0-2147483647)` | lib |
| `key-string <TEXT>` |  | `key-string LINE` | lib |
| `undo accept-lifetime` |  | `no accept-lifetime` | lib |
| `undo cryptographic-algorithm` | +5 | `no cryptographic-algorithm [<md5¦hmac-sha-1¦hmac-sha-256¦hmac-sha-384¦hmac-sha-512>]` | lib |
| `undo key chain <STRING>` |  | `no key chain WORD` | lib |
| `undo key <0-2147483647>` |  | `no key (0-2147483647)` | lib |
| `undo key-string` | +1 | `no key-string [LINE]` | lib |
| `undo send-lifetime` |  | `no send-lifetime` | lib |
| `send-lifetime <STRING> <1-31> <STRING> <1993-2035> <STRING> <1-31> <STRING> <1993-2035>` |  | `send-lifetime HH:MM:SS (1-31) MONTH (1993-2035) HH:MM:SS (1-31) MONTH (1993-2035)` | lib |
| `send-lifetime <STRING> <1-31> <STRING> <1993-2035> <STRING> <STRING> <1-31> <1993-2035>` |  | `send-lifetime HH:MM:SS (1-31) MONTH (1993-2035) HH:MM:SS MONTH (1-31) (1993-2035)` | lib |
| `send-lifetime <STRING> <1-31> <STRING> <1993-2035> duration <1-2147483646>` |  | `send-lifetime HH:MM:SS (1-31) MONTH (1993-2035) duration (1-2147483646)` | lib |
| `send-lifetime <STRING> <STRING> <1-31> <1993-2035> duration <1-2147483646>` |  | `send-lifetime HH:MM:SS MONTH (1-31) (1993-2035) duration (1-2147483646)` | lib |
| `send-lifetime <STRING> <1-31> <STRING> <1993-2035> infinite` |  | `send-lifetime HH:MM:SS (1-31) MONTH (1993-2035) infinite` | lib |
| `send-lifetime <STRING> <STRING> <1-31> <1993-2035> infinite` |  | `send-lifetime HH:MM:SS MONTH (1-31) (1993-2035) infinite` | lib |
| `send-lifetime <STRING> <STRING> <1-31> <1993-2035> <STRING> <1-31> <STRING> <1993-2035>` |  | `send-lifetime HH:MM:SS MONTH (1-31) (1993-2035) HH:MM:SS (1-31) MONTH (1993-2035)` | lib |
| `send-lifetime <STRING> <STRING> <1-31> <1993-2035> <STRING> <STRING> <1-31> <1993-2035>` |  | `send-lifetime HH:MM:SS MONTH (1-31) (1993-2035) HH:MM:SS MONTH (1-31) (1993-2035)` | lib |

## 接口 link-params 视图

共 21 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `admin-grp <STRING>` |  | `admin-grp BITPATTERN` | zebra |
| `ava-bw <STRING>` |  | `ava-bw BANDWIDTH` | zebra |
| `delay <0-16777215>` | +1 | `delay (0-16777215) [min (0-16777215) max (0-16777215)]` | zebra |
| `delay-variation <0-16777215>` |  | `delay-variation (0-16777215)` | zebra |
| `peer <A.B.C.D> as <1-4294967295>` |  | `neighbor A.B.C.D as (1-4294967295)` | zebra |
| `max-rsv-bw <STRING>` |  | `max-rsv-bw BANDWIDTH` | zebra |
| `max-bw <STRING>` |  | `max-bw BANDWIDTH` | zebra |
| `metric <0-4294967295>` |  | `metric (0-4294967295)` | zebra |
| `packet-loss <STRING>` |  | `packet-loss PERCENTAGE` | zebra |
| `res-bw <STRING>` |  | `res-bw BANDWIDTH` | zebra |
| `unrsv-bw <0-7> <STRING>` |  | `unrsv-bw (0-7) BANDWIDTH` | zebra |
| `use-bw <STRING>` |  | `use-bw BANDWIDTH` | zebra |
| `undo admin-grp` |  | `no admin-grp` | zebra |
| `undo ava-bw` |  | `no ava-bw` | zebra |
| `undo delay` |  | `no delay` | zebra |
| `undo delay-variation` |  | `no delay-variation` | zebra |
| `undo peer` |  | `no neighbor` | zebra |
| `undo metric` |  | `no metric` | zebra |
| `undo packet-loss` |  | `no packet-loss` | zebra |
| `undo res-bw` |  | `no res-bw` | zebra |
| `undo use-bw` |  | `no use-bw` | zebra |

## 下一跳组视图

共 3 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `nexthop <A.B.C.D> <TEXT>` | +13 | `[no] nexthop < <A.B.C.D¦X:X::X:X>$addr [INTERFACE$intf [onlink$onlink]] ¦INTERFACE$intf > [{ nexthop-vrf NAME$vrf_name ¦label WORD ¦weight (1-255) ¦backup-idx WORD }]` | lib |
| `backup-group <STRING>` |  | `backup-group WORD$name` | lib |
| `undo backup-group` | +1 | `no backup-group [WORD$name]` | lib |

## FRR segment-routing 视图（建议用华为 segment-routing ipv6）

共 2 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `undo srv6` |  | `no srv6` | zebra |
| `srv6` |  | `srv6` | zebra |

## FRR srv6 视图

共 1 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `locators` |  | `locators` | zebra |

## FRR srv6 locators 视图

共 2 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `undo locator <STRING>` |  | `no locator WORD` | zebra |
| `locator <STRING>` |  | `locator WORD` | zebra |

## FRR srv6 locator 视图

共 1 条定义。

| 华为写法 | 变体 | FRR 原命令定义 | 进程 |
| --- | --- | --- | --- |
| `prefix <PREFIX6>` | +1 | `prefix X:X::X:X/M$prefix [func-bits (16-64)$func_bit_len]` | zebra |
