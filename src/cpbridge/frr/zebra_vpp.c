/*
 * zebra_vpp：让 zebra 以 VPP 为数据面。
 *
 * 1. 接口：不再依赖 netlink 发现。连接 VPP cpbridge 插件的 unix socket，
 *    按 VPP 上报的接口名/状态/MAC/MTU 在 zebra 里创建、更新、删除接口。
 *    FRR ifindex = sw_if_index + CPB_IFINDEX_BASE。
 * 2. 表项：注册 PRE_KERNEL 的 dplane provider。路由、接口地址改为调 VPP
 *    二进制 API 下发，成功后给 ctx 打 skip_kernel，内核 provider 不再写 netlink。
 *    地址装好后，按内核通告的同一条路径（INTF_ADDR_ADD）回送 zebra，生成直连路由。
 * 3. 接口管理状态：zebra 的 shutdown / no shutdown 经 zebra_if_admin_flags 钩子
 *    （见 frr_patches/0001）改为 VPP sw_interface_set_flags。
 *
 * 加载：zebra -M vpp
 * 环境变量：
 *   CPB_SOCKET      cpbridge 插件监听的 socket（默认 /run/vpp/cpbridge.sock）
 *   VPP_API_SOCKET  VPP 二进制 API socket（默认 /run/vpp/api.sock）
 */

#include "config.h"
#include "lib/zebra.h"
#include "lib/libfrr.h"
#include "lib/if.h"
#include "lib/prefix.h"
#include "lib/nexthop.h"
#include "lib/nexthop_group.h"
#include "lib/thread.h"
#include "lib/log.h"
#include "lib/network.h"

#include "zebra/zebra_router.h"
#include "zebra/zebra_dplane.h"
#include "zebra/zebra_ns.h"
#include "zebra/zebra_vrf.h"
#include "zebra/interface.h"
#include "zebra/ioctl.h"
#include "zebra/rib.h"
#include "zebra/debug.h"
#include "zebra/zebra_ptm.h"
#include "zebra/connected.h"
#include <linux/if.h>

#include "cpbridge_proto.h"
#include "vppapi.h"
#include "zebra_vpp.h"

#define ZVPP_RECONNECT_SEC 1

static struct zebra_dplane_provider *zvpp_prov;
static char zvpp_cpb_path[108] = "/run/vpp/cpbridge.sock";
static char zvpp_api_path[108] = "/run/vpp/api.sock";
static int zvpp_fd = -1;
static struct thread *t_read, *t_connect;
static uint8_t zvpp_rxbuf[CPB_MAX_MSG];

/* 统计，show 时用（写入在 dplane 线程，读取在主线程，只是计数） */
static _Atomic uint64_t st_route_ok, st_route_fail, st_addr_ok, st_addr_fail,
	st_if_events;

static void zvpp_connect(struct thread *t);

static bool zvpp_ifindex_is_vpp(ifindex_t ifindex)
{
	return ifindex != IFINDEX_INTERNAL && CPB_IFINDEX_IS_VPP((uint32_t)ifindex);
}

/* ------------------------------------------------------------------ */
/* 主线程：接口事件 */

static uint64_t zvpp_flags(const struct cpb_if *ci)
{
	uint64_t f;

	if (ci->flags & CPB_IF_F_LOOPBACK)
		f = IFF_LOOPBACK;
	else if (ci->flags & CPB_IF_F_P2P)
		f = IFF_POINTOPOINT | IFF_MULTICAST;
	else
		f = IFF_BROADCAST | IFF_MULTICAST;
	if (ci->flags & CPB_IF_F_ADMIN_UP) {
		f |= IFF_UP;
		if ((ci->flags & CPB_IF_F_LINK_UP) ||
		    (ci->flags & CPB_IF_F_LOOPBACK))
			f |= IFF_RUNNING | IFF_LOWER_UP;
	}
	return f;
}

