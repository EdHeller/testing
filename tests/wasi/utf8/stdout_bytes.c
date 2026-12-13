// Writes UTF-8 to stdout in awkward ways: whole strings, a character in two halves, a lone invalid byte, and stderr text.
#include <stdio.h>
#include <string.h>
#include <unistd.h>
int main(void) {
  puts("héllo wörld 日本語 😀");
  fflush(stdout);
  write(1, "\xf0\x9f", 2);        // half of U+1F600 ...
  write(1, "\x98\x80\n", 3);      // ... and the other half
  write(1, "\xe6\x97", 2);        // half of U+65E5 on its own, then a flush point
  write(1, "\xa5!\n", 3);
  fputs("fehler: ünïcödé\n", stderr);
  write(1, "raw:\xff\xfe\n", 7);   // not UTF-8 at all: must get through as bytes
  return 0;
}
