/* wasi-libc's stdio.h plus popen and pclose, which WASI lacks (wasi_port.c has stubs that fail with ENOSYS). */
#include_next <stdio.h>
#ifndef WASI_PORT_STDIO_H
#define WASI_PORT_STDIO_H
#ifdef __cplusplus
extern "C" {
#endif
FILE *popen(const char *, const char *);
int pclose(FILE *);
#ifdef __cplusplus
}
#endif
#endif
