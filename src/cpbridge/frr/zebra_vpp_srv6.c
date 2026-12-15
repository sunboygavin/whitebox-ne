/*
 * zebra_vpp：VRF 与 SRv6（L3VPN / L3EVPN over SRv6 BE/TE）。
 *
 * 一、VRF
 *   控制面 netns 里没有内核 VRF 设备，VRF 由本模块按配置文件直接在 zebra 里
 *   创建（等价于内核上报一个 vrf 设备）：vrf_id = ZV_VRF_ID_BASE + 表号，
 *   同时在 VPP 建同号的 ip4/ip6 表。接口归属以 VPP 为准：VPP 接口所在的
 *   FIB 表号（cpbridge 上报的 table_id）对应哪个 VRF，zebra 就把接口挪进去。
 *
 * 二、SRv6 Endpoint（本端 SID）
 *   1. BGP 为 VRF 分配的 SID（sid vpn export auto）：zebra 下发
 *      seg6local 路由（End.DT4/End.DT6 + VRF 表号），本模块转成
 *      VPP sr localsid，解封装后查 VRF 对应的 VPP 表。
 *   2. 静态 SID（如 P 节点的 End）：来自配置文件 local-sid 行。
 *
 * 三、SRv6 Headend（VPN 路由的封装）
 *   BGP 装进 VRF 的路由，下一跳是远端 PE 的 IPv6 地址并带 seg6 SID。
 *   本模块把每个下一跳换成段列表：
 *     BE：[VPN SID]
 *     TE：[SRv6-TE policy 的段列表..., VPN SID]（按 颜色+端点 匹配 policy）
 *   相同段列表集合共用一个 VPP SR policy（H.Encaps，自动分配 BSID），
 *   路由前缀用 sr steer l3 引流到该 policy。多个下一跳即多条段列表（ECMP）。
 *   TE policy 的段列表以首个 SID 在 zebra RIB 中可达为有效；最高优先级的
 *   候选路径没有有效段列表时用次优先级，全部无效时按 VRF 模式回退 BE。
 *
 * 配置文件（ZVPP_CONF，由网元管理面按华为配置生成，每秒检查一次修改时间）：
 *   encap-source <ipv6>
 *   bsid-prefix <ipv6>            自动分配 BSID 的前缀（/96），默认 fdff:ffff:ffff::
 *   vrf <名称> table <表号> [mode te|be|te-be] [color <颜色>]
 *   local-sid <ipv6> end [psp]
 *   local-sid <ipv6> end-x <下一跳 ipv6> <接口名> [psp]
 *   local-sid <ipv6> end-dt4 <表号> | end-dt6 <表号>
 *   policy <名称> color <颜色> endpoint <ipv6> [bsid <ipv6>]
 *   candidate <policy 名称> preference <优先级> segments <sid>[,<sid>...] [weight <w>]
 * 状态文件（ZVPP_STATUS，JSON）：policy、段列表有效性、引流路由、SID，
 *   供管理面 display 使用。
 */

#include "config.h"
#include "lib/zebra.h"
#include "lib/libfrr.h"
#include "lib/if.h"
#include "lib/vrf.h"
#include "lib/prefix.h"
#include "lib/nexthop.h"
#include "lib/nexthop_group.h"
#include "lib/thread.h"
#include "lib/log.h"
#include "lib/srv6.h"

#include "zebra/zebra_router.h"
#include "zebra/zebra_dplane.h"
#include "zebra/zebra_ns.h"
#include "zebra/zebra_vrf.h"
#include "zebra/interface.h"
#include "zebra/rib.h"
#include <pthread.h>
#include <sys/stat.h>
#include <linux/if.h>

#include "cpbridge_proto.h"
#include "vppapi.h"
#include "zebra_vpp.h"

#define ZV_MAX_SL 8
#define ZV_MAX_CP 4
#define ZV_MAX_NH 16

enum zv_mode { ZV_MODE_TE_BE = 0, ZV_MODE_TE = 1, ZV_MODE_BE = 2 };

struct zv_sl {
	uint32_t weight;
	int n;
	struct in6_addr sids[VPPAPI_SR_MAX_SIDS];
	bool valid;
};

struct zv_cp {
	uint32_t pref;
	int n_sl;
	struct zv_sl sl[ZV_MAX_SL];
};

struct zv_policy {
	char name[64];
	uint32_t color;
	struct in6_addr endpoint;
	bool has_bsid;
	struct in6_addr bsid;
	int n_cp;
	struct zv_cp cp[ZV_MAX_CP];
	int active; /* 当前生效的候选路径下标，-1 无 */
	char prog_key[512]; /* 已下发的显式 BSID policy 的段列表 */
};

struct zv_ssid {
	struct in6_addr sid;
	int behavior;
	struct in6_addr nh;
	char ifname[INTERFACE_NAMSIZ];
	uint32_t table;
	bool psp;
};

struct zv_vrfcfg {
	char name[VRF_NAMSIZ];
	uint32_t table;
	int mode;
	uint32_t color;
};

#define ZV_MAX_ITEMS 128
struct zv_conf {
	bool has_src;
	struct in6_addr src;
	struct in6_addr bsid_pfx;
	int n_sid, n_pol, n_vrf;
	struct zv_ssid sid[ZV_MAX_ITEMS];
	struct zv_policy pol[ZV_MAX_ITEMS];
	struct zv_vrfcfg vrf[ZV_MAX_ITEMS];
};

struct zv_nh {
	struct in6_addr ep;
	struct in6_addr sid;
	uint32_t color;
};

struct zv_dpol {
	struct zv_dpol *next;
	char *key;
	struct in6_addr bsid;
	int refcnt;
	int n_sl;
	struct vppapi_sl sl[ZV_MAX_SL];
};

struct zv_route {
	struct zv_route *next;
	uint32_t table;
	int af;
	uint8_t pfx[16];
	uint8_t plen;
	int n_nh;
	struct zv_nh nh[ZV_MAX_NH];
	struct zv_dpol *pol;
	char path[16]; /* "te" / "be" / "te+be" / "none" */
	bool failed;   /* 上次下发失败：周期对账重试 */
};

struct zv_lsid {
	struct zv_lsid *next;
	struct in6_addr sid;
	uint32_t sw_if_index; /* End.X 出接口 */
	struct in6_addr nh;   /* End.X 下一跳 */
	int behavior;
	uint32_t table;
	bool is_static;
	char origin[16];
};

