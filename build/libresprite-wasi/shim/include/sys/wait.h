#pragma once
#include <sys/types.h>
#define WNOHANG 1
#define WIFEXITED(s) 1
#define WEXITSTATUS(s) (s)
static inline pid_t waitpid(pid_t p, int* s, int o) { if (s) *s = 0; return -1; }
