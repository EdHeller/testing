# Experimental targets

This folder is in the experimental build of the site only. `.gitattributes` marks it `export-ignore`, so the normal
bundle (`git archive`) leaves it out, and the page has no trace of these targets without it: `index.html` and
`targets_worker.js` load `experimental/targets_experimental.js` only if it is there.
`build/package_experimental.sh <out.zip>` makes the experimental bundle.

The targets show in their own **Experimental** group of the target menu:

| target | compiler | assembler | linker | sysroot | tested |
|--------|----------|-----------|--------|---------|--------|
| Mac OS X 10.4 Intel (i386), C | the page's clang, then `stubify` | clang | classic cctools ld (`ld_classic`) | `sysroot-macos-i386` with `macos-headers` | runs under Darling |
| Mac OS X 10.3 / 10.4 PowerPC, C and C++ | GCC 14.2 `cc1`, `cc1plus` (`powerpc-apple-darwin8`) | cctools `as` (`as_ppc`) | classic cctools ld | `sysroot-ppc-darwin` | output compared with the native toolchain; not run (no PowerPC Mac here) |
| Linux OpenRISC (or1k, musl, static), C and C++ | GCC 14.2 `cc1`, `cc1plus` (`or1k-linux-musl`) | GNU as 2.42 (`or1k-as`) | GNU ld 2.42 (`or1k-ld`) | `sysroot-or1k-linux` | runs under `qemu-or1k-static` |

Each `.xz` is a WebAssembly (WASI) program or a sysroot tar, made by:

| file | script |
|------|--------|
| `ld_classic.xz` | `WASI_SDK=<dir> build/ld-classic/make_ld_classic.sh` |
| `as_ppc.xz` | `WASI_SDK=<dir> build/ppc-darwin/make_as_ppc.sh` |
| `cc1-*.xz`, `cc1plus-*.xz` | `build/make_gcc_wasm.sh <target> ...` |
| `or1k-as.xz`, `or1k-ld.xz` | `build/openrisc/make_binutils_wasm.sh` |
| `sysroot-macos-i386.tar.xz` | `build/ld-classic/make_macos_i386_sysroot.sh` |
| `sysroot-ppc-darwin.tar.xz` | `build/ppc-darwin/make_ppc_sysroot.sh` |
| `sysroot-or1k-linux.tar.xz` | `build/openrisc/make_or1k_sysroot.sh` |

All compressed with `xz -9e --check=crc32`. The Mac sysroots hold no Apple SDK: the headers are Apple's open source
(APSL) as in the other Mac targets, and the libSystem files are stubs made from export lists.
