"""华为 VRP 风格命令行。视图可切换，配置下发到 FRR / VPP / 扩展引擎。"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import time
import sys
from pathlib import Path

from . import cmdtree, frrmap
from .backend import CommandError, LiveBackend
from .node import Node, prefix_len
from .profile import FeatureDisabled, load_profile


class Shell:
    def __init__(self, node: Node):
        self.node = node
        self.stack = ["user"]
        # 进入当前视图用过的命令（与 stack[1:] 一一对应；一条命令一次进多层时其余层为空串）
        self._path: list[str] = []
        self.ctx: dict = {}
        # 本地控制台（necli）视为 15 级；SSH/NETCONF 会话由 sshd 按 AAA 用户改写
        self.user = "console"
        self.level = 15
        self.source = "cli"
        self._applied_line = ""
        self.history: list[str] = []
        # 交互会话（本机 necli 交互、SSH 命令行）：save/reboot 等要 [Y/N] 确认；脚本与 NETCONF 不问
        self.interactive = False
        self.pending: dict | None = None
        self.session: tuple | None = None  # ("con", pid) / ("vty", 会话号)，display users 标 + 用
        # 登录认证上下文 {"user", "domain", "peer"}：命令行授权（authorization-cmd）、记账按它找域的方案
        self.auth: dict | None = None
        self.on_reboot = None  # reboot 确认后的动作（necli/sshd 设置）；缺省直接通知主程序

    @property
    def view(self) -> str:
        return self.stack[-1]

    def locked(self):
        """多条命令要连在一起执行（NETCONF 事务等）时用：主程序里的会话返回总线锁，独立 Shell 不需要锁"""
        import contextlib

        return contextlib.nullcontext()

    def _cfg_guard(self, line: str, source: str) -> str:
        """配置锁检查（主程序里的会话见 hub.HubShell）；独立 Shell 没有其他会话，不拦"""
        return ""

    def ask(self, question: str, yes, no="Info: 操作已取消。") -> str:
        """交互会话里挂起一个 [Y/N] 确认：下一行输入作为回答。返回空串（问题由 prompt() 显示）"""
        self.pending = {"q": question, "yes": yes, "no": no}
        return ""

    def prompt(self) -> str:
        if self.pending:
            return self.pending["q"]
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
        if v == "ospfv3":
            return f"[{name}-ospfv3-{self.ctx.get('ospfv3', '1')}]"
        if v == "ospfv3-area":
            return f"[{name}-ospfv3-{self.ctx.get('ospfv3', '1')}-area-{self.ctx.get('ospfv3_area')}]"
        if v == "bgp":
            return f"[{name}-bgp]"
        if v == "bgp-af":
            baf = self.ctx.get("bgp_af", "ipv4")
            if baf.startswith("vpn6-"):
                return f"[{name}-bgp-6-{baf[5:]}]"
            if baf.startswith("vpn-"):
                return f"[{name}-bgp-{baf[4:]}]"
            return f"[{name}-bgp-af-{baf}]"
        if v == "isis":
            return f"[{name}-isis-{self.ctx.get('isis')}]"
        if v == "acl":
            num = self.ctx.get("acl") or ""
            kind = "basic" if num.isdigit() and int(num) < 3000 else "adv"
            six = "6" if self.ctx.get("acl_fam") == "ipv6" else ""
            return f"[{name}-acl{six}-{kind}-{num}]" if num.isdigit() else f"[{name}-acl-{num}]"
        if v == "srv6":
            return f"[{name}-segment-routing-ipv6]"
        if v == "locator":
            return f"[{name}-locator-{self.ctx.get('locator')}]"
        if v == "vpn":
            return f"[{name}-vpn-instance-{self.ctx.get('vrf')}]"
        if v == "vpn-af":
            return f"[{name}-vpn-instance-{self.ctx.get('vrf')}-af-{self.ctx.get('vpn_af', 'ipv4')}]"
        if v == "sr-sl":
            return f"[{name}-segment-routing-ipv6-segment-list-{self.ctx.get('sl')}]"
        if v == "te-policy":
            return f"[{name}-segment-routing-ipv6-policy-{self.ctx.get('te')}]"
        if v == "te-cp":
            return f"[{name}-segment-routing-ipv6-policy-{self.ctx.get('te')}-path]"
        if v == "bgp-evpn":
            return f"[{name}-bgp-af-evpn]"
        if v == "route-policy":
            return f"[{name}-route-policy]"
        if v == "bfd":
            return f"[{name}-bfd]"
        if v == "diagnose":
            return f"[{name}-diagnose]"
        if v == "ui-con":
            return f"[{name}-ui-console0]"
        if v == "ui-vty":
            return f"[{name}-ui-vty{self.ctx.get('vty', '0 4').replace(' ', '-')}]"
        if v == "zone":
            return f"[{name}-zone-{self.ctx.get('zone')}]"
        if v == "secpolicy":
            return f"[{name}-policy-security]"
        if v == "sec-rule":
            return f"[{name}-policy-security-rule-{self.ctx.get('rule')}]"
        if v == "ike-proposal":
            return f"[{name}-ike-proposal-{self.ctx.get('ike_proposal')}]"
        if v == "ike-peer":
            return f"[{name}-ike-peer-{self.ctx.get('ike_peer')}]"
        if v == "ipsec-proposal":
            return f"[{name}-ipsec-proposal-{self.ctx.get('ipsec_proposal')}]"
        if v == "ipsec-profile":
            return f"[{name}-ipsec-profile-{self.ctx.get('ipsec_profile')}]"
        if v == "bfd-sess":
            return f"[{name}-bfd-{self.ctx.get('bfd')}]"
        from . import remoteauth, sshkey

        sub = remoteauth.prompt(v, self.ctx) or sshkey.prompt(v, self.ctx)
        if sub:
            return f"[{name}-{sub}]"
        return f"[{name}-{v}]"

    def run_lines(self, lines: list[str], source: str = "cli", progress=None) -> str:
        out = []
        done = 0
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("!"):
                continue
            done += 1
            if progress is not None and done % 50 == 0:
                try:
                    progress(done)
                except Exception:  # noqa: BLE001
                    pass
            text = self.execute(line, source=source)
            if text == "__EXIT__":
                break  # 用户视图下 quit：结束，不把内部标记带给调用方
            if text:
                out.append(text)
        return "\n".join(out)

    def execute(self, line: str, source: str = "cli") -> str:
        """执行一条命令。任何内部异常都不能让命令行退出：转成 Error 返回，并把调用栈记到 cli-internal.log。"""
        if self.pending:
            p, self.pending = self.pending, None
            ans = "Y" if line.strip().lower() in ("y", "yes") else "N"
            if ans == "Y":
                try:
                    res = p["yes"]()
                except Exception as exc:  # noqa: BLE001
                    ref = self._log_internal(f"<confirm> {p['q']}", exc)
                    res = f"Error: 内部错误（{type(exc).__name__}），操作没有完成。详情已记录（{ref}）"
            else:
                res = p["no"]() if callable(p["no"]) else p["no"]
            self.node.audit(source, f"{p['q']} {ans}", res or "")  # 确认的回答也进审计
            return res
        try:
            return self._execute_guarded(line, source)
        except Exception as exc:  # noqa: BLE001
            ref = self._log_internal(line, exc)
            return f"Error: 内部错误（{type(exc).__name__}），命令没有执行完成。详情已记录（{ref}），请把该文件交给开发人员。"

    def _log_internal(self, line: str, exc: BaseException) -> str:
        import traceback

        path = self.node.root / "cli-internal.log"
        try:
            from .aaa import mask_secret

            with path.open("a", encoding="utf-8") as fh:
                fh.write(f"==== {time.strftime('%F %T')} view={self.view} line={mask_secret(line)!r}\n")
                fh.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
        except Exception:
            pass
        return str(path)

    def _log_component_error(self, line: str, raw: str) -> None:
        """内部组件的原始报错只进内部日志（排障用），用户看到的是翻译后的 Error"""
        try:
            from .aaa import mask_secret

            with (self.node.root / "component-errors.log").open("a", encoding="utf-8") as fh:
                fh.write(f"==== {time.strftime('%F %T')} view={self.view} line={mask_secret(line)!r}\n{raw.rstrip()}\n")
        except Exception:
            pass

    def _execute_guarded(self, line: str, source: str = "cli") -> str:
        self._applied_line = ""
        if line.strip() and source not in ("internal", "diag"):
            self.history = (self.history + [line.strip()])[-10:]
        if self.level < 15 and line.strip() and not line.strip().endswith("?"):
            from . import aaa

            full, err = self._resolve(line.strip())
            if not err and not aaa.level_allows(self.level, full, self.view):
                result = "Error: Unrecognized command found at '^' position.（用户级别不足）"
                self._after(line, result, source)
                return result
        if self.auth and line.strip() and not line.strip().endswith("?") \
                and source not in ("internal", "diag", "startup", "bootstrap"):
            # 命令行授权（authorization-cmd 级别 hwtacacs [local]）：每条命令先问 HWTACACS 服务器
            from . import remoteauth

            full, err = self._resolve(line.strip())
            deny = "" if err else remoteauth.authorize_cmd(self.node, self.auth, self.level, full)
            if deny:
                result = f"Error: {deny}"
                self._after(line, result, source)
                return result
        guard = self._cfg_guard(line.strip(), source)
        if guard:
            self._after(line, guard, source)
            return guard
        self._view_before = (self.view, self.ctx.get("if"))
        self._exec_depth = len(self.stack)  # 命令实际在哪一层执行（到上级视图找到命令时会变浅）
        self._ctx_path = None
        try:
            result = self._execute(line)
        except FeatureDisabled as exc:
            result = f"Error: {exc.detail}"
        except (CommandError, ValueError) as exc:
            from . import facade

            text = str(exc)
            if facade.is_raw_error(text):
                self._log_component_error(line, text)
                result = facade.error_text(self.node, text)
            else:
                result = f"Error: {text}"
        except (IndexError, KeyError) as exc:
            # 处理函数按位置取参数越界：多半是引号把几个词并成了一个。按参数错误报给用户，调用栈仍记下来
            self._log_internal(line, exc)
            result = "Error: Wrong parameter found at '^' position.（参数个数或格式不对；含空格的参数用一对引号括起来）"
        if result and result != "__EXIT__" and self.view != "diagnose":
            result = self._unify_notices(result)
        # 本会话的视图路径：命令在 ctx 所示视图里执行；执行后比 ctx 深就是这条命令进入了新视图，浅就是退出
        keep = max(0, min(self._exec_depth, len(self._path) + 1) - 1)
        self._ctx_path = list(self._path[:keep])
        after = len(self.stack) - 1
        if after > keep:
            self._path = self._ctx_path + [line.strip()] + [""] * (after - keep - 1)
        else:
            self._path = self._ctx_path[:after]
        if result != "__EXIT__":
            self._after(line, result or "", source)
        return result

    _NOTICE = re.compile(r"^(Error|Warning|Info):.*$", re.M)

    def _unify_notices(self, text: str) -> str:
        """提示/报错行里不出现内部组件名和内部接口名（diagnose 视图除外）"""
        from . import facade

        if not re.search(r"FRR|VPP|vpp|vtysh|vppctl|zebra|ospfd|bgpd|isisd|bfdd|staticd", text) \
                and not facade.if_map(self.node):
            return text
        return self._NOTICE.sub(lambda m: facade.plane_words(facade.ifs_text(self.node, m.group(0))), text)

    def _after(self, line: str, result: str, source: str) -> None:
        from .aaa import mask_secret

        if result.startswith("__STELNET__"):
            # 连接请求：审计里写成人看得懂的样子；stelnet 是一次性操作，不进配置记录
            from . import sshclient

            req = sshclient.request_of(result) or {}
            self.node.audit(source, mask_secret(line), f"Info: 发起 STelnet 连接 {sshclient.describe(req)}"
                            if req else "")
            return
        self.node.audit(source, mask_secret(line), result)
        from .node import is_error

        if is_error(result):
            return
        if line == "save" or line.startswith("display") or line.startswith("diagnose"):
            return
        w = line.split()
        if w and w[0] in ("ping", "tracert") or w[:1] == ["screen-length"]:
            return
        # 缩写（dis ver、sys）也要认出查询类/一次性命令：这些不是配置，不进回放记录
        try:
            full, _ = cmdtree.expand(self._view_before[0] if getattr(self, "_view_before", None) else self.view,
                                     line, self.gview())
        except Exception:  # noqa: BLE001
            full = line
        if full.split()[:1] in (["display"], ["compare"], ["ping"], ["tracert"], ["save"], ["reset"],
                                ["diagnose"], ["screen-length"], ["startup"], ["free"], ["configuration"]) \
                or full.startswith("undo configuration exclusive"):
            return
        # 回放记录是一份按时间排的命令表，多个会话（necli、SSH、NETCONF、Web）的命令会交错写进来。
        # 每条命令必须在它当时所在的视图里回放：记录尾部的视图和本会话不同时（换了会话，或本会话视图
        # 不是记录尾部视图的上级），先 return，再把进入本会话视图的命令补上。
        rec = self.node.applied_cli
        if full.split()[:1] in (["system-view"], ["quit"], ["return"], ["end"], ["exit"]):
            return  # 纯视图切换不进记录：下面按需要补进入/退出视图的命令
        ctx = self._ctx_path if self._ctx_path is not None else list(self._path)
        tail = getattr(self.node, "_rec_path", None)
        if getattr(self.node, "_rec_owner", None) is self and tail is not None and tail[:len(ctx)] == ctx:
            rec.extend(["quit"] * (len(tail) - len(ctx)))  # 同一会话退到上级视图
        else:
            if rec and rec[-1] != "return":
                rec.append("return")
            rec.extend(c for c in ctx if c)
        rec.append(self._applied_line or line)
        self.node._rec_owner = self
        self.node._rec_path = list(self._path)
        self._note_block(self._applied_line or line)
        self._applied_line = ""
        self._sync_dependents()
        self.node.save()

    def _sync_dependents(self) -> None:
        """地址/路由/接口变化会影响隧道源地址、区域网段：已配置时做一次幂等对账（内容不变不下发）"""
        n = self.node
        try:
            if any((st.get("tunnel") or {}).get("protocol") for st in n.ifs.values()):
                from . import ipsec

                for name, st in ipsec.tunnels(n).items():
                    if (st.get("tunnel") or {}).get("protocol"):
                        ipsec.apply_tunnel(n, name)
            l2 = getattr(n, "l2ext", None)
            if isinstance(l2, dict) and ((l2.get("lldp") or {}).get("enabled") or l2.get("vrrp")):
                from . import l2ext

                l2ext.apply(n)
            fw = getattr(n, "firewall", None)
            if (isinstance(fw, dict) and (any(z.get("interfaces") for z in fw.get("zones", {}).values())
                                          or fw.get("nat_out") or fw.get("nat_server"))) \
                    or any(st.get("traffic_filter") for st in n.ifs.values()):
                from . import firewall

                firewall.apply_all(n)
        except Exception as exc:  # noqa: BLE001
            self._log_internal("<sync>", exc)

    def _note_block(self, line: str) -> None:
        """记下接口/IS-IS/OSPF 视图里执行成功的命令，display current-configuration 据此补全
        渲染器没有单独状态字段的配置行（举例：isis circuit-type p2p、cost-style wide）。"""
        v, ifn = getattr(self, "_view_before", (self.view, self.ctx.get("if")))
        if v == "interface" and ifn:
            key = f"interface {ifn}"
        elif v in ("isis", "ospf"):
            key = v
        else:
            return
        if self.view != v or self.ctx.get("if") != ifn or getattr(self, "_exec_depth", len(self.stack)) != len(self.stack):
            return  # 进入/切换视图的命令（OSPF area、换一个接口……）由各自渲染器输出，不另记
        full, _ = cmdtree.expand(v, line, self.gview())
        if full.split()[:1] in (["quit"], ["return"], ["display"]):
            return
        ext = self.node.cfg_extra.setdefault(key, [])
        if full.startswith("undo "):
            body = full[5:]
            ext[:] = [x for x in ext if not (x == body or x.startswith(body + " "))]
        else:
            from .node import _SINGLE_HEADS, cfg_head

            head = cfg_head(full)
            single = _SINGLE_HEADS.get(head) == len(head.split())
            ext[:] = [x for x in ext if x != full and not (single and cfg_head(x) == head)]
            ext.append(full)
        if not ext:
            self.node.cfg_extra.pop(key, None)

    # ----- VRP 在线帮助 / 补全 / 缩写 -----
    def gview(self, view: str | None = None) -> str | None:
        return frrmap.gen_view(view or self.view, self.ctx)

    def help(self, line: str) -> str:
        try:
            return self._help_impl(line)
        except Exception as exc:  # noqa: BLE001
            self._log_internal(line, exc)
            return "Error: 帮助信息生成失败（已记录）"

    def _help_impl(self, line: str) -> str:
        """line 以 ? 结尾：dis? 列关键字，display ? 列下一级"""
        return cmdtree.format_help(cmdtree.help_lines(self.view, line, self.gview()))

    def complete(self, line: str) -> list[str]:
        try:
            return self._complete_impl(line)
        except Exception as exc:  # noqa: BLE001
            self._log_internal(line, exc)
            return []

    def _complete_impl(self, line: str) -> list[str]:
        return cmdtree.complete(self.view, line, self.gview())

    def _resolve(self, line: str) -> tuple[str, str]:
        """在当前视图展开缩写；当前视图不认识时按 VRP 习惯到上级视图找，找到就退回那一级执行。"""
        text, err = cmdtree.expand(self.view, line, self.gview())
        if not err:
            return text, ""
        if self.view in ("user",):
            return line, err
        for depth in range(len(self.stack) - 2, 0, -1):
            parent = self.stack[depth]
            ptext, perr = cmdtree.expand(parent, line, self.gview(parent))
            if not perr:
                self.stack = self.stack[: depth + 1]
                self._exec_depth = len(self.stack)
                return ptext, ""
        return line, err

    def _execute(self, line: str) -> str:
        if not line.strip():
            return ""
        if line in ("help",):
            return self._help()
        if line.endswith("?"):
            return self.help(line)
        if " | " in line and line.split()[0].startswith("dis"):
            return self._pipe(line)
        line, err = self._resolve(line)
        if err:
            return err
        gen = self._gen_exec(line)
        if gen is not None:
            return gen
        if line == "save":
            def _save() -> str:
                self.node.write_startup()
                self.node.audit(self.source, "save (confirmed)", "")
                return "Info: 当前配置已写入启动配置，重启后按此恢复"

            if self.interactive:
                return self.ask("The current configuration will be written to the device. "
                                "Are you sure to continue? [Y/N]:", _save)
            return _save()
        if line == "reboot":
            return self._reboot()
        if line in ("screen-length 0", "screen-length 0 temporary"):
            return ""
        if line == "return" or line == "end":
            self.stack = ["user"]
            return ""
        if line == "quit" or line == "exit":
            if len(self.stack) > 1:
                self.stack.pop()
                return ""
            return "__EXIT__"
        if line == "system-view":
            if self.view != "user":
                return "Error: 已经在系统视图或更深视图，先 quit/return"
            self.stack.append("system")
            return ""
        if line == "diagnose" and self.view == "system":
            self.stack.append("diagnose")
            return ""
        if self.view == "diagnose" and line.split()[:2] == ["display", "component"]:
            return self._component(line.split()[2:])
        if line.startswith("display "):
            return self._display(line[len("display ") :].strip())
        if self.view == "user" and line.split()[0] == "stelnet":
            from . import sshclient

            return sshclient.handle_user(self, shlex.split(line)[1:])
        if line.startswith("ping ") or line.startswith("tracert "):
            from . import diag

            args = shlex.split(line)
            return (diag.run_ping if args[0] == "ping" else diag.run_tracert)(self.node, args[1:])
        if line.startswith("diagnose"):
            return self._diagnose(line)
        if line.split()[0] == "license":
            from . import license as _lic

            out = _lic.handle_user(self, line.split())
            if out is not None:
                return out
        if line.split()[:2] in (["reset", "firewall"], ["reset", "nat"]):
            from . import firewall

            out = firewall.handle_user(self, line.split())
            if out is not None:
                return out
        if line.split()[:2] in (["reset", "ike"], ["reset", "ipsec"]):
            from . import ipsec

            out = ipsec.handle_user(self, line.split())
            if out is not None:
                return out
        if line.split()[0] in ("free", "configuration") or line.startswith("undo configuration "):
            from . import sessions

            out = sessions.handle_user(self, line)
            if out is not None:
                return out
        if line.split()[0] in ("compare", "reset", "startup"):
            from . import ops

            out = ops.handle_user(self, line)
            if out is not None:
                return out
        if line.split()[0] == "test-aaa":
            from . import remoteauth

            return remoteauth.test_aaa(self, shlex.split(line))
        if self.view == "user":
            return "Error: 请先进入 system-view"
        return self._config(line)

    def _reboot(self) -> str:
        """与真实设备一致：先比较配置，有未保存的改动问要不要保存，再确认重启。脚本里执行不问、直接重启（不保存）。"""
        from . import ops

        def _go() -> str:
            if self.on_reboot is not None:
                return self.on_reboot()
            from .lifecycle import request_reboot

            err = request_reboot(self.node.root)
            if err:
                return f"Error: {err}"
            self.node.note(f"reboot requested by {self.user} ({self.source})")
            return "Info: system is rebooting, please wait..."

        def _confirm_reboot() -> str:
            return self.ask("System will reboot! Continue? [Y/N]:", _go)

        if not self.interactive:
            return _go()
        saved = ops.saved_config(self.node)
        dirty = saved is None or saved != self.node.running_config()
        if not dirty:
            return _confirm_reboot()

        def _save_then() -> str:
            self.node.write_startup()
            self.node.audit(self.source, "save (before reboot)", "")
            _confirm_reboot()
            return "Info: Save the configuration successfully."

        def _nosave() -> str:
            _confirm_reboot()
            return "Info: 不保存，未保存的配置在重启后丢失。"

        self.ask("Warning: The current configuration has not been saved. Save it before reboot? [Y/N]:",
                 _save_then, no=_nosave)
        return "Info: The system is comparing the configuration, please wait."

    def _config(self, line: str) -> str:
        parts = shlex.split(line)
        if not parts:
            return ""
        from . import mgmtcli

        handled = mgmtcli.handle_config(self, parts, line)
        if handled is not None:
            return handled
        from . import oam

        handled = oam.handle_config(self, parts)
        if handled is not None:
            return handled
        from . import ipsec

        handled = ipsec.handle_config(self, parts)
        if handled is not None:
            return handled
        from . import firewall

        handled = firewall.handle_config(self, parts)
        if handled is not None:
            return handled
        from . import acl as _acl

        handled = _acl.handle_config(self, parts)
        if handled is not None:
            return handled
        from . import l2ext

        handled = l2ext.handle_config(self, parts)
        if handled is not None:
            return handled
        handled = self._srv6_evpn(parts)
        if handled is not None:
            from .node import is_error

            if not is_error(handled):
                self.node.save()
            return handled
        if parts[0] == "sysname" and len(parts) >= 2:
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,246}", parts[1]):
                return "Error: 设备名只能包含字母、数字和 . _ -，长度 1-246"
            self.node.sysname = parts[1]
            # FRR 主机名同步：IS-IS 动态主机名、BGP hostname 能力、日志里都用设备名
            try:
                self.node.backend.frr_set(f"hostname {parts[1]}")
                if hasattr(self.node.backend, "frr_hostname"):
                    self.node.backend.frr_hostname(parts[1])
            except (CommandError, OSError):
                pass
            self.node.save()
            return ""
        if parts[:2] == ["undo", "interface"] and len(parts) >= 3 and self.view == "system":
            self.node.delete_interface(parts[2])
            self.node.save()
            return ""
        if parts[0] == "interface" and len(parts) >= 2:
            from .ports import parse_interface

            want = parse_interface(parts[1])
            phys = getattr(self.node, "phys_ports", None) or []
            if want["kind"] == "ge" and phys:
                parent = want["huawei"].split(".")[0]
                # 开机时登记了本设备的物理口：不存在的物理口（或其子接口）与华为一样直接报错，不凭空创建
                if parent not in phys:
                    return f"Error: 接口 {parent} 不存在（本设备物理口：{phys[0]} ~ {phys[-1]}）"
            spec = self.node.ensure_if(parts[1])
            self.ctx["if"] = spec["huawei"]
            self.ctx["spec"] = spec
            self.stack.append("interface")
            self.node.save()
            return ""
        if self.view == "interface":
            return self._if_cmd(parts)
        if parts[:2] in (["ip", "route-static"], ["ipv6", "route-static"]) or (
                parts[0] == "undo" and parts[1:3] in (["ip", "route-static"], ["ipv6", "route-static"])):
            from . import static

            undo = parts[0] == "undo"
            try:
                r = static.parse(parts[1:] if undo else parts, self.node)
                if undo:
                    static.remove(self.node, r)
                else:
                    static.add(self.node, r)
            except static.RouteError as exc:
                return f"Error: {exc}"
            self.node.save()
            return ""
        if parts[0] == "ospf" and len(parts) == 2 and self.view == "system":
            if self.node.ospf is None:
                self.node.set_ospf(parts[1], "0.0.0.0")
            self.ctx["ospf"] = parts[1]
            self.stack.append("ospf")
            return ""
        if parts[0] == "undo" and len(parts) >= 3 and parts[1] in ("ospf", "bgp", "isis"):
            return self._undo_proto(parts[1], parts[2])
        if parts[:3] == ["undo", "ipv6", "route-static"] and len(parts) >= 6:
            self.node.undo_route("ipv6", f"{parts[3]}/{parts[4]}", parts[5])
            self.node.save()
            return ""
        if self.view == "ospf" and parts[0] == "router-id":
            self.node.set_ospf(self.ctx.get("ospf", "1"), parts[1])
            self.node.save()
            return ""
        if self.view == "ospf" and parts[0] == "import-route":
            self.node.ospf_import(parts[1])
            self.node.save()
            return ""
        if self.view == "ospf" and parts[:2] == ["undo", "import-route"]:
            self.node.ospf_import(parts[2], undo=True)
            self.node.save()
            return ""
        if self.view == "ospf" and parts[0] == "silent-interface":
            spec = self.node.ensure_if(parts[1])
            self.node.backend.frr_set("router ospf", f"passive-interface {spec['linux']}", "exit")
            self.node.save()
            return ""
        if self.view == "ospf-area" and parts[:2] == ["undo", "network"]:
            from .node import wildcard_to_cidr
            cidr = wildcard_to_cidr(parts[2], parts[3])
            area = self.ctx.get("area", "0.0.0.0")
            if self.node.ospf:
                self.node.ospf["networks"] = [n for n in self.node.ospf["networks"] if n["cidr"] != cidr]
            self.node.backend.frr_set("router ospf", f"no network {cidr} area {area}", "exit")
            self.node.save()
            return ""
        if self.view == "bgp" and parts[:2] in (["ipv4-family", "unicast"], ["ipv6-family", "unicast"]):
            self.ctx["bgp_af"] = "ipv6" if parts[0] == "ipv6-family" else "ipv4"
            self.stack.append("bgp-af")
            return ""
        if self.view == "bgp" and parts[:2] in (["ipv4-family", "vpn-instance"], ["ipv6-family", "vpn-instance"]):
            fam = "ipv6" if parts[0] == "ipv6-family" else "ipv4"
            try:
                self.node.bgp_vpn_af(parts[2], fam)
            except ValueError as exc:
                return f"Error: {exc}"
            self.ctx["bgp_af"] = ("vpn6-" if fam == "ipv6" else "vpn-") + parts[2]
            self.stack.append("bgp-af")
            return ""
        if self.view == "bgp" and parts[:2] == ["undo", "peer"] and len(parts) > 3:
            return self._bgp_peer_attr_undo(parts[2], parts[3])
        if self.view == "bgp" and parts[:2] == ["undo", "peer"]:
            self.node.undo_bgp_peer(parts[2])
            self.node.save()
            return ""
        if self.view == "bgp" and parts[0] == "peer" and len(parts) >= 3 and parts[2] != "as-number":
            return self._bgp_peer_attr(parts)
        if self.view == "bgp-af":
            return self._bgp_af(parts)
        if self.view == "isis" and parts[:2] == ["cost-style", "wide"]:
            self.node.backend.frr_set(f"router isis {self.ctx['isis']}", "metric-style wide", "exit")
            return ""
        if self.view == "isis" and parts[0] == "import-route":
            self.node.isis_import(parts[1])
            self.node.save()
            return ""
        if self.view == "isis" and parts[:2] == ["undo", "import-route"]:
            self.node.isis_import(parts[2], undo=True)
            self.node.save()
            return ""
        if parts[0] == "ospf" and len(parts) >= 4 and parts[2] == "router-id":
            self.node.set_ospf(parts[1], parts[3])
            self.ctx["ospf"] = parts[1]
            self.stack.append("ospf")
            self.node.save()
            return ""
        if parts[0] == "ospfv3" or parts[:2] == ["undo", "ospfv3"] or self.view in ("ospfv3", "ospfv3-area"):
            from . import ospfv3 as _o3

            r = _o3.system(self, parts) if self.view == "system" else _o3.view(self, parts)
            if r is not None:
                return r
        if self.view == "ospf" and parts[0] == "area":
            self.ctx["area"] = parts[1]
            self.stack.append("ospf-area")
            return ""
        if self.view == "ospf-area" and parts[0] == "network" and len(parts) >= 3:
            self.node.ospf_network(parts[1], parts[2], self.ctx.get("area", "0.0.0.0"))
            self.node.save()
            return ""
        if parts[0] == "bgp" and len(parts) >= 2 and parts[1].isdigit():
            if self.node.bgp and self.node.bgp.get("asn") == parts[1]:
                # 再次进入 BGP 视图不改已有 router-id
                self.ctx["bgp"] = parts[1]
                self.stack.append("bgp")
                return ""
            rid = "10.0.0.1"
            self.node.set_bgp(parts[1], rid)
            self.ctx["bgp"] = parts[1]
            self.stack.append("bgp")
            self.node.save()
            return ""
        if self.view == "bgp" and parts[0] == "router-id":
            self.node.set_bgp(self.node.bgp["asn"], parts[1])
            self.node.save()
            return ""
        if self.view == "bgp" and parts[0] == "peer" and "as-number" in parts:
            self.node.bgp_peer(parts[1], parts[3])
            self.node.save()
            return ""
        if parts[0] == "isis" and len(parts) >= 2:
            self.ctx["isis"] = parts[1]
            self.stack.append("isis")
            return ""
        if self.view == "isis" and parts[0] == "network-entity":
            if not re.fullmatch(r"[0-9A-Fa-f]{2}(\.[0-9A-Fa-f]{4}){1,6}\.[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}\.00", parts[1]):
                return f"Error: NET {parts[1]} 格式错误（如 49.0001.0000.0000.0001.00）"
            self.ctx["net"] = parts[1]
            self.node.set_isis(self.ctx["isis"], parts[1], None)
            self.node.save()
            return ""
        if self.view == "isis" and parts[0] == "is-level":
            self.node.set_isis(self.ctx["isis"], self.ctx.get("net") or (self.node.isis or {}).get("net"), parts[1])
            self.node.save()
            return ""
        if parts[0] == "rip":
            self.node.set_rip(parts[1] if len(parts) > 1 else "1", "10.0.0.0/8")
            self.node.save()
            return ""
        if parts[0] == "vlan" and len(parts) >= 2 and parts[1].isdigit():
            self.node.set_vlan(parts[1])
            self.ctx["vlan"] = parts[1]
            self.stack.append("vlan")
            self.node.save()
            return ""
        if self.view == "vlan" and parts[0] == "description":
            self.node.set_vlan(self.ctx["vlan"], " ".join(parts[1:]).strip('"'))
            self.node.save()
            return ""
        if parts[:2] == ["ip", "vpn-instance"]:
            self.ctx["vrf"] = parts[2]
            self.stack.append("vpn")
            return ""
        if self.view == "vpn" and parts[0] == "route-distinguisher":
            self.node.set_vrf(self.ctx["vrf"], parts[1])
            self.node.save()
            return ""
        if self.view == "vpn" and parts[0] in ("ipv4-family", "ipv6-family"):
            self.stack.append("vpn-af")
            return ""
        if parts[0] == "acl" and len(parts) >= 2:
            self.ctx["acl"] = parts[-1]
            self.stack.append("acl")
            return ""
        if self.view == "acl" and parts[0] == "rule":
            return self._acl_rule(parts)
        if parts[:2] == ["evpn", "vni"] and "mac" in parts and "interface" in parts:
            spec = self.node.ensure_if(parts[parts.index("interface") + 1])
            self.node.add_l2_evpn(
                int(parts[2]),
                parts[parts.index("rd") + 1],
                parts[parts.index("rt") + 1],
                parts[parts.index("mac") + 1],
                spec,
            )
            self.node.save()
            return ""
        if parts[:2] == ["segment-routing", "ipv6"] or parts == ["segment-routing"]:
            self.node.require("srv6")
            self.stack.append("srv6")
            return ""
        if self.view == "srv6" and parts[0] == "locator":
            self.ctx["locator"] = parts[1]
            self.stack.append("locator")
            return ""
        if self.view == "locator" and parts[0] == "prefix":
            self.node.set_locator(self.ctx["locator"], parts[1], int(parts[2]) if len(parts) > 2 else 64)
            self.node.save()
            return ""
        if self.view == "srv6" and parts[0] == "policy":
            # policy NAME endpoint IPV6 color N binding-sid SID next SID
            name = parts[1]
            endpoint = parts[parts.index("endpoint") + 1]
            color = int(parts[parts.index("color") + 1])
            bsid = parts[parts.index("binding-sid") + 1]
            nxt = parts[parts.index("next") + 1]
            self.node.add_srv6_policy(name, endpoint, color, bsid, nxt)
            self.node.save()
            return ""
        if self.view == "srv6" and parts[:2] == ["steer", "l3"]:
            self.node.steer_srv6(parts[2], parts[parts.index("policy") + 1])
            self.node.save()
            return ""
        if self.view == "locator" and parts[0] == "opcode":
            vpn = ""
            if "vpn-instance" in parts:
                vpn = parts[parts.index("vpn-instance") + 1]
            self.node.add_opcode(parts[1], parts[2], vpn)
            self.node.save()
            return ""
        if parts[0] == "bfd" and len(parts) == 1:
            self.stack.append("bfd")
            return ""
        if self.view == "bfd" and parts[0] == "session":
            # session NAME peer IP interface IF
            self.ctx["bfd"] = parts[1]
            self.ctx["bfd_peer"] = parts[3]
            self.ctx["bfd_if"] = parts[5]
            self.ctx["bfd_tx"] = 100
            self.ctx["bfd_rx"] = 100
            self.ctx["bfd_mult"] = 3
            self.stack.append("bfd-sess")
            return ""
        if self.view == "bfd-sess" and parts[0] in ("min-tx-interval", "min-rx-interval", "detect-multiplier"):
            if parts[0] == "min-tx-interval":
                self.ctx["bfd_tx"] = int(parts[1])
            elif parts[0] == "min-rx-interval":
                self.ctx["bfd_rx"] = int(parts[1])
            else:
                self.ctx["bfd_mult"] = int(parts[1])
            spec = self.node.ensure_if(self.ctx["bfd_if"])
            self.node.add_bfd(
                self.ctx["bfd"], self.ctx["bfd_peer"], spec,
                self.ctx["bfd_tx"], self.ctx["bfd_rx"], self.ctx["bfd_mult"],
            )
            self.node.save()
            return ""
        if parts[:2] == ["apn", "instance"]:
            self.node.require("apn")
            self.ctx["apn"] = parts[2]
            self.ctx["apn_id"] = int(parts[4]) if len(parts) >= 5 and parts[3] == "id" else 1
            self.stack.append("apn")
            from .engine import ApnInstance

            self.node.engine.add_apn(ApnInstance(self.ctx["apn"], self.ctx["apn_id"]))
            self.node.save()
            return ""
        if self.view == "apn" and parts[0] == "match":
            inst = self.node.engine.apn[self.ctx["apn"]]
            if "destination" in parts:
                inst.dst = parts[parts.index("destination") + 1]
            if "source" in parts:
                inst.src = parts[parts.index("source") + 1]
            if "protocol" in parts:
                inst.proto = parts[parts.index("protocol") + 1]
            if "dest-port" in parts:
                inst.dport = int(parts[parts.index("dest-port") + 1])
            self.node.save()
            return ""
        if parts[:2] == ["ifit", "instance"]:
            self.node.require("ifit")
            self.ctx["ifit"] = parts[2]
            self.stack.append("ifit")
            return ""
        if self.view == "ifit" and parts[0] == "period":
            self.ctx["ifit_period"] = int(parts[1])
            return ""
        if self.view == "ifit" and parts[0] == "flow":
            from .engine import IfitInstance

            def grab(flag, default=""):
                return parts[parts.index(flag) + 1] if flag in parts else default

            inst = IfitInstance(
                name=self.ctx["ifit"],
                vpn=grab("vpn", "vpn1"),
                interface=grab("interface", "GE0/0/0"),
                src=grab("source"),
                dst=grab("destination"),
                proto=int(grab("protocol", "17")),
                sport=int(grab("source-port", "0")),
                dport=int(grab("dest-port", "0")),
                period=int(self.ctx.get("ifit_period", 10)),
                e2e=True,
                hop=True,
            )
            self.node.engine.add_ifit(inst)
            self.node.save()
            return ""
        if parts[0] == "telemetry" and parts[1] == "sample-interval":
            self.node.telemetry_interval(int(parts[2]))
            self.node.save()
            return ""
        if parts[:2] == ["dns", "resolve"]:
            self.node.require("dns")
            self.node.dns["enabled"] = True
            self.node.save()
            return ""
        if parts[:2] == ["dns", "server"]:
            self.node.require("dns")
            if parts[2] not in self.node.dns["servers"]:
                self.node.dns["servers"].append(parts[2])
            self.node.save()
            return ""
        if parts == ["dhcp", "enable"]:
            self.node.require("dhcp")
            self.node.dhcp["enabled"] = True
            self.node.save()
            return ""
        if parts[:2] == ["ip", "pool"]:
            self.node.require("dhcp")
            self.ctx["pool"] = parts[2]
            self.node.dhcp["pools"].setdefault(parts[2], {})
            self.stack.append("pool")
            self.node.save()
            return ""
        if self.view == "pool" and parts[0] == "network":
            pool = self.node.dhcp["pools"][self.ctx["pool"]]
            pool["network"] = parts[1]
            pool["mask"] = parts[3] if len(parts) > 3 else "255.255.255.0"
            self.node.save()
            return ""
        if self.view == "pool" and parts[0] == "gateway-list":
            self.node.dhcp["pools"][self.ctx["pool"]]["gateway"] = parts[1]
            self.node.save()
            return ""
        if parts[:2] == ["nat66", "static"]:
            local = parts[parts.index("local") + 1]
            external = parts[parts.index("external") + 1]
            self.node.add_nat66(local, external)
            self.node.save()
            return ""
        if parts[:2] == ["nat64", "prefix"]:
            self.ctx["nat64_prefix"] = parts[2]
            self.ctx["nat64_plen"] = int(parts[3]) if len(parts) > 3 else 96
            return ""
        if parts[:2] == ["nat64", "pool"]:
            self.node.add_nat64(
                self.ctx.get("nat64_prefix", "64:ff9b::"),
                int(self.ctx.get("nat64_plen", 96)),
                parts[2],
                parts[3],
            )
            self.node.save()
            return ""
        if parts[:2] == ["ztna", "policy"]:
            self.ctx["ztna"] = parts[2]
            self.ctx["ztna_body"] = {"name": parts[2], "users": [], "min_score": 0, "action": "permit", "dest": "any"}
            self.stack.append("ztna")
            return ""
        if self.view == "ztna":
            body = self.ctx["ztna_body"]
            if parts[0] == "user":
                if parts[1] not in body["users"]:
                    body["users"].append(parts[1])
            elif parts[0] == "min-score":
                body["min_score"] = int(parts[1])
            elif parts[0] == "action":
                body["action"] = parts[1]
            self.node.add_ztna(body)
            self.node.save()
            return ""
        if parts == ["ips", "enable"]:
            n = self.node.enable_ips()
            self.node.save()
            return f"Info: IPS 引擎已加载示例签名 {n} 条（目标库 {self.node.engine.capability()['ips_target']}，feed 未挂载）"
        if parts == ["alg", "enable"]:
            self.node.require("alg")
            self.node.note("alg enabled")
            self.node.save()
            return ""
        if parts[0] == "tilfa" or (parts[:3] == ["srv6", "ti-lfa", "enable"]):
            self.node.require("tilfa")
            return ""
        if "vpn-frr" in line:
            self.node.require("vpn_frr")
            return ""
        return f"Error: 无法识别的命令: {line}"

    def _if_cmd(self, parts: list[str]) -> str:
        spec = self.ctx["spec"]
        from . import ipv6nd

        from . import ospfv3 as _o3

        o3 = _o3.interface(self, spec, parts)
        if o3 is not None:
            return o3
        nd_out = ipv6nd.command(self.node, spec, parts)
        if nd_out is not None:
            if not nd_out:
                self.node.save()
            return nd_out
        if parts[0] == "description":
            self.node.set_description(spec, " ".join(parts[1:]).strip('"'))
        elif parts[:2] == ["ip", "address"] and parts[2] != "dhcp-alloc":
            if parts[4:5] == ["sub"]:
                self.node.add_ipv4_sub(spec, parts[2], parts[3])
            else:
                self.node.set_ipv4(spec, parts[2], parts[3])
        elif parts[:3] == ["ip", "address", "dhcp-alloc"]:
            self.node.require("dhcp")
            self.node.ifs[spec["huawei"]]["dhcp"] = "client"
        elif parts[:2] == ["ipv6", "address"]:
            token = parts[2]
            if "/" in token:
                addr, plen = token.split("/")
            else:
                addr, plen = token, parts[3]
            self.node.set_ipv6(spec, addr, int(plen))
        elif parts[:3] == ["undo", "ip", "address"]:
            if parts[5:6] == ["sub"]:
                self.node.undo_ipv4_sub(spec, parts[3], parts[4])
            elif len(parts) >= 5:
                self.node.undo_ipv4(spec, parts[3], parts[4])
            else:
                self.node.undo_ipv4(spec)
        elif parts == ["undo", "description"]:
            self.node.set_description(spec, "")
        elif parts[:3] == ["undo", "ipv6", "address"]:
            cidr = ""
            if len(parts) >= 4:
                cidr = parts[3] if "/" in parts[3] else f"{parts[3]}/{parts[4] if len(parts) > 4 else 128}"
            self.node.undo_ipv6(spec, cidr)
        elif parts == ["undo", "mtu"]:
            self.node.undo_mtu(spec)
        elif parts[0] == "ospf" and len(parts) >= 3:
            _remember_if_extra(self.node, spec, parts)
            sub = parts[1:]
            if sub[0] == "network-type":
                self.node.ospf_if(spec, "network " + ("point-to-point" if sub[1] == "p2p" else "broadcast"))
            elif sub[:2] == ["timer", "hello"]:
                self.node.ospf_if(spec, f"hello-interval {sub[2]}")
            elif sub[:2] == ["timer", "dead"]:
                self.node.ospf_if(spec, f"dead-interval {sub[2]}")
            elif sub[0] == "cost":
                self.node.ospf_if(spec, f"cost {sub[1]}")
            else:
                return f"Error: 接口视图无法识别: {' '.join(parts)}"
        elif parts[:2] == ["isis", "cost"]:
            self.node.isis_if(spec, f"metric {parts[2]}")
            _remember_if_extra(self.node, spec, parts)
        elif parts[:3] == ["isis", "circuit-type", "p2p"]:
            self.node.isis_if(spec, "network point-to-point")
            _remember_if_extra(self.node, spec, parts)
        elif parts == ["shutdown"]:
            self.node.set_admin(spec, False)
        elif parts == ["undo", "shutdown"]:
            self.node.set_admin(spec, True)
        elif parts[0] == "mtu":
            self.node.set_mtu(spec, int(parts[1]))
        elif parts[0] == "speed":
            self.node.set_speed_duplex(spec, parts[1], None)
        elif parts[0] == "duplex":
            self.node.set_speed_duplex(spec, None, parts[1])
        elif parts[:3] == ["dot1q", "termination", "vid"]:
            self.node.set_dot1q(spec, int(parts[3]))
        elif parts[:2] == ["qos", "car"]:
            cir = int(parts[parts.index("cir") + 1])
            pir = int(parts[parts.index("pir") + 1]) if "pir" in parts else cir
            self.node.qos_car(spec, cir, pir)
        elif parts[0] == "bandwidth":
            kbps = int(parts[1])
            self.node.qos_car(spec, kbps, kbps)
            self.node.ifs[spec["huawei"]]["bandwidth"] = kbps
        elif parts[:2] == ["isis", "enable"]:
            self.node.isis_enable_if(spec, parts[2])
        elif parts[:3] == ["undo", "isis", "enable"]:
            self.node.isis_disable_if(spec)
        elif parts[:2] == ["dhcp", "select"]:
            self.node.require("dhcp")
            self.node.ifs[spec["huawei"]]["dhcp"] = "server"
        else:
            return f"Error: 接口视图无法识别: {' '.join(parts)}"
        self.node.save()
        return ""

    def _undo_proto(self, proto: str, ident: str) -> str:
        n = self.node
        if proto == "ospf":
            n.ospf = None
            n.backend.frr_set("no router ospf")
            n.drop_extra(lambda key, x: key == "ospf" or (key.startswith("interface ") and x.startswith("ospf ")))
        elif proto == "bgp":
            n.bgp = None
            n.backend.frr_set(f"no router bgp {ident}")
        elif proto == "isis":
            n.isis = None
            n.backend.frr_set(f"no router isis {ident}")
            n.drop_extra(lambda key, x: key == "isis" or (key.startswith("interface ") and x.startswith("isis ")))
        n.save()
        return ""

    def _bgp_peer_attr_undo(self, ip: str, what: str) -> str:
        n = self.node
        if n.bgp is None:
            return "Error: 先配置 bgp <as>"
        peer = next((p for p in n.bgp.get("peers") or [] if p["ip"] == ip), None)
        if peer is None:
            return f"Error: 对等体 {ip} 不存在"
        head = {"description": "description", "connect-interface": "update-source", "ebgp-max-hop": "ebgp-multihop",
                "timer": "timers", "password": "password"}.get(what)
        if head is None:
            return f"Error: 无法识别的 peer 属性: {what}"
        old = [a for a in peer.get("attrs") or [] if a.split()[0] == head]
        peer["attrs"] = [a for a in peer.get("attrs") or [] if a.split()[0] != head]
        if not old:
            return ""
        lines = [f"no neighbor {ip} {head}"]
        if head == "ebgp-multihop":
            lines.append(f"no neighbor {ip} disable-connected-check")
        n.backend.frr_set(f"router bgp {n.bgp['asn']}", *lines, "exit")
        n.save()
        return ""

    def _bgp_peer_attr(self, parts: list[str]) -> str:
        ip, what = parts[1], parts[2]
        n = self.node
        if what == "description":
            n.bgp_peer_attr(ip, "description " + " ".join(parts[3:]).strip('"'))
        elif what == "connect-interface":
            spec = n.ensure_if(parts[3])
            n.bgp_peer_attr(ip, f"update-source {spec['linux']}")
        elif what == "ebgp-max-hop":
            n.bgp_peer_attr(ip, "ebgp-multihop" + (f" {parts[3]}" if len(parts) > 3 else ""))
            # 多跳 EBGP 的下一跳本来就不是直连。FRR 8.4 在对端重启、IGP 路由短暂消失时，偶尔会把下一跳按
            # “必须直连”重新登记，IGP 路由回来后也一直不可达（实测卡住 10 分钟以上）。关掉直连检查后不再出现
            n.backend.frr_set(f"router bgp {n.bgp['asn']}", f"neighbor {ip} disable-connected-check", "exit")
        elif what == "timer" and "keepalive" in parts and "hold" in parts:
            ka = parts[parts.index("keepalive") + 1]
            hold = parts[parts.index("hold") + 1]
            n.bgp_peer_attr(ip, f"timers {ka} {hold}")
        elif what == "password" and len(parts) >= 5:
            from .oam import decrypt, is_cipher

            from .oam import encrypt

            pw = decrypt(n.root, parts[4]) if is_cipher(parts[4]) else parts[4]
            n.bgp_peer_attr(ip, f"password {pw}", store=f"password {parts[4] if is_cipher(parts[4]) else encrypt(n.root, pw)}")
        else:
            return f"Error: 无法识别的 peer 属性: {' '.join(parts)}"
        n.save()
        return ""

    def _gen_exec(self, line: str) -> str | None:
        """原生命令树没有、由 FRR 命令生成的华为命令：还原成 FRR 命令经 vtysh 执行"""
        tokens = line.split()
        m = cmdtree.walk(self.view, tokens, self.gview())
        node = m.node
        if not m.ok or node is None or not node.terminal or node.native or not node.gen:
            return None
        idx, hw = node.gen[0]
        frr_cmd = frrmap.render(idx, hw, m.expanded, area=self.ctx.get("area", ""))
        b = self.node.backend
        if frrmap.is_show(idx):
            from . import facade

            return facade.show_text(self.node, b.vtysh(frr_cmd))
        if self.view == "user":
            return "Error: 请先进入 system-view"
        ctx_lines = frrmap.frr_context(self.node, self.view, self.ctx)
        try:
            out = b.frr_set(*ctx_lines, frr_cmd)
        except CommandError as exc:
            from . import facade

            self._log_component_error(line, str(exc))
            return facade.error_text(self.node, str(exc))
        new_view = frrmap.entering(self.view, line)
        if new_view:
            if new_view == "keychain":
                self.ctx["keychain"] = tokens[-1]
            elif new_view == "keychain-key":
                self.ctx["key"] = tokens[-1]
            elif new_view == "nexthop-group":
                self.ctx["nhg"] = tokens[-1]
            elif new_view == "bfd-profile":
                self.ctx["bfd_profile"] = tokens[-1]
            self.stack.append(new_view)
        self.node.gen_lines.append({"ctx": ctx_lines, "frr": frr_cmd, "hw": line})
        self.node.save()
        if out.strip().startswith("%"):
            from . import facade

            self._log_component_error(line, out)
            return facade.error_text(self.node, out)
        return ""

    def _srv6_evpn(self, parts: list[str]) -> str | None:
        """L3EVPN/L3VPN over SRv6（BE/TE）相关华为命令。不是这些命令返回 None。"""
        n = self.node
        v = self.view
        undo = parts[0] == "undo"
        b = parts[1:] if undo else parts
        if not b:
            return None

        def arg(key: str, default: str = "") -> str:
            return b[b.index(key) + 1] if key in b and b.index(key) + 1 < len(b) else default

        # ---- VPN 实例
        if v == "system" and b[:2] == ["ip", "vpn-instance"] and len(b) >= 3 and not undo:
            n.vpn_instance(b[2])
            self.ctx["vrf"] = b[2]
            self.stack.append("vpn")
            return ""
        if v in ("vpn", "vpn-af") and b[0] in ("ipv4-family", "ipv6-family") and not undo:
            fam = "ipv6" if b[0] == "ipv6-family" else "ipv4"
            n.vpn_af_enable(self.ctx["vrf"], fam)
            if v == "vpn-af":
                self.stack.pop()
            self.ctx["vpn_af"] = fam
            self.stack.append("vpn-af")
            return ""
        if v == "vpn" and b[0] == "ipv6-family" and undo:
            vv = n._vrf(self.ctx["vrf"])
            if (n.bgp or {}).get("vpn6", {}).get(self.ctx["vrf"]):
                return f"Error: 先删除 BGP 下的 ipv6-family vpn-instance {self.ctx['vrf']}"
            vv.pop("af6", None)
            n._apply_bgp_vrf(self.ctx["vrf"])
            return ""
        # 地址族视图下的 RD / VPN Target 只给本地址族；VPN 实例视图下的两个地址族共用
        vaf = self.ctx.get("vpn_af", "ipv4") if v == "vpn-af" else "all"
        if v in ("vpn", "vpn-af") and b[0] == "route-distinguisher" and (len(b) >= 2 or undo):
            n.vpn_rd(self.ctx["vrf"], "" if undo else b[1], vaf)
            return ""
        if v in ("vpn", "vpn-af") and b[0] == "vpn-target" and len(b) >= 2:
            rts = [x for x in b[1:] if ":" in x]
            direction = next((x for x in b[1:] if x in ("both", "export-extcommunity", "import-extcommunity")), "both")
            n.vpn_target(self.ctx["vrf"], rts, direction, evpn="evpn" in b, af=vaf, undo=undo)
            return ""
        if v == "vpn-af" and b[:2] == ["import", "route-policy"] and len(b) >= 3:
            n.vpn_import_policy(self.ctx["vrf"], "" if undo else b[2], vaf)
            return ""
        # ---- 接口
        if v == "interface" and b[:3] == ["ip", "binding", "vpn-instance"] and len(b) >= 4:
            n.bind_vpn(self.ctx["spec"], b[3])
            return "Info: 接口绑定 VPN 后原 IP 地址已删除，请重新配置"
        if v == "interface" and b[:3] == ["isis", "ipv6", "enable"]:
            pid = b[3] if len(b) > 3 else (n.isis or {}).get("id", "1")
            n.isis_ipv6_if(self.ctx["spec"], pid, undo=undo)
            return ""
        # ---- segment-routing ipv6
        if v == "srv6" and b[:2] == ["encapsulation", "source-address"] and len(b) >= 3:
            n.srv6_encap_source(b[2])
            return ""
        if v == "srv6" and b[0] == "locator" and "ipv6-prefix" in b and not undo:
            pfx = arg("ipv6-prefix")
            plen = int(b[b.index("ipv6-prefix") + 2]) if len(b) > b.index("ipv6-prefix") + 2 else 64
            n.srv6_locator(b[1], pfx, plen, int(arg("static", "0") or 0))
            self.ctx["locator"] = b[1]
            self.stack.append("locator")
            return ""
        if v == "locator" and b[0] == "opcode" and len(b) >= 3 and \
                self.ctx.get("locator") in n._sx()["locators"]:
            n.srv6_opcode(self.ctx["locator"], b[1], b[2], arg("vpn-instance"), psp="psp" in b)
            return ""
        if v == "srv6" and b[0] == "segment-list" and len(b) >= 2 and not undo:
            n.srv6_segment_list(b[1])
            self.ctx["sl"] = b[1]
            self.stack.append("sr-sl")
            return ""
        if v == "sr-sl" and b[0] == "index" and len(b) >= 2:
            n.srv6_sl_index(self.ctx["sl"], int(b[1]), arg("ipv6") or "::", undo=undo)
            return ""
        if v == "srv6" and b[:2] == ["srv6-te", "policy"] and len(b) >= 3:
            if undo:
                n.undo_te_policy(b[2])
                return ""
            n.srv6_te_policy(b[2], arg("endpoint"), int(arg("color", "0")))
            self.ctx["te"] = b[2]
            self.stack.append("te-policy")
            return ""
        if v == "te-policy" and b[0] == "binding-sid" and len(b) >= 2:
            n.srv6_te_bsid(self.ctx["te"], b[1])
            return ""
        if v == "te-policy" and b[:2] == ["candidate-path", "preference"] and len(b) >= 3:
            if undo:
                n.srv6_te_candidate(self.ctx["te"], int(b[2]), undo=True)
                return ""
            n.srv6_te_candidate(self.ctx["te"], int(b[2]))
            self.ctx["te_pref"] = int(b[2])
            self.stack.append("te-cp")
            return ""
        if v == "te-cp" and b[0] == "segment-list" and len(b) >= 2:
            n.srv6_te_candidate(self.ctx["te"], self.ctx["te_pref"], b[1], int(arg("weight", "1")), undo=undo)
            return ""
        # ---- IS-IS 发布 locator
        if v == "isis" and b[:3] == ["segment-routing", "ipv6", "locator"] and len(b) >= 4:
            n.isis_srv6_locator(b[3], undo=undo)
            return ""
        if v == "isis" and b[:2] == ["ipv6", "enable"]:
            topo = "standard"
            if "topology" in b:
                topo = b[b.index("topology") + 1] if len(b) > b.index("topology") + 1 else "standard"
            if not undo and (n.isis is None or n.isis.get("id") != self.ctx.get("isis")):
                n.set_isis(self.ctx["isis"], self.ctx.get("net"), None)  # 华为进了 isis 视图进程就在，先配 ipv6 也行
            n.isis_ipv6(None if undo else topo)
            return ""
        # ---- BGP
        if v == "bgp" and b[0] == "peer" and len(b) >= 4 and b[2] == "connect-interface":
            n.bgp_connect_interface(b[1], b[3])
            return ""
        if v == "bgp" and b[:2] == ["l2vpn-family", "evpn"] and not undo:
            n.require("evpn")
            self.stack.append("bgp-evpn")
            return ""
        if v == "bgp-evpn" and b[0] == "peer" and len(b) >= 3 and b[2] == "enable":
            n.bgp_evpn_peer(b[1], enable=not undo)
            return ""
        if v == "bgp-evpn" and b[0] == "peer" and "advertise" in b and "encap-type" in b:
            return ""  # SRv6 封装由 VPN 实例的 segment-routing ipv6 ... evpn 决定
        baf = self.ctx.get("bgp_af") or ""
        fam = "ipv6" if baf.startswith("vpn6-") else "ipv4"
        vrf = baf.split("-", 1)[1] if baf.startswith(("vpn-", "vpn6-")) else ""
        if v == "bgp-af" and vrf:
            if b[0] == "import-route" and len(b) >= 2:
                if undo:
                    n.bgp_vpn_set(vrf, fam, undo_import=b[1])
                else:
                    n.bgp_vpn_set(vrf, fam, imports=[b[1]])
                return ""
            if b[:2] == ["advertise", "l2vpn"]:
                n.bgp_vpn_set(vrf, fam, advertise_evpn=not undo)
                return ""
            if b[:3] == ["segment-routing", "ipv6", "locator"] and len(b) >= 4:
                n.bgp_vpn_set(vrf, fam, locator="" if undo else b[3])
                return ""
            if b[:3] == ["segment-routing", "ipv6", "best-effort"]:
                n.bgp_vpn_set(vrf, fam, be=not undo)
                return ""
            if b[:3] == ["segment-routing", "ipv6", "traffic-engineer"]:
                n.bgp_vpn_set(vrf, fam, te=not undo)
                return ""
            if b[0] == "network" and len(b) >= 2:
                return "Error: VPN 实例地址族里请用 import-route 引入路由"
        # ---- route-policy（颜色）
        if v == "system" and b[0] == "route-policy" and len(b) >= 4 and not undo:
            rp = n.route_policies.setdefault(b[1], {"nodes": {}, "color": 0})
            node_id = b[b.index("node") + 1] if "node" in b else "10"
            rp["nodes"].setdefault(node_id, {"action": b[2], "apply": [], "match": []})
            self.ctx["rp"] = b[1]
            self.ctx["rp_node"] = node_id
            n.backend.frr_set(f"route-map {b[1]} {b[2]} {node_id}", "exit")
            self.stack.append("route-policy")
            return ""
        if v == "route-policy" and b[:2] == ["apply", "extcommunity"] and "color" in b:
            raw = arg("color")
            color = int(raw.split(":")[-1])
            rp = n.route_policies[self.ctx["rp"]]
            rp["color"] = 0 if undo else color
            node = rp["nodes"][self.ctx["rp_node"]]
            node["apply"] = [a for a in node["apply"] if not a.startswith("color")] + ([] if undo else [f"color {color}"])
            act = node["action"]
            n.backend.frr_set(f"route-map {self.ctx['rp']} {act} {self.ctx['rp_node']}",
                              ("no " if undo else "") + f"set sr-te color {color}", "exit")
            for name, vv in n.vrfs.items():
                if vv.get("import_policy") == self.ctx["rp"]:
                    n.vpn_import_policy(name, self.ctx["rp"])
            return ""
        return None

    def _bgp_af(self, parts: list[str]) -> str:
        n = self.node
        af = self.ctx.get("bgp_af", "ipv4")
        undo = parts[0] == "undo"
        body = parts[1:] if undo else parts
        if body[0] == "network":
            net = body[1]
            if ":" in net:
                cidr = f"{net}/{body[2]}" if len(body) > 2 else net
            elif len(body) > 2:
                cidr = f"{net}/{prefix_len(body[2])}"
            else:
                cidr = f"{net}/32" if net.count(".") == 3 else net
            if undo:
                if n.bgp:
                    n.bgp["networks"] = [c for c in n.bgp.get("networks", []) if c != cidr]
                famname = "ipv6" if ":" in cidr else "ipv4"
                n.backend.frr_set(f"router bgp {n.bgp['asn']}", f"address-family {famname} unicast",
                                  f"no network {cidr}", "exit-address-family", "exit")
            else:
                n.bgp_network(cidr)
        elif body[0] == "import-route":
            n.bgp_import(body[1], body[2] if len(body) > 2 else "", "ipv6" if af == "ipv6" else "ipv4", undo)
        elif body[0] == "peer" and body[-1] == "enable":
            famname = "ipv6" if af == "ipv6" else "ipv4"
            if not any(p["ip"] == body[1] for p in n.bgp.get("peers") or []):
                return f"Error: 对等体 {body[1]} 不存在，先配置 peer {body[1]} as-number"
            on = n.bgp.setdefault("af_peers", {}).setdefault(famname, [])
            if undo and body[1] in on:
                on.remove(body[1])
            elif not undo and body[1] not in on:
                on.append(body[1])
            n.backend.frr_set(f"router bgp {n.bgp['asn']}", f"address-family {famname} unicast",
                              ("no " if undo else "") + f"neighbor {body[1]} activate",
                              "exit-address-family", "exit")
        else:
            return f"Error: 地址族视图无法识别: {' '.join(parts)}"
        n.save()
        return ""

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

    def _pipe(self, line: str) -> str:
        """display ... | include/exclude/begin/count 正则（与 VRP 一致，正则区分大小写）"""
        head, _, flt = line.partition(" | ")
        w = flt.split(None, 1)
        if not w:
            return "Error: Incomplete command found at '^' position."
        kind = next((k for k in ("include", "exclude", "begin", "count", "section") if k.startswith(w[0])), None)
        if kind is None:
            return f"Error: Unrecognized command found at '^' position. (| {w[0]})"
        if kind != "count" and len(w) < 2:
            return "Error: Incomplete command found at '^' position."
        try:
            rx = re.compile(w[1].strip().strip('"')) if len(w) > 1 else None
        except re.error as exc:
            return f"Error: 正则表达式错误: {exc}"
        out = self._execute(head)
        from .node import is_error

        if is_error(out):
            return out
        lines = out.splitlines()
        if kind == "include":
            lines = [l for l in lines if rx.search(l)]
        elif kind == "exclude":
            lines = [l for l in lines if not rx.search(l)]
        elif kind == "begin":
            idx = next((i for i, l in enumerate(lines) if rx.search(l)), len(lines))
            lines = lines[idx:]
        elif kind == "section":
            lines = [l for b in _config_blocks(out) if rx.search(b[0]) for l in b]
        else:
            lines = [l for l in lines if rx is None or rx.search(l)]
            return f"Total lines: {len(lines)}"
        return "\n".join(lines)

    def _display(self, what: str) -> str:
        n = self.node
        b = n.backend
        from . import mgmtcli

        out = mgmtcli.handle_display(self, what)
        if out is not None:
            return out
        from . import license as _lic

        out = _lic.handle_display(self.node, what.split())
        if out is not None:
            return out
        from . import consistency

        out = consistency.handle_display(self, what)
        if out is not None:
            return out
        from . import oam

        out = oam.handle_display(self, what)
        if out is not None:
            return out
        from . import ipsec

        out = ipsec.handle_display(self, what)
        if out is not None:
            return out
        from . import firewall

        out = firewall.handle_display(self, what)
        if out is not None:
            return out
        from . import l2ext

        out = l2ext.handle_display(self, what)
        if out is not None:
            return out
        from . import hwdisplay, ops

        out = hwdisplay.handle(self, what)
        if out is not None:
            return out
        out = ops.handle_display(self, what)
        if out is not None:
            return out
        out = self._display_routing(what)
        if out is not None:
            return out
        if what == "version":
            return hwdisplay.version(n)
        if what == "current-configuration":
            return n.running_config()
        if what.startswith("current-configuration "):
            rest = what.split()[1:]
            blocks = _config_blocks(n.running_config())
            if rest[0] == "interface":
                want = ""
                if len(rest) > 1:
                    from .ports import parse_interface

                    try:
                        want = parse_interface(" ".join(rest[1:]))["huawei"]
                    except ValueError as exc:
                        return f"Error: {exc}"
                sel = [b for b in blocks if b[0].startswith("interface ") and (not want or b[0].split()[1] == want)]
                if want and not sel:
                    return f"Error: 接口 {want} 没有配置"
            elif rest[0] == "configuration" and len(rest) > 1:
                key = " ".join(rest[1:])
                sel = [b for b in blocks if b[0] == key or b[0].startswith(key + " ")]
                if not sel:
                    return f"Info: 没有 {key} 相关配置"
            else:
                return f"Error: Unrecognized command found at '^' position. ({' '.join(rest)})"
            return "\n".join(l for b in sel for l in b + ["#"])
        if what == "this":
            return self._display_this()
        if what == "saved-configuration":
            path = n.root / "startup-config.json"
            if not path.exists():
                return "Info: 没有启动配置。在用户视图执行 save"
            data = json.loads(path.read_text(encoding="utf-8"))
            return "\n".join(data.get("applied_cli") or []) + "\n"
        if what == "device":
            return n.device_text()
        if what == "clock":
            from . import hwdisplay

            return hwdisplay.clock(n)
        if what in ("ip routing-table", "ipv6 routing-table"):
            return hwdisplay.routing_table(n, [], what.startswith("ipv6"))
        if what in ("ip fib", "ipv6 fib"):
            return ops.handle_display(self, "fib" if what == "ip fib" else "ipv6 fib")
        if what in ("ip interface brief", "interface brief"):
            rows = ["Interface                         IP Address/Mask    Physical   Protocol"]
            for st in n.ifs.values():
                rows.append(
                    f"{st['huawei']:<33} {(st.get('ipv4') or 'unassigned'):<18} "
                    f"{'up' if st.get('admin_up') else 'down':<10} up"
                )
            return "\n".join(rows)
        if what == "interface":
            return hwdisplay.interface_detail(n, hwdisplay._if_order(n))
        if what.startswith("ospf"):
            return hwdisplay.ospf_brief(n)
        if what.startswith("bgp"):
            return hwdisplay.bgp_peer(n, "ipv4 unicast", "")
        if what.startswith("isis"):
            return hwdisplay.isis_peer(n, False)
        if what.startswith("bfd"):
            return hwdisplay.bfd_session(n, "verbose" in what)
        if what.startswith(("acl", "traffic-filter")):
            from . import acl as _acl

            got = _acl.display(n, what.split())
            if got is not None:
                return got
        if what.startswith("acl"):
            lines = []
            for acl, rules in n.engine.acls.items():
                lines.append(f"ACL {acl}")
                for r in rules:
                    lines.append(f" rule {r.rule_id} {r.action} {r.proto} src {r.src} dst {r.dst} dport {r.dport}")
            return "\n".join(lines) or "Info: 没有配置 ACL"
        if what.startswith("srv6"):
            n.reconcile_srv6_from_vpp()
            lines = [f"Locator {n.srv6.get('locator')} {n.srv6.get('prefix')}"]
            for op in n.srv6.get("opcodes") or []:
                lines.append(f" {op['sid']} {op['behavior']} vpn {op.get('vpn','')}")
            for pol in n.srv6.get("policies") or []:
                lines.append(
                    f" policy {pol['name']} endpoint {pol['endpoint']} color {pol['color']} "
                    f"bsid {pol['bsid']} next {pol['next']} steer {pol.get('steer','')}"
                )
            return "\n".join(lines)
        if what.startswith("vpn-instance") or what == "ip vpn-instance":
            return hwdisplay.vpn_instance(n, "verbose" in what)
        if what.startswith("vlan"):
            rows = []
            for v in n.vlans.values():
                rows.append(
                    f"VLAN {v['id']} {v.get('description','')} if {v.get('interface','')} bridge {v.get('bridge','')}"
                )
            return "\n".join(rows) or "No VLAN"
        if what.startswith("evpn") or what.startswith("l2vpn"):
            rows = ["L2 EVPN"]
            for item in n.l2evpn:
                rows.append(
                    f" vni {item['vni']} rd {item['rd']} rt {item['rt']} mac {item['mac']} {item['interface']}"
                )
            rows.append(f" Total EVPN instance(s): {len(n.l2evpn)}")
            return "\n".join(rows)
        if what.startswith("qos"):
            lines = [f"{k}: CIR {v['cir']} kbps PIR {v['pir']} kbps" for k, v in n.engine.qos.items()]
            return "\n".join(lines) or "Info: 没有配置 QoS（接口限速：qos car cir ... pir ...）"
        if what.startswith("apn"):
            lines = [f"capacity {__import__('ge_ne.profile', fromlist=['APN_CAPACITY']).APN_CAPACITY} used {len(n.engine.apn)}"]
            for inst in n.engine.apn.values():
                lines.append(f" {inst.name} id {inst.apn_id} dst {inst.dst} packets {inst.packets}")
            return "\n".join(lines)
        if what.startswith("ifit"):
            lines = []
            for inst in n.engine.ifit.values():
                lines.append(
                    f"{inst.name} period {inst.period}s vpn {inst.vpn} if {inst.interface} "
                    f"tx {inst.tx} rx {inst.rx} loss {n.engine.ifit_loss(inst.name)} e2e={inst.e2e} hop={inst.hop}"
                )
            return "\n".join(lines) or "No IFIT instance"
        if what in ("nat", "nat66", "nat all"):
            lines = [f"NAT66 {item}" for item in n.engine.nat66]
            return "\n".join(lines) or "Info: 没有配置 NAT66"
        if what == "nat64":
            return f"NAT64 prefix {n.engine.nat64_prefix or '-'} pool {n.engine.nat64_pool or '-'}"
        if what.startswith("ztna"):
            n.require("ztna")
            return json.dumps({"policies": n.engine.ztna, "decisions": n.engine.ztna_decisions[-5:]}, ensure_ascii=False, indent=2)
        if what.startswith("ips") or what.startswith("security engine"):
            return json.dumps(n.engine.capability(), ensure_ascii=False, indent=2)
        if what == "security modules" or what == "module":
            mods = sorted(n.profile.enabled)
            return "Enabled modules:\n" + "\n".join(f"  {m}" for m in mods)
        if what in ("logfile", "audit"):
            path = n.root / "audit.log"
            if not path.exists():
                return "Info: 审计日志为空"
            lines = path.read_text(encoding="utf-8").splitlines()[-40:]
            return "\n".join(lines)
        if what in ("alarm", "alarm active", "trapbuffer"):
            from . import hwdisplay

            return hwdisplay.alarm_active(n)
        if what == "alarm history":
            from . import hwdisplay

            return hwdisplay.alarm_history(n)
        if what in ("cpu", "memory"):
            return hwdisplay.memory_usage(n) if what == "memory" else hwdisplay.cpu_usage(n)
        return f"Error: 不支持的 display {what}"

    def _display_this(self) -> str:
        """当前视图的配置块（系统视图为全部）"""
        text = self.node.running_config()
        v = self.view
        if v in ("user", "system"):
            return text
        blocks = _config_blocks(text)
        head = {
            "interface": lambda b: b[0] == f"interface {self.ctx.get('if')}",
            "aaa": lambda b: b[0] == "aaa",
            "netconf": lambda b: b[0] == "netconf",
            "ui-vty": lambda b: b[0].startswith("user-interface vty"),
            "aaa-authen": lambda b: b[0] == "aaa",
            "aaa-author": lambda b: b[0] == "aaa",
            "aaa-acct": lambda b: b[0] == "aaa",
            "aaa-domain": lambda b: b[0] == "aaa",
            "radius-tmpl": lambda b: b[0] == f"radius-server template {self.ctx.get('radius_tmpl')}",
            "hwtacacs-tmpl": lambda b: b[0] == f"hwtacacs-server template {self.ctx.get('hwtacacs_tmpl')}",
            "pubkey": lambda b: b[0].endswith(f"peer-public-key {self.ctx.get('pk_name')} encoding-type openssh"),
            "bgp": lambda b: b[0].startswith("bgp "),
            "isis": lambda b: b[0].startswith("isis "),
            "ospf": lambda b: b[0].startswith("ospf "),
            "ospfv3": lambda b: b[0].startswith("ospfv3 "),
            "vpn": lambda b: b[0] == f"ip vpn-instance {self.ctx.get('vpn')}",
            "srv6": lambda b: b[0] == "segment-routing ipv6",
        }.get(v)
        if head is None:
            # 更深的视图：取第一个顶层祖先视图的块
            for anc in reversed(self.stack[:-1]):
                if anc in ("bgp", "isis", "ospf", "ospfv3", "vpn", "srv6"):
                    self.stack.append(anc)
                    try:
                        return self._display_this()
                    finally:
                        self.stack.pop()
            return text
        sel = [b for b in blocks if head(b)]
        return "\n".join(l for b in sel for l in b) + "\n#" if sel else "#"

    def _display_routing(self, what: str) -> str | None:
        """SRv6、VPN 实例、数据面相关的 display；协议表项由 hwdisplay 按华为格式输出。
        这里只按网元自己的数据回显，组件原始输出只在 diagnose 视图里看。"""
        n = self.node
        w = what.split()
        if n.cpbridge and what in ("segment-routing ipv6 local-sid", "srv6 local-sid"):
            return n.display_local_sids()
        if w[:2] == ["srv6-te", "policy"]:
            return n.display_te_policies(w[2] if len(w) > 2 else "")
        if w[:2] == ["srv6-te", "steering"]:
            return n.display_steering()
        if w[:2] == ["ip", "vpn-instance"]:
            rows = [f"{'VPN-Instance':<16}{'RD':<16}{'Table':<8}{'Mode':<8}{'Color':<7}Interfaces"]
            for name, v in n.vrfs.items():
                if len(w) > 2 and w[2] not in ("verbose", name):
                    continue
                ifs = ",".join(k for k, st in n.ifs.items() if st.get("vrf") == name)
                rds = "/".join(dict.fromkeys(e["rd"] for f, e in ((f, n.vpn_af_eff(name, f)) for f in ("ipv4", "ipv6"))
                                             if e["rd"])) or "-"
                rows.append(f"{name:<16}{rds:<16}{v.get('table') or '-':<8}"
                            f"{v.get('mode') or '-':<8}{v.get('color') or '-':<7}{ifs}")
            return "\n".join(rows)
        if w == ["ipv6", "interface", "brief"]:
            rows = ["Interface                         IPv6 Address                  Physical"]
            for st in n.ifs.values():
                rows.append(f"{st['huawei']:<33} {(st.get('ipv6') or 'unassigned'):<29} "
                            f"{'up' if st.get('admin_up') else 'down'}")
            return "\n".join(rows)
        if w in (["cpbridge"], ["dataplane"]):
            from . import facade

            v = facade.versions(n)
            return "\n".join([
                f"Forwarding mode  : {'cpbridge（控制面直连转发面）' if n.cpbridge else 'legacy（控制面经内核下发）'}",
                f"Forwarding module: FWD {v['fwd'] or '-'}",
                f"Interfaces       : {len(n.ifs)}",
                "Info: 转发模块的原始状态请在 diagnose 视图执行 display component forwarding-plane <命令>",
            ])
        return None

    def _component(self, w: list[str]) -> str:
        """diagnose 视图：内部组件的原始状态，只读（只允许 show 类命令）"""
        from . import ops

        if w == ["status"]:
            return ops.process_text(self.node, internal=True)
        if len(w) < 2 or w[0] not in ("control-plane", "forwarding-plane"):
            return "Error: Incomplete command found at '^' position."
        rest = w[1:]
        if rest[0] == "show":
            rest = rest[1:]
        cmd = " ".join(rest)
        if not cmd or re.search(r"[|;&`$<>\\]", cmd):
            return "Error: 只能执行组件的查看命令（不带 show 前缀也可以），不支持管道和特殊字符"
        b = self.node.backend
        out = b.vtysh("show " + cmd) if w[0] == "control-plane" else b.vpp("show " + cmd)
        return out if out.strip() else "Info: 组件没有回显（未运行或命令无输出）"

    def _diagnose(self, line: str) -> str:
        try:
            return self._diagnose_impl(line)
        except (IndexError, KeyError, ValueError) as exc:
            return f"Error: diagnose 参数错误或对象不存在（{exc}）"

    def _diagnose_impl(self, line: str) -> str:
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

    def _help(self) -> str:
        return self.help("?")


def _remember_if_extra(node, spec: dict, parts: list[str]) -> None:
    """接口下没有单独状态字段的协议命令，原样记下来供 display current-configuration 输出。
    同一前缀（去掉最后一个参数）的旧值被替换。"""
    st = node.ifs[spec["huawei"]]
    line = " ".join(parts)
    key = " ".join(parts[:-1]) if len(parts) > 2 else line
    extra = [x for x in st.get("extra") or [] if not (x == line or x.startswith(key + " ") or x == key)]
    extra.append(line)
    st["extra"] = extra


def _config_blocks(text: str) -> list[list[str]]:
    """把配置文本按顶层命令分块：一块 = 一行不缩进的命令 + 其后缩进的行"""
    blocks: list[list[str]] = []
    for line in text.splitlines():
        if not line.strip() or line.strip() == "#" or line == "return":
            continue
        if line[0] != " " or not blocks:
            blocks.append([line])
        else:
            blocks[-1].append(line)
    return blocks


class NeStoppedError(RuntimeError):
    """网元已停止：状态文件残留但底层进程不在。"""


def _sock_reachable(path: str | None, timeout: float = 0.5) -> bool:
    from .lifecycle import sock_reachable

    return sock_reachable(path, timeout)


def ne_alive(runtime: dict) -> bool:
    """VPP 控制 socket 或 FRR vty 任一可连 => 网元在跑。

    不能只用 runtime.json 里的 PID 判活：Docker 方案的 PID 是容器内编号
    （supervisor_pid=1 / vpp_pid=10），在宿主机上对应 systemd 等无关进程。
    """
    from .lifecycle import runtime_sockets_alive

    return runtime_sockets_alive(runtime)


def attach(name: str, *, offline: bool = False):
    """接到网元上开一个会话。

    - 在主程序里（SSH/NETCONF/Web/SNMP/IPsec）：共享主程序唯一的运行配置（hub）
    - 在主程序外（necli）：经管理通道把命令交给主程序执行
    - 主程序是不带管理通道的旧版本：退回直接读写配置（多人同时配置可能互相覆盖，necli 会提示）
    - offline=True：网元已停止时只读查看残留配置（necli --offline），不经管理通道、不能改配置
    """
    from . import hub
    from .lifecycle import root_of

    root = root_of(name)
    if offline:
        return attach_direct(name, root, readonly=True)
    h = hub.get(name)
    if h is not None:
        return h.shell()
    remote = hub.connect(root)
    if remote is not None:
        return remote
    return attach_direct(name, root)


def attach_direct(name: str, root: Path | None = None, readonly: bool = False) -> Shell:
    from .lifecycle import root_of

    root = root or root_of(name)
    try:
        runtime = json.loads((root / "runtime.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NeStoppedError(f"网元 {name} 没有有效状态文件（{exc}）") from exc
    # 命令进程通常在宿主机，IP 配置要进网元 netns；容器内 netns 为空。
    inside = os.environ.get("NE_INSIDE") == "1" or os.environ.get("NE_IN_CONTAINER") == "1"
    netns = None if inside else runtime.get("netns")
    profile = load_profile(runtime["profile"])
    backend = LiveBackend(netns, runtime["frr"], runtime["vpp_sock"], runtime.get("datapath", "legacy"))
    node = Node(profile, backend, str(root))
    node.load()
    sh = Shell(node)
    if readonly:
        sh.level = 1  # 只读：与 1 级用户相同，只能 display，任何配置/保存/重启都拒绝
        sh.offline = True
    return sh


class _TtyIO:
    """本地终端：raw 模式逐字符读。timeout>0 时超过这么久没有输入抛 TimeoutError（Console 空闲超时）"""

    def __init__(self, timeout: float = 0):
        self.fd = sys.stdin.fileno()
        self.timeout = timeout

    def getch(self) -> str:
        data = b""
        while True:
            if self.timeout and not data:
                import select

                r, _, _ = select.select([self.fd], [], [], self.timeout)
                if not r:
                    raise TimeoutError
            data += os.read(self.fd, 1)
            if not data:
                raise EOFError
            try:
                return data.decode("utf-8")
            except UnicodeDecodeError:
                if len(data) >= 4:
                    data = b""

    def write(self, text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()


def align_caret(prompt: str, raw: str, out: str) -> str:
    """交互终端里 ^ 要对准屏幕上的字符：命令解析给出的列号不含提示符和行首空格，这里补上（与华为一致）"""
    if not out:
        return out
    first, sep, rest = out.partition("\n")
    if first.strip() != "^":
        return out
    import unicodedata

    width = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in prompt)
    lead = len(raw) - len(raw.lstrip())
    return " " * (width + lead) + first + sep + rest


class VrpLineEditor:
    """VRP 体验的行编辑：输入 ? 立即显示帮助（不用回车），Tab 补全，上下键翻历史。
    io 提供 getch()/write()；缺省为本地终端，SSH 会话传入通道适配器。"""

    def __init__(self, shell: "Shell", io=None, idle: float = 0):
        self.shell = shell
        self.history: list[str] = []
        self.io = io
        self.idle = idle

    def _redraw(self, prompt: str, buf: str) -> None:
        self.io.write("\r\x1b[K" + prompt + buf)

    def read(self, prompt: str) -> str:
        if self.io is None:
            import termios
            import tty

            self.io = _TtyIO(self.idle)
            fd = self.io.fd
            old = termios.tcgetattr(fd)
            try:
                tty.setraw(fd, termios.TCSADRAIN)  # 不丢弃提前敲进来的字符（缺省 TCSAFLUSH 会清掉）
                return self._read(prompt)
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
                self.io = None
        return self._read(prompt)

    def _read(self, prompt: str) -> str:
        io = self.io
        buf = ""
        hist_pos = len(self.history)
        io.write(prompt)
        while True:
            ch = io.getch()
            if ch in ("\r", "\n"):
                io.write("\r\n")
                if buf.strip():
                    self.history.append(buf)
                    self.history = self.history[-100:]
                return buf
            if ch == "\x03":  # Ctrl-C 清空当前行
                io.write("^C\r\n")
                buf = ""
                self._redraw(prompt, buf)
                continue
            if ch == "\x04":  # Ctrl-D
                if not buf:
                    raise EOFError
                continue
            if ch == "\x1a":  # Ctrl-Z 回用户视图
                io.write("\r\n")
                return "return"
            if ch in ("\x7f", "\x08"):
                buf = buf[:-1]
                self._redraw(prompt, buf)
                continue
            if ch == "\x15":  # Ctrl-U
                buf = ""
                self._redraw(prompt, buf)
                continue
            if ch == "\x1b":
                seq = io.getch() + io.getch()
                if seq == "[A" and self.history:
                    hist_pos = max(0, hist_pos - 1)
                    buf = self.history[hist_pos]
                elif seq == "[B" and self.history:
                    hist_pos = min(len(self.history), hist_pos + 1)
                    buf = self.history[hist_pos] if hist_pos < len(self.history) else ""
                self._redraw(prompt, buf)
                continue
            if ch == "?":
                io.write("?\r\n")
                text = self.shell.help(buf + "?")
                io.write(text.replace("\n", "\r\n") + "\r\n\r\n")
                self._redraw(prompt, buf)
                continue
            if ch == "\t":
                cands = self.shell.complete(buf)
                if len(cands) == 1:
                    buf = cands[0]
                elif cands:
                    common = os.path.commonprefix(cands)
                    if len(common) > len(buf):
                        buf = common
                    else:
                        words = [c.split()[-1] for c in cands]
                        io.write("\r\n" + "  ".join(words) + "\r\n")
                self._redraw(prompt, buf)
                continue
            if ch.isprintable():
                buf += ch
                io.write(ch)


def _gate(name: str, wait: float, tty: bool) -> int:
    """与真实路由器一致：网元没起来不能登录；正在启动/恢复配置时等它就绪。返回 0 表示可以登录。"""
    from . import lifecycle

    root = lifecycle.root_of(name)
    st = lifecycle.state(root)
    if st["phase"] == "ready":
        return 0
    if st["phase"] in ("stopped", "absent", "stopping") or wait <= 0:
        print(lifecycle.not_ready_message(name, st), file=sys.stderr)
        return 1 if st["phase"] in ("stopped", "absent", "stopping") else 3

    def show(cur: dict) -> None:
        detail = f"（{cur['detail']}）" if cur.get("detail") else ""
        msg = f"Info: 网元 {name} {cur['text']}{detail}，就绪后自动进入命令行……"
        if tty:
            sys.stderr.write("\r\x1b[K" + msg)
            sys.stderr.flush()
        else:
            print(msg, file=sys.stderr, flush=True)

    try:
        st = lifecycle.wait_ready(root, wait, show)
    except KeyboardInterrupt:
        print("\nInfo: 已取消等待。", file=sys.stderr)
        return 3
    if tty:
        sys.stderr.write("\n")
    if st["phase"] == "ready":
        if tty:
            print("Info: 配置恢复完成，系统就绪。")
        return 0
    print(lifecycle.not_ready_message(name, st), file=sys.stderr)
    return 1 if st["phase"] in ("stopped", "absent", "stopping") else 3


def _console_login(shell: Shell) -> bool:
    """Console 交互登录：按 user-interface console 0 的 authentication-mode 认证。返回 False 表示认证失败、退出。"""
    import getpass

    from . import aaa
    from .oam import local_now, syslog

    node = shell.node
    m = aaa.ensure_mgmt(node)
    con = m["console"]
    hdr = (m.get("header") or {}).get("login")
    if hdr:
        print(hdr)
    mode = con.get("auth", "none")
    shell.level = int(con.get("level", 15))
    res = None
    if mode == "aaa":
        for _ in range(3):
            try:
                user = input("Username:").strip()
                pw = getpass.getpass("Password:")
            except (EOFError, KeyboardInterrupt):
                print()
                return False
            res = aaa.authenticate(node.root, user, pw, "terminal", peer="console", via="console")
            syslog(node.root, "notification" if res.ok else "warning", "SHELL",
                   f"Console user login {'succeeded' if res.ok else 'failed'}. (UserName={user}"
                   f"{'' if res.ok else ', Reason=' + res.reason})")
            if res.ok:
                shell.user, shell.level = user, res.level
                shell.auth = {"user": user, "domain": res.domain or "default_admin", "peer": "console",
                              "level": res.level, "method": res.method}
                break
            kind = "Local authentication" if res.method == "local" else "Authentication"
            print(f"Error: {kind} is rejected.（{res.reason}）")
        else:
            return False
    elif mode == "password":
        for _ in range(3):
            try:
                pw = getpass.getpass("Password:")
            except (EOFError, KeyboardInterrupt):
                print()
                return False
            if aaa.verify_password(pw, con.get("hash", "")):
                break
            print("Error: The password is invalid.")
        else:
            syslog(node.root, "warning", "SHELL", "Console user login failed. (Reason=wrong password)")
            return False
    shell.source = f"console:{shell.user}"
    now = local_now(getattr(node, "oam", None))
    print(f"Info: The current login time is {now.strftime('%Y-%m-%d %H:%M:%S')}.")
    if res is not None:
        for ln in aaa.login_banner(res):
            print(ln)
        if res.must_change and not _change_initial_password(shell, input, getpass.getpass, print):
            return False
    shdr = (m.get("header") or {}).get("shell")
    if shdr:
        print(shdr)
    return True


def _change_initial_password(shell: Shell, ask, ask_secret, say) -> bool:
    """首次开局的管理员口令还没改：提示修改（与华为一致，可以暂不修改）。各登录方式共用，ask/ask_secret/say 由调用方提供。"""
    from . import aaa
    from .mgmtcli import change_own_password

    try:
        ans = ask("Warning: The password is the initial password. Change it now? [Y/N]:").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    if ans not in ("y", "yes"):
        say("Warning: 仍在使用初始口令，存在安全风险，请尽快修改。")
        return True
    for _ in range(3):
        try:
            old = ask_secret("Please enter old password:")
            new = ask_secret("Please enter new password:")
            again = ask_secret("Please confirm new password:")
        except (EOFError, KeyboardInterrupt):
            return False
        if hasattr(shell, "refresh"):
            shell.refresh()
        u = (shell.node.aaa.get("users") or {}).get(shell.user) or {}
        if not aaa.verify_password(old, u.get("hash", "")):
            say("Error: The old password is incorrect.")
            continue
        if new != again:
            say("Error: The two new passwords are different.")
            continue
        if new == old:
            say("Error: The new password cannot be the same as the old one.")
            continue
        if hasattr(shell, "change_password"):  # necli：交给主程序改
            err = shell.change_password(shell.user, new)
        else:
            err = change_own_password(shell, shell.user, new)
        if err:
            say(err)
            continue
        say("Info: Your password has been changed. Save the change to survive a reboot.")
        return True
    say("Warning: 口令没有修改成功，仍在使用初始口令。")
    return True


def _register_console(shell: Shell) -> Path | None:
    from .mgmtcli import console_dir

    d = console_dir(shell.node.root)
    try:
        d.mkdir(exist_ok=True)
        f = d / f"{os.getpid()}.json"
        rec = {"pid": os.getpid(), "user": shell.user, "since": time.strftime("%F %T"), "active": time.time(),
               "auth": (shell.node.mgmt or {}).get("console", {}).get("auth", "none")}
        f.write_text(json.dumps(rec), encoding="utf-8")
        shell.session = ("con", os.getpid())
        return f
    except OSError:
        return None


def _touch_console(path: Path | None) -> None:
    if path is None:
        return
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
        rec["active"] = time.time()
        path.write_text(json.dumps(rec), encoding="utf-8")
    except (OSError, ValueError):
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="数联 CPE 华为风格 CLI")
    parser.add_argument("--name", default=os.environ.get("NE_NAME", "cpe-routing"))
    parser.add_argument("-c", dest="cmds", action="append", default=[])
    parser.add_argument("-f", dest="file")
    parser.add_argument("--wait", type=float, default=float(os.environ.get("NE_CLI_WAIT", "600")),
                        help="网元正在启动时最多等多少秒再登录（缺省 600；0 表示不等，直接报未就绪）")
    parser.add_argument("--no-wait", action="store_true", help="同 --wait 0")
    parser.add_argument("--offline", action="store_true",
                        help="网元已停止时仅查看残留配置（只读；不下发、不探测底层）")
    args = parser.parse_args(argv)
    tty = sys.stdin.isatty() and not args.cmds and not args.file
    rc = 0 if args.offline else _gate(args.name, 0 if args.no_wait else args.wait, sys.stderr.isatty())
    if rc:
        if rc == 1:
            print(f"Info: 网元停止时可只读查看残留配置：necli --name {args.name} --offline", file=sys.stderr)
        return rc
    try:
        shell = attach(args.name, offline=args.offline)
    except Exception as exc:  # noqa: BLE001
        if isinstance(exc, NeStoppedError):
            print(f"Error: 连接网元 {args.name} 失败：{exc}")
        else:
            print(f"Error: 连接网元 {args.name} 失败：{exc}。确认网元已启动（systemctl status whitebox-ne@{args.name}）")
        return 1
    if args.offline:
        print("Info: 离线只读模式：只能 display 查看残留配置，不能修改。", file=sys.stderr)
    elif not getattr(shell, "remote", False):
        print("Warning: 网元主程序没有提供管理通道（版本较旧，重启网元后生效），本次直接读写配置；"
              "此时多人同时配置可能互相覆盖。", file=sys.stderr)
    try:
        return _main_session(shell, args, tty)
    except SessionFreed:
        print("\nInfo: 本会话已被结束（管理员执行了 free user-interface，或网元正在停止）。")
        return 0
    except ConnectionError as exc:
        print(f"\nInfo: 与网元的连接已断开：{exc}")
        return 0
    finally:
        if hasattr(shell, "close"):
            shell.close()


class SessionFreed(BaseException):
    """本 Console 会话被 free user-interface 强制下线（主程序发 SIGTERM）"""


def _on_freed(signum, frame) -> None:
    raise SessionFreed


def _console_stelnet(shell, text: str, reg) -> str:
    """Console 上 STelnet 到下一台网元：终端切到 raw 模式直接转发，窗口变化（SIGWINCH）转给对端"""
    import signal
    import termios
    import tty as _tty

    from . import sshclient

    req = sshclient.request_of(text)
    if req is None:
        return "Error: 内部错误（STelnet 请求格式不对）"
    fd = sys.stdin.fileno()
    sys.stdout.flush()
    try:
        old = termios.tcgetattr(fd)
    except termios.error:
        old = None
    hold: dict = {}
    term = sshclient.tty_term()

    def winch(*_a):
        cb = hold.get("cb")
        if cb is not None:
            cb(*term.size())

    prev = signal.signal(signal.SIGWINCH, winch)
    try:
        if old is not None:
            _tty.setraw(fd, termios.TCSANOW)  # 不用缺省的 TCSAFLUSH：那会丢掉用户已经敲进来的字符
        return sshclient.run(req, term, sshclient.store_for(shell), on_activity=lambda: _touch_console(reg),
                             on_resize_hook=lambda cb: hold.__setitem__("cb", cb))
    except sshclient.Aborted:
        raise EOFError from None
    finally:
        signal.signal(signal.SIGWINCH, prev)
        if old is not None:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _main_session(shell, args, tty: bool) -> int:
    lines: list[str] = []
    if args.file:
        lines.extend(Path(args.file).read_text(encoding="utf-8").splitlines())
    lines.extend(args.cmds)
    if lines:
        text = shell.run_lines(lines)
        if text:
            print(text)
        return 0
    if tty:
        if not _console_login(shell):
            print("Info: 登录失败，已退出。")
            return 1
        shell.interactive = True
        reg = _register_console(shell)
        from . import remoteauth

        acct = remoteauth.acct_start(shell.root if hasattr(shell, "root") else shell.node.root,
                                     getattr(shell, "auth", None))
        import signal

        signal.signal(signal.SIGTERM, _on_freed)  # free user-interface console：停在等输入时也能立即退出
        from . import aaa as _aaa

        idle = int(_aaa.ensure_mgmt(shell.node)["console"].get("idle_timeout", 600))
        print("WhiteBox CPE. Enter system-view to configure. quit to leave. ? 查看帮助，Tab 补全。")
        editor = VrpLineEditor(shell, idle=idle)
        try:
            while True:
                try:
                    line = editor.read(shell.prompt())
                except EOFError:
                    print()
                    return 0
                except TimeoutError:
                    print("\nInfo: 空闲超时，已退出登录（user-interface console 0 / idle-timeout 可调整）。")
                    return 0
                except KeyboardInterrupt:
                    print()
                    continue
                _touch_console(reg)
                prompt = shell.prompt()
                text = shell.execute(line.strip())
                if text == "__EXIT__":
                    return 0
                if text.startswith("__STELNET__"):
                    try:
                        text = _console_stelnet(shell, text, reg)
                    except EOFError:
                        print()
                        return 0
                if text:
                    print(align_caret(prompt, line, text))
        finally:
            remoteauth.acct_stop(shell.root if hasattr(shell, "root") else shell.node.root, acct, wait=5)
            if reg is not None:
                try:
                    reg.unlink()
                except OSError:
                    pass
    else:
        text = shell.run_lines(sys.stdin.read().splitlines())
        if text:
            print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
