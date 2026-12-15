/*
 * cpbridge probe：华为 ping / tracert 的数据面实现。
 *
 * VPP 自带的 ping 不支持 TTL、TOS、DF、指定源地址，也没有 traceroute；
 * 查 VPN 路由（SRv6 steering 这类非邻接 DPO）时还会报 "no egress interface"。
 * 这里在指定 FIB 表里直接构造探测报文送进 ip4/ip6-lookup，回包分三类收：
 *   - ICMP echo reply（本模块发出的 id 才收，其余转交 ping 插件原来的节点）
 *   - ICMP 超时（tracert 中间跳）
 *   - ICMP 不可达（tracert 到达目的：UDP 端口不可达）
 *
 * CLI（供管理面 python 调用，输出一行一个探测结果）：
 *   cpb probe <ip> [table-id N] [source <intf>] [src <ip>] [ttl N] [tos N] [df]
 *             [size N] [count N] [interval MS] [timeout MS] [udp [port N]]
 *   probe seq=1 ttl=255 result=reply from=10.0.12.2 code=0 rtt=0.512 bytes=56 rttl=64
 *   probe seq=2 ttl=255 result=timeout
 *   summary sent=2 received=1
 *
 * 同一时刻只跑一个探测会话（CLI 串行），并发时第二个返回 busy。
 */

#include <vlib/vlib.h>
#include <vnet/vnet.h>
#include <vnet/ip/ip.h>
#include <vnet/ip/ip4.h>
#include <vnet/ip/ip6.h>
#include <vnet/ip/icmp4.h>
#include <vnet/ip/icmp6.h>
#include <vnet/ip/icmp46_packet.h>
#include <vnet/udp/udp_packet.h>
#include <vnet/fib/fib_table.h>
#include <vnet/fib/fib_entry.h>
#include <vnet/fib/fib_sas.h>
#include <vnet/fib/ip4_fib.h>
#include <vnet/fib/ip6_fib.h>

#define CPB_PROBE_EV_REPLY 0x50

enum
{
  PR_NONE = 0,
  PR_REPLY,
  PR_TTL,
  PR_UNREACH,
};

typedef struct
{
  /* 当前会话 */
  u8 active;
  u8 is_ip6;
  u8 udp;
  u16 ident;
  u16 seq;
  u32 cli_process;
  f64 sent_at;
  /* 结果（节点写，CLI 读） */
  u8 result;
  u8 code;
  u8 rttl;
  u16 rx_bytes;
  ip46_address_t from;
  f64 rx_at;
  /* 截获登记 */
  u8 hooked4;
  u8 hooked6;
  /* 截获前各 ICMP 类型原来的处理节点在本节点上的 next 下标：不是本次探测的报文原样交回，
   * 不改变主机协议栈的行为（PMTUD 的 Fragmentation Needed、会话层的端口不可达等）。 */
  u32 orig4_next[256];
  u32 orig6_next[256];
  u64 foreign;
  u64 malformed;
  u16 ident_ctr;
} cpb_probe_main_t;

static cpb_probe_main_t cpb_probe_main;

/* VPP 26.10 的 ICMP 分发表（icmp4.c / icmp6.c 里的私有结构，全局符号由 libvnet 导出）。
 * 只读 next 下标，用来记住截获前的处理节点；布局在 probe_hook 里自检，不符时不读。 */
typedef struct
{
  uword *type_and_code_by_name;
  uword *type_by_name;
  u8 ip4_input_next_index_by_type[256];
} cpb_icmp4_main_t;

typedef struct
{
  uword *type_and_code_by_name;
  uword *type_by_name;
  u8 input_next_index_by_type[256];
} cpb_icmp6_main_t;

extern cpb_icmp4_main_t icmp4_main;
extern cpb_icmp6_main_t icmp6_main;
extern vlib_node_registration_t ip4_icmp_input_node;
extern vlib_node_registration_t ip6_icmp_input_node;

/* ------------------------------------------------------------------ */
/* 收包节点 */

