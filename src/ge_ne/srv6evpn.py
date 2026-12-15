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

    _AF_KEYS = (("rd", ""), ("rt_import", []), ("rt_export", []), ("evpn_rt_import", []),
                ("evpn_rt_export", []), ("import_policy", ""))

    def _vaf(self, name: str, af: str = "ipv4") -> dict:
        """VPN 实例各层的配置：
        ipv4 —— ipv4-family 下的（存在实例本身，兼容旧配置）；ipv6 —— ipv6-family 下的（v["af6"]）；
        all —— 直接在实例视图下配的 RD / VPN Target，两个地址族共用（v["all"]）。"""
        v = self._vrf(name)
        if af == "ipv4":
            return v
        key = "af6" if af == "ipv6" else "all"
        a = v.get(key)
        if a is None:
            a = v[key] = {}
        for k, d in self._AF_KEYS:
            a.setdefault(k, list(d) if isinstance(d, list) else d)
        return a

    def vpn_af_enable(self, name: str, af: str) -> None:
        if af == "ipv6":
            self._vaf(name, "ipv6")

    def vpn_af_eff(self, name: str, af: str) -> dict:
        """某地址族实际生效的 RD / RT：实例视图的通用配置 + 本地址族的配置。
        地址族没有生效的 RD 时视为未激活（与华为一致：没有 RD 的地址族不能用）。"""
        v = self._vrf(name)
        if af == "ipv6" and v.get("af6") is None:
            return {"active": False, "rd": ""}
        own = v if af == "ipv4" else v["af6"]
        com = v.get("all") or {}
        out = {"rd": com.get("rd") or own.get("rd") or ""}
        for k in ("evpn_rt_import", "evpn_rt_export", "rt_import", "rt_export"):
            seen: list[str] = []
            for rt in list(com.get(k) or []) + list(own.get(k) or []):
                if rt not in seen:
                    seen.append(rt)
            out[k] = seen
        out["active"] = bool(out["rd"])
        return out

    def _evpn_rt(self, eff: dict, key: str) -> list[str]:
        return eff.get(f"evpn_rt_{key}") or eff.get(f"rt_{key}") or []

    def _check_vrf_evpn(self, name: str) -> None:
        """FRR 的 EVPN 里一个 VRF 只有一个 RD、一套 RT，两个地址族都激活时必须一致，否则拒绝（不悄悄合并）"""
        e4, e6 = self.vpn_af_eff(name, "ipv4"), self.vpn_af_eff(name, "ipv6")
        if not (e4["active"] and e6["active"]):
            return
        # 只有两个地址族都在 BGP 下使用时才会同时下到 FRR，这时才要求一致（配置过程中的先后顺序不受限制）
        if not self.bgp or (self.bgp.get("vpn") or {}).get(name) is None \
                or (self.bgp.get("vpn6") or {}).get(name) is None:
            return
        if e4["rd"] != e6["rd"]:
            raise ValueError(f"VPN 实例 {name} 的 IPv4 地址族 RD {e4['rd']} 与 IPv6 地址族 RD {e6['rd']} 不同；"
                             "本设备的 EVPN（SRv6）一个 VPN 实例只能用一个 RD：两个地址族配相同的 RD，"
                             "或在 VPN 实例视图下配置两个地址族通用的 RD")
        for key in ("import", "export"):
            a, b = self._evpn_rt(e4, key), self._evpn_rt(e6, key)
            if sorted(a) != sorted(b):
                raise ValueError(f"VPN 实例 {name} 两个地址族的 {key} VPN Target 不同（IPv4：{' '.join(a) or '无'}；"
                                 f"IPv6：{' '.join(b) or '无'}）；本设备的 EVPN（SRv6）一个 VPN 实例只能用一套 VPN Target："
                                 "配成相同，或在 VPN 实例视图下配置通用的 VPN Target")

    def _vrf_change(self, name: str, fn) -> None:
        """改 RD / RT：先在副本上改、检查两个地址族是否冲突，冲突就回退并报错"""
        import copy

        v = self._vrf(name)
        backup = copy.deepcopy(v)
        fn()
        try:
            self._check_vrf_evpn(name)
            if self.bgp:
                for fam, key in (("ipv4", "vpn"), ("ipv6", "vpn6")):
                    if (self.bgp.get(key) or {}).get(name) is not None and not self.vpn_af_eff(name, fam)["rd"]:
                        raise ValueError(f"BGP 下还有 {fam}-family vpn-instance {name}，不能删除该地址族的 RD；"
                                         f"先执行 bgp 下的 undo {fam}-family vpn-instance {name}")
        except ValueError:
            self.vrfs[name] = backup
            raise
        self._apply_bgp_vrf(name)

    def vpn_rd(self, name: str, rd: str, af: str = "ipv4") -> None:
        v = self._vrf(name)
        if rd:
            if af == "all" and any((v.get("rd") if f == "ipv4" else (v.get("af6") or {}).get("rd")) for f in ("ipv4", "ipv6")):
                raise ValueError("地址族下已经配置了 RD，先删除地址族下的 RD，再在 VPN 实例视图下配置通用 RD")
            if af != "all" and (v.get("all") or {}).get("rd"):
                raise ValueError(f"VPN 实例视图下已配置通用 RD {v['all']['rd']}，两个地址族都用它；"
                                 "要每个地址族单独配，先在实例视图下 undo route-distinguisher")
            cur = self._vaf(name, af).get("rd")
            if cur and cur != rd:
                raise ValueError(f"已配置 RD {cur}，要修改先 undo route-distinguisher")

        def change():
            self._vaf(name, af)["rd"] = rd
        self._vrf_change(name, change)

    def vpn_target(self, name: str, rts: list[str], direction: str, evpn: bool, af: str = "ipv4",
                   undo: bool = False) -> None:
        keys = ("evpn_rt_import", "evpn_rt_export") if evpn else ("rt_import", "rt_export")

        def change():
            v = self._vaf(name, af)
            for rt in rts:
                for k, dirs in ((keys[0], ("both", "import-extcommunity", "import")),
                                (keys[1], ("both", "export-extcommunity", "export"))):
                    if direction not in dirs:
                        continue
                    if undo:
                        v[k] = [x for x in v[k] if x != rt]
                    elif rt not in v[k]:
                        v[k].append(rt)
        self._vrf_change(name, change)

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
        if not undo and not self.isis.get("ipv6"):
            raise ValueError("IS-IS 进程没有使能 IPv6，先在 isis 视图下执行 ipv6 enable topology ipv6")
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
        if self.isis is None:
            raise ValueError("先配置 isis")
        if not self.isis.get("ipv6"):
            raise ValueError(f"IS-IS 进程 {self.isis['id']} 没有使能 IPv6，先在 isis 视图下执行 ipv6 enable topology ipv6"
                             "（或 ipv6 enable topology standard）")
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
        if fam == "ipv6" and "af6" not in v:
            raise ValueError(f"VPN 实例 {vrf} 没有使能 IPv6 地址族，先在 ip vpn-instance {vrf} 下执行 ipv6-family")
        vpns0 = self.bgp.get("vpn6" if fam == "ipv6" else "vpn") or {}
        if vrf not in vpns0 and not self.vpn_af_eff(vrf, fam)["rd"]:
            raise ValueError(f"VPN 实例 {vrf} 的 {fam} 地址族没有配置 RD（在 {fam}-family 下或 VPN 实例视图下配置 "
                             "route-distinguisher），不能在 BGP 下使用")
        vpns = self.bgp.setdefault("vpn6" if fam == "ipv6" else "vpn", {})
        if vrf in vpns:
            return vpns[vrf]
        vpns[vrf] = {"imports": [], "advertise_evpn": False, "locator": "", "be": False, "te": False}
        try:
            self._check_vrf_evpn(vrf)
        except ValueError:
            vpns.pop(vrf)
            raise
        return vpns[vrf]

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
        e4, e6 = self.vpn_af_eff(vrf, "ipv4"), self.vpn_af_eff(vrf, "ipv6")
        # 只有激活（有 RD）的地址族下到 FRR；两个都激活时 RD / RT 一致（_check_vrf_evpn 保证）
        af4 = (self.bgp.get("vpn") or {}).get(vrf)
        af6 = (self.bgp.get("vpn6") or {}).get(vrf)
        v = e4 if (af4 is not None and e4["active"]) or af6 is None or not e6["active"] else e6
        vv = self.vrfs[vrf]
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
        prev = vv.get("_frr_evpn") or {"rd": "", "import": [], "export": []}
        rd = v.get("rd") or ""
        if rd:
            lines.append(f"rd {rd}")
        elif prev["rd"]:
            lines.append(f"no rd {prev['rd']}")
        cur = {"rd": rd}
        for key in ("import", "export"):
            want = self._evpn_rt(v, key)
            for rt in prev[key]:
                if rt not in want:
                    lines.append(f"no route-target {key} {rt}")
            for rt in want:
                lines.append(f"route-target {key} {rt}")
            cur[key] = list(want)
        vv["_frr_evpn"] = cur
        for fam, af, eff in (("ipv4", af4, e4), ("ipv6", af6, e6)):
            if af is None:
                continue
            if af.get("advertise_evpn") and eff["active"]:
                lines.append(f"advertise {fam} unicast")
                af["_frr_adv"] = True
            elif af.pop("_frr_adv", False):
                lines.append(f"no advertise {fam} unicast")
        if any(af and af.get("advertise_evpn") and af.get("locator") and eff["active"]
               for af, eff in ((af4, e4), (af6, e6))):
            lines.append("encapsulation srv6")
        lines += ["exit-address-family", "exit"]
        self.backend.frr_set(*lines)

    # ------------------------------------------------------------------ VPN 实例地址族里的 BGP（PE-CE）
    def _vpn_af_cfg(self, vrf: str, fam: str) -> dict:
        af = (self.bgp or {}).get("vpn6" if fam == "ipv6" else "vpn", {}).get(vrf)
        if af is None:
            raise ValueError(f"BGP 下没有 {fam}-family vpn-instance {vrf}")
        af.setdefault("peers", [])
        af.setdefault("networks", [])
        return af

    @staticmethod
    def _check_fam_addr(fam: str, ip: str, what: str) -> None:
        if (":" in ip) != (fam == "ipv6"):
            raise ValueError(f"{fam}-family vpn-instance 下的{what}必须是 {'IPv6' if fam == 'ipv6' else 'IPv4'} 地址")

    def bgp_vpn_peer(self, vrf: str, fam: str, ip: str, asn: str) -> None:
        """ipv4-family vpn-instance V 下 peer X as-number AS：VPN 实例里的 CE 邻居，建立后在本地址族使能"""
        af = self._vpn_af_cfg(vrf, fam)
        self._check_fam_addr(fam, ip, "对等体")
        self._apply_bgp_vrf(vrf)
        old = next((p for p in af["peers"] if p["ip"] == ip), None)
        if old is not None:
            old["asn"] = asn
        else:
            af["peers"].append({"ip": ip, "asn": asn, "enable": True})
        on = (old or af["peers"][-1]).get("enable", True)
        self.backend.frr_set(f"router bgp {self.bgp['asn']} vrf {vrf}", f"neighbor {ip} remote-as {asn}",
                             f"address-family {fam} unicast",
                             ("" if on else "no ") + f"neighbor {ip} activate",
                             "exit-address-family", "exit")

    def bgp_vpn_peer_undo(self, vrf: str, fam: str, ip: str) -> None:
        af = self._vpn_af_cfg(vrf, fam)
        if not any(p["ip"] == ip for p in af["peers"]):
            raise ValueError(f"对等体 {ip} 不存在")
        # 先下发再改模型：FRR 拒绝时模型不变
        self.backend.frr_set(f"router bgp {self.bgp['asn']} vrf {vrf}", f"no neighbor {ip}", "exit")
        af["peers"] = [p for p in af["peers"] if p["ip"] != ip]

    def bgp_vpn_peer_enable(self, vrf: str, fam: str, ip: str, on: bool) -> None:
        af = self._vpn_af_cfg(vrf, fam)
        peer = next((p for p in af["peers"] if p["ip"] == ip), None)
        if peer is None:
            raise ValueError(f"对等体 {ip} 不存在，先在本地址族配置 peer {ip} as-number")
        self.backend.frr_set(f"router bgp {self.bgp['asn']} vrf {vrf}", f"address-family {fam} unicast",
                             ("" if on else "no ") + f"neighbor {ip} activate", "exit-address-family", "exit")
        peer["enable"] = on

    def bgp_vpn_peer_desc(self, vrf: str, fam: str, ip: str, text: str) -> None:
        af = self._vpn_af_cfg(vrf, fam)
        peer = next((p for p in af["peers"] if p["ip"] == ip), None)
        if peer is None:
            raise ValueError(f"对等体 {ip} 不存在，先在本地址族配置 peer {ip} as-number")
        if text:
            self.backend.frr_set(f"router bgp {self.bgp['asn']} vrf {vrf}", f"neighbor {ip} description {text}",
                                 "exit")
            peer["description"] = text
        elif peer.pop("description", None):
            self.backend.frr_set(f"router bgp {self.bgp['asn']} vrf {vrf}", f"no neighbor {ip} description",
                                 "exit")

    def bgp_vpn_network(self, vrf: str, fam: str, cidr: str, undo: bool = False) -> None:
        af = self._vpn_af_cfg(vrf, fam)
        self._check_fam_addr(fam, cidr, "网段")
        if undo and cidr not in af["networks"]:
            raise ValueError(f"网段 {cidr} 没有配置")
        self._apply_bgp_vrf(vrf)
        self.backend.frr_set(f"router bgp {self.bgp['asn']} vrf {vrf}", f"address-family {fam} unicast",
                             ("no " if undo else "") + f"network {cidr}", "exit-address-family", "exit")
        if undo:
            af["networks"].remove(cidr)
        elif cidr not in af["networks"]:
            af["networks"].append(cidr)

    def bgp_vpn_af_undo(self, vrf: str, fam: str) -> None:
        """undo ipv4-family / ipv6-family vpn-instance V：撤掉该地址族的邻居、网段、引入和 SID；两个地址族都没了
        就整个删掉 router bgp <as> vrf V"""
        key = "vpn6" if fam == "ipv6" else "vpn"
        vpns = (self.bgp or {}).get(key) or {}
        af = vpns.get(vrf)
        if af is None:
            raise ValueError(f"BGP 下没有 {fam}-family vpn-instance {vrf}")
        other = (self.bgp.get("vpn" if fam == "ipv6" else "vpn6") or {}).get(vrf)
        asn = self.bgp["asn"]
        if other is None:
            self.backend.frr_set(f"no router bgp {asn} vrf {vrf}")
            self.vrfs.get(vrf, {}).pop("_frr_evpn", None)
        else:
            redist = {"direct": "connected", "static": "static", "ospf": "ospf", "isis": "isis", "rip": "rip",
                      "ospfv3": "ospf6"}
            lines = [f"router bgp {asn} vrf {vrf}"]
            lines += [f"no neighbor {p['ip']}" for p in af.get("peers", [])]
            lines.append(f"address-family {fam} unicast")
            lines += [f"no network {c}" for c in af.get("networks", [])]
            lines += [f"no redistribute {redist[x]}" for x in af.get("_frr_imports", []) if x in redist]
            if af.get("_frr_sid"):
                lines.append("no sid vpn export auto")
            lines.append("exit-address-family")
            if af.get("_frr_adv"):
                lines += ["address-family l2vpn evpn", f"no advertise {fam} unicast", "exit-address-family"]
            lines.append("exit")
            self.backend.frr_set(*lines)
        vpns.pop(vrf)
        self.gen_lines[:] = [g for g in self.gen_lines
                             if (g.get("path") or [])[:2] != [f"bgp {asn}", f"{fam}-family vpn-instance {vrf}"]]
        self._write_zvpp()
        if other is not None:
            self._apply_bgp_vrf(vrf)

    def vpn_instance_undo(self, name: str) -> None:
        """undo ip vpn-instance：被引用时拒绝（与设备一致，先解除引用再删）"""
        self._vrf(name)
        bound = [h for h, st in self.ifs.items() if st.get("vrf") == name]
        if bound:
            raise ValueError(f"VPN 实例 {name} 仍绑定在接口 {', '.join(bound)} 上，先执行 undo ip binding vpn-instance")
        for fam, key in (("ipv4", "vpn"), ("ipv6", "vpn6")):
            if ((self.bgp or {}).get(key) or {}).get(name) is not None:
                raise ValueError(f"BGP 下还有 {fam}-family vpn-instance {name}，先执行 undo {fam}-family vpn-instance {name}")
        if any(r.get("vrf") == name or r.get("nh_vrf") == name for r in self.routes):
            raise ValueError(f"还有 VPN 实例 {name} 的静态路由，先删除")
        for loc, lv in (self._sx().get("locators") or {}).items():
            if any(o.get("vpn") == name for o in lv.get("opcodes", [])):
                raise ValueError(f"locator {loc} 下还有指向 {name} 的 opcode，先删除")
        v = self.vrfs.pop(name)
        if self.cpbridge:
            self._write_zvpp()  # zebra_vpp 发现配置里没有该 VRF，删 VRF 与 VPP 表
        else:
            self.backend.frr_set(f"no vrf {name}")
        self.note(f"VPN 实例 {name} 已删除（表 {v.get('table')}）")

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
