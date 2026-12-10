/*
 * cpbridge 线协议：VPP（数据面）与 FRR（控制面）之间的 unix socket 通道。
 *
 * 一条 AF_UNIX / SOCK_SEQPACKET 连接，一个消息一个报文，边界由内核保证。
 * VPP 插件是服务端，zebra 模块和各协议进程（经 shim）是客户端。
 *
 *   VPP -> FRR : 接口发现与状态（CPB_IF_*），punt 上来的协议报文（CPB_PKT_RX）
 *   FRR -> VPP : 订阅哪些协议报文（CPB_REGISTER），要发出去的协议报文（CPB_PKT_TX）
 *
 * 路由、接口地址、接口管理状态等表项不走这个通道，zebra 直接调用 VPP 二进制 API。
 *
 * 所有多字节字段为主机字节序（两端同机）。报文 payload 保持网络字节序。
 */
#ifndef CPBRIDGE_PROTO_H
#define CPBRIDGE_PROTO_H

#include <stdint.h>

#define CPB_VERSION 1

/* FRR 侧 ifindex = VPP sw_if_index + CPB_IFINDEX_BASE。两端都用这个换算，
 * 不需要额外的映射表，也不会和控制面 netns 里内核的 lo(1) 冲突。 */
#define CPB_IFINDEX_BASE 1000u
#define CPB_SW_TO_IFINDEX(sw) ((sw) + CPB_IFINDEX_BASE)
#define CPB_IFINDEX_TO_SW(ifx) ((ifx) - CPB_IFINDEX_BASE)
#define CPB_IFINDEX_IS_VPP(ifx) ((ifx) >= CPB_IFINDEX_BASE && (ifx) != 0xffffffffu)

#define CPB_ANY_SW_IF_INDEX 0xffffffffu
#define CPB_MAX_MSG 16384
#define CPB_IFNAMSIZ 16 /* 与 FRR INTERFACE_NAMSIZ / 内核 IFNAMSIZ 一致，含结尾 0 */

enum cpb_msg_type {
	CPB_HELLO = 1,	      /* C->S cpb_hello；S->C 回 cpb_hello 后推送全量接口 */
	CPB_IF_UPDATE = 2,    /* S->C cpb_if：新增或属性变化 */
	CPB_IF_DELETE = 3,    /* S->C cpb_if：只有 sw_if_index 有效 */
	CPB_IF_DUMP_DONE = 4, /* S->C 无负载：全量推送结束 */
	CPB_REGISTER = 10,    /* C->S cpb_register */
	CPB_UNREGISTER = 11,  /* C->S cpb_register */
	CPB_PKT_RX = 20,      /* S->C cpb_pkt + 报文 */
	CPB_PKT_TX = 21,      /* C->S cpb_pkt + 报文 */
};

struct cpb_hdr {
	uint16_t type;
	uint16_t flags;
	uint32_t len; /* 含本头部的总长度 */
};

enum cpb_role {
	CPB_ROLE_ZEBRA = 1, /* 只收接口事件 */
	CPB_ROLE_PROTO = 2, /* 协议进程：收接口事件 + 订阅报文 */
};

struct cpb_hello {
	uint32_t version;
	uint32_t role;
	char name[32];
};

#define CPB_IF_F_ADMIN_UP (1u << 0)
#define CPB_IF_F_LINK_UP (1u << 1)
#define CPB_IF_F_LOOPBACK (1u << 2)
#define CPB_IF_F_SUBIF (1u << 3)
#define CPB_IF_F_P2P (1u << 4)

struct cpb_if {
	uint32_t sw_if_index;
	uint32_t sup_sw_if_index; /* 子接口的父接口，物理口等于自身 */
	uint32_t flags;		  /* CPB_IF_F_* */
	uint32_t mtu;		  /* L3 MTU */
	uint32_t speed_kbps;
	uint32_t table_id; /* IPv4 FIB 表号，0 为全局表 */
	uint16_t vlan;	   /* dot1q 外层 VLAN，0 为无 */
	uint8_t mac[6];
	char name[CPB_IFNAMSIZ];	/* 控制面看到的接口名（VPP tag 或去掉 host- 前缀） */
	char vpp_name[64];		/* VPP 内部名，仅用于显示和排障 */
};

/* 订阅种类 */
enum cpb_kind {
	CPB_K_IP_PROTO = 1, /* 按 IP 协议号：OSPF(89)、VRRP(112) 等 */
	CPB_K_UDP_PORT = 2, /* 按 UDP 目的端口：BFD(3784/4784/3785)、RIP(520)、RIPng(521) */
	CPB_K_OSI = 3,	    /* IS-IS：802.3 LLC DSAP/SSAP 0xFE */
};

#define CPB_AF_IP4 4
#define CPB_AF_IP6 6

struct cpb_register {
	uint8_t kind; /* cpb_kind */
	uint8_t af;   /* CPB_AF_IP4 / CPB_AF_IP6，OSI 为 0 */
	uint8_t proto; /* CPB_K_IP_PROTO 用 */
	uint8_t pad;
	uint16_t port; /* CPB_K_UDP_PORT 用 */
	uint16_t pad2;
	uint32_t sw_if_index; /* CPB_ANY_SW_IF_INDEX 表示所有接口 */
};

/*
 * 报文头。RX/TX 共用。
 *   IP 类：payload 是完整 IP 报文（含 IP 头，UDP 类含 UDP 头）。
 *   OSI 类：payload 是 LLC(3 字节) + IS-IS PDU，以太头由 VPP 构造/剥离。
 *
 * TX:
 *   sw_if_index = CPB_ANY_SW_IF_INDEX：按 table_id 查 FIB 转发（单播）。
 *   sw_if_index 指定：组播/广播/OSI 直接从该接口发出（VPP 生成二层头，子接口带 VLAN），
 *                     单播在该接口所在 FIB 中查路由，并标记为本机始发（不减 TTL）。
 */
struct cpb_pkt {
	uint32_t sw_if_index;
	uint32_t table_id;
	uint8_t kind; /* cpb_kind */
	uint8_t af;
	uint8_t src_mac[6]; /* RX：报文源 MAC */
	uint8_t dst_mac[6]; /* RX：报文目的 MAC；TX/OSI：目的 MAC */
	uint16_t pad;
};

#endif /* CPBRIDGE_PROTO_H */
