/*
 * cpb_shim：FRR 协议进程的报文收发改走 VPP。
 *
 * 以 LD_PRELOAD 方式加载到 ospfd / bfdd / ripd / isisd 等进程里。协议进程原来的
 * 处理逻辑一行不改，它们创建的 IPv4/IPv6 raw socket、UDP socket、AF_PACKET
 * socket 被本库接管：
 *   - 返回给进程的 fd 是一对 AF_UNIX 数据报 socket 的一端，poll/read 语义不变；
 *   - 收：VPP cpbridge 插件经 punt 节点上送的报文，由本库后台线程按订阅分发，
 *         recvmsg 时还原源地址、IP_PKTINFO、IP_TTL、sockaddr_ll 等辅助信息；
 *   - 发：sendmsg/sendto 时把报文（必要时补 IP/UDP 头）写给 VPP，由 VPP 发出。
 * 内核协议栈完全不参与；控制面 netns 里也没有数据口。
 *
 * TCP（BGP）不经过本库，由 VPP host stack 承载，见 docs/开发说明-FRR与VPP合一.md。
 *
 * 环境变量：
 *   CPB_SOCKET     cpbridge socket（默认 /run/vpp/cpbridge.sock）
 *   CPB_SHIM_NAME  在 VPP 侧显示的客户端名（默认取进程名）
 *   CPB_SHIM_DEBUG 非空时把收发事件打到 stderr
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <arpa/inet.h>
#include <net/if.h>
#include <netinet/in.h>
#include <netinet/ip.h>
#include <netinet/ip6.h>
#include <netinet/udp.h>
#include <linux/if_packet.h>
#include <linux/if_ether.h>
#include <linux/if_arp.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <sys/un.h>

#include "cpbridge_proto.h"

#define MAX_FD 8192
#define MAX_IF 4096
#define SHIM_EXPORT __attribute__((visibility("default")))

enum shim_kind { SK_NONE = 0, SK_RAW = 1, SK_UDP = 2, SK_PKT = 3 };

struct shim_sock {
	int used;
	int peer;	  /* 本库写入端 */
	int family;	  /* AF_INET / AF_INET6 / AF_PACKET */
	int kind;
	int proto;	  /* raw 的 IP 协议号 */
	uint16_t lport;	  /* 主机序 */
	uint8_t laddr[16];
	int bound;
	char bind_dev[IFNAMSIZ];
	uint32_t bind_sw; /* SO_BINDTODEVICE / sll_ifindex 解析后的 sw_if_index */
	uint32_t mcast_sw;
	int hdrincl;
	int ttl, mcast_ttl, tos;
	int connected;
	uint8_t raddr[16];
	uint16_t rport;
};

/* 头部放在每个交给进程的数据报前面 */
struct shim_rx_meta {
	uint32_t sw_if_index;
	uint8_t af;
	uint8_t kind;
	uint8_t src_mac[6];
	uint8_t dst_mac[6];
	uint16_t pad;
};

struct shim_if {
	int valid;
	char name[CPB_IFNAMSIZ];
	uint8_t mac[6];
};

static struct shim_sock socks[MAX_FD];
static struct shim_if ifs[MAX_IF];
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t tx_lock = PTHREAD_MUTEX_INITIALIZER;
static int vpp_fd = -1;
static int started;
static int debug;
static char sock_path[108] = "/run/vpp/cpbridge.sock";
static char client_name[32];

/* 需要重放的订阅 */
static struct cpb_register regs[256];
static int n_regs;

static int (*real_socket)(int, int, int);
static int (*real_close)(int);
static int (*real_bind)(int, const struct sockaddr *, socklen_t);
static int (*real_connect)(int, const struct sockaddr *, socklen_t);
static int (*real_setsockopt)(int, int, int, const void *, socklen_t);
static int (*real_getsockopt)(int, int, int, void *, socklen_t *);
static int (*real_getsockname)(int, struct sockaddr *, socklen_t *);
static int (*real_getpeername)(int, struct sockaddr *, socklen_t *);
static ssize_t (*real_recv)(int, void *, size_t, int);
static ssize_t (*real_send)(int, const void *, size_t, int);

static void dbg(const char *fmt, ...)
{
	va_list ap;
	if (!debug)
		return;
	va_start(ap, fmt);
	fprintf(stderr, "cpb_shim[%d]: ", getpid());
	vfprintf(stderr, fmt, ap);
	fputc('\n', stderr);
	va_end(ap);
}

static void resolve(void)
{
	if (real_socket)
		return;
	debug = getenv("CPB_SHIM_DEBUG") && *getenv("CPB_SHIM_DEBUG");
	real_socket = dlsym(RTLD_NEXT, "socket");
	real_close = dlsym(RTLD_NEXT, "close");
	real_bind = dlsym(RTLD_NEXT, "bind");
	real_connect = dlsym(RTLD_NEXT, "connect");
	real_setsockopt = dlsym(RTLD_NEXT, "setsockopt");
	real_getsockopt = dlsym(RTLD_NEXT, "getsockopt");
	real_getsockname = dlsym(RTLD_NEXT, "getsockname");
	real_getpeername = dlsym(RTLD_NEXT, "getpeername");
	real_recv = dlsym(RTLD_NEXT, "recv");
	real_send = dlsym(RTLD_NEXT, "send");
}

static struct shim_sock *get(int fd)
{
	if (fd < 0 || fd >= MAX_FD || !socks[fd].used)
		return NULL;
	return &socks[fd];
}

static uint32_t name_to_sw(const char *name)
{
	int i;
	if (!name || !name[0])
		return CPB_ANY_SW_IF_INDEX;
	for (i = 0; i < MAX_IF; i++)
		if (ifs[i].valid && !strncmp(ifs[i].name, name, CPB_IFNAMSIZ))
			return (uint32_t)i;
	return CPB_ANY_SW_IF_INDEX;
}

static uint32_t ifindex_to_sw(int ifindex)
{
	if (ifindex <= 0 || !CPB_IFINDEX_IS_VPP((uint32_t)ifindex))
		return CPB_ANY_SW_IF_INDEX;
	return CPB_IFINDEX_TO_SW((uint32_t)ifindex);
}

/* ------------------------------------------------------------------ */
/* 与 VPP 的连接 */

