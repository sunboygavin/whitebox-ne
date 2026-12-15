/*
 * VAPI 封装：路由、接口地址、接口管理状态、VRF 表。
 * 见 vppapi.h。
 */
#include <pthread.h>
#include <string.h>
#include <stdio.h>

#include <vapi/vapi.h>
#include <vapi/vpe.api.vapi.h>
#include <vapi/ip.api.vapi.h>
#include <vapi/interface.api.vapi.h>
#include <vapi/sr.api.vapi.h>

#include "vppapi.h"

DEFINE_VAPI_MSG_IDS_VPE_API_JSON;
DEFINE_VAPI_MSG_IDS_IP_API_JSON;
DEFINE_VAPI_MSG_IDS_INTERFACE_API_JSON;
DEFINE_VAPI_MSG_IDS_SR_API_JSON;

static pthread_mutex_t api_lock = PTHREAD_MUTEX_INITIALIZER;
static vapi_ctx_t api_ctx;
static int api_up;

int vppapi_connect(const char *sock_path, const char *client_name)
{
	vapi_error_e rv;

	pthread_mutex_lock(&api_lock);
	if (api_up) {
		pthread_mutex_unlock(&api_lock);
		return 0;
	}
	if (!api_ctx && vapi_ctx_alloc(&api_ctx) != VAPI_OK) {
		pthread_mutex_unlock(&api_lock);
		return -1;
	}
	rv = vapi_connect_ex(api_ctx, client_name, sock_path, 64, 32,
			     VAPI_MODE_BLOCKING, true, true);
	if (rv == VAPI_OK)
		api_up = 1;
	pthread_mutex_unlock(&api_lock);
	return rv == VAPI_OK ? 0 : -(int)rv;
}

void vppapi_disconnect(void)
{
	pthread_mutex_lock(&api_lock);
	if (api_up)
		vapi_disconnect(api_ctx);
	api_up = 0;
	pthread_mutex_unlock(&api_lock);
}

int vppapi_is_connected(void)
{
	return api_up;
}

const char *vppapi_strerror(int rv)
{
	static __thread char buf[48];
	if (rv == 0)
		return "ok";
	if (rv < 0)
		snprintf(buf, sizeof(buf), "vapi error %d", -rv);
	else
		snprintf(buf, sizeof(buf), "vpp retval -%d", rv);
	return buf;
}

/* 所有回复都只带 retval，统一一个回调 */
#define RETVAL_CB(name)                                                        \
	static vapi_error_e name##_cb(struct vapi_ctx_s *ctx, void *cb_ctx,    \
				      vapi_error_e rv, bool is_last,           \
				      vapi_payload_##name##_reply *reply)      \
	{                                                                      \
		int *out = cb_ctx;                                             \
		(void)ctx;                                                     \
		(void)is_last;                                                 \
		if (rv != VAPI_OK)                                             \
			*out = -(int)rv;                                       \
		else if (reply)                                                \
			*out = reply->retval < 0 ? -reply->retval : 0;         \
		return VAPI_OK;                                                \
	}

RETVAL_CB(ip_route_add_del)
RETVAL_CB(sw_interface_add_del_address)
RETVAL_CB(sw_interface_set_flags)
RETVAL_CB(ip_table_add_del)
RETVAL_CB(sr_localsid_add_del)
RETVAL_CB(sw_interface_ip6_enable_disable)
RETVAL_CB(sw_interface_ip6_set_link_local_address)
RETVAL_CB(sr_policy_add)
RETVAL_CB(sr_policy_mod)
RETVAL_CB(sr_policy_del)
RETVAL_CB(sr_steering_add_del)
RETVAL_CB(sr_set_encap_source)

/* VAPI 失败一般是 VPP 重启或连接断开：标记断开，交给上层重连 */
static int finish(vapi_error_e rv, int result)
{
	if (rv != VAPI_OK) {
		if (rv == VAPI_ECON_FAIL || rv == VAPI_ENOTSOCK ||
		    rv == VAPI_EAGAIN || rv == VAPI_ENORESP)
			api_up = 0;
		return -(int)rv;
	}
	return result;
}