static_always_inline int
probe_match_inner4 (cpb_probe_main_t *pm, ip4_header_t *in, u32 avail)
{
  if (avail < sizeof (ip4_header_t) + 8)
    return 0;
  /* 内层头长度先校验再用（截断、畸形的差错报文不越界读） */
  if (ip4_header_bytes (in) < sizeof (ip4_header_t) ||
      avail < ip4_header_bytes (in) + 8)
    return 0;
  u8 *l4 = (u8 *) in + ip4_header_bytes (in);
  if (pm->udp && in->protocol == IP_PROTOCOL_UDP)
    {
      udp_header_t *u = (udp_header_t *) l4;
      return clib_net_to_host_u16 (u->src_port) == pm->ident;
    }
  if (!pm->udp && in->protocol == IP_PROTOCOL_ICMP)
    {
      u16 *id = (u16 *) (l4 + 4);
      return clib_net_to_host_u16 (id[0]) == pm->ident &&
	     clib_net_to_host_u16 (id[1]) == pm->seq;
    }
  return 0;
}

static_always_inline int
probe_match_inner6 (cpb_probe_main_t *pm, ip6_header_t *in, u32 avail)
{
  if (avail < sizeof (ip6_header_t) + 8)
    return 0;
  u8 *l4 = (u8 *) (in + 1);
  if (pm->udp && in->protocol == IP_PROTOCOL_UDP)
    {
      udp_header_t *u = (udp_header_t *) l4;
      return clib_net_to_host_u16 (u->src_port) == pm->ident;
    }
  if (!pm->udp && in->protocol == IP_PROTOCOL_ICMP6)
    {
      u16 *id = (u16 *) (l4 + 4);
      return clib_net_to_host_u16 (id[0]) == pm->ident &&
	     clib_net_to_host_u16 (id[1]) == pm->seq;
    }
  return 0;
}

static void
probe_record (vlib_main_t *vm, cpb_probe_main_t *pm, u8 result, u8 code,
	      ip46_address_t *from, u8 rttl, u16 bytes)
{
  if (pm->result != PR_NONE)
    return;
  pm->result = result;
  pm->code = code;
  pm->from = *from;
  pm->rttl = rttl;
  pm->rx_bytes = bytes;
  pm->rx_at = vlib_time_now (vm);
  vlib_process_signal_event_mt (vm, pm->cli_process, CPB_PROBE_EV_REPLY, 0);
}

static uword
cpb_probe4_fn (vlib_main_t *vm, vlib_node_runtime_t *node, vlib_frame_t *frame)
{
  cpb_probe_main_t *pm = &cpb_probe_main;
  u32 *from = vlib_frame_vector_args (frame);
  u32 n = frame->n_vectors;

  for (u32 i = 0; i < n; i++)
    {
      vlib_buffer_t *b = vlib_get_buffer (vm, from[i]);
      ip4_header_t *ip = vlib_buffer_get_current (b);
      u32 len = b->current_length;
      u32 hl;
      int mine = 0;

      /* 先校验长度再读 ICMP 字段 */
      if (len < sizeof (ip4_header_t) ||
	  (hl = ip4_header_bytes (ip)) < sizeof (ip4_header_t) || len < hl + 8)
	{
	  pm->malformed++;
	  vlib_set_next_frame_buffer (vm, node, 0, from[i]);
	  continue;
	}
      icmp46_header_t *ic = (icmp46_header_t *) ((u8 *) ip + hl);

      if (pm->active && !pm->is_ip6)
	{
	  ip46_address_t src = { 0 };
	  src.ip4 = ip->src_address;
	  u16 *id = (u16 *) (ic + 1);
	  if (ic->type == ICMP4_echo_reply && !pm->udp &&
	      clib_net_to_host_u16 (id[0]) == pm->ident &&
	      clib_net_to_host_u16 (id[1]) == pm->seq)
	    {
	      mine = 1;
	      probe_record (vm, pm, PR_REPLY, 0, &src, ip->ttl,
			    clib_net_to_host_u16 (ip->length) - hl - 8);
	    }
	  else if ((ic->type == ICMP4_time_exceeded ||
		    ic->type == ICMP4_destination_unreachable) &&
		   probe_match_inner4 (pm, (ip4_header_t *) ((u8 *) ic + 8),
				       len - hl - 8))
	    {
	      mine = 1;
	      probe_record (vm, pm,
			    ic->type == ICMP4_time_exceeded ? PR_TTL :
							      PR_UNREACH,
			    ic->code, &src, ip->ttl,
			    clib_net_to_host_u16 (ip->length) - hl);
	    }
	}

      if (mine)
	vlib_set_next_frame_buffer (vm, node, 0, from[i]); /* 已收下，回收缓冲 */
      else
	{
	  pm->foreign++;
	  vlib_set_next_frame_buffer (vm, node, pm->orig4_next[ic->type], from[i]);
	}
    }
  return n;
}