static int vpp_send(uint16_t type, const void *a, uint32_t alen, const void *b,
		    uint32_t blen)
{
	struct cpb_hdr h = {.type = type, .len = sizeof(h) + alen + blen};
	struct iovec iov[3] = {{&h, sizeof(h)},
			       {(void *)a, alen},
			       {(void *)b, blen}};
	struct msghdr mh = {.msg_iov = iov, .msg_iovlen = 3};
	ssize_t n;

	pthread_mutex_lock(&tx_lock);
	n = vpp_fd >= 0 ? sendmsg(vpp_fd, &mh, MSG_NOSIGNAL) : -1;
	pthread_mutex_unlock(&tx_lock);
	return n < 0 ? -1 : 0;
}

static void add_reg(const struct cpb_register *r)
{
	int i;
	pthread_mutex_lock(&lock);
	for (i = 0; i < n_regs; i++)
		if (!memcmp(&regs[i], r, sizeof(*r))) {
			pthread_mutex_unlock(&lock);
			return;
		}
	if (n_regs < (int)(sizeof(regs) / sizeof(regs[0])))
		regs[n_regs++] = *r;
	pthread_mutex_unlock(&lock);
	vpp_send(CPB_REGISTER, r, sizeof(*r), NULL, 0);
}

static int vpp_connect_once(void)
{
	struct sockaddr_un sun = {.sun_family = AF_UNIX};
	struct cpb_hello hello = {.version = CPB_VERSION,
				  .role = CPB_ROLE_PROTO};
	int fd, i, sz = 4 << 20;

	fd = real_socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
	if (fd < 0)
		return -1;
	strncpy(sun.sun_path, sock_path, sizeof(sun.sun_path) - 1);
	if (real_connect(fd, (struct sockaddr *)&sun, sizeof(sun)) < 0) {
		real_close(fd);
		return -1;
	}
	real_setsockopt(fd, SOL_SOCKET, SO_SNDBUF, &sz, sizeof(sz));
	real_setsockopt(fd, SOL_SOCKET, SO_RCVBUF, &sz, sizeof(sz));
	pthread_mutex_lock(&tx_lock);
	vpp_fd = fd;
	pthread_mutex_unlock(&tx_lock);
	strncpy(hello.name, client_name, sizeof(hello.name) - 1);
	vpp_send(CPB_HELLO, &hello, sizeof(hello), NULL, 0);
	pthread_mutex_lock(&lock);
	for (i = 0; i < n_regs; i++) {
		struct cpb_register r = regs[i];
		pthread_mutex_unlock(&lock);
		vpp_send(CPB_REGISTER, &r, sizeof(r), NULL, 0);
		pthread_mutex_lock(&lock);
	}
	pthread_mutex_unlock(&lock);
	dbg("connected to %s", sock_path);
	return 0;
}

static int sock_matches(struct shim_sock *s, const struct cpb_pkt *p,
			const uint8_t *data, uint32_t len)
{
	uint8_t proto = 0;
	uint16_t dport = 0;
	const uint8_t *dst = NULL;
	int fam = p->af == CPB_AF_IP6 ? AF_INET6 : AF_INET;

	if (p->kind == CPB_K_OSI)
		return s->kind == SK_PKT &&
		       (s->bind_sw == CPB_ANY_SW_IF_INDEX ||
			s->bind_sw == p->sw_if_index);
	if (s->family != fam)
		return 0;
	if (s->bind_sw != CPB_ANY_SW_IF_INDEX && s->bind_sw != p->sw_if_index)
		return 0;
	if (fam == AF_INET) {
		const struct iphdr *ip = (const void *)data;
		uint32_t hl = ip->ihl * 4;
		if (len < sizeof(*ip))
			return 0;
		proto = ip->protocol;
		dst = (const uint8_t *)&ip->daddr;
		if (proto == IPPROTO_UDP && len >= hl + 8)
			dport = ntohs(((const struct udphdr *)(data + hl))->dest);
	} else {
		const struct ip6_hdr *ip6 = (const void *)data;
		if (len < sizeof(*ip6))
			return 0;
		proto = ip6->ip6_nxt;
		dst = (const uint8_t *)&ip6->ip6_dst;
		if (proto == IPPROTO_UDP && len >= 48)
			dport = ntohs(((const struct udphdr *)(ip6 + 1))->dest);
	}
	if (s->kind == SK_RAW)
		return p->kind == CPB_K_IP_PROTO && s->proto == proto;
	if (s->kind == SK_UDP) {
		static const uint8_t zero[16];
		int alen = fam == AF_INET ? 4 : 16;
		if (p->kind != CPB_K_UDP_PORT || s->lport != dport)
			return 0;
		/* 绑定了具体单播地址时只收发给该地址的报文；组播照收 */
		if (memcmp(s->laddr, zero, alen) && memcmp(s->laddr, dst, alen)) {
			if (fam == AF_INET ? !IN_MULTICAST(ntohl(*(uint32_t *)dst))
					   : dst[0] != 0xff)
				return 0;
		}
		return 1;
	}
	return 0;
}

static void dispatch_rx(const uint8_t *msg, uint32_t len)
{
	const struct cpb_pkt *p = (const void *)(msg + sizeof(struct cpb_hdr));
	const uint8_t *data = (const uint8_t *)(p + 1);
	uint32_t dlen = len - sizeof(struct cpb_hdr) - sizeof(*p);
	struct shim_rx_meta m = {.sw_if_index = p->sw_if_index,
				 .af = p->af,
				 .kind = p->kind};
	int fd;

	memcpy(m.src_mac, p->src_mac, 6);
	memcpy(m.dst_mac, p->dst_mac, 6);
	pthread_mutex_lock(&lock);
	for (fd = 0; fd < MAX_FD; fd++) {
		struct shim_sock *s = &socks[fd];
		struct iovec iov[2] = {{&m, sizeof(m)}, {(void *)data, dlen}};
		struct msghdr mh = {.msg_iov = iov, .msg_iovlen = 2};
		if (!s->used || !sock_matches(s, p, data, dlen))
			continue;
		if (sendmsg(s->peer, &mh, MSG_DONTWAIT | MSG_NOSIGNAL) < 0)
			dbg("fd %d rx queue full, drop", fd);
	}
	pthread_mutex_unlock(&lock);
}

