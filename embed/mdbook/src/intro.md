# Runnable C and C++

Press **Run**. The code is compiled and run in your browser.

```c
#include <stdio.h>

int main(void) {
  for (int i = 1; i <= 3; ++i) printf("hello %d\n", i);
  return 0;
}
```

An editable one:

```c,editable
#include <stdio.h>

int main(void) {
  puts("change me");
  return 0;
}
```

And C++ (needs the C++ package):

```cpp
#include <iostream>
#include <vector>

int main() {
  std::vector<int> v{3, 1, 2};
  for (int x : v) std::cout << x << "\n";
}
```

More: [hidden lines, arguments, input, files and tests](./features.md).