static void zvpp_set_attrs(struct interface *ifp, const struct cpb_if *ci)
{
	int i;

	ifp->mtu = ifp->mtu6 = ci->mtu ? ci->mtu : 1500;
	ifp->metric = 0;
	ifp->speed = ci->speed_kbps / 1000;
	ifp->ll_type = (ci->flags & CPB_IF_F_LOOPBACK) ? ZEBRA_LLT_LOOPBACK
						     : ZEBRA_LLT_ETHER;
	memcpy(ifp->hw_addr, ci->mac, 6);
	ifp->hw_addr_len = 6;
	for (i = 0; i < 6 && !ci->mac[i]; i++)
		;
	if (i == 6)
		ifp->hw_addr_len = 0;
}

/* VPP 上报的 shutdown 状态与 zebra 配置不一致时，以 zebra 配置为准 */
static void zvpp_enforce_admin(struct interface *ifp, const struct cpb_if *ci)
{
	struct zebra_if *zif = ifp->info;
	int vpp_up = !!(ci->flags & CPB_IF_F_ADMIN_UP);

	if (!zif)
		return;
	if (zif->shutdown == IF_ZEBRA_DATA_ON && vpp_up)
		vppapi_if_admin(ci->sw_if_index, 0);
	else if (zif->shutdown == IF_ZEBRA_DATA_OFF && !vpp_up)
		vppapi_if_admin(ci->sw_if_index, 1);
}

/* IPv6 链路本地地址：内核会自动生成并通告，这里由 VPP 的 MAC 推出 EUI-64，
 * 同时写进 VPP 和 zebra（IS-IS/OSPFv3 的 IPv6 下一跳、ND 都依赖它）。 */
static void zvpp_link_local(struct interface *ifp, const struct cpb_if *ci)
{
	struct in6_addr ll = {};
	struct connected *c;
	struct listnode *node;
	int i, rv;

	if (ci->flags & CPB_IF_F_LOOPBACK)
		return;
	for (i = 0; i < 6 && !ci->mac[i]; i++)
		;
	if (i == 6)
		return;
	ll.s6_addr[0] = 0xfe;
	ll.s6_addr[1] = 0x80;
	ll.s6_addr[8] = ci->mac[0] ^ 0x02;
	ll.s6_addr[9] = ci->mac[1];
	ll.s6_addr[10] = ci->mac[2];
	ll.s6_addr[11] = 0xff;
	ll.s6_addr[12] = 0xfe;
	ll.s6_addr[13] = ci->mac[3];
	ll.s6_addr[14] = ci->mac[4];
	ll.s6_addr[15] = ci->mac[5];
	for (ALL_LIST_ELEMENTS_RO(ifp->connected, node, c))
		if (c->address->family == AF_INET6 &&
		    IPV6_ADDR_SAME(&c->address->u.prefix6, &ll))
			return;
	rv = vppapi_ip6_link_local(ci->sw_if_index, ll.s6_addr);
	if (rv) {
		/* 转发面没装上就不报给协议进程（否则 IGP 用一个收不到包的地址当下一跳）；
		 * 接口下次上报时再试 */
		zlog_warn("vpp: %s link-local: %s", ifp->name,
			  vppapi_strerror(rv));
		return;
	}
	connected_add_ipv6(ifp, 0, &ll, NULL, 64, NULL, 0);
}

/* 与内核删除接口的顺序一致：先置 down，再删除；否则 if_delete_update 会拒绝
 * （"still up while being deleted"），留下同一 ifindex 的两个接口对象。 */
static void zvpp_if_remove(struct interface *ifp)
{
	if (if_is_up(ifp) || if_is_operative(ifp)) {
		ifp->flags &= ~(IFF_UP | IFF_RUNNING | IFF_LOWER_UP);
		if_down(ifp);
	}
	if_delete_update(&ifp);
}