static void *reader(void *arg)
{
	static uint8_t buf[CPB_MAX_MSG];
	(void)arg;
	for (;;) {
		if (vpp_fd < 0) {
			if (vpp_connect_once() < 0) {
				usleep(500 * 1000);
				continue;
			}
		}
		ssize_t n = real_recv(vpp_fd, buf, sizeof(buf), 0);
		if (n <= 0) {
			pthread_mutex_lock(&tx_lock);
			real_close(vpp_fd);
			vpp_fd = -1;
			pthread_mutex_unlock(&tx_lock);
			dbg("lost connection to VPP, retrying");
			continue;
		}
		struct cpb_hdr *h = (struct cpb_hdr *)buf;
		if ((size_t)n < sizeof(*h) || h->len != (uint32_t)n)
			continue;
		if (h->type == CPB_PKT_RX &&
		    (size_t)n >= sizeof(*h) + sizeof(struct cpb_pkt))
			dispatch_rx(buf, (uint32_t)n);
		else if ((h->type == CPB_IF_UPDATE || h->type == CPB_IF_DELETE) &&
			 (size_t)n >= sizeof(*h) + sizeof(struct cpb_if)) {
			struct cpb_if *ci = (struct cpb_if *)(h + 1);
			if (ci->sw_if_index < MAX_IF) {
				struct shim_if *e = &ifs[ci->sw_if_index];
				if (h->type == CPB_IF_DELETE)
					e->valid = 0;
				else {
					memcpy(e->name, ci->name, CPB_IFNAMSIZ);
					memcpy(e->mac, ci->mac, 6);
					e->valid = 1;
				}
			}
		}
	}
	return NULL;
}

/* 协议进程以 -d 方式启动时会 fork；后台线程不随 fork 继承，子进程里重新拉起 */
static void after_fork_child(void)
{
	pthread_t t;
	if (!started)
		return;
	pthread_mutex_init(&lock, NULL);
	pthread_mutex_init(&tx_lock, NULL);
	pthread_create(&t, NULL, reader, NULL);
	pthread_detach(t);
}

static void start(void)
{
	pthread_t t;
	const char *e;
	char comm[32] = "frr";
	FILE *f;

	if (__atomic_exchange_n(&started, 1, __ATOMIC_SEQ_CST))
		return;
	resolve();
	if ((e = getenv("CPB_SOCKET")) && *e)
		strncpy(sock_path, e, sizeof(sock_path) - 1);
	debug = getenv("CPB_SHIM_DEBUG") && *getenv("CPB_SHIM_DEBUG");
	if ((e = getenv("CPB_SHIM_NAME")) && *e)
		strncpy(client_name, e, sizeof(client_name) - 1);
	else if ((f = fopen("/proc/self/comm", "r"))) {
		if (fgets(comm, sizeof(comm), f))
			comm[strcspn(comm, "\n")] = 0;
		fclose(f);
		strncpy(client_name, comm, sizeof(client_name) - 1);
	}
	pthread_atfork(NULL, NULL, after_fork_child);
	vpp_connect_once();
	pthread_create(&t, NULL, reader, NULL);
	pthread_detach(t);
}

/* ------------------------------------------------------------------ */
/* socket 接管 */

SHIM_EXPORT int socket(int domain, int type, int protocol)
{
	int base = type & ~(SOCK_NONBLOCK | SOCK_CLOEXEC);
	int kind = SK_NONE, sv[2], sz = 1 << 20;
	struct shim_sock *s;

	resolve();
	if ((domain == AF_INET || domain == AF_INET6) && base == SOCK_RAW)
		kind = SK_RAW;
	else if ((domain == AF_INET || domain == AF_INET6) &&
		 base == SOCK_DGRAM &&
		 (protocol == 0 || protocol == IPPROTO_UDP))
		kind = SK_UDP;
	else if (domain == AF_PACKET && base == SOCK_DGRAM)
		kind = SK_PKT;
	if (kind == SK_NONE)
		return real_socket(domain, type, protocol);

	start();
	if (socketpair(AF_UNIX, SOCK_DGRAM | (type & (SOCK_NONBLOCK | SOCK_CLOEXEC)),
		       0, sv) < 0)
		return -1;
	if (sv[0] >= MAX_FD) {
		real_close(sv[0]);
		real_close(sv[1]);
		errno = EMFILE;
		return -1;
	}
	real_setsockopt(sv[0], SOL_SOCKET, SO_RCVBUF, &sz, sizeof(sz));
	real_setsockopt(sv[1], SOL_SOCKET, SO_SNDBUF, &sz, sizeof(sz));
	fcntl(sv[1], F_SETFD, FD_CLOEXEC);

	pthread_mutex_lock(&lock);
	s = &socks[sv[0]];
	memset(s, 0, sizeof(*s));
	s->used = 1;
	s->peer = sv[1];
	s->family = domain;
	s->kind = kind;
	s->proto = protocol;
	s->bind_sw = CPB_ANY_SW_IF_INDEX;
	s->mcast_sw = CPB_ANY_SW_IF_INDEX;
	s->ttl = kind == SK_PKT ? 0 : 64;
	s->mcast_ttl = 1;
	pthread_mutex_unlock(&lock);

	if (kind == SK_RAW) {
		struct cpb_register r = {.kind = CPB_K_IP_PROTO,
					 .af = domain == AF_INET6 ? CPB_AF_IP6
								  : CPB_AF_IP4,
					 .proto = (uint8_t)protocol,
					 .sw_if_index = CPB_ANY_SW_IF_INDEX};
		add_reg(&r);
	} else if (kind == SK_PKT) {
		struct cpb_register r = {.kind = CPB_K_OSI,
					 .sw_if_index = CPB_ANY_SW_IF_INDEX};
		add_reg(&r);
	}
	dbg("socket(%d,%d,%d) -> fd %d kind %d", domain, base, protocol, sv[0],
	    kind);
	return sv[0];
}

SHIM_EXPORT int close(int fd)
{
	struct shim_sock *s;
	resolve();
	pthread_mutex_lock(&lock);
	s = get(fd);
	if (s) {
		real_close(s->peer);
		s->used = 0;
	}
	pthread_mutex_unlock(&lock);
	return real_close(fd);
}

