/*
 * cpbridge：VPP 数据面与 FRR 控制面之间的桥。
 *
 * 1. 接口发现：VPP 启动后遍历接口，状态/名字/MAC/MTU 变化经 unix socket 推给 FRR。
 * 2. 协议报文上送：OSPF/VRRP 按 IP 协议号、BFD/RIP 按 UDP 端口、IS-IS 按 LLC 0xFE
 *    在 VPP 图里截获（punt 节点），按客户端订阅写入其 unix socket。
 * 3. 协议报文下发：客户端把要发的报文写进 socket，本插件构造二层头或查 FIB 后发出。
 *
 * 线协议见 src/cpbridge/include/cpbridge_proto.h。
 * 路由、地址、接口管理状态等表项由 zebra 直接调 VPP 二进制 API，不经过本插件。
 */

#define _GNU_SOURCE
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>

#include <vlib/vlib.h>
#include <vlib/unix/unix.h>
#include <vlib/file.h>
#include <vnet/vnet.h>
#include <vnet/plugin/plugin.h>
#include <vpp/app/version.h>
#include <vnet/ethernet/ethernet.h>
#include <vnet/ip/ip.h>
#include <vnet/ip/ip4.h>
#include <vnet/ip/ip6.h>
#include <vnet/udp/udp_local.h>
#include <vnet/udp/udp_packet.h>
#include <vnet/llc/llc.h>
#include <vnet/fib/fib_table.h>
#include <vnet/fib/fib_entry.h>
#include <vnet/mfib/mfib_table.h>
#include <vnet/adj/rewrite.h>

#include "cpbridge_proto.h"

#define CPB_DEFAULT_SOCKET "/run/vpp/cpbridge.sock"

typedef struct
{
  int fd;
  u32 file_index;
  u32 role;
  u8 hello_done;
  u8 dead;
  u8 *name;
  struct cpb_register *regs;
  u64 rx_msgs;	   /* 来自客户端的消息数 */
  u64 punt_sent;   /* 已上送报文数 */
  u64 punt_drops;  /* socket 满导致丢弃 */
  u64 tx_pkts;	   /* 客户端请求发出的报文数 */
} cpb_client_t;

typedef struct
{
  u8 valid;
  u8 mfib_done;
  u8 pending;	  /* 新接口先观察一小段时间，等管理面打完 tag 再上报，避免改名 */
  f64 first_seen;
  struct cpb_if info;
} cpb_if_cache_t;

typedef struct
{
  cpb_client_t *clients;
  int listen_fd;
  u32 listen_file_index;
  u8 *socket_path;

  cpb_if_cache_t *ifs; /* 按 sw_if_index 索引 */
  u8 **tx_queue;       /* 待发报文，每个元素是完整的客户端消息 */

  u32 process_node_index;
  u32 node_ip4_proto, node_ip6_proto, node_udp4, node_udp6, node_osi;
  u32 interface_output_node;
  u32 ip4_lookup_node, ip6_lookup_node;

  /* 已向 VPP 图登记过的截获点，避免重复登记 */
  uword *hooked_ip4_proto, *hooked_ip6_proto, *hooked_udp4, *hooked_udp6;
  u8 hooked_osi;
  u8 mfib_local4_done, mfib_local6_done;

  u8 rescan_soon;
  u64 punt_no_listener;
  u64 tx_errors;
  u8 *rxbuf;
} cpb_main_t;

static cpb_main_t cpb_main;

static vlib_node_registration_t cpb_process_node;
static vlib_node_registration_t cpb_ip4_proto_node;
static vlib_node_registration_t cpb_ip6_proto_node;
static vlib_node_registration_t cpb_udp4_node;
static vlib_node_registration_t cpb_udp6_node;
static vlib_node_registration_t cpb_osi_node;

enum
{
  CPB_EV_IF_CHANGED = 1,
  CPB_EV_TX = 2,
};

/* ------------------------------------------------------------------ */
/* 发送给客户端 */

static int
cpb_send (cpb_client_t *c, u16 type, const void *a, u32 alen, const void *b,
	  u32 blen)
{
  struct cpb_hdr h = {.type = type, .flags = 0, .len = sizeof (h) + alen + blen };
  struct iovec iov[3] = {
    {.iov_base = &h, .iov_len = sizeof (h) },
    {.iov_base = (void *) a, .iov_len = alen },
    {.iov_base = (void *) b, .iov_len = blen },
  };
  struct msghdr mh = {.msg_iov = iov, .msg_iovlen = 3 };
  if (c->dead || c->fd < 0)
    return -1;
  ssize_t n = sendmsg (c->fd, &mh, MSG_DONTWAIT | MSG_NOSIGNAL);
  if (n < 0)
    {
      if (errno == EAGAIN || errno == EWOULDBLOCK || errno == ENOBUFS)
	return -2;
      c->dead = 1;
      return -1;
    }
  return 0;
}

/* ------------------------------------------------------------------ */
/* 接口信息 */