static void fill_addr(vapi_type_address *a, int af, const uint8_t *addr)
{
	memset(a, 0, sizeof(*a));
	if (af == VPPAPI_AF_IP6) {
		a->af = ADDRESS_IP6;
		memcpy(a->un.ip6, addr, 16);
	} else {
		a->af = ADDRESS_IP4;
		memcpy(a->un.ip4, addr, 4);
	}
}

int vppapi_route(int is_add, uint32_t table_id, int af, const uint8_t *prefix,
		 uint8_t plen, const struct vppapi_path *paths, int n_paths)
{
	vapi_msg_ip_route_add_del *m;
	vapi_error_e rv;
	int result = -1, i, j;

	if (!is_add)
		n_paths = 0;
	pthread_mutex_lock(&api_lock);
	if (!api_up) {
		pthread_mutex_unlock(&api_lock);
		return -(int)VAPI_ECON_FAIL;
	}
	m = vapi_alloc_ip_route_add_del(api_ctx, n_paths);
	if (!m) {
		pthread_mutex_unlock(&api_lock);
		return -(int)VAPI_ENOMEM;
	}
	m->payload.is_add = is_add;
	/* is_multipath=0：添加时整体替换该前缀的路径集，删除时整条删除 */
	m->payload.is_multipath = 0;
	m->payload.route.table_id = table_id;
	fill_addr(&m->payload.route.prefix.address, af, prefix);
	m->payload.route.prefix.len = plen;
	m->payload.route.n_paths = n_paths;
	for (i = 0; i < n_paths; i++) {
		vapi_type_fib_path *p = &m->payload.route.paths[i];
		const struct vppapi_path *s = &paths[i];
		memset(p, 0, sizeof(*p));
		p->sw_if_index = s->sw_if_index;
		/* 没有出接口时 VPP 在 path.table_id 指的表里递归解析下一跳（fib_api_path_decode）：
		 * 跨 VRF 路由要填下一跳所在 VRF 的表，不是路由自己的表 */
		p->table_id = s->has_nh_table ? s->nh_table : table_id;
		p->rpf_id = ~0;
		p->weight = s->weight ? s->weight : 1;
		p->preference = 0;
		p->type = s->drop ? FIB_API_PATH_TYPE_DROP
				  : FIB_API_PATH_TYPE_NORMAL;
		p->flags = FIB_API_PATH_FLAG_NONE;
		p->proto = (s->af == VPPAPI_AF_IP6 ||
			    (s->af == 0 && af == VPPAPI_AF_IP6))
				   ? FIB_API_PATH_NH_PROTO_IP6
				   : FIB_API_PATH_NH_PROTO_IP4;
		if (s->af == VPPAPI_AF_IP6)
			memcpy(p->nh.address.ip6, s->addr, 16);
		else if (s->af == VPPAPI_AF_IP4)
			memcpy(p->nh.address.ip4, s->addr, 4);
		p->nh.via_label = ~0;
		p->nh.obj_id = ~0;
		p->nh.classify_table_index = ~0;
		p->n_labels = s->n_labels;
		for (j = 0; j < s->n_labels && j < 8; j++) {
			p->label_stack[j].label = s->labels[j];
			p->label_stack[j].ttl = 64;
		}
	}
	rv = vapi_ip_route_add_del(api_ctx, m, ip_route_add_del_cb, &result);
	result = finish(rv, result);
	pthread_mutex_unlock(&api_lock);
	return result;
}

int vppapi_addr(int is_add, uint32_t sw_if_index, int af, const uint8_t *addr,
		uint8_t plen)
{
	vapi_msg_sw_interface_add_del_address *m;
	vapi_error_e rv;
	int result = -1;

	pthread_mutex_lock(&api_lock);
	if (!api_up) {
		pthread_mutex_unlock(&api_lock);
		return -(int)VAPI_ECON_FAIL;
	}
	m = vapi_alloc_sw_interface_add_del_address(api_ctx);
	if (!m) {
		pthread_mutex_unlock(&api_lock);
		return -(int)VAPI_ENOMEM;
	}
	m->payload.sw_if_index = sw_if_index;
	m->payload.is_add = is_add;
	m->payload.del_all = 0;
	fill_addr(&m->payload.prefix.address, af, addr);
	m->payload.prefix.len = plen;
	rv = vapi_sw_interface_add_del_address(api_ctx, m,
					       sw_interface_add_del_address_cb,
					       &result);
	result = finish(rv, result);
	pthread_mutex_unlock(&api_lock);
	return result;
}

