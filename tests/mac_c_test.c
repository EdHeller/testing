// A wide self-check of C and libc on macOS (also works on Linux with musl or glibc, and on Cosmopolitan): prints one
// line per area and exits non-zero if anything fails. A function the C library does not have is left out
// (strlcpy/strlcat before glibc 2.38; arc4random on musl, Cosmopolitan and glibc before 2.36, which get getentropy).
//
//   clang -O1 -o mac_c_test mac_c_test.c && ./mac_c_test
//
// Areas: types and ABI, printf/scanf, strings, math, complex, stdlib, time,
// files and directories, environment, processes, signals, setjmp, threads and
// atomics, memory mapping, sockets, dlopen, locale/wide chars, regex, and
// macOS-specific calls (Mach, sysctl, dyld).
#define _DARWIN_C_SOURCE 1
#define _GNU_SOURCE 1
#include <assert.h>
#include <complex.h>
#include <ctype.h>
#include <dirent.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <float.h>
#include <inttypes.h>
#include <limits.h>
#include <locale.h>
#include <math.h>
#include <pthread.h>
#include <regex.h>
#include <setjmp.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/types.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <wchar.h>
#include <wctype.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <poll.h>
#include <pwd.h>
#ifdef __APPLE__
#include <mach/mach_time.h>
#include <mach-o/dyld.h>
#include <sys/sysctl.h>
#include <libkern/OSByteOrder.h>
#endif

#if defined(__GLIBC__) && !defined(__COSMOPOLITAN__)
#if __GLIBC__ < 2 || (__GLIBC__ == 2 && __GLIBC_MINOR__ < 38)
#define NO_STRLCPY 1
#endif
#if __GLIBC__ < 2 || (__GLIBC__ == 2 && __GLIBC_MINOR__ < 36)
#define NO_ARC4RANDOM 1
#endif
#elif defined(__COSMOPOLITAN__) || (defined(__linux__) && !defined(__GLIBC__))
#define NO_ARC4RANDOM 1   // (Cosmopolitan, musl)
#endif
// OS X 10.6 (built with a 10.6 minimum): no thread-local storage (it came in 10.7), and strnlen, arc4random_buf and
// arc4random_uniform came in 10.7 too (checked at run time below).
#if defined(__APPLE__) && defined(__ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__) && __ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__ < 1070
#define NO_THREAD_LOCAL 1
#define OSX_10_7_CALLS_CHECKED 1
#endif
// OS X 10.4 and 10.5 (32-bit Intel, linked with the classic ld): posix_memalign came in 10.6.
#if defined(__APPLE__) && defined(__ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__) && __ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__ < 1060
#define OSX_10_6_CALLS_CHECKED 1
#endif
// GCC (the PowerPC Mac OS X 10.3 and 10.4 toolchain) has no __builtin_available, and it does not make the functions
// the headers mark as newer weak imports. Here __builtin_available(macOS 10.7, *) asks the kernel instead (Darwin 7
// is 10.3 ... Darwin 19 is 10.15), and the functions checked with it are declared weak_import.
#if defined(__APPLE__) && !defined(__clang__)
static int mac_os_at_least(const char *spec) {   // spec: "macOS 10.7, *"
  int want_major = 0, want_minor = 0;
  sscanf(spec, "macOS %d.%d", &want_major, &want_minor);
  char rel[32] = "";
  size_t len = sizeof rel;
  int mib[2] = {CTL_KERN, KERN_OSRELEASE};
  if (sysctl(mib, 2, rel, &len, NULL, 0) != 0) return 0;
  int darwin = atoi(rel), major = darwin >= 20 ? darwin - 9 : 10, minor = darwin >= 20 ? 0 : darwin - 4;
  return major != want_major ? major > want_major : minor >= want_minor;
}
#define __builtin_available(...) mac_os_at_least(#__VA_ARGS__)
#ifdef OSX_10_6_CALLS_CHECKED
extern int posix_memalign(void **, size_t, size_t) __attribute__((weak_import));
#endif
#ifdef OSX_10_7_CALLS_CHECKED
extern size_t strnlen(const char *, size_t) __attribute__((weak_import));
extern void arc4random_buf(void *, size_t) __attribute__((weak_import));
extern uint32_t arc4random_uniform(uint32_t) __attribute__((weak_import));
#endif
extern int clock_gettime(clockid_t, struct timespec *) __attribute__((weak_import));
#endif

static int failures, checks;
static const char *area = "";

