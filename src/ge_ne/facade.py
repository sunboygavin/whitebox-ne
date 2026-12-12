"""网元对外表现：用户只面对一个网元，看不到里面的控制面组件（FRR）和转发面组件（VPP）。

真实路由器里同样有路由协议进程和转发引擎，但用户看到的是“模块”和“接口”，不是进程名、
Linux 接口名或引擎自己的命令行。本模块是这层翻译的唯一出口：

  - 接口名：Linux 名（ge001）、转发面名（host-ge001、GigabitEthernet0/8/0）一律换成 GE0/0/1；
  - 进程名：zebra / ospfd / vpp … 换成模块名 RM / OSPF / FWD …（display process、日志、告警共用）；
  - 报错：组件的原生报错（“% Unknown command”）换成 VRP 式 Error，原文只进内部日志；
  - 版本：只报模块版本号，不报组件名。

需要看组件原始回显排障时，进 diagnose 视图（3 级以上），见 cli.Shell._component。
"""

from __future__ import annotations

import re

# 内部进程 -> 网元模块（名字参照华为任务/模块的叫法）
MODULES = {
    "vpp": ("FWD", "转发模块"),
    "zebra": ("RM", "路由管理"),
    "staticd": ("STATIC", "静态路由"),
    "ospfd": ("OSPF", "OSPF"),
    "ospf6d": ("OSPFV3", "OSPFv3"),
    "bgpd": ("BGP", "BGP"),
    "isisd": ("ISIS", "IS-IS"),
    "bfdd": ("BFD", "BFD"),
    "ripd": ("RIP", "RIP"),
    "ripngd": ("RIPNG", "RIPng"),
    "pathd": ("SRPOLICY", "SR Policy"),
    "pbrd": ("PBR", "策略路由"),
    "vrrpd": ("VRRP", "VRRP"),
    "ldpd": ("LDP", "LDP"),
    "pimd": ("PIM", "组播"),
    "mgmtd": ("CFG", "配置管理"),
    "watchfrr": ("RM-MON", "路由模块监控"),
}


def module(proc: str) -> str:
    """进程名 -> 模块名；不认识的原样返回"""
    return MODULES.get(proc, (proc, ""))[0]


def module_desc(proc: str) -> str:
    code, desc = MODULES.get(proc, (proc, ""))
    return f"{desc}（{code}）" if desc and desc != code else code


def if_map(node) -> dict[str, str]:
    """内部接口名 -> 华为接口名（Linux 名、转发面名都收）"""
    out: dict[str, str] = {}
    for name, st in (getattr(node, "ifs", None) or {}).items():
        for k in ("linux", "vpp", "vpp_name", "tap"):
            v = st.get(k)
            if isinstance(v, str) and v and v != name:
                out[v] = name
    return out


def _if_rx(names) -> re.Pattern | None:
    names = sorted({n for n in names if n}, key=len, reverse=True)
    if not names:
        return None
    return re.compile(r"(?<![\w/.:-])(" + "|".join(re.escape(n) for n in names) + r")(?![\w/-])")


def ifs_text(node, text: str) -> str:
    """把回显里的内部接口名换成华为接口名"""
    if not text:
        return text
    m = if_map(node)
    rx = _if_rx(m)
    if rx is None:
        return text
    return rx.sub(lambda mo: m[mo.group(1)], text)


# 组件原生报错/提示的固定说法 -> VRP 说法
_ERR = [
    (re.compile(r"unknown command|invalid input|no such command", re.I), "Unrecognized command found at '^' position."),
    (re.compile(r"command incomplete", re.I), "Incomplete command found at '^' position."),
    (re.compile(r"ambiguous command", re.I), "Ambiguous command found at '^' position."),
]
_BOILER = re.compile(r"^(%\s*)?(Configuration failed\.?|Error type:.*|Return code:.*|line \d+:.*)$", re.I)


_RAW = re.compile(r"^\s*%|unknown input|parse error|Error description:|Configuration failed|vnet_|clib_", re.I | re.M)


def is_raw_error(text: str) -> bool:
    """是不是组件原文（FRR 的 “% …”、VPP 的 “unknown input …”）"""
    return bool(_RAW.search(text or ""))


def error_text(node, raw: str) -> str:
    """组件拒绝配置时，用户看到的报错：一行 VRP 式 Error，不带组件原文"""
    lines = [l.strip() for l in (raw or "").splitlines() if l.strip()]
    for rx, msg in _ERR:
        if any(rx.search(l) for l in lines):
            return "Error: " + msg
    if any(re.search(r"unknown input|parse error", l, re.I) for l in lines):
        return "Error: 配置未生效：转发模块不支持这组参数"
    detail = []
    for l in lines:
        if _BOILER.match(l):
            continue
        l = re.sub(r"^%\s*", "", l)
        l = re.sub(r"^Error description:\s*", "", l, flags=re.I)
        detail.append(l)
    msg = ifs_text(node, "；".join(detail[:2])) if detail else "内部模块拒绝了这条配置"
    msg = plane_words(msg)
    return f"Error: 配置未生效：{msg}"


def show_text(node, raw: str) -> str:
    """路由协议模块原生格式的查询结果：接口名换成华为名，原生报错换成 VRP 说法"""
    lines = (raw or "").splitlines()
    if lines and all(l.lstrip().startswith("%") for l in lines if l.strip()):
        msg = re.sub(r"^%\s*", "", next(l for l in lines if l.strip()).strip())
        for rx, vrp in _ERR:
            if rx.search(msg):
                return "Error: " + vrp
        return "Info: " + plane_words(ifs_text(node, msg))
    out = []
    for l in lines:
        if l.lstrip().startswith("% "):
            l = l.replace("% ", "Info: ", 1)
        out.append(l)
    text = ifs_text(node, "\n".join(out))
    # 路由表图例按网元的叫法（含义不变：K 内核 C 直连 S 静态 ...）
    return re.sub(r"^Codes:", "Route Flags:", text, flags=re.M)


_PLANE = [
    (re.compile(r"\bFRRouting\b|\bFRR\b"), "路由协议模块"),
    (re.compile(r"\bVPP\b|\bvpp\b(?![-_])"), "转发模块"),
    (re.compile(r"\bvtysh\b|\bvppctl\b"), "内部组件命令行"),
]


def plane_words(text: str) -> str:
    """面向用户的提示、日志、告警文字里不出现组件名"""
    for rx, rep in _PLANE:
        text = rx.sub(rep, text)
    for proc, (code, _) in MODULES.items():
        if proc in ("vpp",):
            continue
        text = re.sub(rf"\b{re.escape(proc)}\b", code, text)
    return text


def versions(node) -> dict:
    """模块版本号（只取数字），不报组件名"""
    b = node.backend
    out = {"rm": "", "fwd": ""}
    try:
        m = re.search(r"(\d+\.\d+(?:\.\d+)?)", (b.vtysh("show version") or "").splitlines()[0])
        out["rm"] = m.group(1) if m else ""
    except Exception:  # noqa: BLE001
        pass
    try:
        m = re.search(r"v?(\d+\.\d+(?:\.\d+)?)", (b.vpp("show version") or "").splitlines()[0])
        out["fwd"] = m.group(1) if m else ""
    except Exception:  # noqa: BLE001
        pass
    return out