static uword
cpb_probe6_fn (vlib_main_t *vm, vlib_node_runtime_t *node, vlib_frame_t *frame)
{
  cpb_probe_main_t *pm = &cpb_probe_main;
  u32 *from = vlib_frame_vector_args (frame);
  u32 n = frame->n_vectors;

  for (u32 i = 0; i < n; i++)
    {
      vlib_buffer_t *b = vlib_get_buffer (vm, from[i]);
      ip6_header_t *ip = vlib_buffer_get_current (b);
      u32 len = b->current_length;
      int mine = 0;

      if (len < sizeof (*ip) + 8)
	{
	  pm->malformed++;
	  vlib_set_next_frame_buffer (vm, node, 0, from[i]);
	  continue;
	}
      /* 带扩展头（HBH、SRH 等）的 ICMPv6：ICMP 头不在固定头后面，不是本模块发的探测，原样交回 */
      icmp46_header_t *ic = (icmp46_header_t *) (ip + 1);
      int plain = ip->protocol == IP_PROTOCOL_ICMP6;

      if (plain && pm->active && pm->is_ip6)
	{
	  ip46_address_t src = { 0 };
	  src.ip6 = ip->src_address;
	  u16 *id = (u16 *) (ic + 1);
	  u16 plen = clib_net_to_host_u16 (ip->payload_length);
	  if (ic->type == ICMP6_echo_reply && !pm->udp &&
	      clib_net_to_host_u16 (id[0]) == pm->ident &&
	      clib_net_to_host_u16 (id[1]) == pm->seq)
	    {
	      mine = 1;
	      probe_record (vm, pm, PR_REPLY, 0, &src, ip->hop_limit,
			    plen - 8);
	    }
	  else if ((ic->type == ICMP6_time_exceeded ||
		    ic->type == ICMP6_destination_unreachable) &&
		   probe_match_inner6 (pm, (ip6_header_t *) ((u8 *) ic + 8),
				       len - sizeof (*ip) - 8))
	    {
	      mine = 1;
	      probe_record (vm, pm,
			    ic->type == ICMP6_time_exceeded ? PR_TTL :
							      PR_UNREACH,
			    ic->code, &src, ip->hop_limit, plen);
	    }
	}

      if (mine)
	vlib_set_next_frame_buffer (vm, node, 0, from[i]);
      else
	{
	  pm->foreign++;
	  /* 有扩展头时 ICMP 类型读不准，交回 ip6-icmp-input 的出错出口（punt，与未截获时一致） */
	  vlib_set_next_frame_buffer (vm, node,
				      plain ? pm->orig6_next[ic->type] : 1,
				      from[i]);
	}
    }
  return n;
}

VLIB_REGISTER_NODE (cpb_probe4_node, static) = {
  .function = cpb_probe4_fn,
  .name = "cpbridge-probe4",
  .vector_size = sizeof (u32),
  .type = VLIB_NODE_TYPE_INTERNAL,
  .n_next_nodes = 2,
  .next_nodes = { [0] = "error-drop", [1] = "ip4-punt" },
};

VLIB_REGISTER_NODE (cpb_probe6_node, static) = {
  .function = cpb_probe6_fn,
  .name = "cpbridge-probe6",
  .vector_size = sizeof (u32),
  .type = VLIB_NODE_TYPE_INTERNAL,
  .n_next_nodes = 2,
  .next_nodes = { [0] = "error-drop", [1] = "ip6-punt" },
};

/* ip4/ip6-icmp-input 上某个 next 下标对应的节点，在本节点上的 next 下标 */
static u32
probe_relay_next (vlib_main_t *vm, u32 icmp_input, u32 my_node, u32 icmp_next,
		  u32 fallback)
{
  vlib_node_t *in = vlib_get_node (vm, icmp_input);
  if (icmp_next >= vec_len (in->next_nodes) || in->next_nodes[icmp_next] == ~0)
    return fallback;
  return vlib_node_add_next (vm, my_node, in->next_nodes[icmp_next]);
}

