# Runnable C and C++ code blocks (like mdBook's Rust playground, but offline)

Add editable, runnable C and C++ examples to any web page or mdBook book. The code is compiled by
clang and linked by lld, both running as WebAssembly in the visitor's browser, and the program runs there too.
There is no server, no account and no node: just static files.

## Use it on a web page

1. Put the `wasm-clang/` folder next to your page (or anywhere on the same site).
2. Add one line before `</body>`:

   ```html
   <script src="wasm-clang/wasm-clang-embed.js"></script>
   ```
3. Write code blocks as usual:

   ```html
   <pre><code class="language-c">#include &lt;stdio.h&gt;
   int main(void) { puts("hello"); return 0; }
   </code></pre>
   ```

`demo.html` is a complete example. Serve the folder with any static web server (`python3 -m http.server`);
pages opened straight from disk (`file://`) can't start workers.

Every `language-c` block (C) and `language-cpp` / `language-c++` / `language-cc` block (C++, in the C++ package) gets
**Run**, **Edit** and **Reset** buttons. Nothing is downloaded until someone presses Run for the first time (about 30 MB, then cached by the browser).

## Options

Put them on the `<code>` element as classes or `data-` attributes (in mdBook: after the language, e.g. ` ```c,editable `).

| Option | What it does |
|---|---|
| `editable` | start in edit mode |
| `noplayground`, `ignore`, `no_run` | leave the block alone (a normal code block) |
| `data-stdin="text"` | text the program reads from standard input |
| `data-timeout="10"` | stop the program after 10 seconds |
| `data-exceptions` | C++ only: allow `throw` / `catch` (needs the C++ package) |
| `data-wasm3="off"` | don't compile with WebAssembly 3.0 features (tail calls, SIMD, ...), for the oldest browsers |

Lines that start with `//~ ` are hidden in the page but are part of the program (like mdBook's `# ` lines for Rust):

```c
//~ #include <stdio.h>
//~ int main(void) {
  puts("only this line shows");
//~   return 0;
//~ }
```

Script options (attributes on the `<script>` tag): `data-base` (folder that holds the other files),
`data-timeout`, `data-wasm3="off"` apply to every block.

## Use it in an mdBook book

1. Copy the `wasm-clang/` folder into the book's `src/` folder (mdBook copies files that aren't Markdown to the output).
2. Create `theme/head.hbs` in the book's folder with the line from `mdbook/theme/head.hbs`:

   ```hbs
   <script src="{{ path_to_root }}wasm-clang/wasm-clang-embed.js" data-base="{{ path_to_root }}wasm-clang/"></script>
   ```
3. Write fenced blocks in your chapters:

   ````markdown
   ```c,editable
   #include <stdio.h>
   int main(void) { puts("hello"); return 0; }
   ```
   ````

   mdBook turns these into `<code class="language-c editable">`, which the script picks up.
   `mdbook/` has a small example book.

(Tested with mdBook 0.5.4: `mdbook build` on the example book in `mdbook/`, then running its blocks in a browser.)

## Settings, like the Rust playground's attributes

Lines that start with `//@ ` configure the run (hidden, not part of the program):

```c
//@ args: one "two words"
//@ stdin: Ada\nGrace
//@ env: GREETING=hello
//@ file: notes.txt: first\nsecond\n
//@ expect: what it must print
//@ exit: 3
```

`expect:` and `exit:` are only checked by the book test. Next to **Run**, **Edit** and **Reset** there are **Copy** and an eye that shows the hidden lines.
As in mdBook, `ignore` and `no_run` (and `noplayground`) give no Run button; `should_panic` and `compile_fail` are for the book test.

## Test the blocks like `mdbook test`

```bash
node --experimental-wasm-exnref wasm-clang/mdbook-c-test.js path/to/book      # every block is built and run; exit code 1 if one is wrong
```

To have `mdbook build` do it (the build fails when a block does), add a renderer to `book.toml` (mdBook starts it in `book/c-test/`, hence `../..`):

```toml
[output.html]      # needed if your book.toml has no [output.html] table: with any [output.*] table, mdBook builds only those

[output.c-test]
command = "node --experimental-wasm-exnref ../../src/wasm-clang/mdbook-c-test.js"
```

Blocks: `ignore` is skipped, `no_run` is only built, `should_panic` must exit non-zero or trap, `compile_fail` must be rejected by the compiler, otherwise the exit
code must be 0 (or `//@ exit:`) and the output must match `//@ expect:` if there is one. Extra words after the language: `exceptions` (C++), `std=c++17`, `O0`..`O3`.
`{{#include file.c}}` and `{{#include file.c:3:9}}` work when the tool reads the Markdown files directly. Needs node 24 or newer. Tested with mdBook 0.5.4
(`tests/playground/pg_mdbook_test.js` builds the example book with the real `mdbook` and runs its blocks in a browser).

## Notes

- Everything has to be served from one origin. No CORS headers and no special headers (COOP/COEP) are needed; nothing uses
  `SharedArrayBuffer`. If the assets live on another domain they need `Access-Control-Allow-Origin`, and the worker script itself
  must still come from the page's origin.
- Programs run in a WASI (preview 1) sandbox of their own: standard input and output, arguments, environment, a working directory with the files the block names (`//@ file:`), a `/tmp`, real sleeping and clocks, UTF-8 everywhere; no network, no threads, no processes.
- The WebAssembly 3.0 features used (tail calls, extended constants, SIMD, relaxed SIMD, and exnref exceptions) are checked in the
  visitor's browser; whatever it lacks is switched off.
- Licenses: LLVM (Apache-2.0 with LLVM exceptions) and wasi-libc / libc++ (see the `LICENSE*` files).
