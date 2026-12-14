# DOS in a Cosmopolitan fat binary: what works, what cannot, and a proposal

State: `cosmo-fat-dos` (see README) makes `program.com` (x86-64 + ARM64, and a 32-bit DOS program inside) and a 32-bit DOS `program.exe` (DJGPP, CWSDSTUB.EXE in front)
from the same C sources. **DOS runs `program.com` by itself**: `PROGRAM.COM args` (or the same file named `.EXE`), no loader. `APEDOS.EXE` (`APEDOS program.com args`)
is still offered; it is the fallback for files that do not have the DOS header (see "When the header is not made").
The file keeps the **original APE magic** `MZqFpD='`. Tested in DOSBox-X and FreeDOS 1.3 (reports DOS 7.10; `tests/playground/pg_cosmo_dos_self_test.js`, `tests/dos/ape_stub_test.js`); MS-DOS itself was not available.

## The original magic is enough: why DOS can load `MZqFpD='` after all

An APE file starts with `MZqFpD='\n\n`. DOS reads those bytes as an MZ header (offsets in bytes):

| field | bytes | value from the magic | what a reader of the format would expect |
| --- | --- | --- | --- |
| e_cblp | 2-3 | `qF` = 0x4671 | bytes in the last page (not used for the memory by DOS) |
| e_cp | 4-5 | `pD` = 0x4470 | 17520 pages: an image of about 9 MB |
| e_crlc | 6-7 | `='` = 0x273d | 10045 relocations, read from e_lfarlc |
| e_cparhdr | 8-9 | `\n\n` = 0x0a0a | header of 41120 bytes |

Read as the format documentation says, that is a 9 MB image and DOS could not load it (the first attempts here failed that way, and the first answer in this document was
"impossible"). **But the loaders do not do what the documentation says.** The EXEC code of MS-DOS (the 4.0 source that Microsoft published: `v4.0/src/DOS/EXEC.ASM`) is

    MOV AX,exec_pages     ; number of 512 byte pages
    MOV CL,5              ; convert to paragraphs
    SHL AX,CL             ; 16 bit shift: the pages wrap at 2048 (1 MB)
    SUB AX,exec_par_dir   ; minus the header paragraphs = size of the image

FreeDOS (`kernel/task.c`: `image_size = (ExeHeader.exPages << 5) - ExeHeader.exHeaderSize`, in 16 bits, "just let << 5 do the clipping") and DOSBox (`pages & 0x7ff`) do the same, and
none of them looks at e_cblp for the allocation. So `0x4470 << 5` is 0x8e00 paragraphs (581632 bytes): **the size is 36352 paragraphs minus the header size**, and that is what DOS
allocates (+ e_minalloc). Everything else is a free field, and so is byte 9, the second newline.