static void zvpp_if_update(const struct cpb_if *ci)
{
	struct zebra_ns *zns = zebra_ns_lookup(NS_DEFAULT);
	ifindex_t idx = CPB_SW_TO_IFINDEX(ci->sw_if_index);
	struct interface *ifp, *other;
	char name[INTERFACE_NAMSIZ];
	uint64_t nflags = zvpp_flags(ci);

	st_if_events++;
	strlcpy(name, ci->name, sizeof(name));
	if (!name[0])
		return;

	ifp = if_lookup_by_index_per_ns(zns, idx);
	if (ifp && strcmp(ifp->name, name)) {
		/* VPP 侧改了 tag（接口名）：按删除再新建处理 */
		zlog_info("vpp: interface sw_if_index %u renamed %s -> %s",
			  ci->sw_if_index, ifp->name, name);
		zvpp_if_remove(ifp);
		ifp = NULL;
	}

	if (!ifp || !CHECK_FLAG(ifp->status, ZEBRA_INTERFACE_ACTIVE)) {
		if (!ifp)
			ifp = if_get_by_name(name, VRF_DEFAULT, NULL);
		other = if_lookup_by_index_per_ns(zns, idx);
		if (other && other != ifp)
			zvpp_if_remove(other);
		if_set_index(ifp, idx);
		ifp->flags = nflags;
		ifp->ptm_status = ZEBRA_PTM_STATUS_UNKNOWN;
		zvpp_set_attrs(ifp, ci);
		zlog_info("vpp: interface %s add sw_if_index %u ifindex %u flags 0x%llx",
			  name, ci->sw_if_index, idx,
			  (unsigned long long)nflags);
		if_add_update(ifp);
		zvpp_enforce_admin(ifp, ci);
		zvpp_if_bind(ifp, ci->sw_if_index, ci->table_id);
		zvpp_link_local(ifp, ci);
		return;
	}

	zvpp_set_attrs(ifp, ci);
	zvpp_if_bind(ifp, ci->sw_if_index, ci->table_id);
	zvpp_link_local(ifp, ci);
	if (ifp->flags == nflags)
		return;

	if (if_is_no_ptm_operative(ifp)) {
		bool was_up = if_is_operative(ifp);

		ifp->flags = nflags;
		if (!if_is_no_ptm_operative(ifp)) {
			zlog_info("vpp: interface %s down", ifp->name);
			if_down(ifp);
			rib_update(RIB_UPDATE_KERNEL);
		} else if (if_is_operative(ifp)) {
			if_up(ifp, !was_up);
		}
	} else {
		ifp->flags = nflags;
		if (if_is_operative(ifp)) {
			zlog_info("vpp: interface %s up", ifp->name);
			if_up(ifp, true);
		}
	}
}

static void zvpp_if_delete(const struct cpb_if *ci)
{
	struct zebra_ns *zns = zebra_ns_lookup(NS_DEFAULT);
	struct interface *ifp =
		if_lookup_by_index_per_ns(zns, CPB_SW_TO_IFINDEX(ci->sw_if_index));

	st_if_events++;
	if (!ifp)
		return;
	zlog_info("vpp: interface %s deleted", ifp->name);
	zvpp_if_remove(ifp);
}

static void zvpp_close(void)
{
	THREAD_OFF(t_read);
	if (zvpp_fd >= 0)
		close(zvpp_fd);
	zvpp_fd = -1;
}

static void zvpp_lost(const char *why)
{
	struct zebra_ns *zns = zebra_ns_lookup(NS_DEFAULT);
	struct vrf *vrf;
	struct interface *ifp;

	zlog_warn("vpp: cpbridge connection lost (%s), retry in %ds", why,
		  ZVPP_RECONNECT_SEC);
	zvpp_close();
	if (getenv("NE_SUPERVISED")) {
		/* 数据面连接断了（VPP 重启 / 插件异常）：VPP 里的 VRF 表、接口地址、路由、SID 全没了，
		 * 而 zebra 的 RIB 没有变化，不会重新下发。与其在这里逐项补（容易漏），不如退出，由守护进程
		 * 整组重启路由协议进程：zebra 重新从 VPP 学接口、按配置重建 VRF，协议进程重新下发全部路由。 */
		zlog_err("vpp: forwarding-plane state lost, exiting for a full resync by the supervisor");
		exit(1);
	}
	/* 数据面没了：把 VPP 接口全部置 down，路由随之撤销 */
	RB_FOREACH (vrf, vrf_id_head, &vrfs_by_id) {
		FOR_ALL_INTERFACES (vrf, ifp) {
			if (!zvpp_ifindex_is_vpp(ifp->ifindex) ||
			    !if_is_operative(ifp))
				continue;
			ifp->flags &= ~(IFF_RUNNING | IFF_LOWER_UP | IFF_UP);
			if_down(ifp);
		}
	}
	(void)zns;
	thread_add_timer(zrouter.master, zvpp_connect, NULL,
			 ZVPP_RECONNECT_SEC, &t_connect);
}

