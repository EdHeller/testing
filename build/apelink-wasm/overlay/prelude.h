// Compatibility prelude: builds Cosmopolitan's apelink for wasm32-wasi.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <limits.h>
#include <assert.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <getopt.h>
#include <inttypes.h>
#include <stdckdint.h>
#define max_align_t cosmo_max_align_t
#include "libc/integral/c.inc"
#undef max_align_t
typedef int bool32;
#ifdef unassert
#undef unassert
#endif
#define unassert(x) assert(x)

#define _HOSTLINUX   1
#define _HOSTMETAL   2
#define _HOSTWINDOWS 4
#define _HOSTXNU     8
#define _HOSTOPENBSD 16
#define _HOSTFREEBSD 32
#define _HOSTNETBSD  64
int tinyprint(int, const char *, ...);
char *FormatInt32(char *, int32_t);
char *FormatUint32(char *, uint32_t);
char *FormatInt64(char *, int64_t);
char *FormatUint64(char *, uint64_t);

#include <stdalign.h>
#include <stdarg.h>
#define PROT_NONE  0
#define PROT_READ  1
#define PROT_WRITE 2
#define PROT_EXEC  4
#define MAP_PRIVATE 2
#define MAP_SHARED 1
#define MAP_FAILED ((void *)-1)
void *wc_mmap(void *, size_t, int, int, int, long);
#define mmap wc_mmap
void *mempcpy(void *, const void *, size_t);
int startswithi(const char *, const char *);
ssize_t wc_pwrite(int, const void *, size_t, off_t);
#define pwrite wc_pwrite
int wc_close(int);
#define close wc_close