### The header (`apestub.js`, `apeDosHeaderKeepMagic`): the original magic stays

    0-8   MZqFpD='\n     unchanged: every stock APE loader, `ape`, binfmt_misc rule and the x86 boot code see what they always saw
    9     0x0f          (was a second newline) e_cparhdr = 0x0f0a = 3850 paragraphs: the module starts at file offset 0xf0a0
    10..  e_minalloc 0, e_maxalloc 0x0100, e_ss:e_sp 0x0800:0x1000 (module + 0x8000 + 0x1000, away from the code), e_csum 0, e_ip 2, e_cs 0, e_lfarlc 0x1000
    0x3c  e_lfanew (the PE header), unchanged; the shell text, ELF/PE/Mach-O parts and code are untouched
    0x1000  10045 relocations = 40180 bytes of zeros (they exist already: the zero padding between the headers and the first segment; each adds the load segment to word 0 of the module, which e_ip = 2 skips)
    0xf0a0  the real-mode stub (build/dos/apestub.bin, 1094 bytes, no byte 0x27 needed any more: it is not inside the shell's string)

Image = 36352 - 3850 = 32502 paragraphs = 520032 bytes; DOS needs 520288 bytes free (with the PSP). The stub shrinks its block and runs the carried program. If the largest free block is
smaller, DOS says "Not enough memory" (FreeDOS: errorlevel 8). 3850 is the largest header that still puts the module into the zero padding (the next value with the low byte 0x0a,
0x100a, would be at 65696, behind the first segment). The stub: finds its own path in the environment block, picks a directory (TMP, TEMP, else the directory of the file), creates `APxxxx.EXE`, finds the
program (the 48 byte trailer at the end of the file: `CDOSNAT1`, offset, size, 16 unused bytes, `CDOSNAT1`; or the one before a macOS trailer `CSDLNAT1`; or `payoff`/`paysize` at offsets 4 and 8 of the stub when a linker
filled them in), copies it (CWSDSTUB.EXE + the DJGPP COFF image), `EXEC`s it with the command tail and returns the exit code; the temporary file is deleted. `build/dos/apestub.asm` (nasm),
`build/make_apestub.sh` assembles it and copies it into `apestub.js`.

Tested on "DOS 7": **FreeDOS 1.3 (kernel 2043) reports `DOS version 7.10`** (`ver /r`; the test checks it) and runs it; DOSBox-X runs it. Real MS-DOS 7.x (Windows 95/98) and PC DOS 7 cannot be downloaded or
redistributed here, so they are **not tested**; the claim for them is only that their EXEC code is the descendant of the 4.0 source above.

### The earlier layout with a changed magic (still in `apestub.js`: `apeDosLoader`, `apeDosHeader`; not used by the build any more)

`MZ=a`, newline, NUL, `#`: DOS saw e_cblp 0x613d, e_cp 10, e_crlc 35, the stub at 0x1000. It needed the magic patched in the three APE loaders (`ape-x86_64.elf`, `ape-aarch64.elf`, `ape-m1.c`),
`apelink -G`, a renamed `.ape-d.10` loader file, and it gave up BIOS boot and binfmt_misc matching. What fixed those bytes (each was a failed attempt first):
* zsh runs a file that the kernel refuses as a script only if its first line has three letters, one of them lower case; dash (`dash -c ./file`: `system()`, `make`) refuses a control character in the first line.
  (`MZqFpD='` has no control character and has upper and lower case letters: the original magic needs neither trick.)
* a stack (e_ss:e_sp) that points into the code is overwritten by the stub; the header uses module + 0x8000 + 0x1000.
* QEMU's `fat:` directories corrupt files when a program creates and deletes files (the stub does): tests use a real FAT image (`tests/dos/freedos.js`).

## What the playground does (`buildCosmoFat` in `targets_worker.js`, only for `cosmo-fat-dos`)

1. builds both Cosmopolitan halves and the DJGPP program, as before;
2. apelink as for any fat build (stock loaders, no `-G`); the DOS program and the 48 byte trailer are appended; the macOS copy (SDL3 programs) after it;
3. `apeDosHeaderKeepMagic` changes byte 9 and the data fields above and writes the stub.

Other targets (including plain "Cosmopolitan fat") are byte for byte what they were (checked by the test).

### When the header is not made

If the layout is not what apelink makes (bytes that must be zero are not, trailer missing) the build quietly makes the plain APE file and says so in the log: DOS then needs `APEDOS.EXE`.
`APEDOS.EXE` also works with files that have the DOS header (it reads the same trailer).

### Costs and risks (the upstream text: `docs/UPSTREAM_PROPOSAL_APE_DOS.md`, written for the changed magic: the patch needs only `apelink.c` now)

* About 508 KB of free conventional memory are needed to start the file (DOS 7 with himem/emm386 normally has 580-630 KB; a boot with many drivers and TSRs may not). The stub gives the memory back at once.
* Byte 9 is no longer a newline. Nothing in the shell text, the loaders or the boot code looks at it (the second line of the script is inside the string that starts at byte 7).
* e_cblp = 0x4671 is above 511 and e_cp is above 2047, which the format documentation calls invalid; DOSBox-X and FreeDOS take it, MS-DOS 4.0's code reads the same way, real MS-DOS 7 is unverified.
* The BIOS boot path is unchanged by design (the first 9 bytes are the same); a boot test in QEMU shows the same screen for the plain file and the DOS file, which proves only "not worse".
* The trailer must stay last (zip assets added with `zip -A` break it) unless a linker fills in `payoff`/`paysize` in the stub.
* Not tested: macOS and BSD shells, Windows (PE checked with `tests/playground/pecheck.js` only), real hardware, MS-DOS/PC DOS/DR-DOS.

## Tests

* `tests/playground/pg_cosmo_dos_self_test.js <site>`: builds in the playground; header, PE check, trailer; Linux x86-64: exec, `sh`, `bash`, `dash`, `busybox sh`, `zsh file`, `-c ./file` with bash, zsh,
  dash, sh; the stock loader name; ARM64 loader under `qemu-aarch64-static`; DOSBox-X (`.COM` and `.EXE`, arguments, no temporary file); FreeDOS 1.3 (exit code, `TMP`, temporary file removed);
  APEDOS.EXE; the SDL3 sample (macOS trailer still last, DOS finds its trailer in front of it, draws); plain "Cosmopolitan fat" byte for byte as before the change.
* `tests/dos/ape_stub_test.js`: the stub alone (`ape_stub_build.py` makes a file with the same header), also with the program's place filled in and a zip-like tail.
* `tests/playground/pg_cosmo_dos_test.js`, `pg_dos_test.js`, `pg_cosmo_fat_test.js`: unchanged and passing.

## What else exists (done)

1. **A launcher plus a payload.** `APEDOS.EXE` (DJGPP, `build/dos/apedos.c`) finds the trailer, writes the payload to a temporary `.EXE`, runs it, passes the exit code on and deletes it.
2. **A companion file.** The build offers `program.exe` next to `program.com`; on DOS you can run that one too (CWSDPMI inside, or HX's HDPMI32 as the host).

## HX

HX (HXRT 2.20) was tried. `DPMILD32` loads 32-bit PE files and ran a freestanding clang `i686-w64-mingw32` KERNEL32 program in DOSBox-X (it needs
`-march=i586 -mno-sse`, because SSE instructions fault). It has no `msvcrt`, so there is no C library for such programs, and it cannot load the 64-bit PE that is
inside an APE. So HX is used for what fits: its DPMI host `HDPMI32.EXE` runs the DJGPP program (tested), and it is offered with the build. A PE-on-HX target would
need a libc without msvcrt; not pursued.

## Build sources of the DOS targets: what is in the repository and how it is rebuilt

What can be rebuilt here (checked in the container; the kit directories are `kit/dl` downloads: DJGPP gcc 12.2 tarball from build-djgpp, `cwsdpmi.zip`, `HXRT220.zip`, FreeDOS and REDIR; `kit/dj`, `kit/cw`, `kit/hx` are their unpacked trees):

| file in the site | made by | state |
| --- | --- | --- |
| `sysroot-dos-i386.tar.xz` (DJGPP headers and libraries, `djgpp.djl`, CWSDPMI/CWSDSTUB, HDPMI32, APEDOS.EXE) | `build/make_dos_sysroots.sh kit/dj/djgpp kit/dl/cwsdpmi.zip out kit/dl/HXRT220.zip APEDOS.EXE` | **reproduced**: the unpacked tree is identical to the committed one |
| `APEDOS.EXE` | `build/make_apedos.sh kit/dj/djgpp kit/cw/BIN/CWSDSTUB.EXE out` | **reproduced**, byte for byte |
| `cofffix.js` | in the repository | present |
| `djld.xz` (DJGPP's `ld` as WebAssembly) | `[WASM_OPT=...] build/make_djgpp_ld.sh <wasi-sdk 34> <binutils-2.30 source> out.wasm` | **reproduced**: the linked files are byte for byte those of the native DJGPP `ld` (see below) |
| `sysroot-sdl3-dos-i386.tar.xz`, `sysroot-sdl3-dos-headers.tar.xz` | `build/make_sdl3_dos.sh <SDL source> kit/dj/djgpp <wasi-sdk bin> out` | **rebuilt from upstream's DOS port** (a different SDL than the lost build, see below) |

**djld.** `build/make_djgpp_ld.sh <wasi-sdk 34> <binutils source> out.wasm` configures binutils 2.30 for `i586-pc-msdosdjgpp` as an i686 host (the old `config.sub` does not know `wasm32-wasi`), compiles it with wasi-sdk 34
(`-Wno-implicit-function-declaration`; libiberty needs `-std=gnu89`; an empty `libopcodes.a`, because libopcodes needs setjmp and ld does not use it; a `umask()` stub) and then runs Binaryen's
`wasm-opt --fpcast-emu` on `ld-new`. **That last step was the missing piece.** The earlier attempts built the vanilla source from ftp.gnu.org and trapped at the first COFF object (`null function or function
signature mismatch` in `coff_real_object_p`). The cause is not a DJGPP-specific patch: BFD casts function pointers to other signatures all over (`BFD_JUMP_TABLE_*` casts `bfd_true`/`bfd_void`... to every slot of a target vector;
`coff_set_alignment_hook` is a `void (*)(bfd *)` stored and called as `void (*)(bfd *, asection *, void *)`; clang's `-Wcast-function-type-strict` lists them), which is harmless on x86 and a trap in WebAssembly, whose
`call_indirect` compares signatures. `--fpcast-emu` (what Emscripten's `EMULATE_FUNCTION_POINTER_CAST` uses) gives all indirect calls one signature, so no source patch is needed, and DJGPP's `bnu230s.zip` (still not
reachable from here: delorie.com, ftp.fau.de and kernel.org mirrors answer 403) is not needed either. Binaryen: `npm install binaryen@123` gives `node_modules/.bin/wasm-opt` (version_123).
Checked here: (1) `node tests/dos/ld_test.js <new.wasm> <committed djld>` passes, including "same bytes as the reference linker" and the run in DOSBox-X; (2) a larger program (qsort, setjmp, math, malloc, stdio, files)
and a program with the whole SDL3 library (1.79 MB), linked with the same inputs by the native `kit/dj/djgpp/bin/i586-pc-msdosdjgpp-ld` (2.30, same version), by the new wasm and by the committed `djld.xz`: **all three
`.exe` files are identical**; the `-Map` output differs from the native one only in the width of addresses (64-bit host). (3) With the new `djld.xz` in a copy of the site, `pg_dos_test.js`, `pg_cosmo_dos_test.js`,
`pg_cosmo_dos_self_test.js` and `tests/dos/ape_stub_test.js` passed (results in the commit message). The new wasm is 1.17 MB (the old one 0.99 MB; the script's flags were not compared with the lost original, whose
sources are unknown), and the committed `djld.xz` was replaced by it because the script reproduces it and the outputs are equal.

**SDL3 for DOS.** The lost build was SDL 3.4.20 (which has no DOS port) plus a driver written for the playground (`DOS_VideoInit`, `DOS_PollKeyboard`, a VESA 2.0 linear frame buffer); its sources were never found.
Upstream SDL has since got its own DOS port: `libsdl-org/SDL`, main branch (tested: commits e6c2806289a9 and 43aa26b5490b, 3.5.0-dev; the shipped build is 43aa26b5490b), `src/video/dos` (VGA mode 13h, VESA VBE 1.2 and 2.0, linear and banked frame buffers, page flipping, software
cursor), `src/timer/dos`, `src/core/dos` (a cooperative thread scheduler), `src/audio/dos` (Sound Blaster), `src/joystick/dos`, `src/main/dos`, `build-scripts/i586-pc-msdosdjgpp.cmake`, `docs/README-dos.md`.
`build/make_sdl3_dos.sh` builds that with the DJGPP gcc 12.2 of `kit/dj/djgpp` (cmake + ninja, static, no tests/examples) and packs `libSDL3.a` and the headers in the layout of the old tarballs
(`sysroots/dos-i386/lib/libSDL3.a`, `sysroots/dos-i386/include/SDL3/*.h`). Two things differ from the lost build: the headers and the library are SDL 3.5.0-dev (a git revision, not a release), and the library needs `-lm`
(`sdlLibs: ['-lm']` in `targets_data.js`, and in `buildDosPart`). DJGPP's own `ar` needs the host's `libfl.so.2`, so `llvm-ar`/`llvm-ranlib` (wasi-sdk) make the archive.
Checked here: `pg_dos_test.js` (the SDL3 sample builds and draws in DOSBox-X: 11 colours in the screenshot) and `pg_cosmo_dos_test.js`; not checked: Sound Blaster audio, banked VESA modes, VGA 13h, threads, real hardware.

**Portable SDL3 code on DOS (SDL 3.5, December 2026).** Programs written for the other systems build for DOS unchanged; the samples "SDL3 graphics (C)" (the browser one)
and "SDL3 tour, fat Cosmopolitan (C)" (shapes, gradients, text, mouse, events) were built for `dos-i386` and run:

| program | DOSBox-X (S3 SVGA) | FreeDOS 1.3 in QEMU (std VGA, VBE 2.0, `tests/dos/freedos_shot.js`) |
|---|---|---|
| SDL3 graphics, built for DOS | draws | draws |
| SDL3 tour, built for DOS (`PROGRAM.EXE`) | draws, 20 fps, mouse line follows the pointer | draws, 94 fps |
| SDL3 tour, built for "Cosmopolitan fat + DOS" (`TOUR.COM`, one file) | DOS runs the DOS half by itself, draws, 40 fps | the same, 91 fps |

The same `TOUR.COM` runs on Linux x86-64 with `libSDL3.so.0` next to it. ![The tour as one .com file in FreeDOS](img/dos-freedos-sdl3-tour-fat-com.png)

One fix was needed: `SDL_stdinc.h` makes `alloca` a macro for `__builtin_alloca`, and DJGPP's `stdlib.h` then declared `void *__builtin_alloca(size_t)`, a conflicting type,
in any program that includes `SDL.h` before `stdlib.h`. `build/make_dos_sysroots.sh` now does what glibc's `alloca.h` does (`#undef alloca`, the declaration, `#define alloca(_size) __builtin_alloca(_size)`);
`pg_dos_test.js` builds the tour and checks that it draws. Not checked: sound, real hardware, MS-DOS.
The playground sample does not call `SDL_main.h`'s `SDL_RunApp`; the upstream README says SDL needs the "fat DS" near-pointer trick (`__djgpp_nearptr_enable`), which the sample evidently gets without it under DOSBox-X;
a program that sets `SDL_MAIN_HANDLED` has to call it itself.

## Proposal (for upstream, not sent anywhere)

`docs/UPSTREAM_PROPOSAL_APE_DOS.md`: the header, the stub contract, a patch sketch for `tool/build/apelink.c` and the loaders (`docs/apelink-dos.patch`, checked against jart/cosmopolitan at adc7a32 with `git apply --check`, not compiled),
test results and the compatibility risks.
