/* Included before every file of the classic ld, cctools' as and GCC when they are built for WebAssembly (WASI): what WASI
 * lacks. Programs are never started from inside them in the page, so popen and the like fail as on a system without them. */
#ifndef LD_CLASSIC_WASI_PORT_H
#define LD_CLASSIC_WASI_PORT_H
#include <stdio.h>
#include <sys/types.h>
FILE *popen(const char *command, const char *mode);
int pclose(FILE *stream);
mode_t umask(mode_t mask);
uid_t getuid(void);
gid_t getgid(void);
uid_t geteuid(void);
int kill(pid_t pid, int sig);
/* WASI files have no permission bits: setting them succeeds and does nothing */
int wasi_port_fchmod(int fd, mode_t mode);
int wasi_port_chmod(const char *path, mode_t mode);
#ifndef WASI_PORT_C
#define fchmod wasi_port_fchmod
#define chmod wasi_port_chmod
#endif
/* main(argc, argv, envp) is not a main WASI's start code calls: wasi_main.c's main calls it */
#if defined(WASI_PORT_RENAME_MAIN) && !defined(WASI_PORT_C)
#define main wasi_port_main
#endif
#endif