static pthread_mutex_t zv_lock = PTHREAD_MUTEX_INITIALIZER;
static struct zv_conf *zv_cf;  /* 当前配置，持锁访问 */
static struct zv_route *zv_routes;
static struct zv_dpol *zv_dpols;
static struct zv_lsid *zv_lsids;
static uint32_t zv_bsid_next = 1;
static bool zv_src_applied;
static struct in6_addr zv_src_cur;

static char zv_conf_path[256] = "/etc/frr/zebra_vpp.conf";
static char zv_status_path[256] = "";
static struct timespec zv_conf_mtime;
static bool zv_conf_seen;
static struct thread *t_poll;
static bool zv_dirty_status = true;

/* 接口缓存：sw_if_index -> 最近一次上报的表号（主线程） */
#define ZV_MAX_IF 4096
static int32_t zv_if_table[ZV_MAX_IF];

/* ------------------------------------------------------------------ */
/* 工具 */

static const char *ip6s(const struct in6_addr *a, char *buf)
{
	return inet_ntop(AF_INET6, a, buf, INET6_ADDRSTRLEN);
}

static struct zv_vrfcfg *zv_vrfcfg_by_table(uint32_t table)
{
	int i;

	if (!zv_cf)
		return NULL;
	for (i = 0; i < zv_cf->n_vrf; i++)
		if (zv_cf->vrf[i].table == table)
			return &zv_cf->vrf[i];
	return NULL;
}

static struct zv_policy *zv_policy_find(uint32_t color,
					 const struct in6_addr *ep)
{
	int i;

	if (!zv_cf)
		return NULL;
	for (i = 0; i < zv_cf->n_pol; i++)
		if (zv_cf->pol[i].color == color &&
		    IPV6_ADDR_SAME(&zv_cf->pol[i].endpoint, ep))
			return &zv_cf->pol[i];
	return NULL;
}

static void sl_key(char *buf, size_t len, const struct vppapi_sl *sls, int n)
{
	int i, j;
	size_t o = 0;
	char a[INET6_ADDRSTRLEN];

	buf[0] = 0;
	for (i = 0; i < n && o < len; i++) {
		o += snprintf(buf + o, len - o, "%s%u:", i ? "|" : "",
			      sls[i].weight);
		for (j = 0; j < sls[i].n_sids && o < len; j++)
			o += snprintf(buf + o, len - o, "%s%s", j ? "," : "",
				      inet_ntop(AF_INET6, sls[i].sids[j], a,
						sizeof(a)));
	}
}

/* ------------------------------------------------------------------ */
/* 封装：派生 policy（段列表集合 -> BSID） */

static void zv_alloc_bsid(struct in6_addr *out)
{
	uint32_t n = zv_bsid_next++;

	*out = zv_cf ? zv_cf->bsid_pfx : *out;
	out->s6_addr[12] = n >> 24;
	out->s6_addr[13] = n >> 16;
	out->s6_addr[14] = n >> 8;
	out->s6_addr[15] = n;
}

static struct zv_dpol *zv_dpol_get(const struct vppapi_sl *sls, int n)
{
	char key[2048];
	struct zv_dpol *d;
	int rv;

	sl_key(key, sizeof(key), sls, n);
	for (d = zv_dpols; d; d = d->next)
		if (!strcmp(d->key, key)) {
			d->refcnt++;
			return d;
		}
	d = calloc(1, sizeof(*d));
	d->key = strdup(key);
	d->n_sl = n;
	memcpy(d->sl, sls, n * sizeof(*sls));
	zv_alloc_bsid(&d->bsid);
	rv = vppapi_sr_policy_add(d->bsid.s6_addr, d->sl, d->n_sl);
	if (rv) {
		zlog_warn("vpp: sr policy add (%s) failed: %s", key,
			  vppapi_strerror(rv));
		free(d->key);
		free(d);
		return NULL;
	}
	d->refcnt = 1;
	d->next = zv_dpols;
	zv_dpols = d;
	return d;
}

static void zv_dpol_put(struct zv_dpol *d)
{
	struct zv_dpol **pp;

	if (!d || --d->refcnt > 0)
		return;
	vppapi_sr_policy_del(d->bsid.s6_addr);
	for (pp = &zv_dpols; *pp; pp = &(*pp)->next)
		if (*pp == d) {
			*pp = d->next;
			break;
		}
	free(d->key);
	free(d);
}

/* 一条路由的段列表集合，返回条数；te/be 标出用到的方式 */
static int zv_route_sls(const struct zv_route *r, struct vppapi_sl *out,
			bool *te, bool *be)
{
	struct zv_vrfcfg *vc = zv_vrfcfg_by_table(r->table);
	int mode = vc ? vc->mode : ZV_MODE_TE_BE;
	uint32_t dcolor = vc ? vc->color : 0;
	int i, j, k, n = 0;

	*te = *be = false;
	for (i = 0; i < r->n_nh && n < ZV_MAX_SL; i++) {
		const struct zv_nh *nh = &r->nh[i];
		uint32_t color = nh->color ? nh->color : dcolor;
		struct zv_policy *p = NULL;
		bool used = false;

		if (mode != ZV_MODE_BE && color)
			p = zv_policy_find(color, &nh->ep);
		if (p && p->active >= 0) {
			struct zv_cp *cp = &p->cp[p->active];

			for (j = 0; j < cp->n_sl && n < ZV_MAX_SL; j++) {
				struct zv_sl *sl = &cp->sl[j];
				struct vppapi_sl *o = &out[n];

				if (!sl->valid ||
				    sl->n + 1 > VPPAPI_SR_MAX_SIDS)
					continue;
				memset(o, 0, sizeof(*o));
				o->weight = sl->weight ? sl->weight : 1;
				for (k = 0; k < sl->n; k++)
					memcpy(o->sids[k], &sl->sids[k], 16);
				/* 段列表末尾已是该 VPN SID 时不重复 */
				if (!sl->n ||
				    !IPV6_ADDR_SAME(&sl->sids[sl->n - 1],
						    &nh->sid))
					memcpy(o->sids[k++], &nh->sid, 16);
				o->n_sids = k;
				n++;
				used = true;
			}
		}
		if (used) {
			*te = true;
			continue;
		}
		if (mode == ZV_MODE_TE)
			continue; /* 只走 TE，没有可用 policy 则不转发 */
		memset(&out[n], 0, sizeof(out[n]));
		out[n].weight = 1;
		out[n].n_sids = 1;
		memcpy(out[n].sids[0], &nh->sid, 16);
		n++;
		*be = true;
	}
	return n;
}

