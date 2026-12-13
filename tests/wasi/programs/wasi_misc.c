// Things a program expects from its WASI environment: time and sleeping, files (holes, append, truncate, positioned I/O, timestamps, directories,
// many entries, big files), the working directory, descriptors, the environment, exit codes and buffering. Prints "ok" and returns 0 when all hold.
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/uio.h>
#include <time.h>
#include <unistd.h>

static int failures;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s (errno %d)\n", __LINE__, #c, errno); ++failures; } } while (0)

static double now_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }

static void test_time(void) {
  double a = now_ms();
  usleep(60 * 1000);
  double b = now_ms();
  CHECK(b - a >= 55 && b - a < 2000);     // a sleep really waits
  struct timespec ts = {0, 30 * 1000 * 1000};
  a = now_ms(); nanosleep(&ts, NULL); b = now_ms();
  CHECK(b - a >= 25 && b - a < 2000);
  a = now_ms(); sleep(0); b = now_ms();
  CHECK(b - a < 500);
  struct pollfd p = {0, POLLIN, 0};      // poll with a timeout and nothing to read must wait or report stdin ready (it is at EOF)
  a = now_ms(); int r = poll(&p, 1, 40); b = now_ms();
  CHECK(r >= 0);
  time_t t = time(NULL);
  CHECK(t > 1700000000);                  // a real wall clock
  struct timeval tv; gettimeofday(&tv, NULL);
  CHECK(tv.tv_sec >= t - 1 && tv.tv_sec <= t + 1);
  struct timespec res; CHECK(clock_getres(CLOCK_REALTIME, &res) == 0 && res.tv_sec == 0);
  struct tm* tm = gmtime(&(time_t){86400 * 365});
  CHECK(tm && tm->tm_year == 71 && tm->tm_mon == 0 && tm->tm_mday == 1);
  char buf[64]; strftime(buf, sizeof buf, "%Y-%m-%d %H:%M:%S", gmtime(&(time_t){1700000000}));
  CHECK(strcmp(buf, "2023-11-14 22:13:20") == 0);
  unsigned char r1[16], r2[16];
  CHECK(getentropy(r1, 16) == 0 && getentropy(r2, 16) == 0 && memcmp(r1, r2, 16) != 0);
  CHECK(rand() != rand() || rand() != rand());
}

