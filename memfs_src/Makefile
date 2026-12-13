# Builds memfs (WASI preview1 in-memory filesystem) with wasi-sdk.
# Usage: make WASI_SDK=/path/to/wasi-sdk
WASI_SDK ?= /opt/wasi-sdk
CC = $(WASI_SDK)/bin/clang
LD = $(WASI_SDK)/bin/wasm-ld
SYSROOT = $(WASI_SDK)/share/wasi-sysroot
LIBDIR = $(SYSROOT)/lib/wasm32-wasip1

memfs: memfs.o stb_sprintf.o
	$(LD) -L$(LIBDIR) --no-entry --export-dynamic --allow-undefined -o $@ $^ -lc

memfs.o: memfs.c
	$(CC) --target=wasm32-wasip1 --sysroot=$(SYSROOT) -O2 -Wall -Wextra -Wno-unused-parameter -c -o $@ $<

stb_sprintf.o: stb_sprintf.h
	$(CC) --target=wasm32-wasip1 --sysroot=$(SYSROOT) -DSTB_SPRINTF_IMPLEMENTATION -x c -O2 -c -o $@ $<

clean:
	rm -f memfs memfs.o stb_sprintf.o

.PHONY: clean
