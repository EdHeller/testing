# Linux OpenRISC (or1k), experimental

This directory builds what the page's experimental **Linux OpenRISC** target uses: static C and C++ programs for 32-bit
OpenRISC 1000 Linux with musl. LLVM has no OpenRISC back end, so it is GCC's: the page runs GCC's `cc1`/`cc1plus` and GNU
`as` and `ld` as WebAssembly. It is in the experimental build of the site only (see `experimental/README.md`).

| file | what it does |
|------|--------------|
| `make_or1k_toolchain.sh` | a native `or1k-linux-musl` cross toolchain: binutils 2.42, GCC 14.2, musl 1.2.5, libstdc++ (static only) |
| `make_or1k_sysroot.sh` | packs that toolchain's headers and libraries into `sysroot-or1k-linux.tar` (`sysroots/or1k-linux/`), debug info stripped |
| `make_binutils_wasm.sh` | GNU `as` and `ld` for `or1k-linux-musl` as WASI programs: `or1k-as.wasm`, `or1k-ld.wasm` |
| `../make_gcc_wasm.sh` | GCC's `cc1` and `cc1plus` as WASI programs, for any GCC target (`or1k-linux-musl` here) |

The page then puts these, xz-compressed, in `experimental/`: `cc1-or1k-linux-musl.xz`, `cc1plus-or1k-linux-musl.xz`,
`or1k-as.xz`, `or1k-ld.xz` and `sysroot-or1k-linux.tar.xz`.

## What the target does

- compile: `cc1 -quiet -nostdinc -isystem <c++ dirs> -isystem usr/include -isystem gcc/include ...` (`cc1plus` also gets
  `-D_GNU_SOURCE`, as GCC's driver passes it on Linux);
- assemble: `as`;
- link: `ld -Bstatic crt1.o crti.o crtbeginT.o <objects> [-lstdc++ -lm] --start-group -lgcc -lc --end-group crtend.o crtn.o`,
  the command GCC's own driver gives `collect2`.

The programs run under QEMU's user mode: `qemu-or1k-static ./program` (Debian and Ubuntu: `apt install qemu-user-static`).