/* 持锁调用：按当前配置重新计算并下发一条路由的引流。返回 VPP 的结果（0 成功）。
 * 更新时直接覆盖（VPP 对已有引流的 add 就是原地改指向，且先校验新 BSID）：不先删旧的，
 * 新的下发失败时旧引流和 r->pol 都保持不变——周期对账发现 key 不同会再试，不会“状态已更新、
 * 数据面却没有”而永不重试。 */
static int zv_route_apply(struct zv_route *r, bool force)
{
	struct vppapi_sl sls[ZV_MAX_SL];
	char key[2048];
	struct zv_dpol *d, *old = r->pol;
	bool te, be;
	int n, rv;

	n = zv_route_sls(r, sls, &te, &be);
	snprintf(r->path, sizeof(r->path), "%s",
		 te && be ? "te+be" : te ? "te" : be ? "be" : "none");
	if (n == 0) {
		r->failed = false;
		if (old) {
			vppapi_sr_steer(0, r->table, r->af, r->pfx, r->plen,
					NULL);
			r->pol = NULL;
			zv_dpol_put(old);
		}
		return 0;
	}
	sl_key(key, sizeof(key), sls, n);
	if (old && !force && !strcmp(old->key, key))
		return 0;
	d = zv_dpol_get(sls, n);
	if (!d)
		return -1;
	rv = vppapi_sr_steer(1, r->table, r->af, r->pfx, r->plen,
			     d->bsid.s6_addr);
	if (rv) {
		zlog_warn("vpp: sr steer table %u failed: %s (keeping previous path, will retry)",
			  r->table, vppapi_strerror(rv));
		zv_dpol_put(d); /* 与 zv_dpol_get 的引用配对；旧的仍由 r->pol 持有 */
		r->failed = true;
		return rv;
	}
	r->failed = false;
	r->pol = d;
	zv_dpol_put(old); /* d 可能就是 old（force 重下）：get 已多加一次引用，这里配对 */
	zv_dirty_status = true;
	return 0;
}

static struct zv_route *zv_route_find(uint32_t table, int af,
				      const uint8_t *pfx, uint8_t plen,
				      struct zv_route ***prevp)
{
	struct zv_route **pp, *r;

	for (pp = &zv_routes; (r = *pp); pp = &r->next)
		if (r->table == table && r->af == af && r->plen == plen &&
		    !memcmp(r->pfx, pfx, af == VPPAPI_AF_IP6 ? 16 : 4)) {
			if (prevp)
				*prevp = pp;
			return r;
		}
	return NULL;
}

/* ------------------------------------------------------------------ */
/* Endpoint：本端 SID */

static struct zv_lsid *zv_lsid_find(const struct in6_addr *sid,
				    struct zv_lsid ***prevp)
{
	struct zv_lsid **pp, *l;

	for (pp = &zv_lsids; (l = *pp); pp = &l->next)
		if (IPV6_ADDR_SAME(&l->sid, sid)) {
			if (prevp)
				*prevp = pp;
			return l;
		}
	return NULL;
}

static int zv_lsid_del(const struct in6_addr *sid)
{
	struct zv_lsid **pp, *l = zv_lsid_find(sid, &pp);
	int rv;

	if (!l)
		return 0;
	rv = vppapi_sr_localsid(0, sid->s6_addr, l->behavior, l->table, NULL,
				~0u, 0);
	*pp = l->next;
	free(l);
	zv_dirty_status = true;
	return rv > 0 ? 0 : rv;
}

static int zv_lsid_add(const struct in6_addr *sid, int behavior,
		       uint32_t table, const struct in6_addr *nh,
		       uint32_t sw_if_index, bool psp, bool is_static,
		       const char *origin)
{
	struct zv_lsid *l = zv_lsid_find(sid, NULL);
	char a[INET6_ADDRSTRLEN];
	int rv;

	if (l) {
		/* End.X 的出接口 / 下一跳变了（接口重建换了 sw_if_index）也要重下 */
		if (l->behavior == behavior && l->table == table &&
		    l->is_static == is_static && l->sw_if_index == sw_if_index &&
		    (!nh || IPV6_ADDR_SAME(&l->nh, nh)))
			return 0;
		zv_lsid_del(sid);
	}
	rv = vppapi_sr_localsid(1, sid->s6_addr, behavior, table,
				nh ? nh->s6_addr : NULL, sw_if_index, psp);
	if (rv == -1) {
		/* 转发面里已有同地址的 SID（zebra 重启前下的，本进程不知道）：按当前配置重建 */
		vppapi_sr_localsid(0, sid->s6_addr, behavior, table, NULL, ~0u, 0);
		rv = vppapi_sr_localsid(1, sid->s6_addr, behavior, table,
					nh ? nh->s6_addr : NULL, sw_if_index,
					psp);
	}
	if (rv) {
		zlog_warn("vpp: sr localsid %s behavior %d table %u: %s",
			  ip6s(sid, a), behavior, table, vppapi_strerror(rv));
		return rv;
	}
	l = calloc(1, sizeof(*l));
	l->sid = *sid;
	l->sw_if_index = sw_if_index;
	if (nh)
		l->nh = *nh;
	l->behavior = behavior;
	l->table = table;
	l->is_static = is_static;
	strlcpy(l->origin, origin, sizeof(l->origin));
	l->next = zv_lsids;
	zv_lsids = l;
	zv_dirty_status = true;
	return 0;
}

/* ------------------------------------------------------------------ */
/* dplane 线程入口 */

static int seg6local_to_vpp(enum seg6local_action_t a)
{
	switch (a) {
	case ZEBRA_SEG6_LOCAL_ACTION_END:
		return VPPAPI_SR_END;
	case ZEBRA_SEG6_LOCAL_ACTION_END_X:
		return VPPAPI_SR_END_X;
	case ZEBRA_SEG6_LOCAL_ACTION_END_DX4:
		return VPPAPI_SR_END_DX4;
	case ZEBRA_SEG6_LOCAL_ACTION_END_DX6:
		return VPPAPI_SR_END_DX6;
	case ZEBRA_SEG6_LOCAL_ACTION_END_DT4:
		return VPPAPI_SR_END_DT4;
	case ZEBRA_SEG6_LOCAL_ACTION_END_DT6:
		return VPPAPI_SR_END_DT6;
	default:
		return -1;
	}
}

