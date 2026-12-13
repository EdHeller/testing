# Hidden lines, settings and tests

These work like mdBook's Rust blocks. **Run** compiles and runs the block in your browser, **Edit** lets you change it,
the eye shows the hidden lines.

## Hidden lines

Lines that start with `//~ ` are part of the program but not shown (mdBook uses `# ` for Rust, which is a C preprocessor line here):

```c
//~ #include <stdio.h>
//~
//~ int main(void) {
    puts("only this line shows");
//~     return 0;
//~ }
```

## Arguments, input, environment and files

`//@ ` lines tell the page how to run the program. They are hidden and are not part of the program. The program runs in a
folder of its own with a real WASI file system, so `fopen` finds the `file:` text, and `/tmp` exists.

```c
//@ args: one "two words"
//@ stdin: Ada\nGrace
//@ env: GREETING=héllo
//@ file: notes.txt: first line\nsecond line\n
//@ expect: 3 args: one|two words
//@ expect: hello Ada, Grace! héllo
//@ expect: notes.txt: 2 lines
//~ #include <stdio.h>
//~ #include <stdlib.h>
int main(int argc, char** argv) {
  printf("%d args: %s|%s\n", argc, argv[1], argv[2]);
  char a[32], b[32];
  scanf("%31s %31s", a, b);
  printf("hello %s, %s! %s\n", a, b, getenv("GREETING"));
  FILE* f = fopen("notes.txt", "r");
  int lines = 0, c;
  while ((c = fgetc(f)) != EOF) lines += c == '\n';
  printf("notes.txt: %d lines\n", lines);
  return 0;
}
```

## What the book test checks

`mdbook-c-test.js` builds and runs every block, like `mdbook test` does for Rust. `expect:` is what the program must print and `exit:`
its exit code. As in Rust: `ignore` skips a block, `no_run` only builds it, `should_panic` wants a failing exit, `compile_fail` wants an error.

```c,should_panic
#include <stdlib.h>
int main(void) { abort(); }
```

```c,compile_fail
int main(void) { return missing_name; }
```

```c
//@ exit: 3
int main(void) { return 3; }
```

```cpp,exceptions
#include <iostream>
#include <stdexcept>
int main() {
  try { throw std::runtime_error("caught"); }
  catch (const std::exception& e) { std::cout << e.what() << "\n"; }
}
//@ expect: caught
```