static void zvpp_read(struct thread *t)
{
	for (;;) {
		ssize_t n = recv(zvpp_fd, zvpp_rxbuf, sizeof(zvpp_rxbuf),
				 MSG_DONTWAIT);
		struct cpb_hdr *h = (struct cpb_hdr *)zvpp_rxbuf;
		void *body = zvpp_rxbuf + sizeof(*h);

		if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK))
			break;
		if (n < 0 && errno == EINTR)
			continue;
		if (n <= 0) {
			zvpp_lost(n == 0 ? "closed" : safe_strerror(errno));
			return;
		}
		if ((size_t)n < sizeof(*h) || h->len != (uint32_t)n)
			continue;
		switch (h->type) {
		case CPB_IF_UPDATE:
			if (n >= (ssize_t)(sizeof(*h) + sizeof(struct cpb_if)))
				zvpp_if_update(body);
			break;
		case CPB_IF_DELETE:
			if (n >= (ssize_t)(sizeof(*h) + sizeof(struct cpb_if)))
				zvpp_if_delete(body);
			break;
		case CPB_IF_DUMP_DONE:
			zlog_info("vpp: initial interface dump done");
			break;
		default:
			break;
		}
	}
	thread_add_read(zrouter.master, zvpp_read, NULL, zvpp_fd, &t_read);
}

static void zvpp_connect(struct thread *t)
{
	struct sockaddr_un sun = {.sun_family = AF_UNIX};
	struct {
		struct cpb_hdr h;
		struct cpb_hello b;
	} hello = {};
	int fd, rv;

	if (!vppapi_is_connected()) {
		rv = vppapi_connect(zvpp_api_path, "frr-zebra");
		if (rv) {
			thread_add_timer(zrouter.master, zvpp_connect, NULL,
					 ZVPP_RECONNECT_SEC, &t_connect);
			return;
		}
		zlog_notice("vpp: binary API connected via %s", zvpp_api_path);
		zvpp_srv6_resync();
	}

	fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
	strlcpy(sun.sun_path, zvpp_cpb_path, sizeof(sun.sun_path));
	if (fd < 0 || connect(fd, (struct sockaddr *)&sun, sizeof(sun)) < 0) {
		if (fd >= 0)
			close(fd);
		thread_add_timer(zrouter.master, zvpp_connect, NULL,
				 ZVPP_RECONNECT_SEC, &t_connect);
		return;
	}
	hello.h.type = CPB_HELLO;
	hello.h.len = sizeof(hello);
	hello.b.version = CPB_VERSION;
	hello.b.role = CPB_ROLE_ZEBRA;
	strlcpy(hello.b.name, "zebra", sizeof(hello.b.name));
	if (send(fd, &hello, sizeof(hello), MSG_NOSIGNAL) != sizeof(hello)) {
		close(fd);
		thread_add_timer(zrouter.master, zvpp_connect, NULL,
				 ZVPP_RECONNECT_SEC, &t_connect);
		return;
	}
	set_nonblocking(fd);
	zvpp_fd = fd;
	zlog_notice("vpp: cpbridge connected via %s", zvpp_cpb_path);
	thread_add_read(zrouter.master, zvpp_read, NULL, zvpp_fd, &t_read);
}

