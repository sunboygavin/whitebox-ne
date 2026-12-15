#!/usr/bin/env python3
"""最小 IPv6 主机（纯用户态，原始以太帧收发）：内核没有 IPv6 时也能当组网里的 IPv6 主机。

只用标准库：AF_PACKET 收发以太帧，自己组 IPv6/ICMPv6（邻居请求/通告、回显请求/应答、UDP 端口不可达），自己算校验和。

  # 当一台“在线主机”：应答发给 ADDR 的邻居请求和 ping
  ip netns exec h2 python3 tests/v6host.py serve --dev h2i --ip 2001:db8:2::10 [--seconds 600]
  # 从这台主机经网关 ping 目的（同时应答网关对本机的邻居请求）
  ip netns exec h1 python3 tests/v6host.py ping --dev h1i --ip 2001:db8:1::10 --gw 2001:db8:1::1 \
        --dst 2001:db8:2::10 [--count 3] [--hlim 64] [--size 56] [--expect reply|time-exceeded|unreachable]
  # 只做邻居解析：打印网关 MAC
  ip netns exec h1 python3 tests/v6host.py resolve --dev h1i --ip 2001:db8:1::10 --gw 2001:db8:1::1

ping 每个探测打一行：reply from X hlim=N bytes=M time=T ms / time-exceeded from X / unreachable(code) from X / timeout。
按 --expect 判定，全部探测都符合时退出码 0。
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import select
import socket
import struct
import sys
import time

ETH_P_ALL = 0x0003
ETH_P_IPV6 = 0x86DD


def mac_of(dev: str) -> bytes:
    with open(f"/sys/class/net/{dev}/address") as f:
        return bytes.fromhex(f.read().strip().replace(":", ""))


def mac_str(b: bytes) -> str:
    return ":".join(f"{x:02x}" for x in b)


def csum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\0"
    s = sum(struct.unpack(f"!{len(data) // 2}H", data))
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return (~s) & 0xFFFF


def icmp6(src: bytes, dst: bytes, body: bytes) -> bytes:
    """body 是 type/code/0 校验和/其余；返回填好校验和的 ICMPv6"""
    pseudo = src + dst + struct.pack("!I3xB", len(body), 58)
    c = csum(pseudo + body)
    return body[:2] + struct.pack("!H", c) + body[4:]


def ip6(src: bytes, dst: bytes, payload: bytes, nh: int = 58, hlim: int = 64) -> bytes:
    return struct.pack("!IHBB", 6 << 28, len(payload), nh, hlim) + src + dst + payload


def eth(dst: bytes, src: bytes, payload: bytes) -> bytes:
    return dst + src + struct.pack("!H", ETH_P_IPV6) + payload


def solicited(addr: bytes) -> bytes:
    return ipaddress.IPv6Address("ff02::1:ff00:0").packed[:13] + addr[13:]


def mcast_mac(addr: bytes) -> bytes:
    return b"\x33\x33" + addr[12:]


def link_local(mac: bytes) -> bytes:
    eui = bytes([mac[0] ^ 2]) + mac[1:3] + b"\xff\xfe" + mac[3:]
    return b"\xfe\x80" + b"\0" * 6 + eui


class Host:
    def __init__(self, dev: str, ip: str):
        self.dev = dev
        self.mac = mac_of(dev)
        self.ip = ipaddress.IPv6Address(ip).packed
        self.ll = link_local(self.mac)
        self.s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ALL))
        self.s.bind((dev, 0))
        self.neigh: dict[bytes, bytes] = {}

    def send(self, frame: bytes) -> None:
        self.s.send(frame)

    def ns(self, target: bytes) -> None:
        body = struct.pack("!BBHI", 135, 0, 0, 0) + target + struct.pack("!BB", 1, 1) + self.mac
        d = solicited(target)
        self.send(eth(mcast_mac(d), self.mac, ip6(self.ip, d, icmp6(self.ip, d, body), hlim=255)))

    def na(self, to_mac: bytes, to_ip: bytes, target: bytes) -> None:
        flags = 0x60000000  # Solicited + Override
        body = struct.pack("!BBHI", 136, 0, 0, flags) + target + struct.pack("!BB", 2, 1) + self.mac
        self.send(eth(to_mac, self.mac, ip6(target, to_ip, icmp6(target, to_ip, body), hlim=255)))

    def echo(self, dmac: bytes, dst: bytes, ident: int, seq: int, size: int, hlim: int) -> None:
        body = struct.pack("!BBHHH", 128, 0, 0, ident, seq) + bytes(i & 0xFF for i in range(size))
        self.send(eth(dmac, self.mac, ip6(self.ip, dst, icmp6(self.ip, dst, body), hlim=hlim)))

    def handle(self, frame: bytes):
        """处理一帧：自动应答邻居请求与回显请求；返回解析出的 (类型, 源地址, hlim, icmp 体) 或 None"""
        if len(frame) < 14 + 40 + 4 or struct.unpack("!H", frame[12:14])[0] != ETH_P_IPV6:
            return None
        smac = frame[6:12]
        ip = frame[14:]
        nh, hlim = ip[6], ip[7]
        src, dst = ip[8:24], ip[24:40]
        if nh == 17 and dst == self.ip:
            # 像真实主机一样：UDP 没有监听端口时回端口不可达（tracert 靠它判断到达目的）
            orig = ip[:40 + struct.unpack("!H", ip[4:6])[0]][:1232]
            unr = struct.pack("!BBHI", 1, 4, 0, 0) + orig
            self.send(eth(smac, self.mac, ip6(self.ip, src, icmp6(self.ip, src, unr))))
            return None
        if nh != 58:
            return None
        body = ip[40:40 + struct.unpack("!H", ip[4:6])[0]]
        typ = body[0]
        if typ == 135 and len(body) >= 24:  # 邻居请求
            target = body[8:24]
            if target in (self.ip, self.ll):
                if src != b"\0" * 16:
                    self.neigh[src] = smac
                self.na(smac, src if src != b"\0" * 16 else ipaddress.IPv6Address("ff02::1").packed, target)
            return None
        if typ == 136 and len(body) >= 24:  # 邻居通告
            self.neigh[body[8:24]] = smac
            return ("na", body[8:24], hlim, body)
        if typ == 128 and dst == self.ip:  # 回显请求
            reply = struct.pack("!BBH", 129, 0, 0) + body[4:]
            self.send(eth(smac, self.mac, ip6(self.ip, src, icmp6(self.ip, src, reply))))
            return ("echo-request", src, hlim, body)
        if dst not in (self.ip, self.ll):
            return None
        if typ == 129:
            return ("reply", src, hlim, body)
        if typ == 3:
            return ("time-exceeded", src, hlim, body)
        if typ == 1:
            return (f"unreachable({body[1]})", src, hlim, body)
        if typ == 2:
            return ("packet-too-big", src, hlim, body)
        return None

    def pump(self, seconds: float, want=None):
        end = time.time() + seconds
        while True:
            left = end - time.time()
            if left <= 0:
                return None
            r, _, _ = select.select([self.s], [], [], left)
            if not r:
                continue
            frame, addr = self.s.recvfrom(65535)
            if addr[2] == socket.PACKET_OUTGOING:
                continue
            got = self.handle(frame)
            if got and want and want(got):
                return got

    def resolve(self, gw: bytes, tries: int = 3) -> bytes | None:
        for _ in range(tries):
            if gw in self.neigh:
                return self.neigh[gw]
            self.ns(gw)
            self.pump(1.0, lambda g: g[0] == "na" and g[1] == gw)
        return self.neigh.get(gw)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["serve", "ping", "resolve"])
    ap.add_argument("--dev", required=True)
    ap.add_argument("--ip", required=True)
    ap.add_argument("--gw")
    ap.add_argument("--dst")
    ap.add_argument("--count", type=int, default=3)
    ap.add_argument("--hlim", type=int, default=64)
    ap.add_argument("--size", type=int, default=56)
    ap.add_argument("--timeout", type=float, default=2.0)
    ap.add_argument("--seconds", type=float, default=600)
    ap.add_argument("--expect", default="reply")
    a = ap.parse_args()
    h = Host(a.dev, a.ip)
    if a.mode == "serve":
        h.ns(h.ip)  # 上线时发一次（类似 DAD），让交换网学到 MAC

        def show(g):  # 打印收到的回显请求的源地址（验证 NAT66 等翻译）
            if g[0] == "echo-request":
                print(f"echo-request from {ipaddress.IPv6Address(g[1])} hlim={g[2]}", flush=True)
            return False

        h.pump(a.seconds, show)
        return 0
    gw = ipaddress.IPv6Address(a.gw).packed
    gmac = h.resolve(gw)
    if a.mode == "resolve":
        print(f"{a.gw} is-at {mac_str(gmac)}" if gmac else f"{a.gw} unresolved")
        return 0 if gmac else 1
    if not gmac:
        print(f"gateway {a.gw} unresolved")
        return 1
    dst = ipaddress.IPv6Address(a.dst).packed
    ident = os.getpid() & 0xFFFF
    good = 0
    for seq in range(1, a.count + 1):
        t0 = time.time()
        h.echo(gmac, dst, ident, seq, a.size, a.hlim)

        def mine(g):
            if g[0] == "reply":
                return g[1] == dst and struct.unpack("!HH", g[3][4:8]) == (ident, seq)
            if g[0] in ("na", "echo-request"):
                return False
            inner = g[3][8:]  # 差错报文里带着原报文
            return len(inner) >= 48 and inner[24:40] == dst and struct.unpack("!HH", inner[44:48]) == (ident, seq)

        g = h.pump(a.timeout, mine)
        if not g:
            print(f"seq={seq} timeout")
            continue
        src = ipaddress.IPv6Address(g[1])
        ms = (time.time() - t0) * 1000
        if g[0] == "reply":
            print(f"seq={seq} reply from {src} hlim={g[2]} bytes={len(g[3]) - 8} time={ms:.1f} ms")
        else:
            print(f"seq={seq} {g[0]} from {src}")
        if g[0].startswith(a.expect):
            good += 1
    return 0 if good == a.count else 1


if __name__ == "__main__":
    sys.exit(main())
