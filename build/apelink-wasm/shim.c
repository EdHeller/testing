// Small replacements for the Cosmopolitan libc functions apelink uses, for WASI.
#include "prelude.h"
#include <stdarg.h>
#include <string.h>
#include <unistd.h>

int tinyprint(int fd, const char *s, ...) {
  va_list va;
  int n = 0;
  va_start(va, s);
  for (; s; s = va_arg(va, const char *)) {
    size_t len = strlen(s);
    while (len) { ssize_t w = write(fd, s, len); if (w <= 0) break; s += w; len -= w; n += w; }
  }
  va_end(va);
  return n;
}
static char *fmt_u64(char *p, uint64_t x) {
  char tmp[24]; int n = 0;
  do { tmp[n++] = '0' + x % 10; x /= 10; } while (x);
  while (n) *p++ = tmp[--n];
  *p = 0;
  return p;
}
char *FormatUint64(char *p, uint64_t x) { return fmt_u64(p, x); }
char *FormatUint32(char *p, uint32_t x) { return fmt_u64(p, x); }
char *FormatInt64(char *p, int64_t x) { if (x < 0) { *p++ = '-'; return fmt_u64(p, -(uint64_t)x); } return fmt_u64(p, x); }
char *FormatInt32(char *p, int32_t x) { return FormatInt64(p, x); }
void *mempcpy(void *d, const void *s, size_t n) { return (char *)memcpy(d, s, n) + n; }
// Only private read/write file mappings are used: read the file into memory.
void *wc_mmap(void *addr, size_t size, int prot, int flags, int fd, long off) {
  char *p = malloc(size ? size : 1);
  if (!p) return MAP_FAILED;
  size_t got = 0;
  while (got < size) { ssize_t r = pread(fd, p + got, size - got, off + got); if (r <= 0) break; got += r; }
  if (got != size) { free(p); return MAP_FAILED; }
  return p;
}
struct SymbolTable;
struct SymbolTable *OpenSymbolTable(const char *path) { (void)path; return 0; }  // only used without -s
#include <strings.h>
int startswithi(const char *s, const char *prefix) { return strncasecmp(s, prefix, strlen(prefix)) == 0; }

// The in-page file system does not do writes at arbitrary offsets reliably, and apelink
// fills its output out of order: collect the output in memory and write it in order when
// the file is closed.
#undef pwrite
#undef close
static unsigned char *out_buf;
static size_t out_size, out_cap;
static int out_fd = -1;
ssize_t wc_pwrite(int fd, const void *buf, size_t n, off_t off) {
  if (out_fd != -1 && fd != out_fd) return -1;
  out_fd = fd;
  size_t end = (size_t)off + n;
  if (end > out_cap) {
    size_t cap = out_cap ? out_cap : 1 << 16;
    while (cap < end) cap *= 2;
    unsigned char *p = realloc(out_buf, cap);
    if (!p) return -1;
    memset(p + out_cap, 0, cap - out_cap);
    out_buf = p;
    out_cap = cap;
  }
  memcpy(out_buf + off, buf, n);
  if (end > out_size) out_size = end;
  return n;
}
int wc_close(int fd) {
  if (fd == out_fd && out_buf) {
    size_t done = 0;
    while (done < out_size) {
      ssize_t w = write(fd, out_buf + done, out_size - done);
      if (w <= 0) return -1;
      done += w;
    }
    free(out_buf);
    out_buf = 0;
    out_fd = -1;
  }
  return close(fd);
}
