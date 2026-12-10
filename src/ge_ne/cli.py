"""华为 VRP 风格命令行。视图可切换，配置下发到 FRR / VPP / 扩展引擎。"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from .backend import CommandError, LiveBackend
from .node import Node
from .profile import FeatureDisabled, load_profile


class Shell:
    def __init__(self, node: Node):
        self.node = node
        self.stack = ["user"]
        self.ctx: dict = {}

    @property
    def view(self) -> str:
        return self.stack[-1]

    def prompt(self) -> str:
        name = self.node.sysname
        v = self.view
        if v == "user":
            return f"<{name}>"
        if v == "system":
            return f"[{name}]"
        if v == "interface":
            return f"[{name}-{self.ctx.get('if', 'if')}]"
        if v == "ospf":
            return f"[{name}-ospf-{self.ctx.get('ospf', '1')}]"
        if v == "ospf-area":
            return f"[{name}-ospf-{self.ctx.get('ospf', '1')}-area-{self.ctx.get('area')}]"
        if v == "bgp":
            return f"[{name}-bgp]"
        if v == "isis":
            return f"[{name}-isis-{self.ctx.get('isis')}]"
        if v == "acl":
            return f"[{name}-acl-{self.ctx.get('acl')}]"
        if v == "srv6":
            return f"[{name}-segment-routing-ipv6]"
        if v == "locator":
            return f"[{name}-locator-{self.ctx.get('locator')}]"
        if v == "bfd":
            return f"[{name}-bfd]"
        if v == "bfd-sess":
            return f"[{name}-bfd-{self.ctx.get('bfd')}]"
        return f"[{name}-{v}]"

    def run_lines(self, lines: list[str], source: str = "cli") -> str:
        out = []
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("!"):
                continue
            text = self.execute(line, source=source)
            if text:
                out.append(text)
            if text == "__EXIT__":
                break
        return "\n".join(out)

    def execute(self, line: str, source: str = "cli") -> str:
        try:
            result = self._execute(line)
        except FeatureDisabled as exc:
            result = f"Error: {exc.detail}"
        except (CommandError, ValueError) as exc:
            result = f"Error: {exc}"
        if result != "__EXIT__":
            self._after(line, result or "", source)
        return result

    def _after(self, line: str, result: str, source: str) -> None:
        self.node.audit(source, line, result)
        if result.startswith("Error:"):
            return
        action = getattr(self, "_last_action", "")
        if action.startswith("disp_") or action in ("diagnose", "save", "noop"):
            return
        if "?" in line or line.strip() == "help":
            return
        self.node.applied_cli.append(line)
        self.node.save()

    def _execute(self, line: str) -> str:
        from .cli_ops import dispatch
        from .grammar import ResolveError, help_text, resolve

        self._last_action = ""
        if line in ("?", "help") or line.endswith("?"):
            return help_text(self.view, "?" if line == "help" else line)
        try:
            words = shlex.split(line)
        except ValueError as exc:
            return f"Error: {exc}"
        try:
            cmd, args = resolve(self.view, words)
        except ResolveError as exc:
            if exc.kind == "ambiguous":
                return "Error: 命令不唯一。输入 ? 查看可选项\n" + exc.detail
            if exc.kind == "incomplete":
                return "Error: 命令不完整。输入 ? 查看下一级关键字"
            return f"Error: 无法识别的命令: {line}"
        self._last_action = cmd.action
        if cmd.module:
            self.node.require(cmd.module)
        text = dispatch(self, cmd, args)
        if text.startswith("Error:"):
            return text
        if cmd.enter:
            self.stack.append(cmd.enter)
        return text

    def _acl_rule(self, parts: list[str]) -> str:
        # rule 5 permit tcp source 10.1.1.0 0.0.0.255 destination 10.9.0.0 0.0.0.255 destination-port eq 80
        rule_id = int(parts[1])
        action = parts[2]
        proto = "ip"
        src = "any"
        dst = "any"
        dport = "any"
        mac = ""
        app = ""
        zone = ""
        src6 = ""
        dst6 = ""
        if len(parts) > 3 and parts[3] in ("tcp", "udp", "icmp", "ip"):
            proto = parts[3]
        if "source" in parts:
            src = parts[parts.index("source") + 1]
            if ":" in src:
                src6 = src
        if "destination" in parts:
            dst = parts[parts.index("destination") + 1]
            if ":" in dst:
                dst6 = dst
        if "destination-port" in parts and "eq" in parts:
            dport = parts[parts.index("eq") + 1]
        if "mac-address" in parts:
            mac = parts[parts.index("mac-address") + 1]
        if "application" in parts:
            app = parts[parts.index("application") + 1]
        if "source-zone" in parts:
            zone = parts[parts.index("source-zone") + 1]
        if src not in ("any",) and ":" not in src and "/" not in src and "." in src:
            # wildcard follows
            idx = parts.index("source") + 2
            if idx < len(parts) and "." in parts[idx]:
                from .node import wildcard_to_cidr

                src = wildcard_to_cidr(src, parts[idx])
        self.node.acl_rule(
            self.ctx["acl"], rule_id, action, src=src, dst=dst, src6=src6, dst6=dst6,
            proto=proto, dport=dport, mac=mac, app=app, zone=zone,
        )
        self.node.save()
        return ""

    def _diagnose(self, line: str) -> str:
        parts = shlex.split(line)
        n = self.node
        if parts[:3] == ["diagnose", "apn", "inject"] or (len(parts) >= 3 and parts[0] == "diagnose" and parts[1] == "apn"):
            name = parts[-1]
            blob = n.engine.encapsulate_apn(name, b"\x60" + b"\x00" * 16)
            n.save()
            return f"APN DOH+payload {blob[:24].hex()} packets {n.engine.apn[name].packets}"
        if len(parts) >= 3 and parts[1] == "ifit":
            name = parts[3] if len(parts) > 3 else parts[2]
            count = int(parts[parts.index("count") + 1]) if "count" in parts else 4
            payload = b"\x45" + b"\x00" * 19
            for i in range(count):
                n.engine.ifit_mark(name, payload, rx=i % 2 == 1)
            if count:
                n.engine.ifit_rotate(name)
            n.save()
            inst = n.engine.ifit[name]
            return f"IFIT {name} tx {inst.tx} rx {inst.rx} loss {n.engine.ifit_loss(name)} color {inst.color}"
        if len(parts) >= 3 and parts[1] == "ipsec":
            prop = parts[-1]
            raw = n.engine.esp_protect(prop, b"cpe-packet-payload")
            back = n.engine.esp_unprotect(prop, raw)
            return f"ESP roundtrip ok={back == b'cpe-packet-payload'} bytes {len(raw)} mode-byte {raw[0]}"
        if len(parts) >= 2 and parts[1] == "acl":
            acl = parts[3] if len(parts) > 3 else parts[2]
            pkt = {"src": "10.1.1.10", "dst": "10.9.0.10", "proto": "tcp", "dport": "80"}
            return f"ACL {acl} -> {n.engine.match_acl(acl, pkt)}"
        if len(parts) >= 2 and parts[1] == "nat66":
            src = parts[parts.index("src") + 1]
            dst = parts[parts.index("dst") + 1]
            return "translate " + str(n.engine.translate_nat66(src, dst))
        if len(parts) >= 2 and parts[1] == "ztna":
            user, score, dest = parts[2], int(parts[3]), parts[4] if len(parts) > 4 else "any"
            return n.engine.ztna_eval(user, score, dest)
        if len(parts) >= 2 and parts[1] == "alg":
            sample = {
                "ftp": b"PORT 10,1,1,10,0,80\r\n",
                "dns": b"\x00\x01\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00",
                "sip": b"INVITE sip:bob@example SIP/2.0\r\n",
                "rtsp": b"DESCRIBE rtsp://cam/1 RTSP/1.0\r\n",
                "h323": b"\x03\x00\x00\x10H323",
                "netbios": b"NetBIOS name",
                "msn": b"MSNP1",
                "pptp": b"\x00\x01PPTP",
                "rsh": b"\x02rsh",
                "sqlnet": b"(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)))",
            }.get(parts[2], b"")
            kind = n.engine.alg_detect(sample)
            extra = ""
            if parts[2] == "ftp":
                extra = " rewrite " + n.engine.alg_rewrite_ftp_port("PORT", "198.51.100.10", 2000).strip()
            return f"alg {kind}{extra}"
        if len(parts) >= 2 and parts[1] == "ips":
            n.enable_ips()
            payload = parts[-1].encode() if len(parts) > 3 else b"probe ${jndi:ldap://evil/a}"
            hit = n.engine.scan(payload)
            n.save()
            return json.dumps(hit or {"action": "permit"}, ensure_ascii=False)
        return "Error: diagnose 用法见文档"

def _arm_readline(shell: Shell) -> None:
    try:
        import readline
    except ImportError:
        return
    from .grammar import completions

    readline.set_completer_delims(" \t\n")
    readline.parse_and_bind("tab: complete")

    def complete(text, state):
        if state == 0:
            shell._compl = completions(shell.view, readline.get_line_buffer())
        try:
            return shell._compl[state]
        except IndexError:
            return None

    readline.set_completer(complete)


def attach(name: str) -> Shell:
    root = Path("/var/lib/whitebox") / name
    runtime = json.loads((root / "runtime.json").read_text(encoding="utf-8"))
    # 命令进程通常在宿主机，IP 配置要进网元 netns；容器内 netns 为空。
    inside = os.environ.get("NE_INSIDE") == "1" or os.environ.get("NE_IN_CONTAINER") == "1"
    netns = None if inside else runtime.get("netns")
    profile = load_profile(runtime["profile"])
    backend = LiveBackend(netns, runtime["frr"], runtime["vpp_sock"])
    node = Node(profile, backend, str(root))
    node.load()
    return Shell(node)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="数联 CPE 华为风格 CLI")
    parser.add_argument("--name", default=os.environ.get("NE_NAME", "cpe-routing"))
    parser.add_argument("-c", dest="cmds", action="append", default=[])
    parser.add_argument("-f", dest="file")
    args = parser.parse_args(argv)
    shell = attach(args.name)
    lines: list[str] = []
    if args.file:
        lines.extend(Path(args.file).read_text(encoding="utf-8").splitlines())
    lines.extend(args.cmds)
    if lines:
        text = shell.run_lines(lines)
        if text:
            print(text)
        return 0
    if sys.stdin.isatty():
        print("WhiteBox CPE. Enter system-view to configure. ? 查看当前视图，Tab 补全。quit to leave.")
        _arm_readline(shell)
        while True:
            try:
                line = input(shell.prompt() + " ")
            except EOFError:
                print()
                return 0
            text = shell.execute(line.strip())
            if text == "__EXIT__":
                return 0
            if text:
                print(text)
    else:
        text = shell.run_lines(sys.stdin.read().splitlines())
        if text:
            print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
