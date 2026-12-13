#pragma once
// WASI has no processes; Launcher code compiles, spawning always fails.
#include <sys/types.h>
typedef struct { int dummy; } posix_spawn_file_actions_t;
typedef struct { int dummy; } posix_spawnattr_t;
static inline int posix_spawnp(pid_t* pid, const char* f, const posix_spawn_file_actions_t* a, const posix_spawnattr_t* b, char* const argv[], char* const envp[]) { return 38; }
static inline int posix_spawn(pid_t* pid, const char* f, const posix_spawn_file_actions_t* a, const posix_spawnattr_t* b, char* const argv[], char* const envp[]) { return 38; }