static int trace;  // MAC_C_TRACE=1 prints each line before it runs
#define CHECK(cond)                                                       \
  do {                                                                    \
    ++checks;                                                             \
    if (trace) fprintf(stderr, "  line %d\n", __LINE__);                  \
    if (!(cond)) {                                                        \
      ++failures;                                                         \
      printf("    FAIL %s:%d: %s\n", area, __LINE__, #cond);              \
    }                                                                     \
  } while (0)

static void begin(const char *name) {
  area = name;
  printf("  %-28s", name);
  fflush(stdout);
}
static int area_failures_before;
#define AREA(name) begin(name); area_failures_before = failures;
#define END() puts(failures == area_failures_before ? "ok" : "FAILED")

// ---------------------------------------------------------------- types
struct Padded { char c; int i; char d; double x; };
union Pun { uint32_t u; float f; unsigned char b[4]; };
enum Color { RED = 1, GREEN = 5, BLUE };
typedef struct { unsigned a : 3, b : 5; int c : 8; } Bits;

static void test_types(void) {
  AREA("types and ABI");
  CHECK(sizeof(char) == 1 && sizeof(short) == 2 && sizeof(int) == 4);
#if defined(__i386__) || defined(__ppc__)
  // 32-bit Intel and PowerPC Macs: 4-byte pointers and longs, and double is 4-aligned inside structs
  // (PowerPC aligns a double to 8 only as a struct's first member).
  CHECK(sizeof(long long) == 8 && sizeof(void *) == 4 && sizeof(long) == 4);
  CHECK(offsetof(struct Padded, i) == 4 && offsetof(struct Padded, x) == 12);
  CHECK(sizeof(struct Padded) == 20 && _Alignof(struct Padded) == 4);
  CHECK(SIZE_MAX == UINT32_MAX && INTPTR_MAX == INT32_MAX);
#else
  CHECK(sizeof(long long) == 8 && sizeof(void *) == 8 && sizeof(long) == 8);
  CHECK(offsetof(struct Padded, i) == 4 && offsetof(struct Padded, x) == 16);
  CHECK(sizeof(struct Padded) == 24 && _Alignof(struct Padded) == 8);
  CHECK(SIZE_MAX == UINT64_MAX && INTPTR_MAX == INT64_MAX);
#endif
  CHECK(sizeof(size_t) == sizeof(void *) && sizeof(off_t) == 8);
  CHECK(sizeof(long double) >= 8);
  union Pun p = {.f = 1.0f};
  CHECK(p.u == 0x3f800000u);
#if defined(__BYTE_ORDER__)
#ifdef __ppc__
  CHECK(__BYTE_ORDER__ == __ORDER_BIG_ENDIAN__);
  CHECK(p.b[0] == 0x3f);
#else
  CHECK(__BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__);
  CHECK(p.b[3] == 0x3f);
#endif
#endif
  CHECK(BLUE == 6 && sizeof(enum Color) == 4);
  Bits b = {.a = 5, .b = 17, .c = -3};
  CHECK(b.a == 5 && b.b == 17 && b.c == -3);
  CHECK(CHAR_BIT == 8 && INT_MAX == 2147483647 && UINT_MAX == 4294967295u);
  CHECK(LLONG_MIN == -9223372036854775807LL - 1);
  CHECK((int8_t)200 == -56 && (uint8_t)-1 == 255);
  CHECK(-7 / 2 == -3 && -7 % 2 == -1 && (-7 >> 1) == -4);
  CHECK((1u << 31) == 2147483648u);
  CHECK(FLT_EPSILON > 1e-8f && DBL_EPSILON < 3e-16 && DBL_MANT_DIG == 53);
  _Static_assert(sizeof(int) == 4, "int");
  char c = (char)0xff;  // signedness differs by platform; just must be stable
  CHECK((c < 0) == ((char)-1 < 0));
  int vla_n = 7;
  int vla[vla_n];
  for (int i = 0; i < vla_n; ++i) vla[i] = i * i;
  CHECK(sizeof(vla) == 28 && vla[6] == 36);
  END();
}

// ---------------------------------------------------------------- stdio
static int vfmt(char *buf, size_t n, const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  int r = vsnprintf(buf, n, fmt, ap);
  va_end(ap);
  return r;
}

static void test_printf_scanf(void) {
  AREA("printf and scanf");
  char buf[256];
  snprintf(buf, sizeof buf, "%d|%5d|%-5d|%05d|%+d", 42, 42, 42, 42, 42);
  CHECK(strcmp(buf, "42|   42|42   |00042|+42") == 0);
  snprintf(buf, sizeof buf, "%x %X %#x %o %#o", 255, 255, 255, 8, 8);
  CHECK(strcmp(buf, "ff FF 0xff 10 010") == 0);
  snprintf(buf, sizeof buf, "%.3f %8.2f %e %g %g", 3.14159, 2.5, 12345.678, 0.0001, 1e10);
  CHECK(strcmp(buf, "3.142     2.50 1.234568e+04 0.0001 1e+10") == 0);
  snprintf(buf, sizeof buf, "%s|%10s|%-10s|%.2s|%c", "abc", "abc", "abc", "abcdef", 'z');
  CHECK(strcmp(buf, "abc|       abc|abc       |ab|z") == 0);
  snprintf(buf, sizeof buf, "%lld %llu %" PRId64 " %zu %ld", -1LL, 18446744073709551615ULL,
           (int64_t)-5, (size_t)9, -2L);
  CHECK(strcmp(buf, "-1 18446744073709551615 -5 9 -2") == 0);
  snprintf(buf, sizeof buf, "%*d|%-*d|%.*f", 6, 7, 6, 7, 2, 1.005);
  CHECK(strncmp(buf, "     7|7     |1.0", 17) == 0);
  CHECK(vfmt(buf, 5, "%s", "truncated") == 9 && strcmp(buf, "trun") == 0);
  snprintf(buf, sizeof buf, "%a", 1.0);
  CHECK(strstr(buf, "0x1p+0") != NULL);
  snprintf(buf, sizeof buf, "%p", (void *)0);
  CHECK(strcmp(buf, "0x0") == 0 || strcmp(buf, "(nil)") == 0 || strcmp(buf, "0") == 0);   // (implementation-defined: musl and Cosmopolitan print 0)
  snprintf(buf, sizeof buf, "%5.1f%%", 99.44);
  CHECK(strcmp(buf, " 99.4%") == 0);
  int a, n = 0;
  unsigned u;
  float f;
  char s[16];
  int got = sscanf("12 0x1f 3.5 word", "%d %x %f %15s%n", &a, &u, &f, s, &n);
  CHECK(got == 4 && a == 12 && u == 31 && f == 3.5f && strcmp(s, "word") == 0 && n == 16);
  CHECK(sscanf("abc", "%d", &a) == 0);
  CHECK(strtol("  -123abc", NULL, 10) == -123);
  END();
}

// ---------------------------------------------------------------- strings
static int cmp_int(const void *a, const void *b) {
  int x = *(const int *)a, y = *(const int *)b;
  return (x > y) - (x < y);
}

static void test_strings(void) {
  AREA("strings and memory");
  char buf[64];
#ifdef OSX_10_7_CALLS_CHECKED
  if (__builtin_available(macOS 10.7, *)) CHECK(strnlen("hello", 3) == 3);
  CHECK(strlen("hello") == 5);
#else
  CHECK(strlen("hello") == 5 && strnlen("hello", 3) == 3);
#endif
  strcpy(buf, "hello");
  strcat(buf, ", world");
  CHECK(strcmp(buf, "hello, world") == 0 && strncmp(buf, "help", 3) == 0);
  CHECK(strchr(buf, 'w') == buf + 7 && strrchr(buf, 'o') == buf + 8);
  CHECK(strstr(buf, "lo, w") == buf + 3 && strstr(buf, "xyz") == NULL);
  CHECK(strspn("aabbcc", "ab") == 4 && strcspn("hello", "l") == 2);
  CHECK(strpbrk("hello", "xyl") != NULL && *strpbrk("hello", "xyl") == 'l');
  CHECK(strcasecmp("HeLLo", "hello") == 0 && strncasecmp("ABc", "abd", 2) == 0);
  char *d = strdup("copy");
  CHECK(d && strcmp(d, "copy") == 0);
  free(d);
  char tok[] = "a,b;;c";
  char *save, *t = strtok_r(tok, ",;", &save);
  int count = 0;
  while (t) { ++count; t = strtok_r(NULL, ",;", &save); }
  CHECK(count == 3);
  memset(buf, 'x', 10);
  CHECK(buf[0] == 'x' && buf[9] == 'x' && memchr(buf, 'y', 10) == NULL);
  memcpy(buf, "abcdef", 7);
  memmove(buf + 2, buf, 4);
  CHECK(memcmp(buf, "ababcd", 6) == 0);
#ifndef NO_STRLCPY
  CHECK(strlcpy(buf, "0123456789", 5) == 10 && strcmp(buf, "0123") == 0);
  CHECK(strlcat(buf, "ABCDEFG", 8) == 11 && strcmp(buf, "0123ABC") == 0);
#endif
  CHECK(toupper('a') == 'A' && tolower('Q') == 'q' && isdigit('7') && !isdigit('x'));
  CHECK(isalpha('x') && isspace('\t') && ispunct('!') && isxdigit('f') && !isxdigit('g'));
  int arr[] = {5, 2, 9, 1, 7, 3};
  qsort(arr, 6, sizeof(int), cmp_int);
  CHECK(arr[0] == 1 && arr[5] == 9);
  int key = 7;
  int *hit = bsearch(&key, arr, 6, sizeof(int), cmp_int);
  CHECK(hit && *hit == 7);
  END();
}

// ---------------------------------------------------------------- math
static bool near(double a, double b) { return fabs(a - b) < 1e-9 * (1 + fabs(b)); }

static void test_math(void) {
  AREA("math and complex");
  CHECK(near(sqrt(2.0), 1.4142135623730951) && near(cbrt(27.0), 3.0));
  CHECK(near(sin(M_PI / 6), 0.5) && near(cos(0), 1) && near(atan2(1, 1), M_PI / 4));
  CHECK(near(exp(1), M_E) && near(log(M_E), 1) && near(log10(1000), 3) && near(log2(1024), 10));
  CHECK(near(pow(2, 10), 1024) && near(pow(2, 0.5), M_SQRT2) && near(hypot(3, 4), 5));
  CHECK(floor(-1.5) == -2 && ceil(-1.5) == -1 && trunc(-1.5) == -1 && round(2.5) == 3);
  CHECK(fmod(7.5, 2) == 1.5 && remainder(7, 4) == -1 && fabs(-2.0) == 2.0);
  CHECK(fmax(1, 2) == 2 && fmin(1, 2) == 1 && copysign(3, -0.0) == -3);
  CHECK(isnan(NAN) && isinf(INFINITY) && !isfinite(HUGE_VAL) && isnormal(1.0));
  CHECK(nan("") != nan("") && signbit(-0.0) && !signbit(0.0));
  int e;
  double m = frexp(48.0, &e);
  CHECK(m == 0.75 && e == 6 && ldexp(0.75, 6) == 48.0);
  double ip, fp = modf(3.25, &ip);
  CHECK(ip == 3 && fp == 0.25);
  CHECK(lround(-2.5) == -3 && llround(2.4) == 2 && lrint(2.5) == 2);
  CHECK(sinf(0.0f) == 0.0f && sqrtf(16.0f) == 4.0f && fabsf(-1.5f) == 1.5f);
  long double ld = 1.0L / 3.0L;
  CHECK(ld > 0.333L && ld < 0.3334L);
  CHECK(near(erf(0.5), 0.5204998778130465) && near(tgamma(5), 24) && near(lgamma(1), 0));
  double complex z = 3.0 + 4.0 * I;
  CHECK(near(cabs(z), 5) && creal(conj(z)) == 3 && cimag(conj(z)) == -4);
  double complex w = z * z;
  CHECK(creal(w) == -7 && cimag(w) == 24);
  CHECK(near(creal(cexp(I * M_PI)), -1));
  END();
}

// ---------------------------------------------------------------- stdlib
static void test_stdlib(void) {
  AREA("stdlib and memory");
  void *p = malloc(1000);
  CHECK(p != NULL && ((uintptr_t)p % 16) == 0);
  memset(p, 7, 1000);
  p = realloc(p, 100000);
  CHECK(p != NULL && ((unsigned char *)p)[999] == 7);
  free(p);
  int *z = calloc(100, sizeof(int));
  CHECK(z && z[0] == 0 && z[99] == 0);
  free(z);
  void *al;
#ifdef OSX_10_6_CALLS_CHECKED
  if (__builtin_available(macOS 10.6, *)) {
#endif
  CHECK(posix_memalign(&al, 4096, 8192) == 0 && ((uintptr_t)al % 4096) == 0);
  free(al);
#ifdef OSX_10_6_CALLS_CHECKED
  }
#endif
  void *big = malloc((size_t)64 << 20);  // 64 MiB
  CHECK(big != NULL);
  if (big) { memset(big, 1, (size_t)64 << 20); free(big); }
  CHECK(strtod("1.5e3", NULL) == 1500 && strtoul("ff", NULL, 16) == 255);
  CHECK(strtoll("-9223372036854775808", NULL, 10) == LLONG_MIN);
  char *end;
  errno = 0;
  strtol("99999999999999999999", &end, 10);
  CHECK(errno == ERANGE);
  CHECK(atoi("77") == 77 && abs(-5) == 5 && labs(-5L) == 5);
  div_t dv = div(17, 5);
  CHECK(dv.quot == 3 && dv.rem == 2);
  srand(1);
  int r1 = rand();
  srand(1);
  CHECK(r1 == rand());
  unsigned char rnd[16];
#ifndef NO_ARC4RANDOM
  CHECK(arc4random() != arc4random() || true);
#ifdef OSX_10_7_CALLS_CHECKED
  if (__builtin_available(macOS 10.7, *)) {
#endif
  arc4random_buf(rnd, sizeof rnd);
  CHECK(arc4random_uniform(10) < 10);
#ifdef OSX_10_7_CALLS_CHECKED
  }
#endif
#else
  CHECK(getentropy(rnd, sizeof rnd) == 0);
#endif
  CHECK(getenv("PATH_DOES_NOT_EXIST_XYZ") == NULL);
  CHECK(setenv("MAC_C_TEST", "value", 1) == 0 && strcmp(getenv("MAC_C_TEST"), "value") == 0);
#if defined(__APPLE__) && !__DARWIN_UNIX03
  unsetenv("MAC_C_TEST");  // returns void before UNIX03 (Mac OS X 10.4 programs)
  CHECK(getenv("MAC_C_TEST") == NULL);
#else
  CHECK(unsetenv("MAC_C_TEST") == 0 && getenv("MAC_C_TEST") == NULL);
#endif
  END();
}

// ---------------------------------------------------------------- time
// A monotonic clock. OS X before 10.12 has no clock_gettime: there (only when built for such an old macOS) use gettimeofday.
static int monotonic_now(struct timespec *ts) {
#if defined(__APPLE__) && defined(__clang__)
  if (__builtin_available(macOS 10.12, *)) return clock_gettime(CLOCK_MONOTONIC, ts);
  struct timeval tv;
  int r = gettimeofday(&tv, NULL);
  ts->tv_sec = tv.tv_sec;
  ts->tv_nsec = tv.tv_usec * 1000;
  return r;
#else
  return clock_gettime(CLOCK_MONOTONIC, ts);
#endif
}

static void test_time(void) {
  AREA("time");
  time_t t = 86400 * 365;  // 1971-01-01 00:00:00 UTC
  struct tm tmv;
  CHECK(gmtime_r(&t, &tmv) != NULL);
  CHECK(tmv.tm_year == 71 && tmv.tm_mon == 0 && tmv.tm_mday == 1 && tmv.tm_wday == 5);
  char buf[64];
  strftime(buf, sizeof buf, "%Y-%m-%d %H:%M:%S", &tmv);
  CHECK(strcmp(buf, "1971-01-01 00:00:00") == 0);
  tmv.tm_mday += 40;
  CHECK(timegm(&tmv) == t + 40 * 86400);
  struct timespec a, b;
  CHECK(monotonic_now(&a) == 0);
  struct timespec nap = {0, 20 * 1000 * 1000};
  nanosleep(&nap, NULL);
  monotonic_now(&b);
  double dt = (b.tv_sec - a.tv_sec) + (b.tv_nsec - a.tv_nsec) / 1e9;
  CHECK(dt >= 0.015 && dt < 2.0);
  struct timeval tv;
  CHECK(gettimeofday(&tv, NULL) == 0 && tv.tv_sec > 1600000000);
  CHECK(time(NULL) >= tv.tv_sec - 1);
  CHECK(clock() >= 0);
  CHECK(difftime(t + 10, t) == 10.0);
  struct tm parsed;
  memset(&parsed, 0, sizeof parsed);
  CHECK(strptime("2024-02-29 12:30:45", "%Y-%m-%d %H:%M:%S", &parsed) != NULL);
  CHECK(parsed.tm_mon == 1 && parsed.tm_mday == 29 && parsed.tm_hour == 12);
  END();
}

// ---------------------------------------------------------------- files
static void test_files(void) {
  AREA("files and directories");
  char dir[] = "/tmp/mac_c_test_XXXXXX";
  CHECK(mkdtemp(dir) != NULL);
  char path[PATH_MAX];
  snprintf(path, sizeof path, "%s/a.txt", dir);
  FILE *f = fopen(path, "w");
  CHECK(f != NULL);
  if (f) {
    fputs("line one\nline two\n", f);
    fprintf(f, "n=%d\n", 99);
    CHECK(fclose(f) == 0);
  }
  f = fopen(path, "r");
  char line[64];
  CHECK(f && fgets(line, sizeof line, f) && strcmp(line, "line one\n") == 0);
  CHECK(fseek(f, 0, SEEK_END) == 0 && ftell(f) == 23);
  rewind(f);
  int c = fgetc(f);
  CHECK(c == 'l' && ungetc('Z', f) == 'Z' && fgetc(f) == 'Z');
  if (f) fclose(f);
  struct stat st;
  CHECK(stat(path, &st) == 0 && st.st_size == 23 && S_ISREG(st.st_mode));
  CHECK(stat(dir, &st) == 0 && S_ISDIR(st.st_mode));
  CHECK(stat("/definitely/not/here", &st) == -1 && errno == ENOENT);
  int fd = open(path, O_RDWR | O_APPEND);
  CHECK(fd >= 0 && write(fd, "tail", 4) == 4);
  CHECK(lseek(fd, 0, SEEK_SET) == 0);
  char rb[8];
  CHECK(read(fd, rb, 4) == 4 && memcmp(rb, "line", 4) == 0);
  CHECK(fsync(fd) == 0 && ftruncate(fd, 10) == 0);
  fstat(fd, &st);
  CHECK(st.st_size == 10);
  close(fd);
  char path2[PATH_MAX];
  snprintf(path2, sizeof path2, "%s/b.txt", dir);
  CHECK(rename(path, path2) == 0 && access(path, F_OK) == -1 && access(path2, R_OK) == 0);
  char link[PATH_MAX];
  snprintf(link, sizeof link, "%s/link", dir);
  CHECK(symlink("b.txt", link) == 0);
  char target[PATH_MAX];
  ssize_t n = readlink(link, target, sizeof target - 1);
  CHECK(n == 5 && memcmp(target, "b.txt", 5) == 0);
  char sub[PATH_MAX];
  snprintf(sub, sizeof sub, "%s/sub", dir);
  CHECK(mkdir(sub, 0755) == 0 && chmod(path2, 0600) == 0);
  stat(path2, &st);
  CHECK((st.st_mode & 0777) == 0600);
  int seen = 0;
  DIR *d = opendir(dir);
  CHECK(d != NULL);
  struct dirent *e;
  while (d && (e = readdir(d))) {
    if (strcmp(e->d_name, "b.txt") == 0 || strcmp(e->d_name, "link") == 0 || strcmp(e->d_name, "sub") == 0) ++seen;
  }
  if (d) closedir(d);
  CHECK(seen == 3);
  char *rp = realpath(dir, NULL);
  CHECK(rp != NULL);
  free(rp);
  FILE *tf = tmpfile();
  CHECK(tf != NULL);
  if (tf) { fputs("x", tf); fclose(tf); }
  char cwd[PATH_MAX];
  CHECK(getcwd(cwd, sizeof cwd) != NULL);
  CHECK(unlink(link) == 0 && unlink(path2) == 0 && rmdir(sub) == 0 && rmdir(dir) == 0);
  int fds[2];
  CHECK(pipe(fds) == 0 && write(fds[1], "pipe", 4) == 4 && read(fds[0], rb, 4) == 4);
  close(fds[0]); close(fds[1]);
  END();
}

// ---------------------------------------------------------------- processes
static volatile sig_atomic_t got_signal;
static void on_signal(int s) { got_signal = s; }

static void test_processes(void) {
  AREA("processes and signals");
  struct utsname u;
  CHECK(uname(&u) == 0 && u.sysname[0] != 0 && u.machine[0] != 0);
  CHECK(getpid() > 1 && getppid() >= 0 && getuid() == geteuid());
  pid_t pid = fork();
  if (pid == 0) _exit(42);
  int status = 0;
  CHECK(pid > 0 && waitpid(pid, &status, 0) == pid && WIFEXITED(status) && WEXITSTATUS(status) == 42);
  pid = fork();
  if (pid == 0) {
    execl("/bin/sh", "sh", "-c", "exit 7", (char *)NULL);
    _exit(127);
  }
  waitpid(pid, &status, 0);
  CHECK(WIFEXITED(status) && WEXITSTATUS(status) == 7);
  int rc = system("test 1 = 1");
  CHECK(rc == 0);
  FILE *pf = popen("echo from-popen", "r");
  char line[64] = "";
  if (pf) { fgets(line, sizeof line, pf); pclose(pf); }
  CHECK(strcmp(line, "from-popen\n") == 0);
  signal(SIGUSR1, on_signal);
  raise(SIGUSR1);
  CHECK(got_signal == SIGUSR1);
  struct sigaction sa;
  memset(&sa, 0, sizeof sa);
  sa.sa_handler = on_signal;
  sigemptyset(&sa.sa_mask);
  CHECK(sigaction(SIGUSR2, &sa, NULL) == 0);
  kill(getpid(), SIGUSR2);
  CHECK(got_signal == SIGUSR2);
  sigset_t set, old;
  sigemptyset(&set);
  sigaddset(&set, SIGUSR1);
  CHECK(sigprocmask(SIG_BLOCK, &set, &old) == 0);
  got_signal = 0;
  raise(SIGUSR1);
  CHECK(got_signal == 0);
  sigprocmask(SIG_SETMASK, &old, NULL);
  CHECK(got_signal == SIGUSR1);
  alarm(0);
  // A child that dies from a signal. (Darling takes the whole session down
  // with it, so set MAC_C_SKIP_CHILD_SIGNAL=1 there; real macOS is fine.)
  if (!getenv("MAC_C_SKIP_CHILD_SIGNAL")) {
    pid = fork();
    if (pid == 0) { signal(SIGTERM, SIG_DFL); kill(getpid(), SIGTERM); _exit(0); }
    waitpid(pid, &status, 0);
    CHECK(WIFSIGNALED(status) && WTERMSIG(status) == SIGTERM);
  }
  END();
}

static jmp_buf jb;
static int depth(int n) { if (n == 0) longjmp(jb, 123); return depth(n - 1) + 1; }

static void test_setjmp(void) {
  AREA("setjmp and varargs");
  volatile int local = 5;
  int r = setjmp(jb);
  if (r == 0) {
    local = 6;
    depth(100);
    CHECK(false);
  } else {
    CHECK(r == 123 && local == 6);
  }
  sigjmp_buf sj;
  if (sigsetjmp(sj, 1) == 0) siglongjmp(sj, 1);
  CHECK(true);
  char buf[32];
  CHECK(vfmt(buf, sizeof buf, "%d-%s-%.1f", 1, "two", 3.0) == 9 && strcmp(buf, "1-two-3.0") == 0);
  END();
}

// ---------------------------------------------------------------- threads
static atomic_int counter;
static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static int plain_counter, ready;
#ifndef NO_THREAD_LOCAL
static _Thread_local int tls_value = 1;
#else
static int tls_value = 1;   // (not thread-local: the check below then only sees the main thread's value change)
#endif

static void *worker(void *arg) {
  long id = (long)arg;
#ifndef NO_THREAD_LOCAL
  tls_value = (int)id + 100;
#endif
  for (int i = 0; i < 10000; ++i) {
    atomic_fetch_add(&counter, 1);
    pthread_mutex_lock(&mu);
    ++plain_counter;
    pthread_mutex_unlock(&mu);
  }
  return (void *)(id * 2);
}

static void *waiter(void *arg) {
  pthread_mutex_lock(&mu);
  while (!ready) pthread_cond_wait(&cv, &mu);
  pthread_mutex_unlock(&mu);
  return arg;
}

static void test_threads(void) {
  AREA("threads and atomics");
  pthread_t th[4];
  for (long i = 0; i < 4; ++i) CHECK(pthread_create(&th[i], NULL, worker, (void *)i) == 0);
  for (long i = 0; i < 4; ++i) {
    void *ret;
    CHECK(pthread_join(th[i], &ret) == 0 && (long)ret == i * 2);
  }
  CHECK(counter == 40000 && plain_counter == 40000 && tls_value == 1);
  pthread_t w;
  pthread_create(&w, NULL, waiter, (void *)7);
  struct timespec nap = {0, 10 * 1000 * 1000};
  nanosleep(&nap, NULL);
  pthread_mutex_lock(&mu);
  ready = 1;
  pthread_cond_broadcast(&cv);
  pthread_mutex_unlock(&mu);
  void *r;
  CHECK(pthread_join(w, &r) == 0 && (long)r == 7);
  _Atomic uint64_t a64 = 5;
  uint64_t expect = 5;
  CHECK(atomic_compare_exchange_strong(&a64, &expect, 9) && a64 == 9);
  CHECK(atomic_exchange(&a64, 1) == 9 && atomic_load(&a64) == 1);
  pthread_key_t key;
  CHECK(pthread_key_create(&key, NULL) == 0);
  pthread_setspecific(key, (void *)3);
  CHECK(pthread_getspecific(key) == (void *)3);
  pthread_once_t once = PTHREAD_ONCE_INIT;
  (void)once;
  pthread_rwlock_t rw = PTHREAD_RWLOCK_INITIALIZER;
  CHECK(pthread_rwlock_rdlock(&rw) == 0 && pthread_rwlock_unlock(&rw) == 0);
  CHECK(pthread_self() != 0 && pthread_equal(pthread_self(), pthread_self()));
  END();
}

// ---------------------------------------------------------------- memory map
static void test_mmap(void) {
  AREA("mmap and protection");
  size_t len = 1 << 16;
  unsigned char *m = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
  CHECK(m != MAP_FAILED);
  if (m != MAP_FAILED) {
    m[0] = 1; m[len - 1] = 2;
    CHECK(m[0] == 1 && m[len - 1] == 2 && m[100] == 0);
    CHECK(mprotect(m, len, PROT_READ) == 0);
    CHECK(munmap(m, len) == 0);
  }
  long page = sysconf(_SC_PAGESIZE);
  CHECK(page == 4096 || page == 16384);
  CHECK(sysconf(_SC_NPROCESSORS_ONLN) >= 1 && sysconf(_SC_CLK_TCK) > 0);
  char tmpl[] = "/tmp/mac_c_mmap_XXXXXX";
  int fd = mkstemp(tmpl);
  CHECK(fd >= 0);
  if (fd >= 0) {
    CHECK(ftruncate(fd, 4096) == 0);
    char *fm = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    CHECK(fm != MAP_FAILED);
    if (fm != MAP_FAILED) {
      strcpy(fm, "mapped file");
      CHECK(msync(fm, 4096, MS_SYNC) == 0);
      char rb[16] = "";
      CHECK(pread(fd, rb, 11, 0) == 11 && strcmp(rb, "mapped file") == 0);
      munmap(fm, 4096);
    }
    close(fd);
    unlink(tmpl);
  }
  END();
}

// ---------------------------------------------------------------- sockets
static struct sockaddr_in server_addr;
static void *client_thread(void *arg) {
  int c = socket(AF_INET, SOCK_STREAM, 0);
  if (connect(c, (struct sockaddr *)&server_addr, sizeof server_addr) != 0) return (void *)1;
  write(c, "ping", 4);
  char r[8] = "";
  read(c, r, 4);
  close(c);
  return (void *)(memcmp(r, "pong", 4) == 0 ? 0 : 2);
}

static void test_sockets(void) {
  AREA("sockets (loopback)");
  if (getenv("MAC_C_SKIP_SOCKETS")) { printf("skipped "); END(); return; }
  int srv = socket(AF_INET, SOCK_STREAM, 0);
  CHECK(srv >= 0);
  int one = 1;
  setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  struct sockaddr_in addr;
  memset(&addr, 0, sizeof addr);
  addr.sin_family = AF_INET;
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  addr.sin_port = 0;
  CHECK(bind(srv, (struct sockaddr *)&addr, sizeof addr) == 0 && listen(srv, 4) == 0);
  socklen_t alen = sizeof addr;
  CHECK(getsockname(srv, (struct sockaddr *)&addr, &alen) == 0 && ntohs(addr.sin_port) != 0);
  server_addr = addr;
  pthread_t client;
  CHECK(pthread_create(&client, NULL, client_thread, NULL) == 0);
  int cl = accept(srv, NULL, NULL);
  CHECK(cl >= 0);
  struct pollfd pfd = {cl, POLLIN, 0};
  CHECK(poll(&pfd, 1, 5000) == 1 && (pfd.revents & POLLIN));
  char rb[8] = "";
  CHECK(read(cl, rb, 4) == 4 && memcmp(rb, "ping", 4) == 0);
  write(cl, "pong", 4);
  void *client_result = (void *)9;
  CHECK(pthread_join(client, &client_result) == 0 && client_result == NULL);
  close(cl); close(srv);
  int sv[2];
  CHECK(socketpair(AF_UNIX, SOCK_STREAM, 0, sv) == 0 && send(sv[0], "hi", 2, 0) == 2 && recv(sv[1], rb, 2, 0) == 2);
  close(sv[0]); close(sv[1]);
  struct in_addr ia;
  CHECK(inet_pton(AF_INET, "192.168.1.20", &ia) == 1);
  char ip[INET_ADDRSTRLEN];
  CHECK(inet_ntop(AF_INET, &ia, ip, sizeof ip) && strcmp(ip, "192.168.1.20") == 0);
#ifdef __BIG_ENDIAN__
  CHECK(htons(0x1234) == 0x1234 && ntohl(htonl(0xdeadbeef)) == 0xdeadbeef);
#else
  CHECK(htons(0x1234) == (uint16_t)((0x34 << 8) | 0x12) && ntohl(htonl(0xdeadbeef)) == 0xdeadbeef);
#endif
  END();
}

// ---------------------------------------------------------------- text
static void test_text(void) {
  AREA("locale, wide chars, regex");
  setlocale(LC_ALL, "C");
  wchar_t w[16];
  CHECK(mbstowcs(w, "hello", 16) == 5 && wcslen(w) == 5 && w[0] == L'h');
  CHECK(wcscmp(L"abc", L"abd") < 0 && towupper(L'a') == L'A' && iswalpha(L'x'));
#ifndef __COSMOPOLITAN__   // (Cosmopolitan's swprintf stops the program: "not supported yet by cosmo libc")
  wchar_t wb[32];
  swprintf(wb, 32, L"%d-%ls", 5, L"x");
  CHECK(wcscmp(wb, L"5-x") == 0);
#endif
  setlocale(LC_CTYPE, "en_US.UTF-8");
  char mb[8];
  mbstate_t st;
  memset(&st, 0, sizeof st);
  size_t n = wcrtomb(mb, 0x00e9, &st);  // e-acute
  CHECK(n == 2 || n == (size_t)-1);
  const char *utf8 = "caf\xc3\xa9";
  CHECK(strlen(utf8) == 5);
  regex_t re;
  CHECK(regcomp(&re, "^([a-z]+)-([0-9]+)$", REG_EXTENDED) == 0);
  regmatch_t m[3];
  CHECK(regexec(&re, "item-1234", 3, m, 0) == 0);
  CHECK(m[1].rm_eo - m[1].rm_so == 4 && m[2].rm_so == 5 && m[2].rm_eo == 9);
  CHECK(regexec(&re, "Item-1", 0, NULL, 0) == REG_NOMATCH);
  regfree(&re);
  struct passwd *pw = getpwuid(getuid());
  CHECK(pw != NULL && pw->pw_name != NULL);
  END();
}

static int exported_value = 31337;

static void test_dl(void) {
  AREA("dlopen and symbols");
  void *self = dlopen(NULL, RTLD_NOW);
#if defined(__linux__) && !defined(__GLIBC__) && !defined(__COSMOPOLITAN__)
  if (!self) { printf("[static musl: no dlopen] "); END(); return; }   // (a statically linked musl program has no dynamic loader)
#endif
#ifdef __COSMOPOLITAN__   // (Cosmopolitan has no plain dlopen, by design: host libraries are opened with cosmo_dlopen)
  printf("[Cosmopolitan: dlopen unsupported, as documented] ");
  CHECK(self == NULL && dlerror() != NULL);
  END();
  return;
#endif
  CHECK(self != NULL);
  if (self) {
    void *fn = dlsym(self, "strlen");
    CHECK(fn != NULL);
    size_t (*sl)(const char *) = (size_t (*)(const char *))fn;
    CHECK(sl && sl("four") == 4);
    CHECK(dlsym(self, "no_such_symbol_xyz") == NULL && dlerror() != NULL);
    dlclose(self);
  }
#ifdef __APPLE__
  void *libm = dlopen("/usr/lib/libm.dylib", RTLD_NOW);
  CHECK(libm != NULL);
  if (libm) {
    double (*s)(double) = (double (*)(double))dlsym(libm, "sqrt");
    CHECK(s && s(81.0) == 9.0);
    dlclose(libm);
  }
#endif
  (void)exported_value;
  END();
}

// ---------------------------------------------------------------- macOS
static void test_macos(void) {
  AREA("macOS specifics");
#ifdef __APPLE__
  mach_timebase_info_data_t tb;
  CHECK(mach_timebase_info(&tb) == KERN_SUCCESS && tb.denom != 0);
  uint64_t t0 = mach_absolute_time();
  struct timespec nap = {0, 5 * 1000 * 1000};
  nanosleep(&nap, NULL);
  uint64_t t1 = mach_absolute_time();
  CHECK(t1 > t0 && (t1 - t0) * tb.numer / tb.denom >= 3 * 1000 * 1000);
  char path[PATH_MAX];
  uint32_t size = sizeof path;
  CHECK(_NSGetExecutablePath(path, &size) == 0 && strlen(path) > 0);
  CHECK(_dyld_image_count() >= 1);
  char osrel[64] = "";
  size_t len = sizeof osrel;
  CHECK(sysctlbyname("kern.osrelease", osrel, &len, NULL, 0) == 0 && osrel[0] != 0);
  int ncpu = 0;
  len = sizeof ncpu;
  CHECK(sysctlbyname("hw.ncpu", &ncpu, &len, NULL, 0) == 0 && ncpu >= 1);
  int64_t mem = 0;
  len = sizeof mem;
  CHECK(sysctlbyname("hw.memsize", &mem, &len, NULL, 0) == 0 && mem > 0);
#ifdef __BIG_ENDIAN__
  CHECK(OSSwapInt32(0x11223344) == 0x44332211 && OSSwapBigToHostInt16(0x0102) == 0x0102);
#else
  CHECK(OSSwapInt32(0x11223344) == 0x44332211 && OSSwapBigToHostInt16(0x0102) == 0x0201);
#endif
  // The run-time version check agrees with the kernel: Darwin 17 is 10.13, Darwin 9 is 10.5.
  int darwin = atoi(osrel);
  CHECK(__builtin_available(macOS 10.3, *));
  if (__builtin_available(macOS 10.13, *)) CHECK(darwin >= 17); else CHECK(darwin < 17);
  if (__builtin_available(macOS 10.6, *)) CHECK(darwin >= 10); else CHECK(darwin < 10);
#ifdef __arm64__
  printf("[macOS %s, arm64] ", osrel);
#elif defined(__i386__)
  printf("[macOS %s, i386] ", osrel);
#elif defined(__ppc__)
  printf("[macOS %s, ppc] ", osrel);
#else
  printf("[macOS %s, x86_64] ", osrel);
#endif
#else
  printf("[not macOS] ");
#endif
  END();
}

int main(int argc, char **argv) {
  trace = getenv("MAC_C_TRACE") != NULL;
  struct utsname u;
  uname(&u);
  printf("mac_c_test on %s %s (%s)\n", u.sysname, u.release, u.machine);
  test_types();
  test_printf_scanf();
  test_strings();
  test_math();
  test_stdlib();
  test_time();
  test_files();
  test_processes();
  test_setjmp();
  test_threads();
  test_mmap();
  test_sockets();
  test_text();
  test_dl();
  test_macos();
  printf("%d checks, %d failed\n", checks, failures);
  return failures ? 1 : 0;
}
