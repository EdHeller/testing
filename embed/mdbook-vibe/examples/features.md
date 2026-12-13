# Code blocks you can run

**Run** compiles and runs the block in your browser, **Edit** lets you change it, the eye shows the hidden lines.
The language is C23 and C++23 (with the GNU extensions) unless a block says otherwise.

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

## Arguments, input and environment

`//@ ` lines tell the page how to run the program. They are hidden and are not part of the program. The program has standard input,
output and error, arguments, an environment, clocks and random numbers. It has no file system.

```c
//@ args: one "two words"
//@ stdin: Ada\nGrace
//@ env: GREETING=héllo
//~ #include <stdio.h>
//~ #include <stdlib.h>
int main(int argc, char** argv) {
  printf("%d args: %s|%s\n", argc, argv[1], argv[2]);
  char a[32], b[32];
  scanf("%31s %31s", a, b);
  printf("hello %s, %s! %s\n", a, b, getenv("GREETING"));
  return 0;
}
```

## The language standard

C23: `constexpr`, `nullptr`, `typeof`, `bool` as a keyword.

```c
//~ #include <stdio.h>
static inline int twice(int x) { return 2 * x; }
constexpr int answer = 42;
int main(void) {
  int* nothing = nullptr;
  typeof(answer) copy = answer;
  bool ok = nothing == nullptr && twice(copy) == 84;
  printf("%s\n", ok ? "C23 works" : "no");
}
```

C++23: `std::expected`, `std::ranges`, `if consteval`, deducing `this`.

```cpp
//~ #include <expected>
//~ #include <iostream>
//~ #include <ranges>
//~ #include <vector>
struct Counter {
  int n = 0;
  int bump(this Counter& self) { return ++self.n; }
};
std::expected<int, const char*> half(int x) {
  if (x % 2) return std::unexpected("odd");
  return x / 2;
}
int main() {
  Counter c; c.bump(); c.bump();
  auto evens = std::views::iota(1, 10) | std::views::filter([](int i) { return i % 2 == 0; });
  for (int e : evens) std::cout << e << ' ';
  std::cout << "| bumped " << c.n << " | " << half(8).value() << ' ' << half(3).error() << "\n";
}
```

An older standard for one block: a fence like ```` ```c,std=c99 ```` (or `data-std="c99"`).

```c,std=c99
//~ #include <stdio.h>
int main(void) {
  printf("%ld\n", __STDC_VERSION__);
}
```

## Inline functions and the optimization level

A block is built with `-O2`. A class on the fence picks another level: `O0`, `O1`, `O2`, `O3`, `Os` (small) or `Oz` (smallest), as in
```` ```c,O3 ```` (or `data-opt="3"`).

The inline function here is hidden with `//~` (click the eye to see it). `static inline` works at every level:

```c,O0
//~ #include <stdio.h>
//~ static inline int square(int x) { return x * x; }
int main(void) {
  printf("%d\n", square(7));
}
```

A plain `inline` function in C (no `static`) is only a hint that the compiler may inline it; the C standard also wants one ordinary definition
somewhere. With the optimizer on, the calls are inlined and nothing more is needed. Without it (`O0`) the program needs that definition: the
hidden line `extern int cube(int x);` next to the `inline` one makes the compiler write the function out, so this links at any level:

```c,O0
//~ #include <stdio.h>
//~ inline int cube(int x) { return x * x * x; }
//~ extern int cube(int x);
int main(void) {
  printf("%d\n", cube(3));
}
```

In C++ every `inline` function just works, at every level:

```cpp,O0
//~ #include <iostream>
//~ inline int triple(int x) { return 3 * x; }
int main() {
  std::cout << triple(14) << "\n";
}
```

A size-optimized build (the size of the program is in the output of a build; here only the result):

```c,Oz
//~ #include <stdio.h>
//~ static inline unsigned int bits(unsigned int v) { return __builtin_popcount(v); }
int main(void) {
  printf("%u\n", bits(0xF0F0u));
}
```

## Failing on purpose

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
```
