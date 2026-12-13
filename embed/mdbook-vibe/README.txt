Drop the contents of this folder into your mdBook folder (the one with book.toml), keeping the folder names. Nothing goes into book.toml.

  theme/head.hbs                  two lines that load bookcss-vibe.css and bookjs-vibe.js. If you already have a theme/head.hbs, add them to yours.
  src/bookjs-vibe.js              everything added, in one script: the table of contents starts closed; runnable C/C++ blocks;
                                  the Formatting button (font, font size, line spacing, page width, paragraph style, justification;
                                  colours stay the book's own themes, the paintbrush button)
  src/css/bookcss-vibe.css        the styles of all of that, and a menu bar that stays at the top
  src/fonts/                      the fonts of the Formatting button: Google Fonts under the SIL Open Font License, downloaded only when a
                                  reader picks one. CREDITS.txt (the copyright notice of each font) and the license of each (OFL-<font>.txt)
                                  are next to them; the popup links to the credits. mdBook's own font files in this folder are not touched.
  src/wasm-clang/                 the compiler and runtime for the blocks; vibe.worker.js is its worker. The compiler has a small in-memory file
                                  system of its own (memfs.xz, 33 KB) for headers and object files; the program it builds has none: it runs on a
                                  small WASI with standard input, output and error, arguments, environment, clocks and random numbers.
  examples/features.md            a page that shows the features (not needed in the book; copy it to src/ and add it to SUMMARY.md to try them)

mdBook copies everything in src/ that is not Markdown into the book on every build, so it survives regenerating.

If you used an earlier version of this drop-in, delete its files first:
  src/vibe.js, src/css/vibe.css, src/fonts/vibe/ (the folder), src/mdbook-formatting.js, src/css/mdbook-formatting.css,
  src/fonts/mdbook-formatting-fonts/, src/wasm-clang/wasm-clang-embed.js, src/wasm-clang/wasm-clang-embed-worker.js,
  and the additional-css / additional-js lines in book.toml.

book.toml is the file in the root folder of the book, next to src/ and theme/. You have one already; this drop-in does not need a change in it.
book.toml.add has the two lines for line numbers (below) to paste into yours, and book.toml.example is a whole book.toml to copy lines from.

Line numbers (optional): mdBook has a setting for them. In book.toml:

  [output.html.playground]
  editable = true
  line-numbers = true

(mdBook only passes line-numbers on to the page together with editable = true, which also copies mdBook's own Rust editor files.)
The C/C++ blocks then show line numbers, in the editor too. With the hidden lines (//~ ) hidden, the lines on the page are numbered 1, 2, 3 ...
and compiler messages use those numbers; a message about a hidden line says "(hidden line N)". With the hidden lines shown, every line is
numbered as the compiler counts it (the //@ lines are not part of the program and have no number).

The virtual machine button: if the book is shown in an <iframe> of a page that has a toggleShow() function (it shows and hides the virtual
machine), the menu bar has a terminal-icon button right after the table of contents button that calls it. On its own the book does not show it.
A theme that already has a button with the id mdbook-vm-toggle keeps its own.

Then:  mdbook build   and   cd book && python3 -m http.server 8000     (mdbook serve works too)
Write blocks as ```c or ```cpp (```cpp,exceptions for C++ exceptions). ```c,O0 (or O1, O2, O3, Os, Oz; data-opt="0") picks the optimization
level of a block, O2 unless it says otherwise. The language is C23 and C++23 with the GNU extensions; ```c,std=c99
chooses another standard for one block. Hard-reload once (Ctrl+Shift+R) after updating.
