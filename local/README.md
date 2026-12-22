# wasmcc: the playground's compiler on your own machine

Compiles and links C and C++ to WebAssembly (WASI) with the same clang, lld, libc, libc++ and WASI layer as the page, from a terminal.
Needs **Node 24 or newer** (Windows, macOS or Linux) and nothing else: no xz, no compiler, no network. It is a folder inside the site
(`local/` next to `index.html`), so it uses the site's `clang.xz` (clang and lld in one program) and `sysroot*.tar.xz`; the first run unpacks it
into `local/.cache/` (a few seconds), later runs start in about a second.

```bash
node local/wasmcc.js hello.c -o hello.wasm            # compile + link
node local/wasmcc.js hello.cpp --run -- arg1 arg2     # compile and run (arguments after --)
node local/wasmcc.js a.cpp b.c -O2 -std=c++23 --exceptions
node local/wasmcc.js run hello.wasm arg1              # run any WASI program on the same WASI layer as the page
```

Options: `-o file`, `-O0|1|2|3|s|z`, `-std=`, `-Dname[=value]`, `-Idir`, `--exceptions[=exnref|legacy]`, `--run`, `--syntax-only`,
`--mount dir` (with `--run`: that folder is the program's file system), `--hardening=none|fast|extensive|debug`, `-Wl,<linker flag>`,
`--verbose`. Headers next to the sources (and in `-I` folders) are found.

The `.wasm` files are plain WASI preview 1 programs, so they also run in other runtimes, for example `wasmtime hello.wasm`, `wasmer hello.wasm`,
or Node's own `node:wasi`. (Programs built with `--exceptions` use the exnref exception handling: Node 24 with
`--experimental-wasm-exnref`, wasmtime 25 or newer with `-W exceptions`.)
Not included here: the other targets of the page (Windows, macOS, Linux, Cosmopolitan, SDL3, the canvas): use the page for those.

## Stand-alone packages (no Node needed)

`build/package_local.sh <site folder> <output dir>` makes one package per system, each with its own Node binary (downloaded from nodejs.org and
checked against its SHASUMS256.txt): `wasmcc-win-x64.zip`, `wasmcc-win-arm64.zip`, `wasmcc-darwin-arm64.tar.gz`, `wasmcc-darwin-x64.tar.gz`,
`wasmcc-linux-x64.tar.gz`, `wasmcc-linux-arm64.tar.gz`. Unpack one anywhere and run `wasmcc.cmd hello.cpp --run` (Windows) or
`./wasmcc hello.cpp --run`. Only the Linux x86-64 package has been run so far; the others differ only in the Node binary and the launcher.