static void
cpb_fill_if (vnet_main_t *vnm, u32 sw_if_index, struct cpb_if *o)
{
  vnet_sw_interface_t *sw = vnet_get_sw_interface (vnm, sw_if_index);
  vnet_hw_interface_t *hi = vnet_get_sup_hw_interface (vnm, sw_if_index);
  u8 *tag = vnet_get_sw_interface_tag (vnm, sw_if_index);
  u8 *n;
  const char *p;

  clib_memset (o, 0, sizeof (*o));
  o->sw_if_index = sw_if_index;
  o->sup_sw_if_index = sw->sup_sw_if_index;

  n = format (0, "%U%c", format_vnet_sw_if_index_name, vnm, sw_if_index, 0);
  strncpy (o->vpp_name, (char *) n, sizeof (o->vpp_name) - 1);
  if (tag && tag[0])
    p = (const char *) tag;
  else if (!strncmp ((char *) n, "host-", 5))
    p = (char *) n + 5;
  else
    p = (char *) n;
  strncpy (o->name, p, CPB_IFNAMSIZ - 1);
  vec_free (n);

  if (vnet_sw_interface_is_admin_up (vnm, sw_if_index))
    o->flags |= CPB_IF_F_ADMIN_UP;
  if (vnet_sw_interface_is_link_up (vnm, sw_if_index))
    o->flags |= CPB_IF_F_LINK_UP;
  if (!strncmp (o->vpp_name, "loop", 4))
    o->flags |= CPB_IF_F_LOOPBACK;
  if (vnet_sw_interface_is_sub (vnm, sw_if_index))
    {
      o->flags |= CPB_IF_F_SUBIF;
      o->vlan = sw->sub.eth.outer_vlan_id;
    }
  if (vnet_sw_interface_is_p2p (vnm, sw_if_index))
    o->flags |= CPB_IF_F_P2P;

  o->mtu = vnet_sw_interface_get_mtu (vnm, sw_if_index, VNET_MTU_IP4);
  if (hi)
    {
      o->speed_kbps = hi->link_speed == ~0 ? 0 : hi->link_speed;
      if (vec_len (hi->hw_address) >= 6)
	clib_memcpy (o->mac, hi->hw_address, 6);
    }
  o->table_id = fib_table_get_table_id_for_sw_if_index (FIB_PROTOCOL_IP4,
							 sw_if_index);
}

/* 接口上接受链路本地组播并交给本机：224.0.0.0/24 与 ff02::/16。
 * 没有这一步 VPP 会在 mfib 查表时丢掉 OSPF/RIP 组播 hello。 */
static void
cpb_mfib_accept (u32 sw_if_index)
{
  cpb_main_t *cm = &cpb_main;
  u32 fib4 = mfib_table_get_index_for_sw_if_index (FIB_PROTOCOL_IP4, sw_if_index);
  u32 fib6 = mfib_table_get_index_for_sw_if_index (FIB_PROTOCOL_IP6, sw_if_index);
  mfib_prefix_t p4 = {
    .fp_proto = FIB_PROTOCOL_IP4,
    .fp_len = 24,
    .fp_grp_addr.ip4.as_u32 = clib_host_to_net_u32 (0xe0000000),
  };
  mfib_prefix_t p6 = {
    .fp_proto = FIB_PROTOCOL_IP6,
    .fp_len = 16,
    .fp_grp_addr.ip6.as_u16[0] = clib_host_to_net_u16 (0xff02),
  };
  fib_route_path_t itf4 = {
    .frp_proto = DPO_PROTO_IP4,
    .frp_sw_if_index = sw_if_index,
    .frp_weight = 1,
    .frp_mitf_flags = MFIB_ITF_FLAG_ACCEPT,
  };
  fib_route_path_t itf6 = itf4;
  fib_route_path_t local4 = {
    .frp_proto = DPO_PROTO_IP4,
    .frp_sw_if_index = ~0,
    .frp_weight = 1,
    .frp_flags = FIB_ROUTE_PATH_LOCAL,
    .frp_mitf_flags = MFIB_ITF_FLAG_FORWARD,
  };
  fib_route_path_t local6 = local4;

  itf6.frp_proto = DPO_PROTO_IP6;
  local6.frp_proto = DPO_PROTO_IP6;

  if (fib4 != ~0)
    {
      mfib_table_entry_path_update (fib4, &p4, MFIB_SOURCE_PLUGIN_LOW,
				    MFIB_ENTRY_FLAG_NONE, &itf4);
      mfib_table_entry_path_update (fib4, &p4, MFIB_SOURCE_PLUGIN_LOW,
				    MFIB_ENTRY_FLAG_NONE, &local4);
    }
  if (fib6 != ~0)
    {
      mfib_table_entry_path_update (fib6, &p6, MFIB_SOURCE_PLUGIN_LOW,
				    MFIB_ENTRY_FLAG_NONE, &itf6);
      mfib_table_entry_path_update (fib6, &p6, MFIB_SOURCE_PLUGIN_LOW,
				    MFIB_ENTRY_FLAG_NONE, &local6);
    }
  (void) cm;
}

static void
cpb_broadcast_if (u16 type, struct cpb_if *info)
{
  cpb_main_t *cm = &cpb_main;
  cpb_client_t *c;
  pool_foreach (c, cm->clients)
    {
      if (c->hello_done)
	cpb_send (c, type, info, sizeof (*info), 0, 0);
    }
}

static int
cpb_if_reportable (vnet_main_t *vnm, u32 sw_if_index)
{
  if (sw_if_index == 0) /* local0 */
    return 0;
  if (pool_is_free_index (vnm->interface_main.sw_interfaces, sw_if_index))
    return 0;
  return 1;
}