SHIM_EXPORT int bind(int fd, const struct sockaddr *sa, socklen_t len)
{
	struct shim_sock *s;
	resolve();
	s = get(fd);
	if (!s)
		return real_bind(fd, sa, len);
	/* 收包线程按这些字段匹配套接字（sock_matches），改字段与它互斥，避免读到改了一半的地址 */
	pthread_mutex_lock(&lock);
	if (s->kind == SK_PKT) {
		const struct sockaddr_ll *ll = (const void *)sa;
		s->bind_sw = ifindex_to_sw(ll->sll_ifindex);
		s->bound = 1;
		pthread_mutex_unlock(&lock);
		return 0;
	}
	if (sa->sa_family == AF_INET) {
		const struct sockaddr_in *in = (const void *)sa;
		memset(s->laddr, 0, 16);
		memcpy(s->laddr, &in->sin_addr, 4);
		s->lport = ntohs(in->sin_port);
	} else if (sa->sa_family == AF_INET6) {
		const struct sockaddr_in6 *in6 = (const void *)sa;
		memcpy(s->laddr, &in6->sin6_addr, 16);
		s->lport = ntohs(in6->sin6_port);
	}
	s->bound = 1;
	pthread_mutex_unlock(&lock);
	/* 只为监听端口登记截获；BFD 等发送用的临时源端口不需要 */
	if (s->kind == SK_UDP && s->lport && s->lport < 49152) {
		struct cpb_register r = {.kind = CPB_K_UDP_PORT,
					 .af = s->family == AF_INET6 ? CPB_AF_IP6
								     : CPB_AF_IP4,
					 .port = s->lport,
					 .sw_if_index = CPB_ANY_SW_IF_INDEX};
		add_reg(&r);
	}
	dbg("bind fd %d port %u", fd, s->lport);
	return 0;
}

/*
 * VCL（VPP 会话层）上的 TCP：非阻塞 connect 之后，VPP 的"已连接"事件可能晚于
 * 应用的第一次读到达，这时 read 返回 ENOTCONN，bgpd 会当作致命错误重建会话
 * （日志 "bgp_read_packet error: Transport endpoint is not connected"）。
 * connect 后短时间内的 ENOTCONN 改报 EAGAIN，让应用按"暂无数据"重新等待。
 */
#define SHIM_MAX_TRACK_FD 65536
static uint32_t conn_sec[SHIM_MAX_TRACK_FD];

static uint32_t now_sec(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (uint32_t)ts.tv_sec + 1;
}

static void note_connect(int fd)
{
	if (fd >= 0 && fd < SHIM_MAX_TRACK_FD)
		conn_sec[fd] = now_sec();
}

static ssize_t fix_notconn(int fd, ssize_t rv)
{
	if (rv < 0 && errno == ENOTCONN && fd >= 0 && fd < SHIM_MAX_TRACK_FD &&
	    conn_sec[fd] && now_sec() - conn_sec[fd] <= 10 &&
	    getenv("CPB_SHIM_TCP_SOFTOPTS")) {
		errno = EAGAIN;
		usleep(1000);
	}
	return rv;
}

SHIM_EXPORT int connect(int fd, const struct sockaddr *sa, socklen_t len)
{
	struct shim_sock *s;
	resolve();
	s = get(fd);
	if (!s) {
		int rv = real_connect(fd, sa, len);
		if (rv == 0 || errno == EINPROGRESS)
			note_connect(fd);
		return rv;
	}
	pthread_mutex_lock(&lock);
	if (sa->sa_family == AF_INET) {
		const struct sockaddr_in *in = (const void *)sa;
		memset(s->raddr, 0, 16);
		memcpy(s->raddr, &in->sin_addr, 4);
		s->rport = ntohs(in->sin_port);
	} else if (sa->sa_family == AF_INET6) {
		const struct sockaddr_in6 *in6 = (const void *)sa;
		memcpy(s->raddr, &in6->sin6_addr, 16);
		s->rport = ntohs(in6->sin6_port);
	}
	s->connected = 1;
	pthread_mutex_unlock(&lock);
	return 0;
}

SHIM_EXPORT int setsockopt(int fd, int level, int name, const void *val,
			   socklen_t len)
{
	struct shim_sock *s;
	int iv = 0;

	resolve();
	s = get(fd);
	if (!s) {
		int rv = real_setsockopt(fd, level, name, val, len);
		/*
		 * bgpd 的 TCP 在 VPP host stack 上（VCL），VCL 不支持一部分 IP 层
		 * 选项（TTL/TOS/最小 TTL/绑定设备）。这些选项对会话建立不是必需的，
		 * 设置 CPB_SHIM_TCP_SOFTOPTS=1 时视为成功；TCP_MD5SIG 等安全相关的
		 * 选项仍按原样返回失败。
		 */
		if (rv < 0 && (errno == EOPNOTSUPP || errno == ENOPROTOOPT) &&
		    getenv("CPB_SHIM_TCP_SOFTOPTS") &&
		    ((level == IPPROTO_IP &&
		      (name == IP_TTL || name == IP_MINTTL || name == IP_TOS)) ||
		     (level == IPPROTO_IPV6 &&
		      (name == IPV6_UNICAST_HOPS || name == IPV6_TCLASS ||
		       name == IPV6_MINHOPCOUNT)) ||
		     (level == SOL_SOCKET &&
		      (name == SO_BINDTODEVICE || name == SO_PRIORITY)))) {
			dbg("tcp sockopt %d/%d not supported by host stack, ignored",
			    level, name);
			return 0;
		}
		return rv;
	}
	if (val && len >= sizeof(int))
		memcpy(&iv, val, sizeof(int));
	else if (val && len == 1)
		iv = *(const uint8_t *)val;

	if (level == SOL_SOCKET) {
		switch (name) {
		case SO_RCVBUF:
		case SO_RCVBUFFORCE:
			return real_setsockopt(fd, level, SO_RCVBUF, val, len);
		case SO_BINDTODEVICE: {
			char dev[IFNAMSIZ] = {};
			uint32_t sw;

			if (val && len)
				memcpy(dev, val, len < IFNAMSIZ ? len : IFNAMSIZ - 1);
			sw = name_to_sw(dev);
			pthread_mutex_lock(&lock);
			memcpy(s->bind_dev, dev, sizeof(s->bind_dev));
			s->bind_sw = sw;
			pthread_mutex_unlock(&lock);
			return 0;
		}
		default:
			return 0;
		}
	}
	if (level == IPPROTO_IP) {
		switch (name) {
		case IP_HDRINCL:
			s->hdrincl = iv;
			break;
		case IP_TTL:
			s->ttl = iv;
			break;
		case IP_MULTICAST_TTL:
			s->mcast_ttl = iv;
			break;
		case IP_TOS:
			s->tos = iv;
			break;
		case IP_MULTICAST_IF:
			if (len >= sizeof(struct ip_mreqn))
				s->mcast_sw = ifindex_to_sw(
					((const struct ip_mreqn *)val)->imr_ifindex);
			break;
		}
		return 0;
	}
	if (level == IPPROTO_IPV6) {
		switch (name) {
		case IPV6_UNICAST_HOPS:
			s->ttl = iv < 0 ? 64 : iv;
			break;
		case IPV6_MULTICAST_HOPS:
			s->mcast_ttl = iv < 0 ? 1 : iv;
			break;
		case IPV6_TCLASS:
			s->tos = iv;
			break;
		case IPV6_MULTICAST_IF:
			s->mcast_sw = ifindex_to_sw(iv);
			break;
		}
		return 0;
	}
	return 0; /* SOL_PACKET 成员、BPF 过滤器等：VPP 侧已按协议截获 */
}

