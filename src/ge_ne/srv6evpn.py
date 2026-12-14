"""L3EVPN / L3VPN over SRv6（BE 与 TE）的华为配置落地（合一模式）。

华为配置                                  落地
ip vpn-instance V / ipv4-family           zebra_vpp.conf: vrf V table N（zebra 建 VRF，VPP 建同号表）
  route-distinguisher / vpn-target        FRR: router bgp ASN vrf V 下 l2vpn evpn 的 rd / route-target
interface X / ip binding vpn-instance V   VPP: set interface ip/ip6 table；cpbridge 上报后 zebra 把接口挪进 V
segment-routing ipv6
  encapsulation source-address A          zebra_vpp.conf: encap-source A（VPP sr encaps source）
  locator L ipv6-prefix P len [static n]  FRR: segment-routing srv6 locator（BGP 从中分配 VPN SID）
    opcode ::1 end                        zebra_vpp.conf: local-sid P::1 end（P 节点 End SID）
  segment-list S / index i sid ipv6 X     zebra_vpp.conf: candidate ... segments
  srv6-te policy P endpoint E color C     zebra_vpp.conf: policy / candidate（按 颜色+端点 引流）
    candidate-path preference n / segment-list S [weight w]
isis N / segment-routing ipv6 locator L   FRR: locator 黑洞静态路由 + redistribute ipv6 static（只放 locator）
bgp ASN
  l2vpn-family evpn / peer X enable       FRR: address-family l2vpn evpn / neighbor X activate
  ipv4-family vpn-instance V
    advertise l2vpn evpn                  FRR: vrf V l2vpn evpn advertise ipv4 unicast + encapsulation srv6
    segment-routing ipv6 locator L evpn   FRR: vrf V ipv4 unicast sid vpn export auto（End.DT4）
    segment-routing ipv6 best-effort evpn / traffic-engineer evpn
                                          zebra_vpp.conf: vrf ... mode be|te|te-be
route-policy R / apply extcommunity color 0:C，在 vpn-instance ipv4-family 下 import route-policy R evpn
                                          zebra_vpp.conf: vrf ... color C（该 VPN 的路由按颜色 C 选 TE policy）
"""

from __future__ import annotations

import ipaddress
import json
import time
from pathlib import Path

VRF_TABLE_BASE = 1000


def _ip6(text: str) -> str:
    return str(ipaddress.IPv6Address(text))


