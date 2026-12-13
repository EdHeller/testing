// Prints the arguments and one environment variable, one per line, with the raw bytes the program received.
#include <stdio.h>
#include <stdlib.h>
int main(int argc, char** argv) {
  printf("argc=%d\n", argc);
  for (int i = 1; i < argc; ++i) printf("arg%d=[%s]\n", i, argv[i]);
  const char* g = getenv("GREETING");
  printf("GREETING=[%s]\n", g ? g : "(unset)");
  const char* e = getenv("ÜBER");
  printf("ÜBER=[%s]\n", e ? e : "(unset)");
  return 0;
}