/* 管理状态下发失败时的重试：按 zebra 配置（shutdown / no shutdown）再下一次，直到成功或接口没了 */
static void zvpp_admin_retry(struct thread *t)
{
	ifindex_t ifindex = (ifindex_t)(intptr_t)THREAD_ARG(t);
	struct zebra_ns *zns = zebra_ns_lookup(NS_DEFAULT);
	struct interface *ifp = if_lookup_by_index_per_ns(zns, ifindex);
	struct zebra_if *zif;
	int rv;

	if (!ifp || !(zif = ifp->info) || !zvpp_ifindex_is_vpp(ifindex))
		return;
	rv = vppapi_if_admin(CPB_IFINDEX_TO_SW(ifindex),
			     zif->shutdown == IF_ZEBRA_DATA_ON ? 0 : 1);
	if (rv)
		thread_add_timer(zrouter.master, zvpp_admin_retry,
				 (void *)(intptr_t)ifindex, 2, NULL);
	else
		zlog_info("vpp: %s admin state applied after retry", ifp->name);
}

/* shutdown / no shutdown：改 VPP 的管理状态，结果由 cpbridge 回报 */
static int zvpp_admin_flags(struct interface *ifp, uint64_t flags, bool set)
{
	int rv;

	if (!zvpp_ifindex_is_vpp(ifp->ifindex))
		return 0;
	if (!(flags & IFF_UP)) {
		/* 组播等标志：只是 zebra 内部记账 */
		if (set)
			ifp->flags |= flags;
		else
			ifp->flags &= ~flags;
		return 1;
	}
	rv = vppapi_if_admin(CPB_IFINDEX_TO_SW(ifp->ifindex), set ? 1 : 0);
	if (rv) {
		/* 钩子只能表示“已接管”，不能回错误（否则落到内核 ioctl）：转发面没改成就定时重试，
		 * 保证 VPP 的管理状态最终与配置一致 */
		zlog_warn("vpp: set %s admin %s failed: %s, will retry", ifp->name,
			  set ? "up" : "down", vppapi_strerror(rv));
		thread_add_timer(zrouter.master, zvpp_admin_retry,
				 (void *)(intptr_t)ifp->ifindex, 1, NULL);
	}
	return 1;
}

/* ------------------------------------------------------------------ */
/* dplane 线程：表项下发 */

static uint32_t zvpp_table(uint32_t table)
{
	/* Linux 主表 254 对应 VPP 全局表 0 */
	if (table == 254 || table == 0)
		return 0;
	return table;
}

