mdbook-drop-in-lite: the drop-in without the compiler. The C and C++ blocks do not run (no clang, lld or sysroot, no wasm-clang/ folder);
everything else is the same as in the full drop-in and is about 2 MB instead of 34 MB:

  - hidden lines (//~ ) with the eye button (mdBook's icons, dimmed lines), the copy button, line numbers (book.toml)
  - the Formatting button (font, font size, line spacing, page width, paragraph style, justification) with its Google Fonts and their credits
  - the table of contents starting closed, a menu bar that stays at the top
  - the virtual machine button (terminal icon) right after the table of contents button, as in the full drop-in

Drop the contents of this folder into your mdBook folder (the one with book.toml), keeping the folder names:

  theme/head.hbs                  two lines that load bookcss-vibe.css and bookjs-vibe.js. If you already have a theme/head.hbs, add them to yours.
  src/bookjs-vibe.js              the script (data-run="off" in head.hbs tells it there is no compiler)
  src/css/bookcss-vibe.css        its styles
  src/fonts/                      the fonts of the Formatting button, with CREDITS.txt and the licenses
  book.toml, book.toml.add, book.toml.example   see below
  examples/hidden-lines.md        a page to try it (copy it to src/ and add it to SUMMARY.md)

mdBook copies everything in src/ that is not Markdown into the book on every build, so it survives regenerating.

book.toml is the file in the root folder of the book, next to src/ and theme/. book.toml here is a whole one (title, theme ayu, line numbers);
book.toml.add has only the two lines for line numbers to paste into one you have:

  [output.html.playground]
  editable = true
  line-numbers = true

The virtual machine button: if the book is shown in an <iframe> of a page that has a toggleShow() function (it shows and hides the virtual
machine), the menu bar has a terminal-icon button right after the table of contents button that calls it. On its own the book does not show it.
A theme that already has a button with the id mdbook-vm-toggle keeps its own.

To get running blocks later: take the wasm-clang/ folder from the full mdbook-drop-in.zip (into src/), and remove data-run="off" from theme/head.hbs.

If you used an earlier version, delete its files first: src/vibe.js, src/css/vibe.css, src/fonts/vibe/ (the folder), src/mdbook-formatting.js,
src/css/mdbook-formatting.css, src/fonts/mdbook-formatting-fonts/, and any additional-css / additional-js lines in book.toml.

Then:  mdbook build   and   cd book && python3 -m http.server 8000     (mdbook serve works too)
