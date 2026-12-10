# zebra_vpp.so：zebra 的 VPP 数据面模块。
# 需要与运行中 zebra 同一份已 configure+编译的 FRR 源码树（FRR_SRC），以及 vpp-dev。
#   make FRR_SRC=/path/to/frr && make install
FRR_SRC ?= /usr/src/frr
MODULEDIR ?= /usr/lib/frr/modules
CFLAGS ?= -O2 -g
CFLAGS += -fPIC -Wall -I../include
FRR_CFLAGS = -DHAVE_CONFIG_H -I$(FRR_SRC) -I$(FRR_SRC)/lib -I$(FRR_SRC)/include

all: zebra_vpp.so

vppapi.o: vppapi.c vppapi.h
	$(CC) $(CFLAGS) -c $< -o $@

zebra_vpp.o: zebra_vpp.c vppapi.h ../include/cpbridge_proto.h
	$(CC) $(CFLAGS) $(FRR_CFLAGS) -c $< -o $@

zebra_vpp.so: zebra_vpp.o vppapi.o
	$(CC) -shared -o $@ $^ -lvapiclient -lvppinfra -lpthread

install: zebra_vpp.so
	install -D -m 0644 zebra_vpp.so $(DESTDIR)$(MODULEDIR)/zebra_vpp.so

clean:
	rm -f *.o *.so

.PHONY: all install clean