int vppapi_if_admin(uint32_t sw_if_index, int up)
{
	vapi_msg_sw_interface_set_flags *m;
	vapi_error_e rv;
	int result = -1;

	pthread_mutex_lock(&api_lock);
	if (!api_up) {
		pthread_mutex_unlock(&api_lock);
		return -(int)VAPI_ECON_FAIL;
	}
	m = vapi_alloc_sw_interface_set_flags(api_ctx);
	if (!m) {
		pthread_mutex_unlock(&api_lock);
		return -(int)VAPI_ENOMEM;
	}
	m->payload.sw_if_index = sw_if_index;
	m->payload.flags = up ? IF_STATUS_API_FLAG_ADMIN_UP : 0;
	rv = vapi_sw_interface_set_flags(api_ctx, m, sw_interface_set_flags_cb,
					 &result);
	result = finish(rv, result);
	pthread_mutex_unlock(&api_lock);
	return result;
}

int vppapi_table(int is_add, int af, uint32_t table_id)
{
	vapi_msg_ip_table_add_del *m;
	vapi_error_e rv;
	int result = -1;

	if (table_id == 0)
		return 0;
	pthread_mutex_lock(&api_lock);
	if (!api_up) {
		pthread_mutex_unlock(&api_lock);
		return -(int)VAPI_ECON_FAIL;
	}
	m = vapi_alloc_ip_table_add_del(api_ctx);
	if (!m) {
		pthread_mutex_unlock(&api_lock);
		return -(int)VAPI_ENOMEM;
	}
	m->payload.is_add = is_add;
	m->payload.table.table_id = table_id;
	m->payload.table.is_ip6 = af == VPPAPI_AF_IP6;
	snprintf((char *)m->payload.table.name, sizeof(m->payload.table.name),
		 "frr-%u", table_id);
	rv = vapi_ip_table_add_del(api_ctx, m, ip_table_add_del_cb, &result);
	result = finish(rv, result);
	pthread_mutex_unlock(&api_lock);
	return result;
}

/* ------------------------------------------------------------------ */
/* SRv6 */

#define API_BEGIN(type, var)                                                   \
	vapi_msg_##type *var;                                                  \
	vapi_error_e rv;                                                       \
	int result = -1;                                                       \
	pthread_mutex_lock(&api_lock);                                         \
	if (!api_up) {                                                         \
		pthread_mutex_unlock(&api_lock);                               \
		return -(int)VAPI_ECON_FAIL;                                   \
	}                                                                      \
	var = vapi_alloc_##type(api_ctx);                                      \
	if (!var) {                                                            \
		pthread_mutex_unlock(&api_lock);                               \
		return -(int)VAPI_ENOMEM;                                      \
	}

#define API_END(type, var)                                                     \
	rv = vapi_##type(api_ctx, var, type##_cb, &result);                    \
	result = finish(rv, result);                                           \
	pthread_mutex_unlock(&api_lock);                                       \
	return result;

static void fill_sl(vapi_type_srv6_sid_list *d, const struct vppapi_sl *s)
{
	int i;

	memset(d, 0, sizeof(*d));
	d->num_sids = s->n_sids > VPPAPI_SR_MAX_SIDS ? VPPAPI_SR_MAX_SIDS
						      : s->n_sids;
	d->weight = s->weight ? s->weight : 1;
	for (i = 0; i < d->num_sids; i++)
		memcpy(d->sids[i], s->sids[i], 16);
}

int vppapi_sr_localsid(int is_add, const uint8_t *sid, int behavior,
		       uint32_t table, const uint8_t *nh6,
		       uint32_t sw_if_index, int psp)
{
	API_BEGIN(sr_localsid_add_del, m)
	m->payload.is_del = !is_add;
	memcpy(m->payload.localsid, sid, 16);
	m->payload.end_psp = psp ? true : false;
	m->payload.behavior = behavior;
	/* END.DT4/DT6：sw_if_index 字段携带解封装查表的表号（VPP 约定） */
	if (behavior == VPPAPI_SR_END_DT4 || behavior == VPPAPI_SR_END_DT6)
		m->payload.sw_if_index = table;
	else
		m->payload.sw_if_index = sw_if_index;
	m->payload.vlan_index = ~0;
	m->payload.fib_table = 0;
	if (nh6) {
		m->payload.nh_addr.af = ADDRESS_IP6;
		memcpy(m->payload.nh_addr.un.ip6, nh6, 16);
	}
	API_END(sr_localsid_add_del, m)
}