/* 把三种 ICMP 类型挂到本节点，先记下它们原来的处理节点。每次探测前调用：
 * 别的模块（会话层的端口不可达处理等）后来又登记了同一类型时，重新记下并挂回。 */
static void
probe_hook (vlib_main_t *vm, int is_ip6)
{
  cpb_probe_main_t *pm = &cpb_probe_main;
  static const u8 t4[] = { ICMP4_echo_reply, ICMP4_time_exceeded,
			   ICMP4_destination_unreachable };
  static const u8 t6[] = { ICMP6_echo_reply, ICMP6_time_exceeded,
			   ICMP6_destination_unreachable };
  u32 in_idx = is_ip6 ? ip6_icmp_input_node.index : ip4_icmp_input_node.index;
  u32 my = is_ip6 ? cpb_probe6_node.index : cpb_probe4_node.index;
  u8 *tbl = is_ip6 ? icmp6_main.input_next_index_by_type :
		     icmp4_main.ip4_input_next_index_by_type;
  u32 *orig = is_ip6 ? pm->orig6_next : pm->orig4_next;
  const u8 *types = is_ip6 ? t6 : t4;
  u32 punt = 1; /* 本节点 next[1] = ip4-punt / ip6-punt */

  vlib_worker_thread_barrier_sync (vm);
  u32 my_in_icmp = vlib_node_add_next (vm, in_idx, my);
  /* 布局自检：echo request 的分发项必须指向 ip4/ip6-icmp-echo-request */
  vlib_node_t *req = vlib_get_node_by_name (
    vm, (u8 *) (is_ip6 ? "ip6-icmp-echo-request" : "ip4-icmp-echo-request"));
  u8 req_type = is_ip6 ? ICMP6_echo_request : ICMP4_echo_request;
  int layout_ok = req && tbl[req_type] == vlib_node_add_next (vm, in_idx, req->index);

  for (u32 i = 0; i < 256; i++)
    if (orig[i] == 0)
      orig[i] = punt;
  for (u32 k = 0; k < 3; k++)
    {
      u8 t = types[k];
      if (layout_ok && tbl[t] == my_in_icmp)
	continue; /* 已经是本节点 */
      orig[t] = layout_ok ? probe_relay_next (vm, in_idx, my, tbl[t], punt) : punt;
      if (is_ip6)
	icmp6_register_type (vm, t, my);
      else
	ip4_icmp_register_type (vm, t, my);
    }
  if (is_ip6)
    pm->hooked6 = 1;
  else
    pm->hooked4 = 1;
  vlib_worker_thread_barrier_release (vm);
}

/* ------------------------------------------------------------------ */
/* 发包 */

/* 选源地址：指定接口用接口地址；否则按出接口选；出接口解析不出来（SRv6 steering 等）
 * 时取同一张表里第一个有地址的接口 */