SHIM_EXPORT int getsockopt(int fd, int level, int name, void *val,
			   socklen_t *len)
{
	struct shim_sock *s;
	resolve();
	s = get(fd);
	if (!s) {
		int rv = real_getsockopt(fd, level, name, val, len);
		/*
		 * VCL 的 poll 在混合 fd 时可能提前报可写，此时 SO_ERROR 为 0 但
		 * 连接尚未建立（getsockname 得到 0.0.0.0），bgpd 会因取不到本端
		 * 地址而复位会话。这里在报告成功前最多等 3 秒，直到本端地址就绪。
		 */
		if (rv == 0 && level == SOL_SOCKET && name == SO_ERROR && val &&
		    *(int *)val == 0 && getenv("CPB_SHIM_TCP_SOFTOPTS")) {
			int i;
			/* 以对端地址可取（连接真正建立）为准；绑了源地址
			 * （update-source）时本端地址一开始就有，不能作依据 */
			for (i = 0; i < 300; i++) {
				struct sockaddr_storage ss;
				socklen_t sl = sizeof(ss);

				memset(&ss, 0, sizeof(ss));
				if (real_getpeername(fd, (void *)&ss, &sl) == 0 &&
				    (ss.ss_family == AF_INET ||
				     ss.ss_family == AF_INET6))
					break;
				if (errno != ENOTCONN && errno != EINPROGRESS &&
				    errno != EAGAIN)
					break;
				usleep(10000);
			}
			/* 3 秒还没建立：如实报超时，让 bgpd 按连接失败重试，
			 * 而不是拿一个没有本端地址的连接继续（随后会被复位） */
			if (i == 300)
				*(int *)val = ETIMEDOUT;
		}
		return rv;
	}
	if (level == SOL_SOCKET && (name == SO_RCVBUF || name == SO_SNDBUF))
		return real_getsockopt(fd, level, name, val, len);
	if (val && len && *len >= sizeof(int))
		*(int *)val = 0;
	return 0;
}

SHIM_EXPORT int getsockname(int fd, struct sockaddr *sa, socklen_t *len)
{
	struct shim_sock *s;
	resolve();
	s = get(fd);
	if (!s) {
		int rv = real_getsockname(fd, sa, len);
		if (debug && rv == 0 && sa->sa_family == AF_INET)
			dbg("getsockname fd %d -> %s", fd,
			    inet_ntoa(((struct sockaddr_in *)sa)->sin_addr));
		return rv;
	}
	if (s->family == AF_INET && *len >= sizeof(struct sockaddr_in)) {
		struct sockaddr_in *in = (void *)sa;
		memset(in, 0, sizeof(*in));
		in->sin_family = AF_INET;
		memcpy(&in->sin_addr, s->laddr, 4);
		in->sin_port = htons(s->lport);
		*len = sizeof(*in);
	} else if (s->family == AF_INET6 &&
		   *len >= sizeof(struct sockaddr_in6)) {
		struct sockaddr_in6 *in6 = (void *)sa;
		memset(in6, 0, sizeof(*in6));
		in6->sin6_family = AF_INET6;
		memcpy(&in6->sin6_addr, s->laddr, 16);
		in6->sin6_port = htons(s->lport);
		*len = sizeof(*in6);
	}
	return 0;
}

/* ------------------------------------------------------------------ */
/* 发送 */

static uint16_t csum16(const void *data, size_t len, uint32_t sum)
{
	const uint8_t *p = data;
	while (len > 1) {
		sum += (p[0] << 8) | p[1];
		p += 2;
		len -= 2;
	}
	if (len)
		sum += p[0] << 8;
	while (sum >> 16)
		sum = (sum & 0xffff) + (sum >> 16);
	return (uint16_t)~sum;
}

