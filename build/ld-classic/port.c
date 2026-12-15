/* What the classic ld needs off macOS (see ld_classic_port.h). */
#define _GNU_SOURCE
#include <stdlib.h>
struct thunked { void *thunk; int (*compare)(void *, const void *, const void *); };
static int unthunk(const void *a, const void *b, void *arg) {
  const struct thunked *t = arg;
  return t->compare(t->thunk, a, b);
}
#ifdef __wasi__
/* wasi-libc has no qsort_r: the linker sorts with no sort inside a comparison, so one saved thunk at a time is enough */
static const struct thunked *current;
static int unthunk_saved(const void *a, const void *b) { return unthunk(a, b, (void *)current); }
void ld_classic_qsort_r(void *base, size_t count, size_t size, void *thunk, int (*compare)(void *, const void *, const void *)) {
  struct thunked t = {thunk, compare};
  const struct thunked *saved = current;
  current = &t;
  qsort(base, count, size, unthunk_saved);
  current = saved;
}
#else
void ld_classic_qsort_r(void *base, size_t count, size_t size, void *thunk, int (*compare)(void *, const void *, const void *)) {
  struct thunked t = {thunk, compare};
  qsort_r(base, count, size, unthunk, &t);
}
#endif

/* uuid_generate_random (libuuid on Linux, libSystem on macOS): a random (version 4) UUID for LC_UUID. */
#include <unistd.h>
#include <sys/random.h>
void uuid_generate_random(unsigned char out[16]) {
  if (getentropy(out, 16) != 0) for (int i = 0; i < 16; i++) out[i] = (unsigned char)rand();
  out[6] = (out[6] & 0x0f) | 0x40;   /* version 4 */
  out[8] = (out[8] & 0x3f) | 0x80;   /* RFC 4122 variant */
}
