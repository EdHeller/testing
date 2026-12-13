#pragma once
#ifdef __cplusplus
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <cstdlib>
extern "C" {
#endif
extern char** environ;
typedef void (*sighandler_t)(int);
#ifdef __cplusplus
}
#endif
#include <sys/types.h>
#include <signal.h>
#ifdef __cplusplus
extern "C" {
#endif
static inline int kill(pid_t pid, int sig) { return -1; }
#ifdef __cplusplus
}
#endif