static ssize_t shim_sendmsg(struct shim_sock *s, const struct msghdr *msg)
{
	static __thread uint8_t pkt[CPB_MAX_MSG];
	uint8_t payload[CPB_MAX_MSG];
	size_t plen = 0, i;
	struct cpb_pkt meta = {.sw_if_index = CPB_ANY_SW_IF_INDEX};
	uint8_t dst[16] = {0}, src[16] = {0};
	uint16_t dport = 0;
	int ifindex = 0, ttl = -1, is_mcast = 0;
	uint32_t out = 0;
	struct cmsghdr *cm;

	for (i = 0; i < (size_t)msg->msg_iovlen; i++) {
		if (plen + msg->msg_iov[i].iov_len > sizeof(payload)) {
			errno = EMSGSIZE;
			return -1;
		}
		memcpy(payload + plen, msg->msg_iov[i].iov_base,
		       msg->msg_iov[i].iov_len);
		plen += msg->msg_iov[i].iov_len;
	}

	/* 目的地址 */
	if (msg->msg_name && s->family == AF_INET) {
		const struct sockaddr_in *in = msg->msg_name;
		memcpy(dst, &in->sin_addr, 4);
		dport = ntohs(in->sin_port);
	} else if (msg->msg_name && s->family == AF_INET6) {
		const struct sockaddr_in6 *in6 = msg->msg_name;
		memcpy(dst, &in6->sin6_addr, 16);
		dport = ntohs(in6->sin6_port);
		if (in6->sin6_scope_id)
			ifindex = in6->sin6_scope_id;
	} else if (s->connected) {
		memcpy(dst, s->raddr, 16);
		dport = s->rport;
	}

	/* 辅助数据：出接口、源地址、TTL */
	for (cm = msg->msg_controllen ? CMSG_FIRSTHDR((struct msghdr *)msg)
				      : NULL;
	     cm; cm = CMSG_NXTHDR((struct msghdr *)msg, cm)) {
		if (cm->cmsg_level == IPPROTO_IP && cm->cmsg_type == IP_PKTINFO) {
			struct in_pktinfo *pi = (void *)CMSG_DATA(cm);
			ifindex = pi->ipi_ifindex;
			if (pi->ipi_spec_dst.s_addr)
				memcpy(src, &pi->ipi_spec_dst, 4);
		} else if (cm->cmsg_level == IPPROTO_IP &&
			   cm->cmsg_type == IP_TTL) {
			memcpy(&ttl, CMSG_DATA(cm), sizeof(int));
		} else if (cm->cmsg_level == IPPROTO_IPV6 &&
			   cm->cmsg_type == IPV6_PKTINFO) {
			struct in6_pktinfo *pi = (void *)CMSG_DATA(cm);
			ifindex = pi->ipi6_ifindex;
			memcpy(src, &pi->ipi6_addr, 16);
		} else if (cm->cmsg_level == IPPROTO_IPV6 &&
			   cm->cmsg_type == IPV6_HOPLIMIT) {
			memcpy(&ttl, CMSG_DATA(cm), sizeof(int));
		}
	}

	if (s->kind == SK_PKT) {
		const struct sockaddr_ll *ll = msg->msg_name;
		if (!ll) {
			errno = EDESTADDRREQ;
			return -1;
		}
		meta.kind = CPB_K_OSI;
		meta.sw_if_index = ifindex_to_sw(ll->sll_ifindex);
		if (meta.sw_if_index == CPB_ANY_SW_IF_INDEX)
			meta.sw_if_index = s->bind_sw;
		memcpy(meta.dst_mac, ll->sll_addr, 6);
		if (vpp_send(CPB_PKT_TX, &meta, sizeof(meta), payload, plen) < 0)
			dbg("osi tx dropped (no VPP)");
		return (ssize_t)plen;
	}

	if (s->family == AF_INET)
		is_mcast = IN_MULTICAST(ntohl(*(uint32_t *)dst)) ||
			   *(uint32_t *)dst == 0xffffffff;
	else
		is_mcast = dst[0] == 0xff;

	/* 出接口：IP_PKTINFO > 组播出接口 > SO_BINDTODEVICE > 查 FIB */
	if (ifindex)
		meta.sw_if_index = ifindex_to_sw(ifindex);
	else if (is_mcast && s->mcast_sw != CPB_ANY_SW_IF_INDEX)
		meta.sw_if_index = s->mcast_sw;
	else {
		if (s->bind_sw == CPB_ANY_SW_IF_INDEX && s->bind_dev[0])
			s->bind_sw = name_to_sw(s->bind_dev);
		meta.sw_if_index = s->bind_sw;
	}
	if (ttl < 0)
		ttl = is_mcast ? s->mcast_ttl : s->ttl;
	if (!memcmp(src, "\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0", 16))
		memcpy(src, s->laddr, 16);

	meta.kind = s->kind == SK_UDP ? CPB_K_UDP_PORT : CPB_K_IP_PROTO;
	if (s->family == AF_INET) {
		struct iphdr *ip = (void *)pkt;
		meta.af = CPB_AF_IP4;
		if (s->kind == SK_RAW && s->hdrincl) {
			if (plen < sizeof(*ip)) {
				errno = EINVAL;
				return -1;
			}
			memcpy(pkt, payload, plen);
			ip->tot_len = htons((uint16_t)plen);
			if (!ip->saddr)
				memcpy(&ip->saddr, src, 4);
			ip->check = 0;
			out = plen;
		} else {
			uint32_t hl = sizeof(*ip);
			uint32_t l4 = s->kind == SK_UDP ? sizeof(struct udphdr) : 0;
			memset(ip, 0, hl);
			ip->version = 4;
			ip->ihl = 5;
			ip->tos = s->tos;
			ip->tot_len = htons((uint16_t)(hl + l4 + plen));
			ip->id = htons((uint16_t)rand());
			ip->ttl = ttl;
			ip->protocol = s->kind == SK_UDP ? IPPROTO_UDP : s->proto;
			memcpy(&ip->saddr, src, 4);
			memcpy(&ip->daddr, dst, 4);
			if (s->kind == SK_UDP) {
				struct udphdr *u = (void *)(pkt + hl);
				u->source = htons(s->lport);
				u->dest = htons(dport);
				u->len = htons((uint16_t)(l4 + plen));
				u->check = 0; /* IPv4 UDP 校验和可为 0 */
			}
			memcpy(pkt + hl + l4, payload, plen);
			ip->check = htons(csum16(ip, hl, 0));
			out = hl + l4 + plen;
		}
	} else {
		struct ip6_hdr *ip6 = (void *)pkt;
		uint32_t l4 = s->kind == SK_UDP ? sizeof(struct udphdr) : 0;
		meta.af = CPB_AF_IP6;
		memset(ip6, 0, sizeof(*ip6));
		ip6->ip6_flow = htonl((6u << 28) | ((uint32_t)s->tos << 20));
		ip6->ip6_plen = htons((uint16_t)(l4 + plen));
		ip6->ip6_nxt = s->kind == SK_UDP ? IPPROTO_UDP : s->proto;
		ip6->ip6_hlim = ttl;
		memcpy(&ip6->ip6_src, src, 16);
		memcpy(&ip6->ip6_dst, dst, 16);
		if (s->kind == SK_UDP) {
			struct udphdr *u = (void *)(ip6 + 1);
			u->source = htons(s->lport);
			u->dest = htons(dport);
			u->len = htons((uint16_t)(l4 + plen));
			u->check = 0; /* 源地址未定时由 VPP 补齐并计算 */
		}
		memcpy(pkt + sizeof(*ip6) + l4, payload, plen);
		out = sizeof(*ip6) + l4 + plen;
	}

	if (vpp_send(CPB_PKT_TX, &meta, sizeof(meta), pkt, out) < 0)
		dbg("tx dropped (no VPP)");
	else
		dbg("tx kind %d sw %d len %u", meta.kind, (int)meta.sw_if_index,
		    out);
	return (ssize_t)plen;
}

SHIM_EXPORT ssize_t sendmsg(int fd, const struct msghdr *msg, int flags)
{
	static ssize_t (*real)(int, const struct msghdr *, int);
	struct shim_sock *s = get(fd);
	if (!s) {
		if (!real)
			real = dlsym(RTLD_NEXT, "sendmsg");
		return real(fd, msg, flags);
	}
	return shim_sendmsg(s, msg);
}

SHIM_EXPORT ssize_t sendto(int fd, const void *buf, size_t len, int flags,
			   const struct sockaddr *to, socklen_t tolen)
{
	static ssize_t (*real)(int, const void *, size_t, int,
			       const struct sockaddr *, socklen_t);
	struct shim_sock *s = get(fd);
	struct iovec iov = {(void *)buf, len};
	struct msghdr mh = {.msg_name = (void *)to,
			    .msg_namelen = tolen,
			    .msg_iov = &iov,
			    .msg_iovlen = 1};
	if (!s) {
		if (!real)
			real = dlsym(RTLD_NEXT, "sendto");
		return real(fd, buf, len, flags, to, tolen);
	}
	return shim_sendmsg(s, &mh);
}

