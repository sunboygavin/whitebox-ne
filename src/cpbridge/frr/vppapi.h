/*
 * zebra 下发表项到 VPP 的薄封装。
 *
 * 只用标准 C 类型，内部用 VAPI（VPP 二进制 API）经 unix socket 连接 VPP。
 * 单独成文件是为了把 vppinfra 的头文件和 FRR 的头文件隔开（宏名冲突）。
 * 所有函数线程安全（内部互斥），返回 0 成功，<0 为 VAPI 错误，>0 为 VPP retval 取负。
 */
#ifndef ZEBRA_VPP_API_H
#define ZEBRA_VPP_API_H

#include <stdint.h>

#define VPPAPI_AF_IP4 4
#define VPPAPI_AF_IP6 6

struct vppapi_path {
	int af;		     /* 下一跳地址族；0 表示无下一跳地址（直连出接口或丢弃） */
	uint8_t addr[16];
	uint32_t sw_if_index; /* 0xffffffff 表示未指定 */
	uint8_t weight;
	uint8_t drop;	      /* 黑洞路由 */
	uint8_t n_labels;
	uint32_t labels[8];
	uint8_t has_nh_table; /* 下一跳在另一个 VRF 里解析（nexthop-vrf / 跨 VRF 路由） */
	uint32_t nh_table;
};

int vppapi_connect(const char *sock_path, const char *client_name);
void vppapi_disconnect(void);
int vppapi_is_connected(void);

int vppapi_route(int is_add, uint32_t table_id, int af, const uint8_t *prefix,
		 uint8_t plen, const struct vppapi_path *paths, int n_paths);
int vppapi_addr(int is_add, uint32_t sw_if_index, int af, const uint8_t *addr,
		uint8_t plen);
int vppapi_if_admin(uint32_t sw_if_index, int up);
int vppapi_table(int is_add, int af, uint32_t table_id);

/* SRv6（行为编号与 VPP sr_behavior 一致） */
#define VPPAPI_SR_END 1
#define VPPAPI_SR_END_X 2
#define VPPAPI_SR_END_DX6 6
#define VPPAPI_SR_END_DX4 7
#define VPPAPI_SR_END_DT6 8
#define VPPAPI_SR_END_DT4 9

#define VPPAPI_SR_MAX_SIDS 16

struct vppapi_sl {
	uint32_t weight;
	uint8_t n_sids;
	uint8_t sids[VPPAPI_SR_MAX_SIDS][16];
};

/* table：END.DT4/DT6 的解封装查表表号；nh6/sw_if_index：END.X */
int vppapi_sr_localsid(int is_add, const uint8_t *sid, int behavior,
		       uint32_t table, const uint8_t *nh6,
		       uint32_t sw_if_index, int psp);
/* 新建封装型 SR policy（H.Encaps），sls[0] 建策略，其余追加为 ECMP 段列表 */
int vppapi_sr_policy_add(const uint8_t *bsid, const struct vppapi_sl *sls,
			 int n_sls);
int vppapi_sr_policy_del(const uint8_t *bsid);
/* L3 引流：table 中的 prefix 走 bsid 对应的 policy */
int vppapi_sr_steer(int is_add, uint32_t table_id, int af,
		    const uint8_t *prefix, uint8_t plen, const uint8_t *bsid);
int vppapi_sr_encap_source(const uint8_t *addr);
int vppapi_ip6_link_local(uint32_t sw_if_index, const uint8_t *ll);

const char *vppapi_strerror(int rv);

#endif