static int
probe_pick_src (u32 fib_index, int is_ip6, u32 sw_if, ip46_address_t *dst,
		ip46_address_t *src)
{
  if (sw_if != ~0)
    {
      if (!is_ip6)
	{
	  ip4_address_t *a = ip4_interface_first_address (&ip4_main, sw_if, 0);
	  if (a)
	    {
	      src->ip4 = *a;
	      return 1;
	    }
	}
      else
	{
	  ip6_address_t *a = ip6_interface_first_address (&ip6_main, sw_if);
	  if (a)
	    {
	      src->ip6 = *a;
	      return 1;
	    }
	}
      return 0;
    }

  fib_prefix_t pfx = { 0 };
  pfx.fp_proto = is_ip6 ? FIB_PROTOCOL_IP6 : FIB_PROTOCOL_IP4;
  pfx.fp_len = is_ip6 ? 128 : 32;
  pfx.fp_addr = *dst;
  fib_node_index_t fei = fib_table_lookup (fib_index, &pfx);
  u32 rsw = fei == FIB_NODE_INDEX_INVALID ?
	      ~0 :
	      fib_entry_get_resolving_interface (fei);
  if (rsw != ~0)
    {
      if (!is_ip6 && fib_sas4_get (rsw, &dst->ip4, &src->ip4))
	return 1;
      if (is_ip6 && fib_sas6_get (rsw, &dst->ip6, &src->ip6))
	return 1;
    }

  vnet_main_t *vnm = vnet_get_main ();
  vnet_sw_interface_t *si;
  pool_foreach (si, vnm->interface_main.sw_interfaces)
    {
      u32 sw = si->sw_if_index;
      if (!is_ip6)
	{
	  if (sw >= vec_len (ip4_main.fib_index_by_sw_if_index) ||
	      ip4_main.fib_index_by_sw_if_index[sw] != fib_index)
	    continue;
	  ip4_address_t *a = ip4_interface_first_address (&ip4_main, sw, 0);
	  if (a)
	    {
	      src->ip4 = *a;
	      return 1;
	    }
	}
      else
	{
	  if (sw >= vec_len (ip6_main.fib_index_by_sw_if_index) ||
	      ip6_main.fib_index_by_sw_if_index[sw] != fib_index)
	    continue;
	  ip6_address_t *a = ip6_interface_first_address (&ip6_main, sw);
	  if (a)
	    {
	      src->ip6 = *a;
	      return 1;
	    }
	}
    }
  return 0;
}

static int
probe_send (vlib_main_t *vm, cpb_probe_main_t *pm, u32 fib_index, u32 sw_rx,
	    ip46_address_t *src, ip46_address_t *dst, u8 ttl, u8 tos, u8 df,
	    u16 size, u16 port)
{
  u32 bi;
  if (vlib_buffer_alloc (vm, &bi, 1) != 1)
    return -1;
  vlib_buffer_t *b = vlib_get_buffer (vm, bi);
  u8 *p = vlib_buffer_get_current (b);
  u32 l4len = 8 + size;
  u32 total;

  if (!pm->is_ip6)
    {
      ip4_header_t *ip = (ip4_header_t *) p;
      total = sizeof (*ip) + l4len;
      if (total > vlib_buffer_get_default_data_size (vm))
	{
	  vlib_buffer_free (vm, &bi, 1);
	  return -2;
	}
      clib_memset (ip, 0, sizeof (*ip));
      ip->ip_version_and_header_length = 0x45;
      ip->tos = tos;
      ip->length = clib_host_to_net_u16 (total);
      ip->fragment_id = clib_host_to_net_u16 (pm->seq);
      ip->flags_and_fragment_offset =
	df ? clib_host_to_net_u16 (IP4_HEADER_FLAG_DONT_FRAGMENT) : 0;
      ip->ttl = ttl;
      ip->protocol = pm->udp ? IP_PROTOCOL_UDP : IP_PROTOCOL_ICMP;
      ip->src_address = src->ip4;
      ip->dst_address = dst->ip4;
      ip->checksum = ip4_header_checksum (ip);
    }
  else
    {
      ip6_header_t *ip = (ip6_header_t *) p;
      total = sizeof (*ip) + l4len;
      if (total > vlib_buffer_get_default_data_size (vm))
	{
	  vlib_buffer_free (vm, &bi, 1);
	  return -2;
	}
      clib_memset (ip, 0, sizeof (*ip));
      ip->ip_version_traffic_class_and_flow_label =
	clib_host_to_net_u32 ((6u << 28) | ((u32) tos << 20));
      ip->payload_length = clib_host_to_net_u16 (l4len);
      ip->protocol = pm->udp ? IP_PROTOCOL_UDP : IP_PROTOCOL_ICMP6;
      ip->hop_limit = ttl;
      ip->src_address = src->ip6;
      ip->dst_address = dst->ip6;
    }

  u8 *l4 = p + (pm->is_ip6 ? sizeof (ip6_header_t) : sizeof (ip4_header_t));
  for (u32 k = 8; k < l4len; k++)
    l4[k] = (u8) (k - 8);
  b->current_length = total;
  b->flags |= VNET_BUFFER_F_LOCALLY_ORIGINATED;

  if (pm->udp)
    {
      udp_header_t *u = (udp_header_t *) l4;
      u->src_port = clib_host_to_net_u16 (pm->ident);
      u->dst_port = clib_host_to_net_u16 (port);
      u->length = clib_host_to_net_u16 (l4len);
      u->checksum = 0;
    }
  else
    {
      icmp46_header_t *ic = (icmp46_header_t *) l4;
      u16 *id = (u16 *) (ic + 1);
      ic->type = pm->is_ip6 ? ICMP6_echo_request : ICMP4_echo_request;
      ic->code = 0;
      ic->checksum = 0;
      id[0] = clib_host_to_net_u16 (pm->ident);
      id[1] = clib_host_to_net_u16 (pm->seq);
    }

  if (!pm->is_ip6)
    {
      ip4_header_t *ip = (ip4_header_t *) p;
      if (pm->udp)
	((udp_header_t *) l4)->checksum =
	  ip4_tcp_udp_compute_checksum (vm, b, ip);
      else
	{
	  ip_csum_t sum = ip_incremental_checksum (0, l4, l4len);
	  ((icmp46_header_t *) l4)->checksum = ~ip_csum_fold (sum);
	}
    }
  else
    {
      int bogus = 0;
      u16 c = ip6_tcp_udp_icmp_compute_checksum (vm, b, (ip6_header_t *) p,
						 &bogus);
      if (pm->udp)
	((udp_header_t *) l4)->checksum = c;
      else
	((icmp46_header_t *) l4)->checksum = c;
    }

  vnet_buffer (b)->sw_if_index[VLIB_RX] = sw_rx == ~0 ? 0 : sw_rx;
  vnet_buffer (b)->sw_if_index[VLIB_TX] = fib_index;

  u32 next = pm->is_ip6 ? ip6_lookup_node.index : ip4_lookup_node.index;
  vlib_frame_t *f = vlib_get_frame_to_node (vm, next);
  u32 *to = vlib_frame_vector_args (f);
  to[0] = bi;
  f->n_vectors = 1;
  vlib_put_frame_to_node (vm, next, f);
  return 0;
}