SHIM_EXPORT ssize_t send(int fd, const void *buf, size_t len, int flags)
{
	struct shim_sock *s = get(fd);
	resolve();
	if (!s)
		return real_send(fd, buf, len, flags);
	return sendto(fd, buf, len, flags, NULL, 0);
}

/* ------------------------------------------------------------------ */
/* 接收 */

static void put_cmsg(struct msghdr *msg, size_t *used, int level, int type,
		     const void *data, size_t dlen)
{
	struct cmsghdr *cm;
	if (!msg->msg_control ||
	    *used + CMSG_SPACE(dlen) > (size_t)msg->msg_controllen) {
		msg->msg_flags |= MSG_CTRUNC;
		return;
	}
	cm = (struct cmsghdr *)((uint8_t *)msg->msg_control + *used);
	cm->cmsg_level = level;
	cm->cmsg_type = type;
	cm->cmsg_len = CMSG_LEN(dlen);
	memcpy(CMSG_DATA(cm), data, dlen);
	*used += CMSG_SPACE(dlen);
}

static ssize_t shim_recvmsg(int fd, struct shim_sock *s, struct msghdr *msg,
			    int flags)
{
	static __thread uint8_t buf[CPB_MAX_MSG + sizeof(struct shim_rx_meta)];
	struct shim_rx_meta *m = (void *)buf;
	uint8_t *data = buf + sizeof(*m), *pl;
	ssize_t n;
	size_t dlen, plen, off = 0, used = 0, i;
	int ifindex;

	resolve();
	n = real_recv(fd, buf, sizeof(buf),
		      flags & (MSG_DONTWAIT | MSG_PEEK | MSG_WAITALL));
	if (n < 0)
		return n;
	if ((size_t)n < sizeof(*m)) {
		errno = EAGAIN;
		return -1;
	}
	dlen = n - sizeof(*m);
	ifindex = (int)CPB_SW_TO_IFINDEX(m->sw_if_index);
	msg->msg_flags = 0;

	if (s->kind == SK_PKT) {
		pl = data;
		plen = dlen;
		if (msg->msg_name && msg->msg_namelen >= sizeof(struct sockaddr_ll)) {
			struct sockaddr_ll *ll = msg->msg_name;
			memset(ll, 0, sizeof(*ll));
			ll->sll_family = AF_PACKET;
			ll->sll_protocol = htons(0x00FE);
			ll->sll_ifindex = ifindex;
			ll->sll_hatype = ARPHRD_ETHER;
			ll->sll_pkttype = (m->dst_mac[0] & 1) ? PACKET_MULTICAST
							      : PACKET_HOST;
			ll->sll_halen = 6;
			memcpy(ll->sll_addr, m->src_mac, 6);
			msg->msg_namelen = sizeof(*ll);
		}
	} else if (m->af == CPB_AF_IP4) {
		struct iphdr *ip = (void *)data;
		size_t hl = ip->ihl * 4;
		struct in_pktinfo pi = {.ipi_ifindex = ifindex};
		int ttl = ip->ttl;
		uint16_t sport = 0;

		if (s->kind == SK_RAW) {
			pl = data;
			plen = dlen;
		} else {
			struct udphdr *u = (void *)(data + hl);
			sport = ntohs(u->source);
			pl = data + hl + sizeof(*u);
			plen = dlen - hl - sizeof(*u);
		}
		if (msg->msg_name && msg->msg_namelen >= sizeof(struct sockaddr_in)) {
			struct sockaddr_in *in = msg->msg_name;
			memset(in, 0, sizeof(*in));
			in->sin_family = AF_INET;
			in->sin_addr.s_addr = ip->saddr;
			in->sin_port = htons(sport);
			msg->msg_namelen = sizeof(*in);
		}
		pi.ipi_addr.s_addr = ip->daddr;
		pi.ipi_spec_dst.s_addr = ip->daddr;
		put_cmsg(msg, &used, IPPROTO_IP, IP_PKTINFO, &pi, sizeof(pi));
		put_cmsg(msg, &used, IPPROTO_IP, IP_TTL, &ttl, sizeof(ttl));
	} else {
		struct ip6_hdr *ip6 = (void *)data;
		struct in6_pktinfo pi = {.ipi6_ifindex = ifindex};
		int hlim = ip6->ip6_hlim;
		uint16_t sport = 0;

		/* IPv6 raw socket 与 UDP 都不带 IPv6 头 */
		if (s->kind == SK_RAW) {
			pl = data + sizeof(*ip6);
			plen = dlen - sizeof(*ip6);
		} else {
			struct udphdr *u = (void *)(ip6 + 1);
			sport = ntohs(u->source);
			pl = data + sizeof(*ip6) + sizeof(*u);
			plen = dlen - sizeof(*ip6) - sizeof(*u);
		}
		if (msg->msg_name &&
		    msg->msg_namelen >= sizeof(struct sockaddr_in6)) {
			struct sockaddr_in6 *in6 = msg->msg_name;
			memset(in6, 0, sizeof(*in6));
			in6->sin6_family = AF_INET6;
			memcpy(&in6->sin6_addr, &ip6->ip6_src, 16);
			in6->sin6_port = htons(sport);
			if (IN6_IS_ADDR_LINKLOCAL(&ip6->ip6_src))
				in6->sin6_scope_id = ifindex;
			msg->msg_namelen = sizeof(*in6);
		}
		memcpy(&pi.ipi6_addr, &ip6->ip6_dst, 16);
		put_cmsg(msg, &used, IPPROTO_IPV6, IPV6_PKTINFO, &pi, sizeof(pi));
		put_cmsg(msg, &used, IPPROTO_IPV6, IPV6_HOPLIMIT, &hlim,
			 sizeof(hlim));
	}
	msg->msg_controllen = used;

	for (i = 0; i < (size_t)msg->msg_iovlen && off < plen; i++) {
		size_t c = msg->msg_iov[i].iov_len;
		if (c > plen - off)
			c = plen - off;
		memcpy(msg->msg_iov[i].iov_base, pl + off, c);
		off += c;
	}
	if (off < plen)
		msg->msg_flags |= MSG_TRUNC;
	if (flags & MSG_TRUNC)
		return (ssize_t)plen;
	return (ssize_t)off;
}