static int zvpp_route(struct zebra_dplane_ctx *ctx, bool add)
{
	const struct prefix *p = dplane_ctx_get_dest(ctx);
	const struct nexthop_group *ng = dplane_ctx_get_ng(ctx);
	struct vppapi_path paths[64];
	struct nexthop *nh;
	uint32_t table = dplane_ctx_get_table(ctx);
	int af, n = 0, rv;
	bool has_srv6 = false;

	if (table == 255)
		return 0;
	/* SRv6：本端 SID 与 VPN 封装路由 */
	if (zvpp_srv6_route(ctx, add, &rv))
		return rv;
	if (p->family == AF_INET)
		af = VPPAPI_AF_IP4;
	else if (p->family == AF_INET6)
		af = VPPAPI_AF_IP6;
	else
		return 0;
	/* 链路本地前缀由 VPP 自己管理 */
	if (af == VPPAPI_AF_IP6 && IN6_IS_ADDR_LINKLOCAL(&p->u.prefix6))
		return 0;
	table = zvpp_table(table);

	if (add && ng) {
		for (ALL_NEXTHOPS_PTR(ng, nh)) {
			struct vppapi_path *vp;

			if (n >= (int)array_size(paths))
				break;
			if (CHECK_FLAG(nh->flags, NEXTHOP_FLAG_RECURSIVE) ||
			    !NEXTHOP_IS_ACTIVE(nh->flags))
				continue;
			if (nh->nh_srv6) {
				has_srv6 = true;
				continue;
			}
			vp = &paths[n];
			memset(vp, 0, sizeof(*vp));
			vp->sw_if_index = 0xffffffff;
			if (nh->vrf_id != dplane_ctx_get_vrf(ctx)) {
				struct zebra_vrf *nzv =
					zebra_vrf_lookup_by_id(nh->vrf_id);

				if (nzv) {
					vp->has_nh_table = 1;
					vp->nh_table = zvpp_table(nzv->table_id);
				}
			}
			vp->weight = nh->weight ? nh->weight : 1;
			if (nh->ifindex && zvpp_ifindex_is_vpp(nh->ifindex))
				vp->sw_if_index = CPB_IFINDEX_TO_SW(nh->ifindex);
			switch (nh->type) {
			case NEXTHOP_TYPE_BLACKHOLE:
				vp->drop = 1;
				break;
			case NEXTHOP_TYPE_IFINDEX:
				if (vp->sw_if_index == 0xffffffff)
					continue; /* 非 VPP 接口（如 lo） */
				break;
			case NEXTHOP_TYPE_IPV4:
			case NEXTHOP_TYPE_IPV4_IFINDEX:
				vp->af = VPPAPI_AF_IP4;
				memcpy(vp->addr, &nh->gate.ipv4, 4);
				break;
			case NEXTHOP_TYPE_IPV6:
			case NEXTHOP_TYPE_IPV6_IFINDEX:
				vp->af = VPPAPI_AF_IP6;
				memcpy(vp->addr, &nh->gate.ipv6, 16);
				break;
			}
			if (nh->nh_label) {
				int i;
				vp->n_labels = MIN(nh->nh_label->num_labels, 8);
				for (i = 0; i < vp->n_labels; i++)
					vp->labels[i] = nh->nh_label->label[i];
			}
			n++;
		}
		if (n == 0) {
			if (has_srv6)
				zlog_info("vpp: %pFX: SRv6 encap nexthops are programmed by the SRv6 manager, skipped",
					  p);
			/* 没有可下到 VPP 的路径：确保 VPP 里没有残留 */
			add = false;
		}
	}

	if (table && add)
		vppapi_table(1, af, table);
	rv = vppapi_route(add, table, af, (const uint8_t *)&p->u.prefix,
			  p->prefixlen, paths, n);
	/* 删除一条 VPP 里本来没有的路由，不算失败 */
	if (!add && rv > 0)
		rv = 0;
	if (rv)
		zlog_warn("vpp: route %s %pFX table %u: %s",
			  add ? "add" : "del", p, table, vppapi_strerror(rv));
	return rv;
}

static void zvpp_addr_notify(struct zebra_dplane_ctx *ctx, bool add)
{
	struct zebra_dplane_ctx *n = dplane_ctx_alloc();

	dplane_ctx_set_op(n, add ? DPLANE_OP_INTF_ADDR_ADD
				 : DPLANE_OP_INTF_ADDR_DEL);
	dplane_ctx_set_ifindex(n, dplane_ctx_get_ifindex(ctx));
	dplane_ctx_set_ns_id(n, dplane_ctx_get_ns_id(ctx));
	dplane_ctx_set_intf_addr(n, dplane_ctx_get_intf_addr(ctx));
	if (dplane_ctx_intf_is_connected(ctx)) {
		dplane_ctx_set_intf_dest(n, dplane_ctx_get_intf_dest(ctx));
		dplane_ctx_intf_set_connected(n);
	}
	dplane_provider_enqueue_to_zebra(n);
}

static int zvpp_addr(struct zebra_dplane_ctx *ctx, bool add)
{
	const struct prefix *p = dplane_ctx_get_intf_addr(ctx);
	ifindex_t ifindex = dplane_ctx_get_ifindex(ctx);
	int rv;

	if (!zvpp_ifindex_is_vpp(ifindex))
		return -1;
	rv = vppapi_addr(add, CPB_IFINDEX_TO_SW(ifindex),
			 p->family == AF_INET6 ? VPPAPI_AF_IP6 : VPPAPI_AF_IP4,
			 (const uint8_t *)&p->u.prefix, p->prefixlen);
	/* 重复添加 / 删除不存在：视为成功，保持幂等 */
	if (rv > 0)
		rv = 0;
	if (rv) {
		zlog_warn("vpp: address %s %pFX ifindex %u: %s",
			  add ? "add" : "del", p, ifindex, vppapi_strerror(rv));
		return rv;
	}
	zvpp_addr_notify(ctx, add);
	return 0;
}

