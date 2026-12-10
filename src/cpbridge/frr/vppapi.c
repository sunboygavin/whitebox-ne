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

#include "vppapi.h"

DEFINE_VAPI_MSG_IDS_VPE_API_JSON;
DEFINE_VAPI_MSG_IDS_IP_API_JSON;
DEFINE_VAPI_MSG_IDS_INTERFACE_API_JSON;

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
		p->table_id = table_id;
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
