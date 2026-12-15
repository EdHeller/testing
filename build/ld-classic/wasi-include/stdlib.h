/* stdlib.h for the WebAssembly (WASI) builds of the classic ld, cctools' as and GCC: WASI's, and mktemp() and mkstemp(),
 * which wasi_port.c has. */
#include_next <stdlib.h>
#ifndef LD_CLASSIC_WASI_STDLIB_H
#define LD_CLASSIC_WASI_STDLIB_H
#ifdef __cplusplus
extern "C" {
#endif
char *mktemp(char *templ);
int mkstemp(char *templ);
#ifdef __cplusplus
}
#endif
#endif