/* 扫描所有接口，向客户端推送变化。周期 1 秒，接口事件时立即触发。 */
static void
cpb_scan_interfaces (void)
{
  cpb_main_t *cm = &cpb_main;
  vnet_main_t *vnm = vnet_get_main ();
  vnet_sw_interface_t *sw;
  u32 i;

  pool_foreach (sw, vnm->interface_main.sw_interfaces)
    {
      u32 idx = sw->sw_if_index;
      struct cpb_if info;
      cpb_if_cache_t *e;

      if (!cpb_if_reportable (vnm, idx))
	continue;
      vec_validate (cm->ifs, idx);
      e = vec_elt_at_index (cm->ifs, idx);
      cpb_fill_if (vnm, idx, &info);
      if (!e->valid)
	{
	  f64 now = vlib_time_now (vlib_get_main ());
	  if (!e->pending)
	    {
	      e->pending = 1;
	      e->first_seen = now;
	      cm->rescan_soon = 1;
	      continue;
	    }
	  if (now - e->first_seen < 0.2)
	    {
	      cm->rescan_soon = 1;
	      continue;
	    }
	  e->pending = 0;
	}
      if (!e->mfib_done)
	{
	  cpb_mfib_accept (idx);
	  e->mfib_done = 1;
	}
      if (!e->valid || memcmp (&e->info, &info, sizeof (info)))
	{
	  e->info = info;
	  e->valid = 1;
	  cpb_broadcast_if (CPB_IF_UPDATE, &info);
	}
    }

  vec_foreach_index (i, cm->ifs)
    {
      cpb_if_cache_t *e = vec_elt_at_index (cm->ifs, i);
      if (e->pending && !cpb_if_reportable (vnm, i))
	clib_memset (e, 0, sizeof (*e));
      if (e->valid && !cpb_if_reportable (vnm, i))
	{
	  struct cpb_if gone = {.sw_if_index = i };
	  memcpy (gone.name, e->info.name, sizeof (gone.name));
	  cpb_broadcast_if (CPB_IF_DELETE, &gone);
	  clib_memset (e, 0, sizeof (*e));
	}
    }
}

static void
cpb_send_full_dump (cpb_client_t *c)
{
  cpb_main_t *cm = &cpb_main;
  cpb_if_cache_t *e;
  vec_foreach (e, cm->ifs)
    {
      if (e->valid)
	cpb_send (c, CPB_IF_UPDATE, &e->info, sizeof (e->info), 0, 0);
    }
  cpb_send (c, CPB_IF_DUMP_DONE, 0, 0, 0, 0);
}

static clib_error_t *
cpb_sw_if_add_del (vnet_main_t *vnm, u32 sw_if_index, u32 is_add)
{
  vlib_main_t *vm = vlib_get_main ();
  if (cpb_main.process_node_index)
    vlib_process_signal_event (vm, cpb_main.process_node_index,
			       CPB_EV_IF_CHANGED, 0);
  return 0;
}
VNET_SW_INTERFACE_ADD_DEL_FUNCTION (cpb_sw_if_add_del);

static clib_error_t *
cpb_sw_if_admin (vnet_main_t *vnm, u32 sw_if_index, u32 flags)
{
  return cpb_sw_if_add_del (vnm, sw_if_index, 1);
}
VNET_SW_INTERFACE_ADMIN_UP_DOWN_FUNCTION (cpb_sw_if_admin);

static clib_error_t *
cpb_hw_if_link (vnet_main_t *vnm, u32 hw_if_index, u32 flags)
{
  return cpb_sw_if_add_del (vnm, 0, 1);
}
VNET_HW_INTERFACE_LINK_UP_DOWN_FUNCTION (cpb_hw_if_link);

/* ------------------------------------------------------------------ */
/* 截获点登记：第一次有人订阅时才把对应协议/端口接到 cpbridge 节点上 */

static void
cpb_hook (struct cpb_register *r)
{
  cpb_main_t *cm = &cpb_main;
  vlib_main_t *vm = vlib_get_main ();

  vlib_worker_thread_barrier_sync (vm);
  switch (r->kind)
    {
    case CPB_K_IP_PROTO:
      if (r->af == CPB_AF_IP4 && !hash_get (cm->hooked_ip4_proto, r->proto))
	{
	  ip4_register_protocol (r->proto, cm->node_ip4_proto);
	  hash_set (cm->hooked_ip4_proto, r->proto, 1);
	}
      if (r->af == CPB_AF_IP6 && !hash_get (cm->hooked_ip6_proto, r->proto))
	{
	  ip6_register_protocol (r->proto, cm->node_ip6_proto);
	  hash_set (cm->hooked_ip6_proto, r->proto, 1);
	}
      break;
    case CPB_K_UDP_PORT:
      if (r->af == CPB_AF_IP4 && !hash_get (cm->hooked_udp4, r->port))
	{
	  udp_register_dst_port (vm, r->port, cm->node_udp4, 1);
	  hash_set (cm->hooked_udp4, r->port, 1);
	}
      if (r->af == CPB_AF_IP6 && !hash_get (cm->hooked_udp6, r->port))
	{
	  udp_register_dst_port (vm, r->port, cm->node_udp6, 0);
	  hash_set (cm->hooked_udp6, r->port, 1);
	}
      break;
    case CPB_K_OSI:
      if (!cm->hooked_osi)
	{
	  llc_register_input_protocol (vm, LLC_PROTOCOL_osi_layer5,
				       cm->node_osi);
	  cm->hooked_osi = 1;
	}
      break;
    }
  vlib_worker_thread_barrier_release (vm);
}