static int sr_policy_mod_add_sl(const uint8_t *bsid, const struct vppapi_sl *sl)
{
	API_BEGIN(sr_policy_mod, m)
	memcpy(m->payload.bsid_addr, bsid, 16);
	m->payload.sr_policy_index = ~0;
	m->payload.fib_table = 0;
	m->payload.operation = SR_POLICY_OP_API_ADD;
	m->payload.sl_index = ~0;
	m->payload.weight = sl->weight ? sl->weight : 1;
	fill_sl(&m->payload.sids, sl);
	API_END(sr_policy_mod, m)
}

static int sr_policy_add_one(const uint8_t *bsid, const struct vppapi_sl *sl)
{
	API_BEGIN(sr_policy_add, m)
	memcpy(m->payload.bsid_addr, bsid, 16);
	m->payload.weight = sl->weight ? sl->weight : 1;
	m->payload.is_encap = true;
	m->payload.is_spray = false;
	m->payload.fib_table = 0;
	fill_sl(&m->payload.sids, sl);
	API_END(sr_policy_add, m)
}

int vppapi_sr_policy_add(const uint8_t *bsid, const struct vppapi_sl *sls,
			 int n_sls)
{
	int i, rv;

	if (n_sls <= 0)
		return -1;
	rv = sr_policy_add_one(bsid, &sls[0]);
	if (rv)
		return rv;
	for (i = 1; i < n_sls; i++) {
		rv = sr_policy_mod_add_sl(bsid, &sls[i]);
		if (rv)
			return rv;
	}
	return 0;
}

int vppapi_sr_policy_del(const uint8_t *bsid)
{
	API_BEGIN(sr_policy_del, m)
	memcpy(m->payload.bsid_addr, bsid, 16);
	m->payload.sr_policy_index = ~0;
	API_END(sr_policy_del, m)
}

int vppapi_sr_steer(int is_add, uint32_t table_id, int af,
		    const uint8_t *prefix, uint8_t plen, const uint8_t *bsid)
{
	API_BEGIN(sr_steering_add_del, m)
	m->payload.is_del = !is_add;
	if (bsid)
		memcpy(m->payload.bsid_addr, bsid, 16);
	m->payload.sr_policy_index = ~0;
	m->payload.table_id = table_id;
	fill_addr(&m->payload.prefix.address, af, prefix);
	m->payload.prefix.len = plen;
	m->payload.sw_if_index = ~0;
	m->payload.traffic_type =
		af == VPPAPI_AF_IP6 ? SR_STEER_API_IPV6 : SR_STEER_API_IPV4;
	API_END(sr_steering_add_del, m)
}

int vppapi_sr_encap_source(const uint8_t *addr)
{
	API_BEGIN(sr_set_encap_source, m)
	memcpy(m->payload.encaps_source, addr, 16);
	API_END(sr_set_encap_source, m)
}

/* IPv6 链路本地：启用 IPv6 并固定为 zebra 记录的同一个地址 */
int vppapi_ip6_link_local(uint32_t sw_if_index, const uint8_t *ll)
{
	int r;
	{
		API_BEGIN(sw_interface_ip6_enable_disable, m)
		m->payload.sw_if_index = sw_if_index;
		m->payload.enable = true;
		rv = vapi_sw_interface_ip6_enable_disable(
			api_ctx, m, sw_interface_ip6_enable_disable_cb, &result);
		result = finish(rv, result);
		pthread_mutex_unlock(&api_lock);
		r = result;
	}
	if (r < 0)
		return r;
	{
		API_BEGIN(sw_interface_ip6_set_link_local_address, m)
		m->payload.sw_if_index = sw_if_index;
		memcpy(m->payload.ip, ll, 16);
		API_END(sw_interface_ip6_set_link_local_address, m)
	}
}
