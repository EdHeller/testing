/* sys/wait.h for the WebAssembly (WASI) build of the classic ld and cctools' as: WASI starts no processes, so fork() fails
 * (wasi_port.c) and these are never reached. */
#ifndef LD_CLASSIC_WASI_SYS_WAIT_H
#define LD_CLASSIC_WASI_SYS_WAIT_H
#include <sys/types.h>
#ifdef __cplusplus
extern "C" {
#endif
#define WIFEXITED(s) (((s) & 0x7f) == 0)
#define WEXITSTATUS(s) (((s) >> 8) & 0xff)
#define WIFSIGNALED(s) (((s) & 0x7f) != 0 && ((s) & 0x7f) != 0x7f)
#define WTERMSIG(s) ((s) & 0x7f)
#define WIFSTOPPED(s) (((s) & 0xff) == 0x7f)
#define WSTOPSIG(s) WEXITSTATUS(s)
#define WNOHANG 1
pid_t wait(int *status);
pid_t waitpid(pid_t pid, int *status, int options);
pid_t fork(void);
pid_t vfork(void);
int execvp(const char *file, char *const argv[]);
int execv(const char *path, char *const argv[]);
#ifdef __cplusplus
}
#endif
#endif