static uint32_t zv_vpp_table(uint32_t t)
{
	return (t == 254 || t == RT_TABLE_MAIN) ? 0 : t;
}

bool zvpp_srv6_route(struct zebra_dplane_ctx *ctx, bool add, int *rvp)
{
	const struct prefix *p = dplane_ctx_get_dest(ctx);
	const struct nexthop_group *ng = dplane_ctx_get_ng(ctx);
	uint32_t table = zv_vpp_table(dplane_ctx_get_table(ctx));
	struct nexthop *nh;
	struct zv_nh nhs[ZV_MAX_NH];
	int n_nh = 0, af, rv = 0;
	const struct nexthop *local = NULL;
	struct zv_route *r, **pp;
	uint8_t pfx[16] = {};

	if (p->family != AF_INET && p->family != AF_INET6)
		return false;
	af = p->family == AF_INET6 ? VPPAPI_AF_IP6 : VPPAPI_AF_IP4;
	memcpy(pfx, &p->u.prefix, af == VPPAPI_AF_IP6 ? 16 : 4);

	if (ng) {
		for (nh = ng->nexthop; nh; nh = nh->next) {
			if (!nh->nh_srv6)
				continue;
			if (nh->nh_srv6->seg6local_action !=
			    ZEBRA_SEG6_LOCAL_ACTION_UNSPEC) {
				local = nh;
				continue;
			}
			if (sid_zero(&nh->nh_srv6->seg6_segs) ||
			    n_nh >= ZV_MAX_NH)
				continue;
			if (add && !CHECK_FLAG(nh->flags, NEXTHOP_FLAG_ACTIVE))
				continue;
			memset(&nhs[n_nh], 0, sizeof(nhs[n_nh]));
			if (nh->type == NEXTHOP_TYPE_IPV6 ||
			    nh->type == NEXTHOP_TYPE_IPV6_IFINDEX)
				nhs[n_nh].ep = nh->gate.ipv6;
			nhs[n_nh].sid = nh->nh_srv6->seg6_segs;
			nhs[n_nh].color = nh->srte_color;
			n_nh++;
		}
	}

	pthread_mutex_lock(&zv_lock);

	/* 本端 SID（seg6local 路由） */
	if (local || (af == VPPAPI_AF_IP6 && p->prefixlen == 128 &&
		      zv_lsid_find(&p->u.prefix6, NULL) &&
		      !zv_lsid_find(&p->u.prefix6, NULL)->is_static)) {
		if (add && local) {
			int b = seg6local_to_vpp(
				local->nh_srv6->seg6local_action);
			const struct seg6local_context *c =
				&local->nh_srv6->seg6local_ctx;

			if (b < 0) {
				zlog_warn("vpp: seg6local action %d for %pFX not supported by VPP",
					  local->nh_srv6->seg6local_action, p);
				rv = -1;
			} else
				rv = zv_lsid_add(&p->u.prefix6, b,
						 zv_vpp_table(c->table), &c->nh6,
						 ~0u, false, false, "bgp");
		} else
			rv = zv_lsid_del(&p->u.prefix6);
		pthread_mutex_unlock(&zv_lock);
		*rvp = rv;
		return true;
	}

	r = zv_route_find(table, af, pfx, p->prefixlen, &pp);
	if (!n_nh || !add) {
		if (!r) {
			pthread_mutex_unlock(&zv_lock);
			return false; /* 不是 SRv6 路由，交给普通路由下发 */
		}
		/* 撤销引流；若仍有普通下一跳，交给普通路由下发 */
		if (r->pol) {
			vppapi_sr_steer(0, r->table, r->af, r->pfx, r->plen,
					NULL);
			zv_dpol_put(r->pol);
		}
		*pp = r->next;
		free(r);
		zv_dirty_status = true;
		pthread_mutex_unlock(&zv_lock);
		if (!add || !n_nh)
			return false;
		*rvp = 0;
		return true;
	}

	if (!r) {
		r = calloc(1, sizeof(*r));
		r->table = table;
		r->af = af;
		memcpy(r->pfx, pfx, 16);
		r->plen = p->prefixlen;
		r->next = zv_routes;
		zv_routes = r;
	}
	r->n_nh = n_nh;
	memcpy(r->nh, nhs, n_nh * sizeof(nhs[0]));
	*rvp = zv_route_apply(r, false); /* 下发失败如实告诉 zebra（路由标记安装失败） */
	zv_dirty_status = true;
	pthread_mutex_unlock(&zv_lock);
	return true;
}

/* ------------------------------------------------------------------ */
/* VRF（主线程） */

#define ZV_VRF_ID_BASE 100000u

static void zv_vrf_create(const char *name, uint32_t table)
{
	vrf_id_t vrf_id = ZV_VRF_ID_BASE + table;
	struct zebra_ns *zns = zebra_ns_lookup(NS_DEFAULT);
	struct vrf *vrf = vrf_lookup_by_id(vrf_id);
	struct zebra_vrf *zvrf;
	struct interface *ifp;

	if (vrf && vrf_is_enabled(vrf) && !strcmp(vrf->name, name))
		return;
	vrf = vrf_update(vrf_id, name);
	if (!vrf) {
		zlog_warn("vpp: vrf %s table %u not created", name, table);
		return;
	}
	zvrf = vrf->info;
	zvrf->table_id = table;
	vppapi_table(1, VPPAPI_AF_IP4, table);
	vppapi_table(1, VPPAPI_AF_IP6, table);
	if (!vrf_enable(vrf)) {
		zlog_warn("vpp: vrf %s enable failed", name);
		return;
	}
	/* VRF 设备接口（内核里 vrf 设备的等价物，seg6local 下一跳指向它） */
	ifp = if_lookup_by_index_per_ns(zns, vrf_id);
	if (!ifp) {
		ifp = if_get_by_name(name, vrf_id, NULL);
		if_set_index(ifp, vrf_id);
	}
	ifp->flags = IFF_UP | IFF_RUNNING | IFF_LOWER_UP | IFF_NOARP |
		     IFF_MASTER;
	ifp->mtu = ifp->mtu6 = 65575;
	{
		struct zebra_if *zif = ifp->info;

		zif->zif_type = ZEBRA_IF_VRF;
		zif->zif_slave_type = ZEBRA_IF_SLAVE_NONE;
	}
	SET_FLAG(ifp->status, ZEBRA_INTERFACE_VRF_LOOPBACK);
	if_add_update(ifp);
	zlog_notice("vpp: vrf %s created, vrf_id %u table %u", name, vrf_id,
		    table);
}