/* ------------------------------------------------------------------ */
/* CLI */

static const char *
probe_result_str (u8 r)
{
  switch (r)
    {
    case PR_REPLY:
      return "reply";
    case PR_TTL:
      return "ttl-exceeded";
    case PR_UNREACH:
      return "unreach";
    default:
      return "timeout";
    }
}

static clib_error_t *
cpb_probe_cli (vlib_main_t *vm, unformat_input_t *in, vlib_cli_command_t *cmd)
{
  cpb_probe_main_t *pm = &cpb_probe_main;
  vnet_main_t *vnm = vnet_get_main ();
  ip46_address_t dst = { 0 }, src = { 0 };
  u8 have_dst = 0, have_src = 0, is_ip6 = 0, udp = 0, df = 0;
  u32 table_id = 0, sw_if = ~0, ttl = 255, tos = 0, size = 56, count = 1;
  u32 interval_ms = 1000, timeout_ms = 2000, port = 33434;

  while (unformat_check_input (in) != UNFORMAT_END_OF_INPUT)
    {
      if (!have_dst && unformat (in, "%U", unformat_ip4_address, &dst.ip4))
	have_dst = 1;
      else if (!have_dst &&
	       unformat (in, "%U", unformat_ip6_address, &dst.ip6))
	have_dst = 1, is_ip6 = 1;
      else if (unformat (in, "table-id %u", &table_id))
	;
      else if (unformat (in, "source %U", unformat_vnet_sw_interface, vnm,
			 &sw_if))
	;
      else if (unformat (in, "src %U", unformat_ip4_address, &src.ip4))
	have_src = 1;
      else if (unformat (in, "src %U", unformat_ip6_address, &src.ip6))
	have_src = 1;
      else if (unformat (in, "ttl %u", &ttl))
	;
      else if (unformat (in, "tos %u", &tos))
	;
      else if (unformat (in, "df"))
	df = 1;
      else if (unformat (in, "size %u", &size))
	;
      else if (unformat (in, "count %u", &count))
	;
      else if (unformat (in, "interval %u", &interval_ms))
	;
      else if (unformat (in, "timeout %u", &timeout_ms))
	;
      else if (unformat (in, "udp port %u", &port))
	udp = 1;
      else if (unformat (in, "udp"))
	udp = 1;
      else
	return clib_error_return (0, "unknown input '%U'",
				  format_unformat_error, in);
    }
  if (!have_dst)
    return clib_error_return (0, "destination address required");
  if (ttl < 1 || ttl > 255 || tos > 255 || size > 9000 || count < 1)
    return clib_error_return (0, "argument out of range");
  if (pm->active)
    return clib_error_return (0, "busy");

  u32 fib_index =
    fib_table_find (is_ip6 ? FIB_PROTOCOL_IP6 : FIB_PROTOCOL_IP4, table_id);
  if (fib_index == ~0)
    return clib_error_return (0, "no such table-id %u", table_id);
  if (!have_src &&
      !probe_pick_src (fib_index, is_ip6, sw_if, &dst, &src))
    return clib_error_return (0, "no source address");

  probe_hook (vm, is_ip6);

  pm->active = 1;
  pm->is_ip6 = is_ip6;
  pm->udp = udp;
  pm->ident = 0x8000 | (++pm->ident_ctr & 0x7fff);
  pm->cli_process = vlib_get_current_process_node_index (vm);

  u32 received = 0, sent = 0;
  for (u32 i = 0; i < count; i++)
    {
      pm->seq = i + 1;
      pm->result = PR_NONE;
      pm->sent_at = vlib_time_now (vm);
      int rv = probe_send (vm, pm, fib_index, sw_if, &src, &dst, ttl, tos,
			   df, size, udp ? port + i : 0);
      if (rv == -2)
	{
	  pm->active = 0;
	  return clib_error_return (0, "size too large");
	}
      if (rv == 0)
	sent++;

      f64 deadline = pm->sent_at + timeout_ms / 1000.0;
      while (pm->result == PR_NONE)
	{
	  f64 left = deadline - vlib_time_now (vm);
	  if (left <= 0)
	    break;
	  vlib_process_wait_for_event_or_clock (vm, left);
	  vlib_process_get_events (vm, 0);
	}

      if (pm->result == PR_NONE)
	vlib_cli_output (vm, "probe seq=%u ttl=%u result=timeout src=%U",
			 pm->seq, ttl, format_ip46_address, &src,
			 IP46_TYPE_ANY);
      else
	{
	  received++;
	  vlib_cli_output (
	    vm,
	    "probe seq=%u ttl=%u result=%s from=%U code=%u rtt=%.3f "
	    "bytes=%u rttl=%u src=%U",
	    pm->seq, ttl, probe_result_str (pm->result), format_ip46_address,
	    &pm->from, IP46_TYPE_ANY, pm->code,
	    (pm->rx_at - pm->sent_at) * 1000.0, pm->rx_bytes, pm->rttl,
	    format_ip46_address, &src, IP46_TYPE_ANY);
	}

      if (i + 1 < count)
	{
	  f64 wake = pm->sent_at + interval_ms / 1000.0;
	  f64 left = wake - vlib_time_now (vm);
	  if (left > 0)
	    vlib_process_suspend (vm, left);
	}
    }
  pm->active = 0;
  vlib_cli_output (vm, "summary sent=%u received=%u", sent, received);
  return 0;
}

VLIB_CLI_COMMAND (cpb_probe_cmd, static) = {
  .path = "cpb probe",
  .short_help = "cpb probe <ip> [table-id N] [source <intf>] [src <ip>] "
		"[ttl N] [tos N] [df] [size N] [count N] [interval MS] "
		"[timeout MS] [udp [port N]]",
  .function = cpb_probe_cli,
  .is_mp_safe = 0,
};

static clib_error_t *
cpb_probe_show (vlib_main_t *vm, unformat_input_t *in,
		vlib_cli_command_t *cmd)
{
  cpb_probe_main_t *pm = &cpb_probe_main;
  vlib_cli_output (vm, "probe hooked4 %u hooked6 %u active %u foreign %llu malformed %llu",
		   pm->hooked4, pm->hooked6, pm->active, pm->foreign, pm->malformed);
  return 0;
}

VLIB_CLI_COMMAND (cpb_probe_show_cmd, static) = {
  .path = "show cpb probe",
  .short_help = "show cpb probe",
  .function = cpb_probe_show,
};
