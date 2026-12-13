// A self-check of C and libc for Windows (x86-64): prints one line per area and exits non-zero if anything fails.
// It is the Windows counterpart of mac_c_test.c, which needs POSIX (fork, sockets, dlfcn.h ...). Here the same ideas use what Windows has:
// LLP64 types, C library, math, time, files, setjmp, threads (Win32), atomics, wide characters and LoadLibrary.
//
//   clang -O1 -o win_c_test.exe win_c_test.c && win_c_test.exe        (in the playground: target Windows x86-64, download, run)
#define _CRT_SECURE_NO_WARNINGS 1
#include <windows.h>
#include <complex.h>
#include <ctype.h>
#include <direct.h>
#include <errno.h>
#include <fcntl.h>
#include <float.h>
#include <inttypes.h>
#include <io.h>
#include <limits.h>
#include <locale.h>
#include <math.h>
#include <setjmp.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <time.h>
#include <wchar.h>
#include <wctype.h>

static int failures, checks;
static const char *area = "";
#define CHECK(cond)                                                       \
  do {                                                                    \
    ++checks;                                                             \
    if (!(cond)) {                                                        \
      ++failures;                                                         \
      printf("    FAIL %s:%d: %s\n", area, __LINE__, #cond);              \
    }                                                                     \
  } while (0)
static int area_failures_before;
#define AREA(name) do { area = name; printf("  %-28s", name); fflush(stdout); area_failures_before = failures; } while (0)
#define END() puts(failures == area_failures_before ? "ok" : "FAILED")

// ---------------------------------------------------------------- types (Windows is LLP64: long is 32 bits)
struct Padded { char c; int i; char d; double x; };
union Pun { uint32_t u; float f; unsigned char b[4]; };
enum Color { RED = 1, GREEN = 5, BLUE };
typedef struct { unsigned a : 3, b : 5; int c : 8; } Bits;

static void test_types(void) {
  AREA("types and ABI");
  CHECK(sizeof(char) == 1 && sizeof(short) == 2 && sizeof(int) == 4);
  CHECK(sizeof(long) == 4 && sizeof(long long) == 8 && sizeof(void *) == 8);
  CHECK(sizeof(size_t) == 8 && sizeof(wchar_t) == 2 && sizeof(DWORD) == 4 && sizeof(HANDLE) == 8);
  CHECK(sizeof(long double) >= 8);
  CHECK(offsetof(struct Padded, i) == 4 && offsetof(struct Padded, x) == 16);
  CHECK(sizeof(struct Padded) == 24 && _Alignof(struct Padded) == 8);
  union Pun p = {.f = 1.0f};
  CHECK(p.u == 0x3f800000u && p.b[3] == 0x3f);
  CHECK(BLUE == 6 && sizeof(enum Color) == 4);
  Bits b = {.a = 5, .b = 17, .c = -3};
  CHECK(b.a == 5 && b.b == 17 && b.c == -3);
  CHECK(CHAR_BIT == 8 && INT_MAX == 2147483647 && UINT_MAX == 4294967295u && LONG_MAX == 2147483647L);
  CHECK(LLONG_MIN == -9223372036854775807LL - 1);
  CHECK(SIZE_MAX == UINT64_MAX && INTPTR_MAX == INT64_MAX);
  CHECK((int8_t)200 == -56 && (uint8_t)-1 == 255);
  CHECK(-7 / 2 == -3 && -7 % 2 == -1 && (-7 >> 1) == -4);
  CHECK((1u << 31) == 2147483648u);
  CHECK(FLT_EPSILON > 1e-8f && DBL_EPSILON < 3e-16 && DBL_MANT_DIG == 53);
  _Static_assert(sizeof(int) == 4, "int");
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
  snprintf(buf, sizeof buf, "%lld %llu %" PRId64 " %zu %ld", -1LL, 18446744073709551615ULL, (int64_t)-5, (size_t)9, -2L);
  CHECK(strcmp(buf, "-1 18446744073709551615 -5 9 -2") == 0);
  snprintf(buf, sizeof buf, "%*d|%-*d|%.*f", 6, 7, 6, 7, 2, 1.005);
  CHECK(strncmp(buf, "     7|7     |1.0", 17) == 0);
  CHECK(vfmt(buf, 5, "%s", "truncated") == 9 && strcmp(buf, "trun") == 0);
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
  CHECK(strlen("hello") == 5 && strnlen("hello", 3) == 3);
  strcpy(buf, "hello");
  strcat(buf, ", world");
  CHECK(strcmp(buf, "hello, world") == 0 && strncmp(buf, "help", 3) == 0);
  CHECK(strchr(buf, 'w') == buf + 7 && strrchr(buf, 'o') == buf + 8);
  CHECK(strstr(buf, "lo, w") == buf + 3 && strstr(buf, "xyz") == NULL);
  CHECK(strspn("aabbcc", "ab") == 4 && strcspn("hello", "l") == 2);
  CHECK(strpbrk("hello", "xyl") != NULL && *strpbrk("hello", "xyl") == 'l');
  CHECK(_stricmp("HeLLo", "hello") == 0 && _strnicmp("ABc", "abd", 2) == 0);
  char *d = _strdup("copy");
  CHECK(d && strcmp(d, "copy") == 0);
  free(d);
  char tok[] = "a,b;;c";
  char *save, *t = strtok_s(tok, ",;", &save);
  int count = 0;
  while (t) { ++count; t = strtok_s(NULL, ",;", &save); }
  CHECK(count == 3);
  memset(buf, 'x', 10);
  CHECK(buf[0] == 'x' && buf[9] == 'x' && memchr(buf, 'y', 10) == NULL);
  memcpy(buf, "abcdef", 7);
  memmove(buf + 2, buf, 4);
  CHECK(memcmp(buf, "ababcd", 6) == 0);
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
static bool approx(double a, double b) { return fabs(a - b) < 1e-9 * (1 + fabs(b)); }

static void test_math(void) {
  AREA("math and complex");
  CHECK(approx(sqrt(2.0), 1.4142135623730951) && approx(cbrt(27.0), 3.0));
  CHECK(approx(sin(M_PI / 6), 0.5) && approx(cos(0), 1) && approx(atan2(1, 1), M_PI / 4));
  CHECK(approx(exp(1), M_E) && approx(log(M_E), 1) && approx(log10(1000), 3) && approx(log2(1024), 10));
  CHECK(approx(pow(2, 10), 1024) && approx(pow(2, 0.5), M_SQRT2) && approx(hypot(3, 4), 5));
  CHECK(floor(-1.5) == -2 && ceil(-1.5) == -1 && trunc(-1.5) == -1 && round(2.5) == 3);
  CHECK(fmod(7.5, 2) == 1.5 && remainder(7, 4) == -1 && fabs(-2.0) == 2.0);
  CHECK(fmax(1, 2) == 2 && fmin(1, 2) == 1 && copysign(3, -0.0) == -3);
  CHECK(isnan(NAN) && isinf(INFINITY) && !isfinite(HUGE_VAL) && isnormal(1.0));
  CHECK(signbit(-0.0) && !signbit(0.0));
  int e;
  double m = frexp(48.0, &e);
  CHECK(m == 0.75 && e == 6 && ldexp(0.75, 6) == 48.0);
  double ip, fp = modf(3.25, &ip);
  CHECK(ip == 3 && fp == 0.25);
  CHECK(lround(-2.5) == -3 && llround(2.4) == 2 && lrint(2.5) == 2);
  CHECK(sinf(0.0f) == 0.0f && sqrtf(16.0f) == 4.0f && fabsf(-1.5f) == 1.5f);
  long double ld = 1.0L / 3.0L;
  CHECK(ld > 0.333L && ld < 0.3334L);
  CHECK(approx(erf(0.5), 0.5204998778130465) && approx(tgamma(5), 24));
  double complex z = 3.0 + 4.0 * I;
  CHECK(approx(cabs(z), 5) && creal(conj(z)) == 3 && cimag(conj(z)) == -4);
  double complex w = z * z;
  CHECK(creal(w) == -7 && cimag(w) == 24);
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
  void *al = _aligned_malloc(8192, 4096);
  CHECK(al != NULL && ((uintptr_t)al % 4096) == 0);
  _aligned_free(al);
  void *big = malloc((size_t)64 << 20);
  CHECK(big != NULL);
  if (big) { memset(big, 1, (size_t)64 << 20); free(big); }
  void *vm = VirtualAlloc(NULL, 1 << 20, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
  CHECK(vm != NULL);
  if (vm) { memset(vm, 3, 1 << 20); CHECK(VirtualFree(vm, 0, MEM_RELEASE)); }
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
  CHECK(getenv("PATH_DOES_NOT_EXIST_XYZ") == NULL);
  CHECK(_putenv("WIN_C_TEST=value") == 0 && strcmp(getenv("WIN_C_TEST"), "value") == 0);
  CHECK(_putenv("WIN_C_TEST=") == 0 && getenv("WIN_C_TEST") == NULL);
  END();
}

// ---------------------------------------------------------------- time
static void test_time(void) {
  AREA("time");
  time_t t = 86400 * 365;  // 1971-01-01 00:00:00 UTC
  struct tm tmv;
  CHECK(gmtime_s(&tmv, &t) == 0);
  CHECK(tmv.tm_year == 71 && tmv.tm_mon == 0 && tmv.tm_mday == 1 && tmv.tm_wday == 5);
  char buf[64];
  strftime(buf, sizeof buf, "%Y-%m-%d %H:%M:%S", &tmv);
  CHECK(strcmp(buf, "1971-01-01 00:00:00") == 0);
  tmv.tm_mday += 40;
  CHECK(_mkgmtime(&tmv) == t + 40 * 86400);
  LARGE_INTEGER f, a, b;
  QueryPerformanceFrequency(&f);
  QueryPerformanceCounter(&a);
  Sleep(20);
  QueryPerformanceCounter(&b);
  double dt = (double)(b.QuadPart - a.QuadPart) / (double)f.QuadPart;
  CHECK(dt >= 0.015 && dt < 2.0);
  CHECK(time(NULL) > 1600000000);
  CHECK(clock() >= 0);
  CHECK(difftime(t + 10, t) == 10.0);
  FILETIME ft;
  GetSystemTimeAsFileTime(&ft);
  CHECK((((uint64_t)ft.dwHighDateTime << 32) | ft.dwLowDateTime) > 132000000000000000ULL);   // after 2019
  CHECK(GetTickCount64() > 0);
  END();
}

// ---------------------------------------------------------------- files
static void test_files(void) {
  AREA("files and directories");
  char dir[MAX_PATH], path[MAX_PATH], path2[MAX_PATH], sub[MAX_PATH];
  char tmp[MAX_PATH];
  DWORD n0 = GetTempPathA(sizeof tmp, tmp);
  CHECK(n0 > 0 && n0 < sizeof tmp);
  snprintf(dir, sizeof dir, "%swin_c_test_%lu", tmp, (unsigned long)GetCurrentProcessId());
  CHECK(_mkdir(dir) == 0);
  snprintf(path, sizeof path, "%s\\a.txt", dir);
  FILE *f = fopen(path, "wb");
  CHECK(f != NULL);
  if (f) {
    fputs("line one\nline two\n", f);
    fprintf(f, "n=%d\n", 99);
    CHECK(fclose(f) == 0);
  }
  f = fopen(path, "rb");
  char line[64];
  CHECK(f && fgets(line, sizeof line, f) && strcmp(line, "line one\n") == 0);
  CHECK(fseek(f, 0, SEEK_END) == 0 && ftell(f) == 23);
  rewind(f);
  int c = fgetc(f);
  CHECK(c == 'l' && ungetc('Z', f) == 'Z' && fgetc(f) == 'Z');
  if (f) fclose(f);
  f = fopen(path, "r");   // text mode: \n stays \n, and the file has no \r
  CHECK(f && fgets(line, sizeof line, f) && strcmp(line, "line one\n") == 0);
  if (f) fclose(f);
  struct _stat64 st;
  CHECK(_stat64(path, &st) == 0 && st.st_size == 23 && (st.st_mode & _S_IFREG));
  CHECK(_stat64(dir, &st) == 0 && (st.st_mode & _S_IFDIR));
  CHECK(_stat64("C:\\definitely\\not\\here", &st) == -1 && errno == ENOENT);
  int fd = _open(path, _O_RDWR | _O_APPEND | _O_BINARY);
  CHECK(fd >= 0 && _write(fd, "tail", 4) == 4);
  CHECK(_lseek(fd, 0, SEEK_SET) == 0);
  char rb[8];
  CHECK(_read(fd, rb, 4) == 4 && memcmp(rb, "line", 4) == 0);
  CHECK(_chsize(fd, 10) == 0);
  CHECK(_filelength(fd) == 10);
  _close(fd);
  snprintf(path2, sizeof path2, "%s\\b.txt", dir);
  CHECK(rename(path, path2) == 0 && _access(path, 0) == -1 && _access(path2, 4) == 0);
  snprintf(sub, sizeof sub, "%s\\sub", dir);
  CHECK(_mkdir(sub) == 0);
  int seen = 0;
  WIN32_FIND_DATAA fdta;
  char pat[MAX_PATH];
  snprintf(pat, sizeof pat, "%s\\*", dir);
  HANDLE h = FindFirstFileA(pat, &fdta);
  CHECK(h != INVALID_HANDLE_VALUE);
  if (h != INVALID_HANDLE_VALUE) {
    do { if (!strcmp(fdta.cFileName, "b.txt") || !strcmp(fdta.cFileName, "sub")) ++seen; } while (FindNextFileA(h, &fdta));
    FindClose(h);
  }
  CHECK(seen == 2);
  char full[MAX_PATH];
  CHECK(_fullpath(full, dir, sizeof full) != NULL);
  FILE *tf = tmpfile();
  if (tf) { fputs("x", tf); fclose(tf); }   // (tmpfile needs a writable root directory on some systems)
  char cwd[MAX_PATH];
  CHECK(_getcwd(cwd, sizeof cwd) != NULL);
  CHECK(remove(path2) == 0 && _rmdir(sub) == 0 && _rmdir(dir) == 0);
  CHECK(_access(dir, 0) == -1);
  END();
}

// ---------------------------------------------------------------- processes (the Win32 way)
static void test_process(void) {
  AREA("process and environment");
  CHECK(GetCurrentProcessId() != 0 && GetCurrentThreadId() != 0);
  char exe[MAX_PATH];
  DWORD n = GetModuleFileNameA(NULL, exe, sizeof exe);
  CHECK(n > 4 && n < sizeof exe);
  CHECK(GetEnvironmentVariableA("PATH_DOES_NOT_EXIST_XYZ", NULL, 0) == 0 && GetLastError() == ERROR_ENVVAR_NOT_FOUND);
  SYSTEM_INFO si;
  GetSystemInfo(&si);
  CHECK(si.dwNumberOfProcessors >= 1 && si.dwPageSize == 4096);
  // run this program again as a child: "child" as argument just exits with 42
  char cmd[MAX_PATH + 32];
  snprintf(cmd, sizeof cmd, "\"%s\" --child", exe);
  STARTUPINFOA sti;
  PROCESS_INFORMATION pi;
  memset(&sti, 0, sizeof sti);
  sti.cb = sizeof sti;
  BOOL ok = CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &sti, &pi);
  CHECK(ok);
  if (ok) {
    CHECK(WaitForSingleObject(pi.hProcess, 20000) == WAIT_OBJECT_0);
    DWORD code = 0;
    CHECK(GetExitCodeProcess(pi.hProcess, &code) && code == 42);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
  }
  END();
}

// ---------------------------------------------------------------- setjmp
static jmp_buf jb;
static void depth(int n) { if (n == 0) longjmp(jb, 123); depth(n - 1); }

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
  char buf[32];
  CHECK(vfmt(buf, sizeof buf, "%d-%s-%.1f", 1, "two", 3.0) == 9 && strcmp(buf, "1-two-3.0") == 0);
  END();
}

// ---------------------------------------------------------------- threads
static atomic_int counter;
static CRITICAL_SECTION cs;
static int plain_counter;
static _Thread_local int tls_value = 1;
static DWORD tls_slot;

static DWORD WINAPI worker(void *arg) {
  intptr_t id = (intptr_t)arg;
  tls_value = (int)id + 100;
  for (int i = 0; i < 10000; ++i) {
    atomic_fetch_add(&counter, 1);
    EnterCriticalSection(&cs);
    ++plain_counter;
    LeaveCriticalSection(&cs);
  }
  return (DWORD)(id * 2);
}

static void test_threads(void) {
  AREA("threads and atomics");
  InitializeCriticalSection(&cs);
  HANDLE th[4];
  for (intptr_t i = 0; i < 4; ++i) { th[i] = CreateThread(NULL, 0, worker, (void *)i, 0, NULL); CHECK(th[i] != NULL); }
  CHECK(WaitForMultipleObjects(4, th, TRUE, 20000) == WAIT_OBJECT_0);
  for (int i = 0; i < 4; ++i) {
    DWORD code = 99;
    CHECK(GetExitCodeThread(th[i], &code) && code == (DWORD)(i * 2));
    CloseHandle(th[i]);
  }
  CHECK(counter == 40000 && plain_counter == 40000 && tls_value == 1);
  HANDLE ev = CreateEventA(NULL, TRUE, FALSE, NULL);
  CHECK(WaitForSingleObject(ev, 10) == WAIT_TIMEOUT);
  SetEvent(ev);
  CHECK(WaitForSingleObject(ev, 10) == WAIT_OBJECT_0);
  CloseHandle(ev);
  _Atomic uint64_t a64 = 5;
  uint64_t expect = 5;
  CHECK(atomic_compare_exchange_strong(&a64, &expect, 9) && a64 == 9);
  CHECK(atomic_exchange(&a64, 1) == 9 && atomic_load(&a64) == 1);
  tls_slot = TlsAlloc();
  CHECK(tls_slot != TLS_OUT_OF_INDEXES && TlsSetValue(tls_slot, (void *)3) && TlsGetValue(tls_slot) == (void *)3);
  TlsFree(tls_slot);
  volatile LONG interlocked = 10;
  CHECK(InterlockedIncrement(&interlocked) == 11 && InterlockedExchange(&interlocked, 2) == 11 && interlocked == 2);
  DeleteCriticalSection(&cs);
  END();
}

// ---------------------------------------------------------------- locale, wide chars
static void test_text(void) {
  AREA("wide chars and UTF-8");
  wchar_t w[16];
  CHECK(mbstowcs(w, "hello", 16) == 5 && wcslen(w) == 5 && w[0] == L'h');
  CHECK(wcscmp(L"abc", L"abd") < 0 && towupper(L'a') == L'A' && iswalpha(L'x'));
  wchar_t wb[32];
  swprintf(wb, 32, L"%d-%ls", 5, L"x");
  CHECK(wcscmp(wb, L"5-x") == 0);
  const char *utf8 = "caf\xc3\xa9";   // "café"
  CHECK(strlen(utf8) == 5);
  wchar_t wide[16];
  int n = MultiByteToWideChar(CP_UTF8, 0, utf8, -1, wide, 16);
  CHECK(n == 5 && wide[3] == 0x00e9 && wide[4] == 0);
  char back[16];
  int m = WideCharToMultiByte(CP_UTF8, 0, wide, -1, back, sizeof back, NULL, NULL);
  CHECK(m == 6 && strcmp(back, utf8) == 0);
  // a character outside the BMP is two UTF-16 units
  n = MultiByteToWideChar(CP_UTF8, 0, "\xf0\x9f\x98\x80", -1, wide, 16);
  CHECK(n == 3 && wide[0] == 0xd83d && wide[1] == 0xde00);
  CHECK(CompareStringA(LOCALE_INVARIANT, NORM_IGNORECASE, "ABC", -1, "abc", -1) == CSTR_EQUAL);
  END();
}

// ---------------------------------------------------------------- LoadLibrary
static void test_dl(void) {
  AREA("LoadLibrary and symbols");
  HMODULE self = GetModuleHandleA(NULL);
  CHECK(self != NULL);
  HMODULE k32 = LoadLibraryA("kernel32.dll");
  CHECK(k32 != NULL);
  if (k32) {
    FARPROC fn = GetProcAddress(k32, "GetCurrentProcessId");
    CHECK(fn != NULL && ((DWORD (WINAPI *)(void))fn)() == GetCurrentProcessId());
    CHECK(GetProcAddress(k32, "no_such_symbol_xyz") == NULL && GetLastError() == ERROR_PROC_NOT_FOUND);
    CHECK(FreeLibrary(k32));
  }
  CHECK(LoadLibraryA("no_such_library_xyz.dll") == NULL && GetLastError() == ERROR_MOD_NOT_FOUND);
  HMODULE crt = GetModuleHandleA("msvcrt.dll");
  if (!crt) crt = GetModuleHandleA("ucrtbase.dll");
  CHECK(crt != NULL);
  END();
}

int main(int argc, char **argv) {
  if (argc > 1 && !strcmp(argv[1], "--child")) return 42;
  OSVERSIONINFOA unused; (void)unused;
  printf("win_c_test on Windows (x86-64)\n");
  test_types();
  test_printf_scanf();
  test_strings();
  test_math();
  test_stdlib();
  test_time();
  test_files();
  test_process();
  test_setjmp();
  test_threads();
  test_text();
  test_dl();
  printf("%d checks, %d failed\n", checks, failures);
  return failures ? 1 : 0;
}