class Srv6EvpnMixin:
    # ------------------------------------------------------------------ 状态
    def _sx(self) -> dict:
        s = self.srv6
        s.setdefault("encap_source", "")
        s.setdefault("locators", {})
        s.setdefault("segment_lists", {})
        s.setdefault("te_policies", {})
        return s

    def _zvpp_paths(self) -> dict:
        from .startup import cp_paths

        inst = getattr(self.backend, "frr_instance", None)
        if not inst or inst == "dry":  # 单元测试（DryBackend）：写在网元目录里
            return {"zvpp_conf": str(self.root / "zebra_vpp.conf"),
                    "zvpp_status": str(self.root / "zebra_vpp.status.json")}
        return cp_paths(inst)

    def _vrf(self, name: str) -> dict:
        v = self.vrfs.get(name)
        if v is None:
            raise ValueError(f"VPN 实例 {name} 不存在，先执行 ip vpn-instance {name}")
        return v

    def _write_zvpp(self) -> None:
        """按当前华为配置生成 zebra_vpp.conf；zebra_vpp 每秒检查修改时间并应用。"""
        if not self.cpbridge:
            return
        s = self._sx()
        lines = ["# 由 ge_ne 按华为配置生成，勿手改"]
        if s["encap_source"]:
            lines.append(f"encap-source {s['encap_source']}")
        for name, v in sorted(self.vrfs.items()):
            if not v.get("table"):
                continue
            mode = v.get("mode") or "te-be"
            line = f"vrf {name} table {v['table']} mode {mode}"
            if v.get("color"):
                line += f" color {v['color']}"
            lines.append(line)
        for loc in s["locators"].values():
            base = ipaddress.IPv6Network(loc["prefix"], strict=False)
            for op in loc.get("opcodes", []):
                sid = _ip6(str(base.network_address + int(ipaddress.IPv6Address(op["opcode"]))))
                op["sid"] = sid
                if op["behavior"] == "end":
                    lines.append(f"local-sid {sid} end" + (" psp" if op.get("psp") else ""))
                elif op["behavior"] in ("end-dt4", "end-dt6") and op.get("vpn"):
                    t = self._vrf(op["vpn"])["table"]
                    lines.append(f"local-sid {sid} {op['behavior']} {t}")
        for name, p in sorted(s["te_policies"].items()):
            line = f"policy {name} color {p['color']} endpoint {p['endpoint']}"
            if p.get("bsid"):
                line += f" bsid {p['bsid']}"
            lines.append(line)
            for pref, sls in sorted(p.get("candidates", {}).items(), key=lambda kv: -int(kv[0])):
                for item in sls:
                    sids = [sid for _, sid in sorted(s["segment_lists"].get(item["list"], []))]
                    if not sids:
                        continue
                    lines.append(
                        f"candidate {name} preference {pref} segments {','.join(sids)}"
                        f" weight {item.get('weight', 1)}"
                    )
        text = "\n".join(lines) + "\n"
        path = Path(self._zvpp_paths()["zvpp_conf"])
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
        except OSError as exc:  # 单元测试 / 无权限环境
            self.note(f"zebra_vpp.conf 未写入：{exc}")

    def zvpp_status(self) -> dict:
        try:
            return json.loads(Path(self._zvpp_paths()["zvpp_status"]).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _wait_frr(self, check: str, needle: str, timeout: float = 6.0) -> bool:
        if not self.cpbridge or not hasattr(self.backend, "frr_instance"):
            return True
        end = time.time() + timeout
        while time.time() < end:
            out = self.backend.vtysh(check) or ""
            if needle in out:
                return True
            time.sleep(0.3)
        return False

    # ------------------------------------------------------------------ VPN 实例
    def vpn_instance(self, name: str) -> dict:
        self.require("vrf")
        v = self.vrfs.get(name)
        if v is None:
            used = {x.get("table") for x in self.vrfs.values()}
            table = next(t for t in range(VRF_TABLE_BASE + 1, VRF_TABLE_BASE + 4096) if t not in used)
            v = {"rd": "", "table": table, "rt_import": [], "rt_export": [], "evpn_rt_import": [],
                 "evpn_rt_export": [], "mode": "te-be", "color": 0, "import_policy": ""}
            self.vrfs[name] = v
        else:
            for k, d in (("table", 0), ("rt_import", []), ("rt_export", []), ("evpn_rt_import", []),
                         ("evpn_rt_export", []), ("mode", "te-be"), ("color", 0), ("import_policy", "")):
                v.setdefault(k, d)
            if not v["table"]:
                used = {x.get("table") for x in self.vrfs.values()}
                v["table"] = next(t for t in range(VRF_TABLE_BASE + 1, VRF_TABLE_BASE + 4096) if t not in used)
        if self.cpbridge:
            self._write_zvpp()
            if not self._wait_frr("show vrf", name):
                self.note(f"zebra 尚未创建 VRF {name}（等 zebra_vpp 读取配置）")
            elif hasattr(self.backend, "frr_instance") and self.backend.frr_instance != "dry":
                from .startup import _default_unreach

                _default_unreach(self.backend, v["table"])
        else:
            self.backend.frr_set(f"vrf {name}", "exit-vrf")
        return v

    def _vaf(self, name: str, af: str = "ipv4") -> dict:
        """VPN 实例的地址族配置：ipv4 存在实例本身（兼容旧配置），ipv6 存在 v["af6"]"""
        v = self._vrf(name)
        if af != "ipv6":
            return v
        a = v.get("af6")
        if a is None:
            a = v["af6"] = {}
        for k, d in (("rd", ""), ("rt_import", []), ("rt_export", []), ("evpn_rt_import", []),
                     ("evpn_rt_export", []), ("import_policy", "")):
            a.setdefault(k, d)
        return a

    def vpn_af_enable(self, name: str, af: str) -> None:
        if af == "ipv6":
            self._vaf(name, "ipv6")

    @staticmethod
    def _vrf_merged(v: dict) -> dict:
        """FRR 里一个 VRF 只有一套 EVPN RD / RT：两个地址族合并下发（RD 以 IPv4 地址族为准）"""
        a6 = v.get("af6") or {}
        out = {"rd": v.get("rd") or a6.get("rd") or ""}
        for k in ("evpn_rt_import", "evpn_rt_export", "rt_import", "rt_export"):
            seen = []
            for rt in list(v.get(k) or []) + list(a6.get(k) or []):
                if rt not in seen:
                    seen.append(rt)
            out[k] = seen
        return out

    def vpn_rd(self, name: str, rd: str, af: str = "ipv4") -> None:
        a = self._vaf(name, af)
        a["rd"] = rd
        self._apply_bgp_vrf(name)

    def vpn_target(self, name: str, rts: list[str], direction: str, evpn: bool, af: str = "ipv4",
                   undo: bool = False) -> None:
        v = self._vaf(name, af)
        if undo:
            for k in ("evpn_rt_import", "evpn_rt_export") if evpn else ("rt_import", "rt_export"):
                v[k] = [x for x in v[k] if x not in rts]
            self._apply_bgp_vrf(name)
            return
        keys = ("evpn_rt_import", "evpn_rt_export") if evpn else ("rt_import", "rt_export")
        for rt in rts:
            if direction in ("both", "import-extcommunity", "import"):
                if rt not in v[keys[0]]:
                    v[keys[0]].append(rt)
            if direction in ("both", "export-extcommunity", "export"):
                if rt not in v[keys[1]]:
                    v[keys[1]].append(rt)
        self._apply_bgp_vrf(name)

    def vpn_import_policy(self, name: str, policy: str, af: str = "ipv4") -> None:
        v = self._vrf(name)
        self._vaf(name, af)["import_policy"] = policy
        # 颜色按 VRF 生效（转发面一个 VRF 一个颜色）：任一地址族的 import 策略带颜色即用
        pols = [v.get("import_policy"), (v.get("af6") or {}).get("import_policy")]
        v["color"] = next((int(self.route_policies.get(x, {}).get("color") or 0) for x in pols
                           if x and self.route_policies.get(x, {}).get("color")), 0)
        self._write_zvpp()

    def bind_vpn(self, spec: dict, vrf: str) -> None:
        """接口绑定 VPN：VPP 改接口所在表，zebra 依据上报把接口挪进 VRF。
        与设备一致：绑定会清掉接口上的 IP 地址，绑定后重新配置。"""
        v = self._vrf(vrf)
        st = self.ifs[spec["huawei"]]
        linux = spec["linux"]
        old_vrf = st.get("vrf") or ""
        old_ctx = f"interface {linux}" + (f" vrf {old_vrf}" if old_vrf else "")
        undo = []
        if st.get("ipv4"):
            undo.append(f"no ip address {st['ipv4']}")
        if st.get("ipv6"):
            undo.append(f"no ipv6 address {st['ipv6']}")
        if undo:
            self.backend.frr_set(old_ctx, *undo, "exit")
        st["ipv4"] = ""
        st["ipv6"] = ""
        st["vrf"] = vrf
        if self.cpbridge:
            vif = spec["vpp"]
            # 接口 IPv6 在公网表里使能过（链路本地地址、ND 组播组）时，换表后这些组播收包项还留在公网表，
            # VPN 表里收不到 NS（RPF 失败），主机解析不到网关。先关接口 IPv6、换表、再打开，组播项建在新表里
            self._wait_vpp_noaddr(vif)
            self.backend.vpp(f"disable ip6 interface {vif}")
            self.backend.vpp_ok(f"set interface ip table {vif} {v['table']}")
            self.backend.vpp_ok(f"set interface ip6 table {vif} {v['table']}")
            self.backend.vpp(f"enable ip6 interface {vif}")
            if not self._wait_frr(f"show interface {linux}", f"vrf: {vrf}"):
                self.note(f"zebra 尚未把 {linux} 放进 {vrf}")
        else:
            self.backend.ip("link", "set", linux, "master", vrf)
        self.note(f"{spec['huawei']} bound to vpn-instance {vrf}，原有 IP 地址已删除")

    def _wait_vpp_noaddr(self, vif: str, timeout: float = 3.0) -> None:
        """等 zebra 把接口地址从转发面删干净（删地址经 cpbridge 异步下发）"""
        if not hasattr(self.backend, "frr_instance") or self.backend.frr_instance == "dry":
            return
        end = time.time() + timeout
        while time.time() < end:
            out = self.backend.vpp(f"show interface addr {vif}") or ""
            if " L3 " not in out:
                return
            time.sleep(0.2)

    def if_frr_ctx(self, spec: dict) -> str:
        vrf = self.ifs.get(spec["huawei"], {}).get("vrf") or ""
        return f"interface {spec['linux']}" + (f" vrf {vrf}" if vrf else "")

    # ------------------------------------------------------------------ SRv6
    def srv6_encap_source(self, addr: str) -> None:
        self.require("srv6")
        self._sx()["encap_source"] = _ip6(addr)
        self._write_zvpp()
        # VPN 路由的 nexthop 用这个地址
        for name in self.vrfs:
            self._apply_bgp_vrf(name)

    def srv6_locator(self, name: str, prefix: str, plen: int, static_bits: int = 0) -> None:
        self.require("srv6")
        net = ipaddress.IPv6Network(f"{prefix}/{plen}", strict=False)
        s = self._sx()
        loc = s["locators"].setdefault(name, {"opcodes": []})
        loc["prefix"] = str(net)
        loc["static"] = static_bits
        self.srv6["locator"] = name
        self.srv6["prefix"] = str(net)
        self.backend.frr_set(
            "segment-routing", "srv6", "locators", f"locator {name}", f"prefix {net}",
            "exit", "exit", "exit", "exit",
            # locator 整段在本机黑洞，具体 SID（/128）由 VPP localsid 更精确匹配
            f"ipv6 route {net} blackhole",
            f"ipv6 prefix-list SRV6-LOCATORS seq {5 + 5 * list(s['locators']).index(name)} permit {net}",
            "route-map SRV6-LOCATORS permit 10",
            "match ipv6 address prefix-list SRV6-LOCATORS",
            "exit",
        )
        self._write_zvpp()

    def srv6_opcode(self, locator: str, opcode: str, behavior: str, vpn: str = "", psp: bool = False) -> None:
        self.require("srv6")
        s = self._sx()
        loc = s["locators"].get(locator)
        if not loc:
            raise ValueError(f"locator {locator} 不存在")
        behavior = behavior.lower().replace(".", "-")
        if behavior not in ("end", "end-dt4", "end-dt6"):
            raise ValueError("支持的 opcode 行为：end、end-dt4、end-dt6")
        if behavior != "end" and not vpn:
            raise ValueError(f"{behavior} 需要 vpn-instance")
        loc["opcodes"] = [o for o in loc["opcodes"] if o["opcode"] != opcode]
        loc["opcodes"].append({"opcode": opcode, "behavior": behavior, "vpn": vpn, "psp": psp})
        self._write_zvpp()

    def srv6_segment_list(self, name: str) -> None:
        self.require("srv6")
        self._sx()["segment_lists"].setdefault(name, [])

    def srv6_sl_index(self, name: str, index: int, sid: str, undo: bool = False) -> None:
        sl = self._sx()["segment_lists"].setdefault(name, [])
        sl[:] = [x for x in sl if x[0] != index]
        if not undo:
            sl.append([index, _ip6(sid)])
            sl.sort()
        self._write_zvpp()

    def srv6_te_policy(self, name: str, endpoint: str, color: int) -> None:
        self.require("srv6")
        p = self._sx()["te_policies"].setdefault(name, {"candidates": {}})
        p["endpoint"] = _ip6(endpoint)
        p["color"] = int(color)
        self._write_zvpp()

    def srv6_te_bsid(self, name: str, bsid: str) -> None:
        self._sx()["te_policies"][name]["bsid"] = _ip6(bsid)
        self._write_zvpp()

    def srv6_te_candidate(self, name: str, pref: int, sl: str = "", weight: int = 1, undo: bool = False) -> None:
        p = self._sx()["te_policies"][name]
        cps = p.setdefault("candidates", {})
        key = str(int(pref))
        cps.setdefault(key, [])
        if sl:
            cps[key] = [x for x in cps[key] if x["list"] != sl]
            if not undo:
                if sl not in self._sx()["segment_lists"]:
                    raise ValueError(f"segment-list {sl} 不存在")
                cps[key].append({"list": sl, "weight": int(weight)})
        elif undo:
            cps.pop(key, None)
        self._write_zvpp()

    def undo_te_policy(self, name: str) -> None:
        self._sx()["te_policies"].pop(name, None)
        self._write_zvpp()

    # ------------------------------------------------------------------ IGP 发布 locator
    def isis_srv6_locator(self, locator: str, undo: bool = False) -> None:
        if self.isis is None:
            raise ValueError("先配置 isis")
        if locator not in self._sx()["locators"]:
            raise ValueError(f"locator {locator} 不存在")
        self.isis["srv6_locator"] = "" if undo else locator
        lvl = "level-1" if self.isis.get("level") == "level-1" else "level-2"
        self.backend.frr_set(
            f"router isis {self.isis['id']}",
            ("no " if undo else "") + f"redistribute ipv6 static {lvl} route-map SRV6-LOCATORS",
            "exit",
        )

    def isis_ipv6_if(self, spec: dict, pid: str, undo: bool = False) -> None:
        self.require("isis")
        st = self.ifs.get(spec["huawei"], {})
        if undo:
            # undo isis ipv6 enable：只停 IPv6（IPv4 IS-IS 照常），以后 isis enable 也不再自动带 IPv6
            self.backend.frr_set(self.if_frr_ctx(spec), f"no ipv6 router isis {pid}", "exit")
            st["isis_v6_off"] = True
            if self.isis is not None and spec["huawei"] in (self.isis.get("ipv6_interfaces") or []):
                self.isis["ipv6_interfaces"].remove(spec["huawei"])
            return
        st.pop("isis_v6_off", None)
        self.backend.frr_set(self.if_frr_ctx(spec), f"ipv6 router isis {pid}", "exit")
        if self.isis is not None:
            v6 = self.isis.setdefault("ipv6_interfaces", [])
            if spec["huawei"] not in v6:
                v6.append(spec["huawei"])

    # ------------------------------------------------------------------ BGP
    def _bgp_asn(self) -> str:
        if not self.bgp:
            raise ValueError("先配置 bgp <as>")
        return self.bgp["asn"]

    def bgp_connect_interface(self, peer: str, ifname: str) -> None:
        from .ports import parse_interface

        spec = parse_interface(ifname)
        st = self.ifs.get(spec["huawei"]) or {}
        want6 = ":" in peer
        addr = (st.get("ipv6") if want6 else st.get("ipv4")) or ""
        src = addr.split("/")[0] if addr else spec["linux"]
        for p in self.bgp.get("peers", []):
            if p["ip"] == peer:
                p["connect_interface"] = spec["huawei"]
        # 合一模式下 BGP 走 VPP 会话层，按地址绑定（不能按接口名 SO_BINDTODEVICE）
        self.backend.frr_set(f"router bgp {self._bgp_asn()}", f"neighbor {peer} update-source {src}",
                             f"neighbor {peer} timers connect 5", "exit")

    def bgp_evpn_peer(self, peer: str, enable: bool = True) -> None:
        self.require("evpn")
        evpn = self.bgp.setdefault("evpn_peers", [])
        if enable and peer not in evpn:
            evpn.append(peer)
        if not enable and peer in evpn:
            evpn.remove(peer)
        self.backend.frr_set(
            f"router bgp {self._bgp_asn()}", "address-family l2vpn evpn",
            ("" if enable else "no ") + f"neighbor {peer} activate",
            "exit-address-family", "exit",
        )

    def bgp_vpn_af(self, vrf: str, fam: str = "ipv4") -> dict:
        v = self._vrf(vrf)
        if fam == "ipv6":
            if "af6" not in v:
                raise ValueError(f"VPN 实例 {vrf} 没有使能 IPv6 地址族，先在 ip vpn-instance {vrf} 下执行 ipv6-family")
        vpns = self.bgp.setdefault("vpn6" if fam == "ipv6" else "vpn", {})
        return vpns.setdefault(vrf, {"imports": [], "advertise_evpn": False, "locator": "",
                                     "be": False, "te": False})

    def bgp_vpn_set(self, vrf: str, fam: str = "ipv4", **kw) -> None:
        af = self.bgp_vpn_af(vrf, fam)
        for k, val in kw.items():
            if k == "imports":
                for proto in val:
                    if proto not in af["imports"]:
                        af["imports"].append(proto)
            elif k == "undo_import":
                af["imports"] = [p for p in af["imports"] if p != val]
            else:
                af[k] = val
        v = self.vrfs[vrf]
        # 转发面按 VRF 选路径（BE / TE），两个地址族的配置取并集
        afs = [x for x in ((self.bgp.get("vpn") or {}).get(vrf), (self.bgp.get("vpn6") or {}).get(vrf)) if x]
        te = any(x.get("te") for x in afs)
        be = any(x.get("be") for x in afs)
        if te and be:
            v["mode"] = "te-be"
        elif te:
            v["mode"] = "te"
        elif be:
            v["mode"] = "be"
        self._write_zvpp()
        self._apply_bgp_vrf(vrf)

    def _apply_bgp_vrf(self, vrf: str) -> None:
        """把 VPN 实例 + BGP vpn-instance 地址族的华为配置整体落到 FRR（幂等）。"""
        if not self.bgp or vrf not in self.vrfs:
            return
        v = self._vrf_merged(self.vrfs[vrf])
        af4 = (self.bgp.get("vpn") or {}).get(vrf)
        af6 = (self.bgp.get("vpn6") or {}).get(vrf)
        if af4 is None and af6 is None:
            return
        asn = self.bgp["asn"]
        rid = self.bgp.get("router_id") or "10.0.0.1"
        s = self._sx()
        lines = []
        locator = (af4 or {}).get("locator") or (af6 or {}).get("locator")
        if locator:
            lines += [f"router bgp {asn}", "segment-routing srv6", f"locator {locator}", "exit", "exit"]
        lines += [f"router bgp {asn} vrf {vrf}", f"bgp router-id {rid}", "no bgp ebgp-requires-policy"]
        redist = {"direct": "connected", "static": "static", "ospf": "ospf", "isis": "isis", "rip": "rip",
                  "ospfv3": "ospf6"}
        for fam, af in (("ipv4", af4), ("ipv6", af6)):
            if af is None:
                continue
            lines.append(f"address-family {fam} unicast")
            want = [p for p in af.get("imports", []) if p in redist and not (fam == "ipv4" and p == "ospfv3")
                    and not (fam == "ipv6" and p == "ospf")]
            # 只撤以前下发过的（FRR 对没配过的 no 命令会报错）
            for proto in af.get("_frr_imports", []):
                if proto not in want:
                    lines.append(f"no redistribute {redist[proto]}")
            for proto in want:
                lines.append(f"redistribute {redist[proto]}")
            af["_frr_imports"] = want
            if af.get("locator"):
                # IPv4 地址族分到 End.DT4，IPv6 地址族分到 End.DT6
                lines.append("sid vpn export auto")
                if s.get("encap_source"):
                    lines.append(f"nexthop vpn export {s['encap_source']}")
                af["_frr_sid"] = True
            elif af.pop("_frr_sid", False):
                lines.append("no sid vpn export auto")
            lines.append("exit-address-family")
        lines.append("address-family l2vpn evpn")
        if v.get("rd"):
            lines.append(f"rd {v['rd']}")
        for rt in v.get("evpn_rt_import") or v.get("rt_import") or []:
            lines.append(f"route-target import {rt}")
        for rt in v.get("evpn_rt_export") or v.get("rt_export") or []:
            lines.append(f"route-target export {rt}")
        for fam, af in (("ipv4", af4), ("ipv6", af6)):
            if af is None:
                continue
            if af.get("advertise_evpn"):
                lines.append(f"advertise {fam} unicast")
                af["_frr_adv"] = True
            elif af.pop("_frr_adv", False):
                lines.append(f"no advertise {fam} unicast")
        if any(af and af.get("advertise_evpn") and af.get("locator") for af in (af4, af6)):
            lines.append("encapsulation srv6")
        lines += ["exit-address-family", "exit"]
        self.backend.frr_set(*lines)

    # ------------------------------------------------------------------ 显示
    def display_local_sids(self) -> str:
        st = self.zvpp_status()
        beh = {1: "End", 2: "End.X", 6: "End.DX6", 7: "End.DX4", 8: "End.DT6", 9: "End.DT4"}
        name_by_table = {v.get("table"): n for n, v in self.vrfs.items()}
        rows = ["My Local-SID Table", "-" * 72,
                f"{'SID':<40}{'FuncType':<10}{'VPN':<12}{'Origin'}"]
        for item in st.get("local_sids", []):
            vpn = name_by_table.get(item.get("table"), "-") if item.get("table") else "-"
            rows.append(f"{item['sid']:<40}{beh.get(item['behavior'], item['behavior']):<10}"
                        f"{vpn:<12}{item.get('origin', '')}")
        rows.append(f"Total SID(s): {len(st.get('local_sids', []))}")
        return "\n".join(rows)

    def display_te_policies(self, name: str = "") -> str:
        st = self.zvpp_status()
        out = []
        for p in st.get("policies", []):
            if name and p["name"] != name:
                continue
            out.append(f"Name            : {p['name']}")
            out.append(f"Endpoint        : {p['endpoint']}")
            out.append(f"Color           : {p['color']}")
            out.append(f"Binding SID     : {p.get('bsid') or '-'}")
            active = p.get("active_preference", -1)
            out.append(f"State           : {'Up' if active >= 0 else 'Down'}")
            for cp in p.get("candidates", []):
                tag = " (active)" if cp["preference"] == active else ""
                out.append(f"  Candidate-path preference {cp['preference']}{tag}")
                for sl in cp.get("segment_lists", []):
                    out.append(f"    Segment-list weight {sl['weight']} "
                               f"{'Valid' if sl['valid'] else 'Invalid'}: {' -> '.join(sl['sids'])}")
            out.append("")
        return "\n".join(out) if out else "Info: 没有 SRv6-TE policy"

    def display_steering(self) -> str:
        st = self.zvpp_status()
        name_by_table = {v.get("table"): n for n, v in self.vrfs.items()}
        rows = [f"{'VPN':<10}{'Prefix':<20}{'Path':<7}{'BSID':<24}Segment list(s)"]
        for r in st.get("steering", []):
            rows.append(f"{name_by_table.get(r['table'], r['table']):<10}{r['prefix']:<20}"
                        f"{r['path']:<7}{r['bsid']:<24}{r['segment_lists']}")
        return "\n".join(rows)
