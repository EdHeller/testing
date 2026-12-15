/* What WASI lacks, for the classic ld and cctools' as built for WebAssembly (see wasi_port.h). Built with -DWASI_PORT_C. */
#include <errno.h>
#include <stdio.h>
#include <sys/stat.h>
#include <sys/types.h>
FILE *popen(const char *command, const char *mode) { (void)command; (void)mode; errno = ENOSYS; return NULL; }
int pclose(FILE *stream) { (void)stream; errno = ENOSYS; return -1; }
mode_t umask(mode_t mask) { (void)mask; return 022; }
pid_t fork(void) { errno = ENOSYS; return -1; }
pid_t vfork(void) { errno = ENOSYS; return -1; }
pid_t wait(int *status) { (void)status; errno = ECHILD; return -1; }
pid_t waitpid(pid_t pid, int *status, int options) { (void)pid; (void)status; (void)options; errno = ECHILD; return -1; }
int execvp(const char *file, char *const argv[]) { (void)file; (void)argv; errno = ENOSYS; return -1; }
int execv(const char *path, char *const argv[]) { (void)path; (void)argv; errno = ENOSYS; return -1; }
#include <pwd.h>
struct passwd *getpwnam(const char *name) { (void)name; return NULL; }
struct passwd *getpwuid(uid_t uid) { (void)uid; return NULL; }
uid_t getuid(void) { return 0; }
gid_t getgid(void) { return 0; }
uid_t geteuid(void) { return 0; }
int wasi_port_fchmod(int fd, mode_t mode) { (void)fd; (void)mode; return 0; }
int wasi_port_chmod(const char *path, mode_t mode) { (void)path; (void)mode; return 0; }
int kill(pid_t pid, int sig) { (void)pid; (void)sig; errno = ENOSYS; return -1; }

/* mktemp and mkstemp: the trailing XXXXXX become letters and digits, tried until a name is free */
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
static int fill_template(char *templ, unsigned *seed) {
  size_t n = strlen(templ);
  if (n < 6 || strcmp(templ + n - 6, "XXXXXX") != 0) { errno = EINVAL; return -1; }
  static const char set[] = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
  for (size_t i = n - 6; i < n; i++) { *seed = *seed * 1103515245u + 12345u; templ[i] = set[(*seed >> 16) % 62]; }
  return 0;
}
int mkstemp(char *templ) {
  unsigned seed = (unsigned)time(NULL) ^ (unsigned)(size_t)templ;
  size_t n = strlen(templ);
  for (int tries = 0; tries < 100; tries++) {
    if (tries) memcpy(templ + n - 6, "XXXXXX", 6);
    if (fill_template(templ, &seed) < 0) return -1;
    int fd = open(templ, O_RDWR | O_CREAT | O_EXCL, 0600);
    if (fd >= 0 || errno != EEXIST) return fd;
  }
  errno = EEXIST;
  return -1;
}
char *mktemp(char *templ) {
  unsigned seed = (unsigned)time(NULL) ^ (unsigned)(size_t)templ;
  size_t n = strlen(templ);
  for (int tries = 0; tries < 100; tries++) {
    if (tries) memcpy(templ + n - 6, "XXXXXX", 6);
    if (fill_template(templ, &seed) < 0) { templ[0] = 0; return templ; }
    if (access(templ, F_OK) != 0) return templ;
  }
  templ[0] = 0;
  return templ;
}