static void zv_vrf_remove(struct vrf *vrf)
{
	struct zebra_ns *zns = zebra_ns_lookup(NS_DEFAULT);
	struct interface *ifp = if_lookup_by_index_per_ns(zns, vrf->vrf_id);

	zlog_notice("vpp: vrf %s removed", vrf->name);
	if (ifp) {
		ifp->flags &= ~(IFF_UP | IFF_RUNNING | IFF_LOWER_UP);
		if_down(ifp);
		if_delete_update(&ifp);
	}
	vrf_delete(vrf);
}

vrf_id_t zvpp_vrf_for_table(uint32_t table)
{
	struct vrf *vrf;

	if (table == 0)
		return VRF_DEFAULT;
	vrf = vrf_lookup_by_id(ZV_VRF_ID_BASE + table);
	if (vrf && vrf_is_enabled(vrf))
		return vrf->vrf_id;
	return VRF_DEFAULT;
}

/* 主线程：VPP 上报接口后，按其 FIB 表号放进对应 VRF */
void zvpp_if_bind(struct interface *ifp, uint32_t sw_if_index,
		  uint32_t table)
{
	vrf_id_t want = zvpp_vrf_for_table(table);

	if (sw_if_index < ZV_MAX_IF)
		zv_if_table[sw_if_index] = (int32_t)table;
	if (!ifp || ifp->vrf->vrf_id == want)
		return;
	zlog_info("vpp: interface %s vrf %s -> %s (table %u)", ifp->name,
		  ifp->vrf->name, vrf_id_to_name(want), table);
	if_handle_vrf_change(ifp, want);
	/* FRR 8.4 的 if_handle_vrf_change 只撤直连路由、不在新 VRF 重装（内核路径靠
	 * 绑定 VRF 时接口 down/up 补装）。zebra 重启时接口带着地址先从 VPP 报上来、
	 * 后挪进 VRF，直连路由就此丢失，VPN 业务路由不再发布。这里补一次 up。 */
	if (if_is_operative(ifp))
		if_up(ifp, true);
}

static void zv_if_rebind_all(void)
{
	struct zebra_ns *zns = zebra_ns_lookup(NS_DEFAULT);
	uint32_t sw;

	for (sw = 0; sw < ZV_MAX_IF; sw++) {
		struct interface *ifp;

		if (zv_if_table[sw] < 0)
			continue;
		ifp = if_lookup_by_index_per_ns(zns, CPB_SW_TO_IFINDEX(sw));
		if (ifp)
			zvpp_if_bind(ifp, sw, (uint32_t)zv_if_table[sw]);
	}
}

/* ------------------------------------------------------------------ */
/* 配置文件 */

static bool parse_ip6(const char *s, struct in6_addr *a)
{
	return s && inet_pton(AF_INET6, s, a) == 1;
}

static struct zv_policy *conf_policy(struct zv_conf *c, const char *name)
{
	int i;

	for (i = 0; i < c->n_pol; i++)
		if (!strcmp(c->pol[i].name, name))
			return &c->pol[i];
	return NULL;
}

