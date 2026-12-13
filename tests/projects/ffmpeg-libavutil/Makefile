CC ?= cc
CFLAGS ?= -O2
CPPFLAGS += -I. -DHAVE_AV_CONFIG_H -D_GNU_SOURCE
OBJS = libavutil/md5.o libavutil/adler32.o libavutil/base64.o libavutil/mem.o libavutil/error.o libavutil/avstring.o libavutil/mathematics.o libavutil/rational.o libavutil/intmath.o libavutil/log.o libavutil/bprint.o libavutil/reverse.o libavutil/utils.o libavutil/crc.o libavutil/sha.o libavutil/time.o libavutil/log2_tab.o
all: demo
libavutil.a: $(OBJS)
	$(AR) rc $@ $^
demo: demo.o libavutil.a
	$(CC) -o $@ demo.o libavutil.a -lm
