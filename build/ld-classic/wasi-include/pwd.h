/* pwd.h for the WebAssembly (WASI) build of the classic ld and cctools' as: WASI has no user database (getpwnam finds no one). */
#ifndef LD_CLASSIC_WASI_PWD_H
#define LD_CLASSIC_WASI_PWD_H
#include <sys/types.h>
#ifdef __cplusplus
extern "C" {
#endif
struct passwd { char *pw_name, *pw_passwd; uid_t pw_uid; gid_t pw_gid; char *pw_gecos, *pw_dir, *pw_shell; };
struct passwd *getpwnam(const char *name);
struct passwd *getpwuid(uid_t uid);
#ifdef __cplusplus
}
#endif
#endif
