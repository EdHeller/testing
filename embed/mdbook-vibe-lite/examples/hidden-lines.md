# Code blocks with hidden lines

This version of the drop-in has no compiler, so the C and C++ blocks do not run. They keep their hidden lines (the eye button shows them dimmed
and hides them again), the copy button, line numbers (see book.toml), and the rest: the Formatting button, the fonts, the menu bar.

## Hidden lines

Lines that start with `//~ ` are part of the program but not shown. The eye button shows them:

```c
//~ #include <stdio.h>
//~
//~ int main(void) {
    puts("only this line shows");
//~     return 0;
//~ }
```

## An inline function, hidden

```c
//~ #include <stdio.h>
//~ static inline int square(int x) { return x * x; }
int main(void) {
  printf("%d\n", square(7));
}
```

A plain `inline` function in C (no `static`) also needs one ordinary definition somewhere; the hidden line `extern int cube(int x);` next to
the definition provides it:

```c
//~ #include <stdio.h>
//~ inline int cube(int x) { return x * x * x; }
//~ extern int cube(int x);
int main(void) {
  printf("%d\n", cube(3));
}
```