static int conf_parse(const char *path, struct zv_conf *c)
{
	FILE *f = fopen(path, "r");
	char line[1024];
	int lineno = 0;

	memset(c, 0, sizeof(*c));
	inet_pton(AF_INET6, "fdff:ffff:ffff::", &c->bsid_pfx);
	if (!f)
		return -1;
	while (fgets(line, sizeof(line), f)) {
		char *tok[64];
		int n = 0;
		char *s, *save = NULL;

		lineno++;
		if ((s = strchr(line, '#')))
			*s = 0;
		for (s = strtok_r(line, " \t\r\n", &save); s && n < 64;
		     s = strtok_r(NULL, " \t\r\n", &save))
			tok[n++] = s;
		if (!n)
			continue;
		if (!strcmp(tok[0], "encap-source") && n >= 2) {
			c->has_src = parse_ip6(tok[1], &c->src);
		} else if (!strcmp(tok[0], "bsid-prefix") && n >= 2) {
			parse_ip6(tok[1], &c->bsid_pfx);
		} else if (!strcmp(tok[0], "vrf") && n >= 4 &&
			   c->n_vrf < ZV_MAX_ITEMS) {
			struct zv_vrfcfg *v = &c->vrf[c->n_vrf];
			int i;

			memset(v, 0, sizeof(*v));
			strlcpy(v->name, tok[1], sizeof(v->name));
			v->table = strtoul(tok[3], NULL, 10);
			for (i = 4; i + 1 < n; i += 2) {
				if (!strcmp(tok[i], "mode"))
					v->mode = !strcmp(tok[i + 1], "te")
							  ? ZV_MODE_TE
						  : !strcmp(tok[i + 1], "be")
							  ? ZV_MODE_BE
							  : ZV_MODE_TE_BE;
				else if (!strcmp(tok[i], "color"))
					v->color = strtoul(tok[i + 1], NULL,
							   10);
			}
			if (v->table)
				c->n_vrf++;
		} else if (!strcmp(tok[0], "local-sid") && n >= 3 &&
			   c->n_sid < ZV_MAX_ITEMS) {
			struct zv_ssid *x = &c->sid[c->n_sid];
			int i = 3;

			memset(x, 0, sizeof(*x));
			if (!parse_ip6(tok[1], &x->sid))
				goto bad;
			if (!strcmp(tok[2], "end"))
				x->behavior = VPPAPI_SR_END;
			else if (!strcmp(tok[2], "end-x") && n >= 5) {
				x->behavior = VPPAPI_SR_END_X;
				if (!parse_ip6(tok[3], &x->nh))
					goto bad;
				strlcpy(x->ifname, tok[4], sizeof(x->ifname));
				i = 5;
			} else if ((!strcmp(tok[2], "end-dt4") ||
				    !strcmp(tok[2], "end-dt6")) &&
				   n >= 4) {
				x->behavior = tok[2][6] == '4'
						      ? VPPAPI_SR_END_DT4
						      : VPPAPI_SR_END_DT6;
				x->table = strtoul(tok[3], NULL, 10);
				i = 4;
			} else
				goto bad;
			if (i < n && !strcmp(tok[i], "psp"))
				x->psp = true;
			c->n_sid++;
		} else if (!strcmp(tok[0], "policy") && n >= 6 &&
			   c->n_pol < ZV_MAX_ITEMS) {
			struct zv_policy *p = &c->pol[c->n_pol];
			int i;

			memset(p, 0, sizeof(*p));
			strlcpy(p->name, tok[1], sizeof(p->name));
			p->active = -1;
			for (i = 2; i + 1 < n; i += 2) {
				if (!strcmp(tok[i], "color"))
					p->color = strtoul(tok[i + 1], NULL,
							   10);
				else if (!strcmp(tok[i], "endpoint")) {
					if (!parse_ip6(tok[i + 1],
						       &p->endpoint))
						goto bad;
				} else if (!strcmp(tok[i], "bsid"))
					p->has_bsid = parse_ip6(tok[i + 1],
								&p->bsid);
			}
			c->n_pol++;
		} else if (!strcmp(tok[0], "candidate") && n >= 6) {
			struct zv_policy *p = conf_policy(c, tok[1]);
			struct zv_cp *cp = NULL;
			struct zv_sl *sl;
			uint32_t pref = 0, weight = 1;
			char *segs = NULL, *t, *sv = NULL;
			int i;

			if (!p)
				goto bad;
			for (i = 2; i + 1 < n; i += 2) {
				if (!strcmp(tok[i], "preference"))
					pref = strtoul(tok[i + 1], NULL, 10);
				else if (!strcmp(tok[i], "segments"))
					segs = tok[i + 1];
				else if (!strcmp(tok[i], "weight"))
					weight = strtoul(tok[i + 1], NULL, 10);
			}
			if (!segs)
				goto bad;
			for (i = 0; i < p->n_cp; i++)
				if (p->cp[i].pref == pref)
					cp = &p->cp[i];
			if (!cp) {
				if (p->n_cp >= ZV_MAX_CP)
					goto bad;
				cp = &p->cp[p->n_cp++];
				memset(cp, 0, sizeof(*cp));
				cp->pref = pref;
			}
			if (cp->n_sl >= ZV_MAX_SL)
				goto bad;
			sl = &cp->sl[cp->n_sl];
			memset(sl, 0, sizeof(*sl));
			sl->weight = weight ? weight : 1;
			for (t = strtok_r(segs, ",", &sv); t;
			     t = strtok_r(NULL, ",", &sv)) {
				if (sl->n >= VPPAPI_SR_MAX_SIDS - 1 ||
				    !parse_ip6(t, &sl->sids[sl->n]))
					goto bad;
				sl->n++;
			}
			cp->n_sl++;
		} else
			goto bad;
		continue;
bad:
		zlog_warn("vpp: %s:%d: ignored invalid line", path, lineno);
	}
	fclose(f);
	return 0;
}

/* 主线程：段列表有效性（首个 SID 在默认 VRF 的 IPv6 RIB 中有非缺省路由） */
static bool sid_reachable(const struct in6_addr *a)
{
	union g_addr g = {};
	struct route_node *rn = NULL;
	struct route_entry *re;

	g.ipv6 = *a;
	re = rib_match(AFI_IP6, SAFI_UNICAST, VRF_DEFAULT, &g, &rn);
	return re && rn && rn->p.prefixlen > 0;
}

/* 返回是否有变化 */
static bool zv_eval_policies(struct zv_conf *c)
{
	bool changed = false;
	int i, j, k;

	for (i = 0; i < c->n_pol; i++) {
		struct zv_policy *p = &c->pol[i];
		int best = -1;

		for (j = 0; j < p->n_cp; j++) {
			bool any = false;

			for (k = 0; k < p->cp[j].n_sl; k++) {
				struct zv_sl *sl = &p->cp[j].sl[k];
				bool v = sl->n > 0 &&
					 sid_reachable(&sl->sids[0]);

				if (v != sl->valid)
					changed = true;
				sl->valid = v;
				any |= v;
			}
			if (any && (best < 0 || p->cp[j].pref > p->cp[best].pref))
				best = j;
		}
		if (best != p->active)
			changed = true;
		p->active = best;
	}
	return changed;
}

/* 持锁：显式配置了 BSID 的 TE policy 本身也下发（可按 BSID 引流） */
static void zv_apply_explicit(struct zv_policy *p, struct zv_policy *old)
{
	struct vppapi_sl sls[ZV_MAX_SL];
	char key[512];
	int n = 0, k;

	if (old && old->prog_key[0] &&
	    (!p || !IPV6_ADDR_SAME(&old->bsid, &p->bsid) || !p->has_bsid))
		vppapi_sr_policy_del(old->bsid.s6_addr);
	if (!p)
		return;
	if (old && IPV6_ADDR_SAME(&old->bsid, &p->bsid) && p->has_bsid)
		strlcpy(p->prog_key, old->prog_key, sizeof(p->prog_key));
	if (!p->has_bsid)
		return;
	if (p->active >= 0) {
		struct zv_cp *cp = &p->cp[p->active];
		int j;

		for (j = 0; j < cp->n_sl && n < ZV_MAX_SL; j++) {
			if (!cp->sl[j].valid)
				continue;
			memset(&sls[n], 0, sizeof(sls[n]));
			sls[n].weight = cp->sl[j].weight;
			sls[n].n_sids = cp->sl[j].n;
			for (k = 0; k < cp->sl[j].n; k++)
				memcpy(sls[n].sids[k], &cp->sl[j].sids[k], 16);
			n++;
		}
	}
	sl_key(key, sizeof(key), sls, n);
	if (!strcmp(key, p->prog_key))
		return;
	if (p->prog_key[0])
		vppapi_sr_policy_del(p->bsid.s6_addr);
	p->prog_key[0] = 0;
	if (n && !vppapi_sr_policy_add(p->bsid.s6_addr, sls, n))
		strlcpy(p->prog_key, key, sizeof(p->prog_key));
}

