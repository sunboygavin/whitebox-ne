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

const char *vppapi_strerror(int rv);

#endif
