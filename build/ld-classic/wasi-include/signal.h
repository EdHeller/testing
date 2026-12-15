/* signal.h for the WebAssembly (WASI) builds of the classic ld, cctools' as and GCC: WASI's, and kill(), which wasi_port.c
 * has (it fails: there are no other processes). */
#include_next <signal.h>
#ifndef LD_CLASSIC_WASI_SIGNAL_H
#define LD_CLASSIC_WASI_SIGNAL_H
#include <sys/types.h>
#ifdef __cplusplus
extern "C" {
#endif
int kill(pid_t pid, int sig);
#ifdef __cplusplus
}
#endif
#endif