/* ------------------------------------------------------------------ */
/* 客户端连接 */

static void
cpb_client_close (cpb_client_t *c)
{
  cpb_main_t *cm = &cpb_main;
  if (c->file_index != ~0)
    clib_file_del_by_index (&file_main, c->file_index);
  else if (c->fd >= 0)
    close (c->fd);
  vec_free (c->name);
  vec_free (c->regs);
  pool_put (cm->clients, c);
}

static void
cpb_handle_msg (cpb_client_t *c, u8 *buf, u32 len)
{
  cpb_main_t *cm = &cpb_main;
  struct cpb_hdr *h = (struct cpb_hdr *) buf;
  u8 *body = buf + sizeof (*h);
  u32 blen;

  if (len < sizeof (*h) || h->len != len)
    return;
  blen = len - sizeof (*h);
  c->rx_msgs++;

  switch (h->type)
    {
    case CPB_HELLO:
      {
	struct cpb_hello *hello = (struct cpb_hello *) body;
	struct cpb_hello rep = {.version = CPB_VERSION, .role = 0 };
	if (blen < sizeof (*hello))
	  return;
	c->role = hello->role;
	vec_reset_length (c->name);
	c->name = format (c->name, "%s",
			  hello->name[sizeof (hello->name) - 1] ? "?" : hello->name);
	strncpy (rep.name, "vpp-cpbridge", sizeof (rep.name) - 1);
	cpb_send (c, CPB_HELLO, &rep, sizeof (rep), 0, 0);
	c->hello_done = 1;
	cpb_send_full_dump (c);
	break;
      }
    case CPB_REGISTER:
    case CPB_UNREGISTER:
      {
	struct cpb_register *r = (struct cpb_register *) body;
	u32 i;
	if (blen < sizeof (*r))
	  return;
	vec_foreach_index (i, c->regs)
	  {
	    if (!memcmp (&c->regs[i], r, sizeof (*r)))
	      {
		vec_del1 (c->regs, i);
		break;
	      }
	  }
	if (h->type == CPB_REGISTER)
	  {
	    vec_add1 (c->regs, *r);
	    cpb_hook (r);
	  }
	break;
      }
    case CPB_PKT_TX:
      {
	u8 *copy = 0;
	if (blen < sizeof (struct cpb_pkt))
	  return;
	vec_add (copy, buf, len);
	vec_add1 (cm->tx_queue, copy);
	c->tx_pkts++;
	vlib_process_signal_event (vlib_get_main (), cm->process_node_index,
				   CPB_EV_TX, 0);
	break;
      }
    default:
      break;
    }
}

static clib_error_t *
cpb_client_read (clib_file_t *uf)
{
  cpb_main_t *cm = &cpb_main;
  cpb_client_t *c = pool_elt_at_index (cm->clients, uf->private_data);

  for (;;)
    {
      ssize_t n = recv (c->fd, cm->rxbuf, CPB_MAX_MSG, MSG_DONTWAIT);
      if (n > 0)
	{
	  cpb_handle_msg (c, cm->rxbuf, (u32) n);
	  continue;
	}
      if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK))
	break;
      c->dead = 1;
      break;
    }
  if (c->dead)
    cpb_client_close (c);
  return 0;
}

static clib_error_t *
cpb_client_error (clib_file_t *uf)
{
  cpb_main_t *cm = &cpb_main;
  cpb_client_t *c = pool_elt_at_index (cm->clients, uf->private_data);
  cpb_client_close (c);
  return 0;
}

static clib_error_t *
cpb_listen_read (clib_file_t *uf)
{
  cpb_main_t *cm = &cpb_main;
  cpb_client_t *c;
  clib_file_t template = { 0 };
  int fd = accept4 (cm->listen_fd, 0, 0, SOCK_NONBLOCK | SOCK_CLOEXEC);
  int sz = 4 << 20;

  if (fd < 0)
    return 0;
  setsockopt (fd, SOL_SOCKET, SO_SNDBUF, &sz, sizeof (sz));
  setsockopt (fd, SOL_SOCKET, SO_RCVBUF, &sz, sizeof (sz));
  pool_get_zero (cm->clients, c);
  c->fd = fd;
  c->file_index = ~0;
  template.read_function = cpb_client_read;
  template.error_function = cpb_client_error;
  template.file_descriptor = fd;
  template.private_data = c - cm->clients;
  template.description = format (0, "cpbridge client fd %d", fd);
  c->file_index = clib_file_add (&file_main, &template);
  return 0;
}