SHIM_EXPORT ssize_t recvmsg(int fd, struct msghdr *msg, int flags)
{
	static ssize_t (*real)(int, struct msghdr *, int);
	struct shim_sock *s = get(fd);
	if (!s) {
		if (!real)
			real = dlsym(RTLD_NEXT, "recvmsg");
		return real(fd, msg, flags);
	}
	return shim_recvmsg(fd, s, msg, flags);
}

SHIM_EXPORT ssize_t recvfrom(int fd, void *buf, size_t len, int flags,
			     struct sockaddr *from, socklen_t *fromlen)
{
	static ssize_t (*real)(int, void *, size_t, int, struct sockaddr *,
			       socklen_t *);
	struct shim_sock *s = get(fd);
	struct iovec iov = {buf, len};
	struct msghdr mh = {.msg_name = from,
			    .msg_namelen = fromlen ? *fromlen : 0,
			    .msg_iov = &iov,
			    .msg_iovlen = 1};
	ssize_t n;
	if (!s) {
		if (!real)
			real = dlsym(RTLD_NEXT, "recvfrom");
		return real(fd, buf, len, flags, from, fromlen);
	}
	n = shim_recvmsg(fd, s, &mh, flags);
	if (n >= 0 && fromlen)
		*fromlen = mh.msg_namelen;
	return n;
}

SHIM_EXPORT ssize_t recv(int fd, void *buf, size_t len, int flags)
{
	struct shim_sock *s = get(fd);
	resolve();
	if (!s)
		return fix_notconn(fd, real_recv(fd, buf, len, flags));
	return recvfrom(fd, buf, len, flags, NULL, NULL);
}

/* _FORTIFY_SOURCE 版本 */
SHIM_EXPORT ssize_t __recv_chk(int fd, void *buf, size_t len, size_t buflen,
			       int flags)
{
	(void)buflen;
	return recv(fd, buf, len, flags);
}

SHIM_EXPORT ssize_t __recvfrom_chk(int fd, void *buf, size_t len,
				   size_t buflen, int flags,
				   struct sockaddr *from, socklen_t *fromlen)
{
	(void)buflen;
	return recvfrom(fd, buf, len, flags, from, fromlen);
}

/* ------------------------------------------------------------------ */
/*
 * bgpd 的 TCP 由 VPP host stack 承载（VCL LD_PRELOAD）。VCL 的 LDP 没有实现
 * ppoll，而 FRR 事件循环在 Linux 上用 ppoll。CPB_SHIM_PPOLL_TO_POLL=1 时把
 * ppoll 转成 poll 交给 VCL 处理；信号掩码不再原子切换，FRR 的信号由自身的
 * sigevent 机制轮询处理，不受影响。
 */
#include <poll.h>
#include <signal.h>
#include <time.h>

/*
 * VCL 的 LDP poll 带超时等待时是忙轮询（VPP 会话与内核 fd 交替以 0 超时查询，直到超时），
 * bgpd 主线程和 I/O 线程空闲时各占大半个核。这里改成：0 超时查一次，没有事件就睡一小会，
 * 睡眠从 50 微秒起按倍数增长到上限（CPB_SHIM_POLL_MAX_US，缺省 1000 微秒），有事件立即返回。
 * 事件延迟最多增加约 1 毫秒，对 BGP 无影响；CPB_SHIM_POLL_MAX_US=0 恢复原来的忙轮询。
 */
static int poll_backoff(int (*real_poll)(struct pollfd *, nfds_t, int),
			struct pollfd *fds, nfds_t nfds, int ms)
{
	static long max_us = -1;
	struct timespec t0, now, ts;
	long sleep_us = 50, left_us;
	int r;

	if (max_us < 0) {
		const char *e = getenv("CPB_SHIM_POLL_MAX_US");
		max_us = e && *e ? atol(e) : 1000;
	}
	if (ms == 0 || max_us == 0)
		return real_poll(fds, nfds, ms);
	clock_gettime(CLOCK_MONOTONIC, &t0);
	for (;;) {
		r = real_poll(fds, nfds, 0);
		if (r != 0)
			return r;
		left_us = sleep_us;
		if (ms > 0) {
			clock_gettime(CLOCK_MONOTONIC, &now);
			left_us = (long)ms * 1000 -
				  ((now.tv_sec - t0.tv_sec) * 1000000L +
				   (now.tv_nsec - t0.tv_nsec) / 1000);
			if (left_us <= 0)
				return 0;
			if (left_us > sleep_us)
				left_us = sleep_us;
		}
		ts.tv_sec = 0;
		ts.tv_nsec = left_us * 1000;
		nanosleep(&ts, NULL);
		if (sleep_us < max_us) {
			sleep_us *= 2;
			if (sleep_us > max_us)
				sleep_us = max_us;
		}
	}
}

SHIM_EXPORT int ppoll(struct pollfd *fds, nfds_t nfds,
		      const struct timespec *tmo, const sigset_t *sigmask)
{
	static int (*real_ppoll)(struct pollfd *, nfds_t,
				 const struct timespec *, const sigset_t *);
	static int (*real_poll)(struct pollfd *, nfds_t, int);
	static int mode = -1;
	int ms;

	if (mode < 0) {
		const char *e = getenv("CPB_SHIM_PPOLL_TO_POLL");
		mode = e && *e == '1';
		real_ppoll = dlsym(RTLD_NEXT, "ppoll");
		real_poll = dlsym(RTLD_NEXT, "poll");
	}
	if (!mode)
		return real_ppoll(fds, nfds, tmo, sigmask);
	(void)sigmask;
	if (!tmo)
		ms = -1;
	else
		ms = (int)(tmo->tv_sec * 1000 + (tmo->tv_nsec + 999999) / 1000000);
	return poll_backoff(real_poll, fds, nfds, ms);
}

/*
 * FRR 以 _FORTIFY_SOURCE 编译时 read() 会变成 __read_chk()，VCL 的 LD_PRELOAD
 * 不接管这个符号，bgpd 对 VPP host stack 会话的读会落到 libc 上失败（EBADF）。
 * 这里转回 read()，由后面的 VCL 处理。
 */
static ssize_t (*next_read)(int, void *, size_t);

SHIM_EXPORT ssize_t read(int fd, void *buf, size_t nbytes)
{
	if (!next_read)
		next_read = dlsym(RTLD_NEXT, "read");
	return fix_notconn(fd, next_read(fd, buf, nbytes));
}

SHIM_EXPORT ssize_t __read_chk(int fd, void *buf, size_t nbytes, size_t buflen)
{
	(void)buflen;
	return read(fd, buf, nbytes);
}
