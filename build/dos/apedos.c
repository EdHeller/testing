// APEDOS.EXE: runs the 32-bit DOS program that a "Cosmopolitan fat + DOS" file (program.com) carries at its end.
//   APEDOS program.com [arguments]
// DOS cannot start a Cosmopolitan .com itself (its MZ header is a shell script to DOS), so this reads the file as data. The DOS program is
// the DJGPP .exe (CWSDSTUB.EXE in front) that is followed by a 48 byte trailer: "CDOSNAT1", offset and size of the program (little endian,
// 64 bit each), 8 bytes unused, "CDOSNAT1". The trailer is the last thing in the file, or sits directly before the offset that the macOS
// trailer ("CSDLNAT1", its first number is where the original program ends) gives, when a macOS copy follows.
// Build: build/make_apedos.sh
#include <process.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static unsigned long long le64(const unsigned char *p) {
  unsigned long long v = 0;
  for (int i = 7; i >= 0; i--) v = v << 8 | p[i];
  return v;
}

static int read_trailer(FILE *f, long at, unsigned char t[48]) {
  if (at < 0 || fseek(f, at, SEEK_SET) || fread(t, 1, 48, f) != 48) return 0;
  return !memcmp(t, "CDOSNAT1", 8) && !memcmp(t + 40, "CDOSNAT1", 8);
}

int main(int argc, char **argv) {
  if (argc < 2) {
    fputs("APEDOS runs the DOS program inside a Cosmopolitan \"fat + DOS\" file.\nUsage: APEDOS program.com [arguments]\n", stderr);
    return 1;
  }
  FILE *f = fopen(argv[1], "rb");
  if (!f) { perror(argv[1]); return 1; }
  fseek(f, 0, SEEK_END);
  long size = ftell(f);
  unsigned char t[48];
  int found = read_trailer(f, size - 48, t);
  if (!found && size >= 48 && fseek(f, size - 48, SEEK_SET) == 0 && fread(t, 1, 48, f) == 48 &&
      !memcmp(t, "CSDLNAT1", 8) && !memcmp(t + 40, "CSDLNAT1", 8)) {
    found = read_trailer(f, (long)le64(t + 8) - 48, t);
  }
  if (!found) { fprintf(stderr, "%s: no DOS program in this file (build it for \"Cosmopolitan fat + DOS\").\n", argv[1]); return 1; }
  unsigned long long off = le64(t + 8), len = le64(t + 16);
  if (off + len > (unsigned long long)size) { fprintf(stderr, "%s: damaged DOS trailer.\n", argv[1]); return 1; }

  // the program goes to a temporary file (8.3 name) in TMP, TEMP or the current directory
  const char *dir = getenv("TMP");
  if (!dir) dir = getenv("TEMP");
  char path[260];
  snprintf(path, sizeof path, "%s%sAPE%05lu.EXE", dir ? dir : "", dir && *dir && dir[strlen(dir) - 1] != '\\' && dir[strlen(dir) - 1] != '/' ? "\\" : "",
           (unsigned long)(clock() + time(NULL)) % 100000UL);
  FILE *o = fopen(path, "wb");
  if (!o) { perror(path); return 1; }
  static unsigned char buf[16384];
  fseek(f, (long)off, SEEK_SET);
  for (unsigned long long left = len; left;) {
    size_t n = left < sizeof buf ? (size_t)left : sizeof buf;
    if (fread(buf, 1, n, f) != n || fwrite(buf, 1, n, o) != n) { fprintf(stderr, "%s: cannot write the program.\n", path); fclose(o); remove(path); return 1; }
    left -= n;
  }
  fclose(o); fclose(f);

  argv[1] = path;
  int code = spawnv(P_WAIT, path, (char *const *)(argv + 1));
  if (code == -1) perror(path);
  remove(path);
  return code == -1 ? 1 : code;
}
