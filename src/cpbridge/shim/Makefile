# libcpb_shim.so：以 LD_PRELOAD 加载到 FRR 协议进程，报文改走 VPP cpbridge。
LIBDIR ?= /usr/lib/frr
CFLAGS ?= -O2 -g
override CFLAGS += -fPIC -Wall -fvisibility=hidden -I../include

all: libcpb_shim.so

libcpb_shim.so: cpb_shim.c ../include/cpbridge_proto.h
	$(CC) $(CFLAGS) -shared -o $@ cpb_shim.c -ldl -lpthread

install: libcpb_shim.so
	install -D -m 0755 libcpb_shim.so $(DESTDIR)$(LIBDIR)/libcpb_shim.so

clean:
	rm -f *.so

.PHONY: all install clean