static bool zv_ssid_pending; /* 有静态 SID 没下成（End.X 接口还没上报、VPP 拒绝）：周期重试 */

static void zv_apply_static_sids(struct zv_conf *c)
{
	struct zebra_ns *zns = zebra_ns_lookup(NS_DEFAULT);
	struct zv_lsid *l, *next;
	int i;

	zv_ssid_pending = false;

	/* 删掉配置里已经没有的静态 SID */
	for (l = zv_lsids; l; l = next) {
		bool keep = false;

		next = l->next;
		if (!l->is_static)
			continue;
		for (i = 0; i < c->n_sid; i++)
			if (IPV6_ADDR_SAME(&c->sid[i].sid, &l->sid) &&
			    c->sid[i].behavior == l->behavior &&
			    c->sid[i].table == l->table)
				keep = true;
		if (!keep)
			zv_lsid_del(&l->sid);
	}
	for (i = 0; i < c->n_sid; i++) {
		struct zv_ssid *x = &c->sid[i];
		uint32_t sw = ~0u;

		if (x->behavior == VPPAPI_SR_END_X) {
			struct interface *ifp =
				if_lookup_by_name_per_ns(zns, x->ifname);

			if (!ifp || !CPB_IFINDEX_IS_VPP((uint32_t)ifp->ifindex)) {
				zv_ssid_pending = true;
				continue;
			}
			sw = CPB_IFINDEX_TO_SW(ifp->ifindex);
		}
		if (zv_lsid_add(&x->sid, x->behavior, x->table,
				x->behavior == VPPAPI_SR_END_X ? &x->nh : NULL, sw,
				x->psp, true, "static"))
			zv_ssid_pending = true;
	}
}

static void zv_write_status(void)
{
	char tmp[300], a[INET6_ADDRSTRLEN], b[INET6_ADDRSTRLEN];
	struct zv_route *r;
	struct zv_lsid *l;
	struct zv_dpol *d;
	FILE *f;
	int i, j, k;

	if (!zv_status_path[0])
		return;
	snprintf(tmp, sizeof(tmp), "%s.tmp", zv_status_path);
	f = fopen(tmp, "w");
	if (!f)
		return;
	fprintf(f, "{\n \"encap_source\": \"%s\",\n",
		zv_src_applied ? ip6s(&zv_src_cur, a) : "");
	fprintf(f, " \"local_sids\": [");
	for (l = zv_lsids; l; l = l->next)
		fprintf(f, "%s\n  {\"sid\": \"%s\", \"behavior\": %d, \"table\": %u, \"origin\": \"%s\"}",
			l == zv_lsids ? "" : ",", ip6s(&l->sid, a),
			l->behavior, l->table, l->origin);
	fprintf(f, "\n ],\n \"policies\": [");
	for (i = 0; zv_cf && i < zv_cf->n_pol; i++) {
		struct zv_policy *p = &zv_cf->pol[i];

		fprintf(f, "%s\n  {\"name\": \"%s\", \"color\": %u, \"endpoint\": \"%s\", \"bsid\": \"%s\", \"active_preference\": %d, \"candidates\": [",
			i ? "," : "", p->name, p->color, ip6s(&p->endpoint, a),
			p->has_bsid ? ip6s(&p->bsid, b) : "",
			p->active >= 0 ? (int)p->cp[p->active].pref : -1);
		for (j = 0; j < p->n_cp; j++) {
			fprintf(f, "%s{\"preference\": %u, \"segment_lists\": [",
				j ? ", " : "", p->cp[j].pref);
			for (k = 0; k < p->cp[j].n_sl; k++) {
				struct zv_sl *sl = &p->cp[j].sl[k];
				int m;

				fprintf(f, "%s{\"weight\": %u, \"valid\": %s, \"sids\": [",
					k ? ", " : "", sl->weight,
					sl->valid ? "true" : "false");
				for (m = 0; m < sl->n; m++)
					fprintf(f, "%s\"%s\"", m ? ", " : "",
						ip6s(&sl->sids[m], a));
				fprintf(f, "]}");
			}
			fprintf(f, "]}");
		}
		fprintf(f, "]}");
	}
	fprintf(f, "\n ],\n \"steering\": [");
	for (r = zv_routes; r; r = r->next) {
		char pfx[INET6_ADDRSTRLEN];

		inet_ntop(r->af == VPPAPI_AF_IP6 ? AF_INET6 : AF_INET, r->pfx,
			  pfx, sizeof(pfx));
		fprintf(f, "%s\n  {\"table\": %u, \"prefix\": \"%s/%u\", \"path\": \"%s\", \"bsid\": \"%s\", \"segment_lists\": \"%s\", \"nexthops\": [",
			r == zv_routes ? "" : ",", r->table, pfx, r->plen,
			r->path, r->pol ? ip6s(&r->pol->bsid, a) : "",
			r->pol ? r->pol->key : "");
		for (i = 0; i < r->n_nh; i++)
			fprintf(f, "%s{\"endpoint\": \"%s\", \"sid\": \"%s\", \"color\": %u}",
				i ? ", " : "", ip6s(&r->nh[i].ep, a),
				ip6s(&r->nh[i].sid, b), r->nh[i].color);
		fprintf(f, "]}");
	}
	fprintf(f, "\n ],\n \"policies_in_vpp\": [");
	for (d = zv_dpols; d; d = d->next)
		fprintf(f, "%s\n  {\"bsid\": \"%s\", \"refcnt\": %d, \"segment_lists\": \"%s\"}",
			d == zv_dpols ? "" : ",", ip6s(&d->bsid, a), d->refcnt,
			d->key);
	fprintf(f, "\n ],\n \"vrfs\": [");
	for (i = 0; zv_cf && i < zv_cf->n_vrf; i++)
		fprintf(f, "%s\n  {\"name\": \"%s\", \"table\": %u, \"mode\": \"%s\", \"color\": %u}",
			i ? "," : "", zv_cf->vrf[i].name, zv_cf->vrf[i].table,
			zv_cf->vrf[i].mode == ZV_MODE_TE   ? "te"
			: zv_cf->vrf[i].mode == ZV_MODE_BE ? "be"
							   : "te-be",
			zv_cf->vrf[i].color);
	fprintf(f, "\n ]\n}\n");
	fclose(f);
	rename(tmp, zv_status_path);
}

