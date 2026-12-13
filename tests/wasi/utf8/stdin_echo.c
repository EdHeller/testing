// Copies stdin to stdout and counts the bytes, so UTF-8 text coming in must come out unchanged.
#include <stdio.h>
int main(void) {
  unsigned char buf[7];   // (small and odd on purpose: it splits characters)
  size_t total = 0, n;
  while ((n = fread(buf, 1, sizeof buf, stdin)) > 0) { fwrite(buf, 1, n, stdout); total += n; }
  fprintf(stderr, "bytes=%zu\n", total);
  return 0;
}