static int zvpp_process(struct zebra_dplane_provider *prov)
{
	int counter, limit = dplane_provider_get_work_limit(prov);
	struct zebra_dplane_ctx *ctx;

	for (counter = 0; counter < limit; counter++) {
		int rv = 0;
		bool handled = true;

		ctx = dplane_provider_dequeue_in_ctx(prov);
		if (!ctx)
			break;

		switch (dplane_ctx_get_op(ctx)) {
		case DPLANE_OP_ROUTE_INSTALL:
		case DPLANE_OP_ROUTE_UPDATE:
			rv = zvpp_route(ctx, true);
			rv ? st_route_fail++ : st_route_ok++;
			break;
		case DPLANE_OP_ROUTE_DELETE:
			rv = zvpp_route(ctx, false);
			rv ? st_route_fail++ : st_route_ok++;
			break;
		case DPLANE_OP_ADDR_INSTALL:
			rv = zvpp_addr(ctx, true);
			rv ? st_addr_fail++ : st_addr_ok++;
			break;
		case DPLANE_OP_ADDR_UNINSTALL:
			rv = zvpp_addr(ctx, false);
			rv ? st_addr_fail++ : st_addr_ok++;
			break;
		/* 下一跳组：路由消息里已带完整路径，VPP 侧不单独建对象 */
		case DPLANE_OP_NH_INSTALL:
		case DPLANE_OP_NH_UPDATE:
		case DPLANE_OP_NH_DELETE:
		/* 邻居与 MAC：VPP 自己做 ARP/ND */
		case DPLANE_OP_NEIGH_INSTALL:
		case DPLANE_OP_NEIGH_UPDATE:
		case DPLANE_OP_NEIGH_DELETE:
		case DPLANE_OP_NEIGH_DISCOVER:
		case DPLANE_OP_NEIGH_IP_INSTALL:
		case DPLANE_OP_NEIGH_IP_DELETE:
			break;
		default:
			handled = false;
			break;
		}

		if (handled) {
			if (rv == 0) {
				dplane_ctx_set_status(ctx,
						      ZEBRA_DPLANE_REQUEST_SUCCESS);
				dplane_ctx_set_skip_kernel(ctx);
			} else {
				dplane_ctx_set_status(ctx,
						      ZEBRA_DPLANE_REQUEST_FAILURE);
				dplane_ctx_set_skip_kernel(ctx);
			}
		}
		dplane_provider_enqueue_out_ctx(prov, ctx);
	}
	if (counter >= limit)
		dplane_provider_work_ready();
	return 0;
}

static int zvpp_start(struct zebra_dplane_provider *prov)
{
	return 0;
}

static int zvpp_fini(struct zebra_dplane_provider *prov, bool early)
{
	if (!early)
		vppapi_disconnect();
	return 0;
}

static int zvpp_late_init(struct thread_master *tm)
{
	const char *e;

	if ((e = getenv("CPB_SOCKET")) && *e)
		strlcpy(zvpp_cpb_path, e, sizeof(zvpp_cpb_path));
	if ((e = getenv("VPP_API_SOCKET")) && *e)
		strlcpy(zvpp_api_path, e, sizeof(zvpp_api_path));

	dplane_provider_register("vpp", DPLANE_PRIO_PRE_KERNEL,
				 DPLANE_PROV_FLAGS_DEFAULT, zvpp_start,
				 zvpp_process, zvpp_fini, NULL, &zvpp_prov);
	hook_register(zebra_if_admin_flags, zvpp_admin_flags);
	zlog_notice("vpp: dataplane module loaded, cpbridge %s, api %s",
		    zvpp_cpb_path, zvpp_api_path);
	thread_add_event(tm, zvpp_connect, NULL, 0, &t_connect);
	zvpp_srv6_init();
	return 0;
}

static int zvpp_module_init(void)
{
	hook_register(frr_late_init, zvpp_late_init);
	return 0;
}

FRR_MODULE_SETUP(.name = "zebra_vpp", .version = "1.0",
		 .description = "zebra dataplane: VPP via cpbridge + binary API",
		 .init = zvpp_module_init, );