static void zv_reconcile_vrfs(struct zv_conf *nc, struct zv_conf *oc)
{
	struct vrf *vrf, *tmp;
	int i;

	for (i = 0; i < nc->n_vrf; i++)
		zv_vrf_create(nc->vrf[i].name, nc->vrf[i].table);
	/* 配置里删掉的 VRF */
	RB_FOREACH_SAFE (vrf, vrf_id_head, &vrfs_by_id, tmp) {
		bool keep = false;

		if (vrf->vrf_id < ZV_VRF_ID_BASE || vrf->vrf_id == VRF_UNKNOWN)
			continue;
		for (i = 0; i < nc->n_vrf; i++)
			if (ZV_VRF_ID_BASE + nc->vrf[i].table == vrf->vrf_id)
				keep = true;
		if (!keep)
			zv_vrf_remove(vrf);
	}
	(void)oc;
	zv_if_rebind_all();
}

/* 主线程定时器：配置变化、TE 有效性、状态文件 */
static void zv_poll(struct thread *t)
{
	struct stat st;
	bool reload = false, resteer = false;
	struct zv_conf *nc = NULL, *oc;
	struct zv_route *r;
	int i, j;

	if (!vppapi_is_connected())
		goto out;

	if (stat(zv_conf_path, &st) == 0) {
		if (!zv_conf_seen ||
		    st.st_mtim.tv_sec != zv_conf_mtime.tv_sec ||
		    st.st_mtim.tv_nsec != zv_conf_mtime.tv_nsec) {
			zv_conf_mtime = st.st_mtim;
			zv_conf_seen = true;
			reload = true;
		}
	} else if (zv_conf_seen || !zv_cf) {
		zv_conf_seen = false;
		reload = true;
	}

	if (reload) {
		nc = calloc(1, sizeof(*nc));
		conf_parse(zv_conf_path, nc);
		zlog_info("vpp: loaded %s: %d vrf, %d local-sid, %d policy",
			  zv_conf_path, nc->n_vrf, nc->n_sid, nc->n_pol);
		/* VRF 在锁外处理：会触发 zebra 的路由处理 */
		zv_reconcile_vrfs(nc, zv_cf);
		zv_eval_policies(nc);
		pthread_mutex_lock(&zv_lock);
		oc = zv_cf;
		/* 显式 BSID policy 对账 */
		for (i = 0; oc && i < oc->n_pol; i++) {
			struct zv_policy *np = NULL;

			for (j = 0; j < nc->n_pol; j++)
				if (!strcmp(nc->pol[j].name, oc->pol[i].name))
					np = &nc->pol[j];
			if (!np)
				zv_apply_explicit(NULL, &oc->pol[i]);
		}
		for (j = 0; j < nc->n_pol; j++) {
			struct zv_policy *op = NULL;

			for (i = 0; oc && i < oc->n_pol; i++)
				if (!strcmp(nc->pol[j].name, oc->pol[i].name))
					op = &oc->pol[i];
			zv_apply_explicit(&nc->pol[j], op);
		}
		zv_cf = nc;
		if (nc->has_src &&
		    (!zv_src_applied || !IPV6_ADDR_SAME(&zv_src_cur, &nc->src))) {
			int rv = vppapi_sr_encap_source(nc->src.s6_addr);

			if (rv == 0) {
				zv_src_applied = true;
				zv_src_cur = nc->src;
			}
		}
		zv_apply_static_sids(nc);
		resteer = true;
		pthread_mutex_unlock(&zv_lock);
		free(oc);
	} else if (zv_cf) {
		/* TE 段列表有效性随底层路由变化 */
		struct zv_conf *c = zv_cf;

		if (zv_ssid_pending) {
			pthread_mutex_lock(&zv_lock);
			zv_apply_static_sids(c);
			pthread_mutex_unlock(&zv_lock);
		}
		if (zv_eval_policies(c)) {
			pthread_mutex_lock(&zv_lock);
			for (i = 0; i < c->n_pol; i++)
				zv_apply_explicit(&c->pol[i], &c->pol[i]);
			resteer = true;
			pthread_mutex_unlock(&zv_lock);
			zlog_info("vpp: SRv6-TE segment list validity changed, re-steering");
		}
	}

	pthread_mutex_lock(&zv_lock);
	for (r = zv_routes; r; r = r->next)
		if (resteer || r->failed)
			zv_route_apply(r, r->failed);
	if (resteer)
		zv_dirty_status = true;
	pthread_mutex_unlock(&zv_lock);
	if (zv_dirty_status) {
		pthread_mutex_lock(&zv_lock);
		zv_write_status();
		zv_dirty_status = false;
		pthread_mutex_unlock(&zv_lock);
	}
out:
	thread_add_timer(zrouter.master, zv_poll, NULL, 1, &t_poll);
}

/* VPP API 重连（VPP 重启）后：VPP 侧状态全部丢失，清空本地记录重新下发 */
void zvpp_srv6_resync(void)
{
	struct zv_route *r;
	struct zv_dpol *d;
	struct zv_lsid *l;
	int i;

	pthread_mutex_lock(&zv_lock);
	while ((d = zv_dpols)) {
		zv_dpols = d->next;
		free(d->key);
		free(d);
	}
	for (r = zv_routes; r; r = r->next)
		r->pol = NULL;
	while ((l = zv_lsids)) {
		zv_lsids = l->next;
		free(l);
	}
	zv_src_applied = false;
	for (i = 0; zv_cf && i < zv_cf->n_pol; i++)
		zv_cf->pol[i].prog_key[0] = 0;
	pthread_mutex_unlock(&zv_lock);
	zv_conf_seen = false; /* 下次轮询整体重载 */
}

void zvpp_srv6_init(void)
{
	const char *e;
	int i;

	for (i = 0; i < ZV_MAX_IF; i++)
		zv_if_table[i] = -1;
	if ((e = getenv("ZVPP_CONF")) && *e)
		strlcpy(zv_conf_path, e, sizeof(zv_conf_path));
	if ((e = getenv("ZVPP_STATUS")) && *e)
		strlcpy(zv_status_path, e, sizeof(zv_status_path));
	thread_add_timer(zrouter.master, zv_poll, NULL, 1, &t_poll);
}
