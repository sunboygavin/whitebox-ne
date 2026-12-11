/* zebra_vpp 模块内部接口（zebra_vpp.c 与 zebra_vpp_srv6.c 之间） */
#ifndef ZEBRA_VPP_H
#define ZEBRA_VPP_H

struct zebra_dplane_ctx;
struct interface;

/* dplane 线程：SRv6 相关路由（seg6local 本端 SID、带 seg6 的 VPN 路由）。
 * 返回 true 表示已处理，结果写入 *rv；false 表示按普通路由处理。 */
bool zvpp_srv6_route(struct zebra_dplane_ctx *ctx, bool add, int *rv);
/* 主线程：接口按 VPP FIB 表号归入 VRF */
void zvpp_if_bind(struct interface *ifp, uint32_t sw_if_index, uint32_t table);
vrf_id_t zvpp_vrf_for_table(uint32_t table);
/* VPP 重连后重新下发 SRv6 状态 */
void zvpp_srv6_resync(void);
void zvpp_srv6_init(void);

#endif