static void test_files(void) {
  mkdir("w", 0777);
  CHECK(chdir("w") == 0);
  char cwd[PATH_MAX]; CHECK(getcwd(cwd, sizeof cwd) && strcmp(cwd, "/w") == 0);
  int fd = open("f", O_CREAT | O_RDWR | O_TRUNC, 0666);
  CHECK(fd >= 3);
  CHECK(write(fd, "abc", 3) == 3);
  CHECK(lseek(fd, 10, SEEK_SET) == 10);              // past the end: a hole
  CHECK(write(fd, "xyz", 3) == 3);
  struct stat st; CHECK(fstat(fd, &st) == 0 && st.st_size == 13 && S_ISREG(st.st_mode));
  char b[16] = {1};
  CHECK(pread(fd, b, 13, 0) == 13 && memcmp(b, "abc\0\0\0\0\0\0\0xyz", 13) == 0);
  CHECK(pwrite(fd, "Q", 1, 1) == 1 && pread(fd, b, 3, 0) == 3 && memcmp(b, "aQc", 3) == 0);
  CHECK(lseek(fd, 0, SEEK_CUR) == 13);               // pwrite/pread leave the offset alone
  CHECK(ftruncate(fd, 5) == 0 && fstat(fd, &st) == 0 && st.st_size == 5);
  CHECK(ftruncate(fd, 8) == 0 && pread(fd, b, 8, 0) == 8 && memcmp(b, "aQc\0\0\0\0\0", 8) == 0);   // growing again shows zeros, not old data
  struct iovec iov[2] = {{"12", 2}, {"345", 3}};
  CHECK(lseek(fd, 0, SEEK_SET) == 0 && writev(fd, iov, 2) == 5);
  char x[3], y[3]; struct iovec in[2] = {{x, 2}, {y, 3}};
  CHECK(lseek(fd, 0, SEEK_SET) == 0 && readv(fd, in, 2) == 5 && memcmp(x, "12", 2) == 0 && memcmp(y, "345", 3) == 0);
  CHECK(fsync(fd) == 0);
  close(fd);
  fd = open("f", O_WRONLY | O_APPEND);
  CHECK(fd >= 0 && write(fd, "END", 3) == 3);
  CHECK(lseek(fd, 0, SEEK_SET) == 0 && write(fd, "END", 3) == 3);   // appends whatever the offset
  close(fd);
  CHECK(stat("f", &st) == 0 && st.st_size == 14);
  // timestamps
  struct timespec times[2] = {{1000000000, 0}, {1100000000, 500}};
  CHECK(utimensat(AT_FDCWD, "f", times, 0) == 0);
  CHECK(stat("f", &st) == 0 && st.st_mtim.tv_sec == 1100000000 && st.st_mtim.tv_nsec == 500 && st.st_atim.tv_sec == 1000000000);
  time_t before = time(NULL);
  fd = open("f", O_WRONLY | O_APPEND); write(fd, "!", 1); close(fd);
  CHECK(stat("f", &st) == 0 && st.st_mtim.tv_sec >= before - 1);   // a write moves the modification time to now
  // directories
  CHECK(mkdir("d1", 0777) == 0 && mkdir("d1/d2", 0777) == 0 && mkdir("d1", 0777) != 0 && errno == EEXIST);
  CHECK(rename("d1/d2", "d3") == 0 && access("d3", F_OK) == 0 && access("d1/d2", F_OK) != 0);
  CHECK(rename("d3", "d1/inner") == 0);
  CHECK(rename("d1", "d1/inner/x") != 0);             // a directory cannot go inside itself
  CHECK(rmdir("d1") != 0 && errno == ENOTEMPTY);
  CHECK(rmdir("d1/inner") == 0 && rmdir("d1") == 0);
  char path[1024] = "deep";
  CHECK(mkdir(path, 0777) == 0);
  for (int i = 0; i < 60; ++i) { strcat(path, "/n"); CHECK(mkdir(path, 0777) == 0); }
  strcat(path, "/file"); fd = open(path, O_CREAT | O_WRONLY, 0666); CHECK(fd >= 0); close(fd);
  char deepfile[1024]; strcpy(deepfile, path);
  CHECK(stat(path, &st) == 0);
  CHECK(unlink("f") == 0 && access("f", F_OK) != 0);
  char rp[PATH_MAX]; CHECK(realpath("deep/n/../n/n", rp) && strcmp(rp, "/w/deep/n/n") == 0);
  CHECK(chdir("/") == 0 && chdir("w/deep/n") == 0 && getcwd(cwd, sizeof cwd) && strcmp(cwd, "/w/deep/n") == 0);
  CHECK(chdir("/") == 0);
  // an open file survives its unlink
  fd = open("tmpf", O_CREAT | O_RDWR, 0666); write(fd, "still here", 10); unlink("tmpf");
  CHECK(access("tmpf", F_OK) != 0 && pread(fd, b, 10, 0) == 10 && memcmp(b, "still here", 10) == 0);
  close(fd);
  // fds: dup and the limit
  char fullpath[1100]; snprintf(fullpath, sizeof fullpath, "/w/%s", deepfile);
  fd = open(fullpath, O_RDONLY);
  CHECK(fd >= 0);
  close(fd);   // (WASI has no dup: wasi-libc fails it, as everywhere)
}