static clib_error_t *
cpb_listen (void)
{
  cpb_main_t *cm = &cpb_main;
  struct sockaddr_un sun = {.sun_family = AF_UNIX };
  clib_file_t template = { 0 };
  int fd;

  if (!cm->socket_path)
    cm->socket_path = format (0, "%s%c", CPB_DEFAULT_SOCKET, 0);
  fd = socket (AF_UNIX, SOCK_SEQPACKET | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
  if (fd < 0)
    return clib_error_return_unix (0, "socket");
  strncpy (sun.sun_path, (char *) cm->socket_path, sizeof (sun.sun_path) - 1);
  unlink (sun.sun_path);
  if (bind (fd, (struct sockaddr *) &sun, sizeof (sun)) < 0)
    {
      close (fd);
      return clib_error_return_unix (0, "bind %s", sun.sun_path);
    }
  chmod (sun.sun_path, 0770);
  if (listen (fd, 16) < 0)
    {
      close (fd);
      return clib_error_return_unix (0, "listen");
    }
  cm->listen_fd = fd;
  template.read_function = cpb_listen_read;
  template.file_descriptor = fd;
  template.description = format (0, "cpbridge listener %s", sun.sun_path);
  cm->listen_file_index = clib_file_add (&file_main, &template);
  return 0;
}

/* ------------------------------------------------------------------ */
/* 发包：客户端消息 -> vlib buffer */

/* 源地址为 0 时按出接口（或路由查出的出接口）补本机地址 */
static u32
cpb_resolve_out_sw (u32 sw, int is_ip6, const void *dst, u32 table_id)
{
  fib_prefix_t pfx = { 0 };
  u32 fib;
  if (sw != CPB_ANY_SW_IF_INDEX)
    return sw;
  pfx.fp_proto = is_ip6 ? FIB_PROTOCOL_IP6 : FIB_PROTOCOL_IP4;
  pfx.fp_len = is_ip6 ? 128 : 32;
  if (is_ip6)
    clib_memcpy (&pfx.fp_addr.ip6, dst, 16);
  else
    clib_memcpy (&pfx.fp_addr.ip4, dst, 4);
  fib = fib_table_find (pfx.fp_proto, table_id);
  if (fib == ~0)
    return ~0;
  return fib_entry_get_resolving_interface (fib_table_lookup (fib, &pfx));
}

static int
cpb_tx_one (vlib_main_t *vm, u8 *msg)
{
  cpb_main_t *cm = &cpb_main;
  vnet_main_t *vnm = vnet_get_main ();
  struct cpb_hdr *h = (struct cpb_hdr *) msg;
  struct cpb_pkt *p = (struct cpb_pkt *) (msg + sizeof (*h));
  u8 *data = (u8 *) (p + 1);
  u32 dlen = h->len - sizeof (*h) - sizeof (*p);
  u32 sw = p->sw_if_index;
  u32 bi = ~0, next_node;
  vlib_buffer_t *b;
  vlib_frame_t *f;
  u32 *to;
  int l2 = 0, is_ip6 = 0, src6_filled = 0;
  u8 dmac[6];

  if (dlen == 0 || dlen > 9216)
    return -1;
  if (sw != CPB_ANY_SW_IF_INDEX && !cpb_if_reportable (vnm, sw))
    return -1;

  if (p->kind == CPB_K_OSI)
    {
      if (sw == CPB_ANY_SW_IF_INDEX)
	return -1;
      l2 = 1;
      clib_memcpy (dmac, p->dst_mac, 6);
    }
  else
    {
      if ((data[0] >> 4) == 6)
	{
	  ip6_header_t *ip6 = (ip6_header_t *) data;
	  if (dlen < sizeof (*ip6))
	    return -1;
	  is_ip6 = 1;
	  if (ip6_address_is_zero (&ip6->src_address))
	    {
	      u32 o = cpb_resolve_out_sw (sw, 1, &ip6->dst_address, p->table_id);
	      ip6_address_t *a =
		o == ~0 ? 0 : ip6_interface_first_address (&ip6_main, o);
	      if (a)
		{
		  ip6->src_address = *a;
		  src6_filled = 1;
		}
	    }
	  if (ip6_address_is_multicast (&ip6->dst_address) &&
	      sw != CPB_ANY_SW_IF_INDEX)
	    {
	      l2 = 1;
	      dmac[0] = 0x33;
	      dmac[1] = 0x33;
	      clib_memcpy (dmac + 2, &ip6->dst_address.as_u8[12], 4);
	    }
	}
      else
	{
	  ip4_header_t *ip4 = (ip4_header_t *) data;
	  if (dlen < sizeof (*ip4))
	    return -1;
	  if (ip4->src_address.as_u32 == 0)
	    {
	      u32 o = cpb_resolve_out_sw (sw, 0, &ip4->dst_address, p->table_id);
	      ip4_address_t *a =
		o == ~0 ? 0 : ip4_interface_first_address (&ip4_main, o, 0);
	      if (a)
		{
		  ip4->src_address = *a;
		  ip4->checksum = 0;
		}
	    }
	  if (ip4->checksum == 0)
	    ip4->checksum = ip4_header_checksum (ip4);
	  if (sw != CPB_ANY_SW_IF_INDEX &&
	      (ip4_address_is_multicast (&ip4->dst_address) ||
	       ip4->dst_address.as_u32 == 0xffffffff))
	    {
	      l2 = 1;
	      if (ip4->dst_address.as_u32 == 0xffffffff)
		clib_memset (dmac, 0xff, 6);
	      else
		{
		  u32 g = clib_net_to_host_u32 (ip4->dst_address.as_u32);
		  dmac[0] = 0x01;
		  dmac[1] = 0x00;
		  dmac[2] = 0x5e;
		  dmac[3] = (g >> 16) & 0x7f;
		  dmac[4] = (g >> 8) & 0xff;
		  dmac[5] = g & 0xff;
		}
	    }
	}
    }

  if (vlib_buffer_add_data (vm, &bi, data, dlen))
    return -1;
  b = vlib_get_buffer (vm, bi);
  b->flags |= VNET_BUFFER_F_LOCALLY_ORIGINATED;
  if (is_ip6 && p->kind != CPB_K_OSI)
    {
      /* IPv6 UDP 校验和必填：源地址可能刚由本插件补上，这里统一计算 */
      ip6_header_t *ip6 = vlib_buffer_get_current (b);
      if (ip6->protocol == IP_PROTOCOL_UDP &&
	  b->current_length >= sizeof (*ip6) + sizeof (udp_header_t))
	{
	  udp_header_t *u = (udp_header_t *) (ip6 + 1);
	  int bogus = 0;
	  u->checksum = 0;
	  u->checksum = ip6_tcp_udp_icmp_compute_checksum (vm, b, ip6, &bogus);
	  if (u->checksum == 0)
	    u->checksum = 0xffff;
	}
      else if (src6_filled)
	{
	  /* 其它带伪首部校验和的协议：源地址是本插件刚补的，应用层按 :: 算的校验和不对，重算。
	   * 校验和字段位置：ICMPv6 在第 2 字节，OSPFv3 在第 12 字节 */
	  u32 off = ip6->protocol == IP_PROTOCOL_ICMP6 ? 2 :
		    ip6->protocol == IP_PROTOCOL_OSPF	   ? 12 :
							     ~0u;
	  if (off != ~0u && b->current_length >= sizeof (*ip6) + off + 2)
	    {
	      u16 *ck = (u16 *) ((u8 *) (ip6 + 1) + off);
	      int bogus = 0;
	      *ck = 0;
	      *ck = ip6_tcp_udp_icmp_compute_checksum (vm, b, ip6, &bogus);
	    }
	}
    }
  vnet_buffer (b)->sw_if_index[VLIB_RX] =
    sw == CPB_ANY_SW_IF_INDEX ? 0 : sw;

  if (l2)
    {
      u8 *rw = vnet_build_rewrite_for_sw_interface (
	vnm, sw, is_ip6 ? VNET_LINK_IP6 : VNET_LINK_IP4, dmac);
      u32 rwlen = vec_len (rw);
      if (!rw || rwlen < 14)
	{
	  vec_free (rw);
	  vlib_buffer_free_one (vm, bi);
	  return -1;
	}
      if (p->kind == CPB_K_OSI)
	{
	  /* 802.3：类型字段换成长度。子接口时 rewrite 里已带 802.1Q 标签。 */
	  u16 l = clib_host_to_net_u16 ((u16) dlen);
	  clib_memcpy (rw + rwlen - 2, &l, 2);
	}
      vlib_buffer_advance (b, -(word) rwlen);
      clib_memcpy (vlib_buffer_get_current (b), rw, rwlen);
      vec_free (rw);
      vnet_buffer (b)->sw_if_index[VLIB_TX] = sw;
      next_node = cm->interface_output_node;
    }
  else
    {
      u32 fib = ~0;
      if (sw == CPB_ANY_SW_IF_INDEX && p->table_id)
	fib = fib_table_find (is_ip6 ? FIB_PROTOCOL_IP6 : FIB_PROTOCOL_IP4,
			      p->table_id);
      vnet_buffer (b)->sw_if_index[VLIB_TX] = fib;
      next_node = is_ip6 ? cm->ip6_lookup_node : cm->ip4_lookup_node;
    }

  f = vlib_get_frame_to_node (vm, next_node);
  to = vlib_frame_vector_args (f);
  to[0] = bi;
  f->n_vectors = 1;
  vlib_put_frame_to_node (vm, next_node, f);
  return 0;
}

static void
cpb_drain_tx (vlib_main_t *vm)
{
  cpb_main_t *cm = &cpb_main;
  u8 **m;
  vec_foreach (m, cm->tx_queue)
    {
      if (cpb_tx_one (vm, *m) < 0)
	cm->tx_errors++;
      vec_free (*m);
    }
  vec_reset_length (cm->tx_queue);
}

/* ------------------------------------------------------------------ */
/* 后台进程：监听、接口扫描、发包 */

static uword
cpb_process (vlib_main_t *vm, vlib_node_runtime_t *rt, vlib_frame_t *f)
{
  cpb_main_t *cm = &cpb_main;
  uword *event_data = 0;
  clib_error_t *err = cpb_listen ();
  if (err)
    clib_error_report (err);

  while (1)
    {
      vlib_process_wait_for_event_or_clock (vm, cm->rescan_soon ? 0.25 : 1.0);
      cm->rescan_soon = 0;
      uword ev = vlib_process_get_events (vm, &event_data);
      vec_reset_length (event_data);
      if (ev == CPB_EV_TX || vec_len (cm->tx_queue))
	cpb_drain_tx (vm);
      cpb_scan_interfaces ();
      if (vec_len (cm->tx_queue))
	cpb_drain_tx (vm);
    }
  return 0;
}

VLIB_REGISTER_NODE (cpb_process_node, static) = {
  .function = cpb_process,
  .type = VLIB_NODE_TYPE_PROCESS,
  .name = "cpbridge-process",
  .process_log2_n_stack_bytes = 18,
};

/* ------------------------------------------------------------------ */
/* punt 节点：把截获的协议报文按订阅送给客户端 */

static int
cpb_reg_match (struct cpb_register *r, u8 kind, u8 af, u8 proto, u16 port,
	       u32 sw)
{
  if (r->kind != kind)
    return 0;
  if (r->sw_if_index != CPB_ANY_SW_IF_INDEX && r->sw_if_index != sw)
    return 0;
  switch (kind)
    {
    case CPB_K_IP_PROTO:
      return r->af == af && r->proto == proto;
    case CPB_K_UDP_PORT:
      return r->af == af && r->port == port;
    case CPB_K_OSI:
      return 1;
    }
  return 0;
}

always_inline uword
cpb_punt_inline (vlib_main_t *vm, vlib_node_runtime_t *node,
		 vlib_frame_t *frame, u8 kind, u8 is_ip6)
{
  cpb_main_t *cm = &cpb_main;
  u32 *from = vlib_frame_vector_args (frame);
  u32 n = frame->n_vectors, i;
  static u8 *flat;

  for (i = 0; i < n; i++)
    {
      vlib_buffer_t *b = vlib_get_buffer (vm, from[i]);
      u32 sw = vnet_buffer (b)->sw_if_index[VLIB_RX];
      struct cpb_pkt meta = {.sw_if_index = sw, .kind = kind };
      u8 proto = 0, delivered = 0;
      u16 port = 0;
      i16 start;
      u32 total;
      cpb_client_t *c;

      /* 找到要上送的起点：IP 类从 IP 头开始，OSI 从 LLC 开始 */
      if (kind == CPB_K_OSI)
	start = b->current_data - 3;
      else if (b->flags & VNET_BUFFER_F_L3_HDR_OFFSET_VALID)
	start = vnet_buffer (b)->l3_hdr_offset;
      else if (kind == CPB_K_UDP_PORT)
	start = b->current_data - sizeof (udp_header_t) -
		(is_ip6 ? sizeof (ip6_header_t) : sizeof (ip4_header_t));
      else
	start = b->current_data;

      if (b->flags & VNET_BUFFER_F_L2_HDR_OFFSET_VALID)
	{
	  ethernet_header_t *eh =
	    (ethernet_header_t *) (b->data + vnet_buffer (b)->l2_hdr_offset);
	  clib_memcpy (meta.dst_mac, eh->dst_address, 6);
	  clib_memcpy (meta.src_mac, eh->src_address, 6);
	}

      total = (b->current_data - start) + vlib_buffer_length_in_chain (vm, b);
      vec_reset_length (flat);
      vec_add (flat, b->data + start, b->current_data - start);
      {
	vlib_buffer_t *cb = b;
	while (1)
	  {
	    vec_add (flat, vlib_buffer_get_current (cb), cb->current_length);
	    if (!(cb->flags & VLIB_BUFFER_NEXT_PRESENT))
	      break;
	    cb = vlib_get_buffer (vm, cb->next_buffer);
	  }
      }
      ASSERT (vec_len (flat) == total);

      if (kind != CPB_K_OSI)
	{
	  if (is_ip6)
	    {
	      ip6_header_t *ip6 = (ip6_header_t *) flat;
	      meta.af = CPB_AF_IP6;
	      proto = ip6->protocol;
	      if (kind == CPB_K_UDP_PORT && vec_len (flat) >= 48)
		port = clib_net_to_host_u16 (((udp_header_t *) (ip6 + 1))->dst_port);
	    }
	  else
	    {
	      ip4_header_t *ip4 = (ip4_header_t *) flat;
	      meta.af = CPB_AF_IP4;
	      proto = ip4->protocol;
	      if (kind == CPB_K_UDP_PORT)
		{
		  u32 hl = ip4_header_bytes (ip4);
		  if (vec_len (flat) >= hl + sizeof (udp_header_t))
		    port = clib_net_to_host_u16 (((udp_header_t *) (flat + hl))->dst_port);
		}
	    }
	}
      meta.table_id = fib_table_get_table_id_for_sw_if_index (
	is_ip6 ? FIB_PROTOCOL_IP6 : FIB_PROTOCOL_IP4, sw);

      pool_foreach (c, cm->clients)
	{
	  struct cpb_register *r;
	  if (!c->hello_done || c->dead)
	    continue;
	  vec_foreach (r, c->regs)
	    {
	      if (cpb_reg_match (r, kind, meta.af, proto, port, sw))
		{
		  if (cpb_send (c, CPB_PKT_RX, &meta, sizeof (meta), flat,
				vec_len (flat)) == 0)
		    c->punt_sent++;
		  else
		    c->punt_drops++;
		  delivered = 1;
		  break;
		}
	    }
	}
      if (!delivered)
	cm->punt_no_listener++;
    }

  vlib_buffer_free (vm, from, n);
  return n;
}

#define CPB_PUNT_NODE(fn, reg, nm, kind, v6)                                 \
  static uword fn (vlib_main_t *vm, vlib_node_runtime_t *node,               \
		   vlib_frame_t *frame)                                      \
  {                                                                          \
    return cpb_punt_inline (vm, node, frame, kind, v6);                      \
  }                                                                          \
  VLIB_REGISTER_NODE (reg, static) = {                                       \
    .function = fn,                                                          \
    .name = nm,                                                              \
    .vector_size = sizeof (u32),                                             \
    .type = VLIB_NODE_TYPE_INTERNAL,                                         \
    .n_next_nodes = 1,                                                       \
    .next_nodes = { [0] = "error-drop" },                                    \
  };

CPB_PUNT_NODE (cpb_ip4_proto_fn, cpb_ip4_proto_node, "cpbridge-ip4-proto",
	       CPB_K_IP_PROTO, 0)
CPB_PUNT_NODE (cpb_ip6_proto_fn, cpb_ip6_proto_node, "cpbridge-ip6-proto",
	       CPB_K_IP_PROTO, 1)
CPB_PUNT_NODE (cpb_udp4_fn, cpb_udp4_node, "cpbridge-udp4", CPB_K_UDP_PORT, 0)
CPB_PUNT_NODE (cpb_udp6_fn, cpb_udp6_node, "cpbridge-udp6", CPB_K_UDP_PORT, 1)
CPB_PUNT_NODE (cpb_osi_fn, cpb_osi_node, "cpbridge-osi", CPB_K_OSI, 0)

/* ------------------------------------------------------------------ */
/* CLI：show cpbridge */

static clib_error_t *
cpb_show (vlib_main_t *vm, unformat_input_t *in, vlib_cli_command_t *cmd)
{
  cpb_main_t *cm = &cpb_main;
  cpb_client_t *c;
  cpb_if_cache_t *e;

  vlib_cli_output (vm, "socket %s  punt-no-listener %llu  tx-errors %llu",
		   cm->socket_path, cm->punt_no_listener, cm->tx_errors);
  pool_foreach (c, cm->clients)
    {
      struct cpb_register *r;
      vlib_cli_output (vm,
		       "client %v role %u fd %d msgs %llu punt %llu drop %llu tx %llu",
		       c->name, c->role, c->fd, c->rx_msgs, c->punt_sent,
		       c->punt_drops, c->tx_pkts);
      vec_foreach (r, c->regs)
	vlib_cli_output (vm, "  reg kind %u af %u proto %u port %u if %d",
			 r->kind, r->af, r->proto, r->port,
			 (int) r->sw_if_index);
    }
  vec_foreach (e, cm->ifs)
    {
      if (e->valid)
	vlib_cli_output (vm, "if %u %s (%s) flags 0x%x mtu %u mac %U",
			 e->info.sw_if_index, e->info.name, e->info.vpp_name,
			 e->info.flags, e->info.mtu, format_ethernet_address,
			 e->info.mac);
    }
  return 0;
}

VLIB_CLI_COMMAND (cpb_show_cmd, static) = {
  .path = "show cpbridge",
  .short_help = "show cpbridge",
  .function = cpb_show,
};

/* ------------------------------------------------------------------ */

static clib_error_t *
cpb_config (vlib_main_t *vm, unformat_input_t *input)
{
  cpb_main_t *cm = &cpb_main;
  u8 *path = 0;
  while (unformat_check_input (input) != UNFORMAT_END_OF_INPUT)
    {
      if (unformat (input, "socket-name %s", &path))
	{
	  vec_free (cm->socket_path);
	  cm->socket_path = format (0, "%v%c", path, 0);
	  vec_free (path);
	}
      else
	return clib_error_return (0, "unknown input '%U'",
				  format_unformat_error, input);
    }
  return 0;
}
VLIB_CONFIG_FUNCTION (cpb_config, "cpbridge");

static clib_error_t *
cpb_init (vlib_main_t *vm)
{
  cpb_main_t *cm = &cpb_main;
  cm->listen_fd = -1;
  cm->process_node_index = cpb_process_node.index;
  cm->node_ip4_proto = cpb_ip4_proto_node.index;
  cm->node_ip6_proto = cpb_ip6_proto_node.index;
  cm->node_udp4 = cpb_udp4_node.index;
  cm->node_udp6 = cpb_udp6_node.index;
  cm->node_osi = cpb_osi_node.index;
  cm->interface_output_node =
    vlib_get_node_by_name (vm, (u8 *) "interface-output")->index;
  cm->ip4_lookup_node = vlib_get_node_by_name (vm, (u8 *) "ip4-lookup")->index;
  cm->ip6_lookup_node = vlib_get_node_by_name (vm, (u8 *) "ip6-lookup")->index;
  cm->hooked_ip4_proto = hash_create (0, sizeof (uword));
  cm->hooked_ip6_proto = hash_create (0, sizeof (uword));
  cm->hooked_udp4 = hash_create (0, sizeof (uword));
  cm->hooked_udp6 = hash_create (0, sizeof (uword));
  vec_validate (cm->rxbuf, CPB_MAX_MSG);
  return 0;
}

VLIB_INIT_FUNCTION (cpb_init);

VLIB_PLUGIN_REGISTER () = {
  .version = VPP_BUILD_VER,
  .description = "cpbridge: FRR control plane <-> VPP data plane bridge",
};
