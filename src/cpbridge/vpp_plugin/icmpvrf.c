/*
 * VPN 里的 ICMP 差错（跳数超时、需要分片）回到 VPN 里。
 *
 * L3VPN over SRv6 的出口 PE 上，End.DT4 / End.DT6 解封装后报文在 VPN 的转发表里转发，但 VPP 记的收包接口
 * 仍是公网的核心接口。报文在 ip4-rewrite / ip6-rewrite 里跳数减到 0 时，ip4-icmp-error / ip6-icmp-error
 * 按收包接口选源地址、按收包接口所在的转发表（公网）查路由，回给 CE 的差错报文在公网表里找不到路由被丢弃，
 * 所以 VPN 里 tracert 经过的 PE 显示 “*”。
 *
 * 这里包装 ip4-icmp-error / ip6-icmp-error 的节点函数：rewrite 产生的差错（跳数超时、需要分片），其邻接的出接口与收包接口
 * （VLIB_RX）不在同一张转发表时（只会发生在解封装进入 VPN 的报文上），先把收包接口改成出接口再交给原函数。
 * icmp-error 随后用 VPN 接口的地址作源、在 VPN 转发表里查路由，差错报文经 SRv6 封装回到入口 PE 和 CE。
 * 公网、或同一张表里转发的报文不受影响。
 */

#include <vlib/vlib.h>
#include <vnet/vnet.h>
#include <vnet/ip/ip.h>
#include <vnet/fib/fib_table.h>
#include <vnet/adj/adj.h>
#include <vnet/ip/icmp46_packet.h>

/* 原 icmp-error 节点函数（ip4 / ip6） */
static vlib_node_function_t *cpb_icmp4_orig, *cpb_icmp6_orig;

static_always_inline void
cpb_icmp_vrf_fix (vlib_main_t *vm, vlib_frame_t *frame, int is_ip6)
{
  u32 *from = vlib_frame_vector_args (frame);
  u32 n = frame->n_vectors, i;
  u32 *fibs = is_ip6 ? ip6_main.fib_index_by_sw_if_index :
		       ip4_main.fib_index_by_sw_if_index;

  for (i = 0; i < n; i++)
    {
      vlib_buffer_t *b = vlib_get_buffer (vm, from[i]);
      u8 type = vnet_buffer (b)->ip.icmp.type;
      u8 code = vnet_buffer (b)->ip.icmp.code;
      u32 rx = vnet_buffer (b)->sw_if_index[VLIB_RX];
      u32 ai = vnet_buffer (b)->ip.adj_index[VLIB_TX];
      u32 tx;
      ip_adjacency_t *adj;

      /* 只处理 rewrite 产生的差错：跳数超时、需要分片 / 包太大 */
      if (is_ip6 ? (type != ICMP6_time_exceeded && type != ICMP6_packet_too_big) :
		   (type != ICMP4_time_exceeded &&
		    !(type == ICMP4_destination_unreachable && code == 4)))
	continue;
      if (rx == ~0 || rx >= vec_len (fibs) || ai == ~0 || pool_is_free_index (adj_pool, ai))
	continue;
      adj = adj_get (ai);
      if (adj->lookup_next_index != IP_LOOKUP_NEXT_REWRITE &&
	  adj->lookup_next_index != IP_LOOKUP_NEXT_MIDCHAIN)
	continue;
      tx = adj->rewrite_header.sw_if_index;
      /* 出接口与收包接口不在同一张转发表：解封装进入 VPN 的报文 */
      if (tx == ~0 || tx >= vec_len (fibs) || fibs[tx] == fibs[rx])
	continue;
      vnet_buffer (b)->sw_if_index[VLIB_RX] = tx;
      vnet_buffer (b)->sw_if_index[VLIB_TX] = ~0;
    }
}

static uword
cpb_icmp4_wrap (vlib_main_t *vm, vlib_node_runtime_t *node, vlib_frame_t *frame)
{
  cpb_icmp_vrf_fix (vm, frame, 0);
  return cpb_icmp4_orig (vm, node, frame);
}

static uword
cpb_icmp6_wrap (vlib_main_t *vm, vlib_node_runtime_t *node, vlib_frame_t *frame)
{
  cpb_icmp_vrf_fix (vm, frame, 1);
  return cpb_icmp6_orig (vm, node, frame);
}

/* 把 icmp-error 节点在各线程上的运行时函数换成先修正收包接口、再调原函数的包装 */
static void
cpb_icmp_vrf_wrap (vlib_main_t *vm, const char *name, vlib_node_function_t **orig,
		   vlib_node_function_t *wrap)
{
  vlib_node_t *n = vlib_get_node_by_name (vm, (u8 *) name);
  u32 t;
  if (!n || *orig)
    return;
  for (t = 0; t < vlib_get_n_threads (); t++)
    {
      vlib_main_t *tvm = vlib_get_main_by_index (t);
      vlib_node_runtime_t *rt;
      if (!tvm)
	continue;
      rt = vlib_node_get_runtime (tvm, n->index);
      if (!*orig)
	*orig = rt->function;
      if (rt->function == *orig)
	rt->function = wrap;
    }
}

static clib_error_t *
cpb_icmp_vrf_enter (vlib_main_t *vm)
{
  vlib_worker_thread_barrier_sync (vm);
  cpb_icmp_vrf_wrap (vm, "ip4-icmp-error", &cpb_icmp4_orig, cpb_icmp4_wrap);
  cpb_icmp_vrf_wrap (vm, "ip6-icmp-error", &cpb_icmp6_orig, cpb_icmp6_wrap);
  vlib_worker_thread_barrier_release (vm);
  return 0;
}

VLIB_MAIN_LOOP_ENTER_FUNCTION (cpb_icmp_vrf_enter);