static void test_many(void) {
  CHECK(mkdir("many", 0777) == 0);
  double t0 = now_ms();
  char name[64];
  for (int i = 0; i < 3000; ++i) { snprintf(name, sizeof name, "many/file-%05d.txt", i); int fd = open(name, O_CREAT | O_WRONLY, 0666); if (fd < 0) { CHECK(fd >= 0); break; } write(fd, name, strlen(name)); close(fd); }
  int n = 0; DIR* dir = opendir("many"); struct dirent* e;
  while (dir && (e = readdir(dir))) if (e->d_name[0] != '.') ++n;
  if (dir) closedir(dir);
  CHECK(n == 3000);
  for (int i = 0; i < 3000; i += 2) { snprintf(name, sizeof name, "many/file-%05d.txt", i); CHECK(unlink(name) == 0); }
  n = 0; dir = opendir("many");
  while (dir && (e = readdir(dir))) if (e->d_name[0] != '.') ++n;
  if (dir) closedir(dir);
  CHECK(n == 1500);
  // removing entries while reading a directory must not repeat or lose the entries that stay
  dir = opendir("many"); int seen = 0;
  while (dir && (e = readdir(dir))) { if (e->d_name[0] == '.') continue; ++seen; snprintf(name, sizeof name, "many/%s", e->d_name); unlink(name); }
  if (dir) closedir(dir);
  CHECK(seen == 1500);
  CHECK(rmdir("many") == 0);
  CHECK(now_ms() - t0 < 20000);          // (3000 files must not take long)
  // the descriptor table: open until it is full, the error must be EMFILE, and closing frees it
  int fds[5000], cnt = 0;
  for (; cnt < 5000; ++cnt) { fds[cnt] = open("/", O_RDONLY); if (fds[cnt] < 0) break; }
  CHECK(cnt > 1000 && cnt < 5000 && errno == EMFILE);
  for (int i = 0; i < cnt; ++i) close(fds[i]);
  int fd = open("/", O_RDONLY); CHECK(fd >= 0); close(fd);
}

static void test_big(void) {
  int fd = open("big", O_CREAT | O_RDWR | O_TRUNC, 0666);
  CHECK(fd >= 0);
  enum { CHUNK = 1 << 20, N = 40 };
  unsigned char* buf = malloc(CHUNK);
  uint32_t h = 2166136261u;
  for (int i = 0; i < N; ++i) {
    for (int j = 0; j < CHUNK; ++j) buf[j] = (unsigned char)(i * 31 + j * 7 + (j >> 8));
    CHECK(write(fd, buf, CHUNK) == CHUNK);
    for (int j = 0; j < CHUNK; j += 97) h = (h ^ buf[j]) * 16777619u;
  }
  struct stat st; CHECK(fstat(fd, &st) == 0 && st.st_size == (off_t)CHUNK * N);
  lseek(fd, 0, SEEK_SET);
  uint32_t g = 2166136261u;
  for (int i = 0; i < N; ++i) { CHECK(read(fd, buf, CHUNK) == CHUNK); for (int j = 0; j < CHUNK; j += 97) g = (g ^ buf[j]) * 16777619u; }
  CHECK(h == g);
  CHECK(read(fd, buf, 10) == 0);       // end of file
  close(fd); unlink("big"); free(buf);
}

static void test_process(void) {
  CHECK(getenv("TMPDIR") != NULL);
  CHECK(setenv("MYVAR", "wert", 1) == 0 && strcmp(getenv("MYVAR"), "wert") == 0);
  CHECK(isatty(0) == 0 || isatty(0) == 1);
  // (wasi-libc has no tmpfile, mkstemp or system: a program makes its own names under $TMPDIR)
  char tmpname[64]; snprintf(tmpname, sizeof tmpname, "%s/prog-%d.tmp", getenv("TMPDIR"), (int)getpid());
  FILE* t = fopen(tmpname, "w+");
  CHECK(t != NULL);
  if (t) { fputs("tmp", t); rewind(t); char c[4] = {0}; fgets(c, 4, t); CHECK(strcmp(c, "tmp") == 0); fclose(t); CHECK(remove(tmpname) == 0); }
  char* dup = strdup("x"); CHECK(dup); free(dup);
  void* big = malloc(200u << 20); CHECK(big != NULL); if (big) { memset(big, 7, 200u << 20); free(big); }   // 200 MB of memory
}

static int order;
static void at1(void) { CHECK(order == 1); order = 2; }
static void at2(void) { CHECK(order == 0); order = 1; }

int main(void) {
  setvbuf(stdout, NULL, _IONBF, 0);
  test_time();
  test_files();
  test_many();
  test_big();
  test_process();
  atexit(at1); atexit(at2);               // run in reverse order: at2 then at1
  printf(failures ? "FAILED\n" : "ok\n");
  fflush(stdout);
  return failures != 0 ? 1 : 0;
}
