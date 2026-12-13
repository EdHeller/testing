// File system calls with UTF-8 names and contents.
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int failures;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s (errno %d)\n", __LINE__, #c, errno); ++failures; } } while (0)

static int cmp(const void* a, const void* b) { return strcmp(*(char* const*)a, *(char* const*)b); }

static void list(const char* dir, char** out, int* n) {
  DIR* d = opendir(dir);
  CHECK(d);
  struct dirent* e;
  *n = 0;
  while (d && (e = readdir(d))) { if (strcmp(e->d_name, ".") && strcmp(e->d_name, "..")) out[(*n)++] = strdup(e->d_name); }
  if (d) closedir(d);
  qsort(out, *n, sizeof(char*), cmp);
}

int main(void) {
  CHECK(mkdir("日本語", 0777) == 0);
  CHECK(mkdir("日本語/サブ", 0777) == 0);
  FILE* f = fopen("日本語/ファイル😀.txt", "w");
  CHECK(f);
  if (f) { fputs("héllo wörld\n日本語\n", f); fclose(f); }
  struct stat st;
  CHECK(stat("日本語/ファイル😀.txt", &st) == 0 && st.st_size == (off_t)strlen("héllo wörld\n日本語\n"));
  CHECK(rename("日本語/ファイル😀.txt", "日本語/サブ/переименован.txt") == 0);
  CHECK(stat("日本語/ファイル😀.txt", &st) != 0 && errno == ENOENT);
  char buf[100] = {0};
  f = fopen("日本語/サブ/переименован.txt", "r");
  CHECK(f);
  if (f) { size_t n = fread(buf, 1, sizeof buf - 1, f); fclose(f); CHECK(n == strlen("héllo wörld\n日本語\n")); }
  CHECK(strcmp(buf, "héllo wörld\n日本語\n") == 0);

  // names that are not valid UTF-8 are just bytes, and so are spaces, quotes and newlines
  const char* odd[] = {"\xff\xfe.bin", "a b", "quote\"s", "new\nline", "back\\slash", ".hidden", "e\xcc\x81.txt" /* e + combining acute */, "\xc3\xa9.txt" /* precomposed é */};
  for (int i = 0; i < 8; ++i) { int fd = open(odd[i], O_CREAT | O_WRONLY, 0666); CHECK(fd >= 0); if (fd >= 0) close(fd); }
  char* names[32]; int n;
  list(".", names, &n);
  const char* want[] = {"\xc3\xa9.txt", "\xff\xfe.bin", ".hidden", "a b", "back\\slash", "e\xcc\x81.txt", "new\nline", "quote\"s", "日本語", "ホスト", "tmp"};
  CHECK(n == 11);
  qsort(want, 11, sizeof(char*), cmp);
  for (int i = 0; i < n && i < 11; ++i) CHECK(strcmp(names[i], want[i]) == 0);
  // the two spellings of é are two different files (no normalisation, no case folding)
  CHECK(access("\xc3\xa9.txt", F_OK) == 0 && access("e\xcc\x81.txt", F_OK) == 0);
  CHECK(access("\xc3\x89.txt", F_OK) != 0);   // É is not é

  // limits: 255 bytes is fine, 256 is too long
  char longname[300];
  memset(longname, 0, sizeof longname);
  for (int i = 0; i < 127; ++i) memcpy(longname + 2 * i, "é", 2);
  longname[254] = 'x';   // 254 + 1 = 255 bytes
  int fd = open(longname, O_CREAT | O_WRONLY, 0666);
  CHECK(fd >= 0);
  if (fd >= 0) close(fd);
  longname[255] = 'y';   // 256 bytes
  fd = open(longname, O_CREAT | O_WRONLY, 0666);
  CHECK(fd < 0 && errno == ENAMETOOLONG);

  // symbolic links keep their target bytes
  CHECK(symlink("日本語/サブ/переименован.txt", "リンク") == 0);
  char link[200] = {0};
  ssize_t ln = readlink("リンク", link, sizeof link - 1);
  CHECK(ln == (ssize_t)strlen("日本語/サブ/переименован.txt") && strcmp(link, "日本語/サブ/переименован.txt") == 0);
  f = fopen("リンク", "r");
  CHECK(f);
  if (f) { fgets(buf, sizeof buf, f); fclose(f); CHECK(strcmp(buf, "héllo wörld\n") == 0); }
  CHECK(unlink("リンク") == 0);

  // a file made by the host (the page) is here, and what we write is for the host
  f = fopen("ホスト/データ.txt", "r");
  CHECK(f);
  if (f) { fgets(buf, sizeof buf, f); fclose(f); CHECK(strcmp(buf, "ホストから😀\n") == 0); }
  CHECK(mkdir("出力", 0777) == 0);
  f = fopen("出力/結果.txt", "w");
  CHECK(f);
  if (f) { fputs("結果: ok ✓\n", f); fclose(f); }

  // remove what we made in the sub directory and check the directory rules with such names
  CHECK(rmdir("日本語") != 0 && errno == ENOTEMPTY);
  CHECK(unlink("日本語/サブ/переименован.txt") == 0);
  CHECK(rmdir("日本語/サブ") == 0);
  CHECK(rmdir("日本語") == 0);
  printf(failures ? "FAILED\n" : "ok\n");
  return failures != 0;
}
