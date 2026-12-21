/*
 * Copyright 2020 WebAssembly Community Group participants
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

// The targets the playground builds for. Used by both the page and its worker (targets_worker.js).
//
// kind 'hosted': a C++ program built against a sysroot with a C library and
//   libc++ (musl on Linux, mingw-w64 on Windows, Apple's open source headers
//   plus a static libc++ on macOS) and linked into an executable
//   with the matching lld flavor. `sysroots` lists the sysroot tarballs to load
//   (sysroot-<name>.tar.xz), unpacked under /sysroots/<name>.
// kind 'wasi': compiled and linked against the bundled wasi-libc/libc++.
// kind 'obj': compiled to an object file only (no linker or libc for it).

const CLANG_RESOURCE_DIR = 'lib/clang/23';

// Exercises libc++ (strings, containers, algorithms, iostream) and exceptions.
const HOSTED_CPP = label => `#include <algorithm>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

int main() {
  std::cout << "Hello from ${label}!" << std::endl;

  std::vector<std::string> names = {"wasm", "clang", "lld"};
  std::sort(names.begin(), names.end());
  std::map<std::string, size_t> lengths;
  for (const auto& name : names) lengths[name] = name.size();
  for (const auto& [name, length] : lengths) {
    std::cout << "  " << name << " has " << length << " letters" << std::endl;
  }

  try {
    throw std::runtime_error("exceptions work too");
  } catch (const std::exception& e) {
    std::cout << "caught: " << e.what() << std::endl;
  }
  return 0;
}
`;

// DOS programs: C, with DJGPP's C library.
const DOS_C = `#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dos.h>
#include <dpmi.h>
#include <pc.h>

int main(int argc, char **argv) {
  printf("Hello from 32-bit DOS!\\n");
  printf("%d argument(s), DOS version %d.%02d\\n", argc, _osmajor, _osminor);

  /* a DPMI host (CWSDPMI.EXE, or the one in Windows/DOSBox/FreeDOS) put this program in 32-bit protected mode */
  __dpmi_free_mem_info mem;
  __dpmi_get_free_memory_information(&mem);
  printf("largest free block: %lu KB\\n", mem.largest_available_free_block_in_bytes / 1024);

  return 0;
}
`;

const OBJ_SRC = `int add(int a, int b) { return a + b; }
`;

const WASI_SRC = `#include <stdio.h>
int main(void) { printf("Hello from WebAssembly (WASI)!\\n"); return 0; }
`;

// musl's loader (and its libc) for each architecture, as the dynamic variant asks for it.
const MUSL_LOADER = {x86_64: 'ld-musl-x86_64.so.1', i386: 'ld-musl-i386.so.1', aarch64: 'ld-musl-aarch64.so.1',
                     arm: 'ld-musl-armhf.so.1', riscv64: 'ld-musl-riscv64.so.1'};
const linux = (id, label, triple, runsOn, cc1Extra = []) => ({
  id: `linux-${id}`, label, triple, kind: 'hosted', fmt: 'elf', os: 'linux',
  sysroots: [`linux-${id}`], sdl: `sdl3-linux-${id}`, runsOn, cc1Extra, src: HOSTED_CPP(label),
  // "Link SDL3 dynamically": a musl program that loads libSDL3.so.0 and musl itself when it starts, so it runs on
  // musl based systems (Alpine) and on others with musl installed (Debian/Ubuntu: sudo apt install musl).
  sdlDyn: {sdl: [`sdl3-linux-${id}`, `sdl3-linux-dyn-${id}`],
           libs: [`/sysroots/linux-${id}/usr/lib/dyn/libSDL3.so`],
           interp: `/lib/${MUSL_LOADER[id]}`, libc: `/sysroots/linux-${id}/usr/lib/dyn/libc.so`,
           files: [{from: `/sysroots/linux-${id}/usr/lib/dyn/libSDL3.so`, name: 'libSDL3.so.0',
                    kind: 'SDL3 shared library for musl systems (keep it next to the program)'}]},
});

// Alpine's RISC-V libraries use the double-float ABI (rv64gc, lp64d).
const RISCV64_FLAGS = ['-target-cpu', 'generic-rv64', '-target-abi', 'lp64d',
    '-target-feature', '+m', '-target-feature', '+a', '-target-feature', '+f',
    '-target-feature', '+d', '-target-feature', '+c'];
// Linux programs that use the system's glibc and libstdc++ (Ubuntu 22.04's headers and libraries, built for glibc 2.35 and
// newer) instead of musl, and load SDL3 from libSDL3.so.0, so the distribution's own SDL3 can be used.
const GLIBC_TRIPLET = {x86_64: 'x86_64-linux-gnu', i386: 'i386-linux-gnu', aarch64: 'aarch64-linux-gnu',
                       arm: 'arm-linux-gnueabihf', riscv64: 'riscv64-linux-gnu'};
const GLIBC_INTERP = {x86_64: '/lib64/ld-linux-x86-64.so.2', i386: '/lib/ld-linux.so.2', aarch64: '/lib/ld-linux-aarch64.so.1',
                      arm: '/lib/ld-linux-armhf.so.3', riscv64: '/lib/ld-linux-riscv64-lp64d.so.1'};
const glibc = (id, label, triple, runsOn, cc1Extra = []) => ({
  id: `glibc-${id}`, label, triple, kind: 'hosted', fmt: 'elf', os: 'glibc', arch: id,
  sysroots: ['glibc-common', `glibc-${id}`], sdl: ['sdl3-glibc-headers', `sdl3-glibc-${id}`], sdlDynamic: true,
  sdlSo: `/sysroots/glibc-${id}/usr/lib/dyn/libSDL3.so`,
  sdlFiles: [{from: `/sysroots/glibc-${id}/usr/lib/dyn/libSDL3.so`, name: 'libSDL3.so.0',
              kind: 'SDL3 shared library (keep it next to the program, or use your system\'s own libSDL3.so.0)'}],
  runsOn, cc1Extra, src: HOSTED_CPP(label),
});

const windows = (id, label, triple, emulation, runsOn) => ({
  id: `windows-${id}`, label, triple, kind: 'hosted', fmt: 'coff', os: 'windows',
  emulation, sysroots: ['mingw-headers', `windows-${id}`], runsOn,
  sdl: ['sdl3-windows-headers', `sdl3-windows-${id}`],
  // SDL's Windows video, input and timer code, from the import libraries in the sysroot.
  sdlLibs: ['-lgdi32', '-lwinmm', '-lole32', '-loleaut32', '-limm32', '-lversion',
            '-lsetupapi', '-luuid', '-lcomdlg32', '-lbcrypt'],
  // The option "Link SDL3 dynamically": link against SDL3.dll's import library, and hand out the DLL.
  sdlDyn: {sdl: ['sdl3-windows-headers', `sdl3-windows-dyn-${id}`, 'sdl3-libs'],
           libs: [`/sysroots/windows-${id}/lib/libSDL3.dll.a`],
           files: [{from: `/sysroots/sdl3-libs/windows-${id}/SDL3.dll`, name: 'SDL3.dll',
                    kind: 'SDL3 shared library (keep it next to the program)'}]},
  src: HOSTED_CPP(label),
});

const macos = (arch, label, triple, runsOn, cc1Extra) => ({
  id: `macos-${arch}`, label, triple, kind: 'hosted', fmt: 'macho', os: 'macos',
  arch, sysroots: ['macos-headers', `macos-${arch}`, `macos-rt-${arch}`], runsOn, cc1Extra,
  minos: arch === 'x86_64' ? '10.13.0' : '11.0.0',
  // SDL3 with its Cocoa window driver. The frameworks are loaded when the program starts
  // (the .tbd files in the add-on are empty stubs that only name them).
  sdl: ['sdl3-macos-headers', `sdl3-macos-${arch}`],
  sdlLibs: [`-F/sysroots/macos-${arch}/System/Library/Frameworks`, '-ObjC', '-lobjc',
            ...['Cocoa', 'AppKit', 'Foundation', 'CoreFoundation', 'CoreGraphics', 'QuartzCore', 'IOKit',
                'Carbon', 'CoreAudio', 'AudioToolbox', 'CoreServices', 'CoreVideo', 'Metal', 'OpenGL'].flatMap(f => ['-framework', f]),
            '-weak_framework', 'UniformTypeIdentifiers'],
  // The same without Cocoa, for machines with no window server (see loadSdl in targets_worker.js).
  sdlHeadless: {sdl: ['sdl3-macos-headless-headers', `sdl3-macos-headless-${arch}`]},
  // "Link SDL3 dynamically": the program loads libSDL3.0.dylib from its own folder (@executable_path);
  // the copy handed out is headless, and can be replaced by a real SDL3 build (for example Homebrew's).
  sdlDyn: {sdl: ['sdl3-macos-headless-headers', `sdl3-macos-dyn-${arch}`, 'sdl3-libs'],
           libs: ['-lSDL3', '-rpath', '@executable_path'],
           files: [{from: '/sysroots/sdl3-libs/macos-universal/libSDL3.0.dylib', name: 'libSDL3.0.dylib',
                    kind: 'SDL3 shared library, Intel and Apple silicon (keep it next to the program)'}]},
  src: HOSTED_CPP(label),
});

// MS-DOS, 32-bit, like DJGPP: protected mode programs (go32 stub + COFF image) that use DJGPP's C library and need a DPMI host
// (CWSDPMI.EXE next to the program, or Windows, DOSBox, FreeDOS and others, which have one). clang writes COFF objects for
// i386-pc-windows-gnu, which are adjusted (cofffix.js) and linked by DJGPP's own linker, built as WebAssembly (djld).
const dos = () => ({
  id: 'dos-i386', label: 'Cosmopolitan DOS 32-bit (DJGPP)', triple: 'i586-pc-msdosdjgpp', cc1Triple: 'i386-pc-windows-gnu', kind: 'hosted', fmt: 'coff', os: 'dos',
  lang: 'c', sysroots: ['dos-i386'], sdl: ['sdl3-dos-headers', 'sdl3-dos-i386'], sdlLibs: ['-lm'],  // libSDL3.a needs libm (float math)
  // Listed with the Cosmopolitan targets: Cosmopolitan has no DOS support of its own (jart/cosmopolitan issue 563 asks for DOS through the HX DOS
  // extender), so this is DJGPP's C library, not Cosmopolitan libc, and the .exe is a separate file, not part of a .com.
  runsOn: 'MS-DOS and FreeDOS (386 or newer; CWSDPMI, the DPMI host, is inside the .exe), DOSBox, 32-bit Windows, and Windows 64-bit under DOSBox',
  src: DOS_C,
});

// Cosmopolitan libc: one program that runs on Linux, macOS, Windows and the BSDs.
// x86-64 comes out as an "actually portable executable" (.com); ARM64 as an ELF
// file (the real cosmocc joins the two with a tool that only runs natively).
const COSMO_SDL_LIBS = {
  x86_64: [{from: '/sysroots/sdl3-libs/windows-x86_64/SDL3.dll', name: 'SDL3.dll', kind: 'SDL3 for Windows (keep it next to the program)'},
           {from: '/sysroots/sdl3-libs/macos-universal/libSDL3.0.dylib', name: 'libSDL3.0.dylib', kind: 'SDL3 for macOS (keep it next to the program)'},
           {from: '/sysroots/sdl3-libs/linux-x86_64/libSDL3.so.0', name: 'libSDL3.so.0', kind: 'SDL3 for Linux x86-64, glibc (keep it next to the program, or install SDL3)'},
           {from: '/sysroots/sdl3-libs/linux-aarch64/libSDL3-aarch64.so.0', name: 'libSDL3-aarch64.so.0', kind: 'SDL3 for Linux ARM64, glibc (keep it next to the program, or install SDL3)'}],
  aarch64: [{from: '/sysroots/sdl3-libs/macos-universal/libSDL3.0.dylib', name: 'libSDL3.0.dylib', kind: 'SDL3 for macOS (keep it next to the program)'},
             {from: '/sysroots/sdl3-libs/linux-aarch64/libSDL3-aarch64.so.0', name: 'libSDL3-aarch64.so.0', kind: 'SDL3 for Linux ARM64, glibc (keep it next to the program, or install SDL3)'}],
};
COSMO_SDL_LIBS.fat = COSMO_SDL_LIBS.x86_64;
const cosmo = (arch, label, triple, runsOn) => ({
  id: `cosmo-${arch}`, label, triple, kind: 'hosted', os: 'cosmo', arch,
  fmt: arch === 'x86_64' ? 'coff' : 'elf',
  sysroots: ['cosmo-headers', `cosmo-${arch}`, ...(arch === 'x86_64' ? ['cosmo-ape'] : [])],
  // SDL3 is not built into the program: a small layer loads the system's own SDL3 library
  // (SDL3.dll, libSDL3.so.0, libSDL3.dylib) with cosmo_dlopen() when the program first uses SDL.
  sdl: ['sdl3-cosmo-headers', `sdl3-cosmo-${arch}`, 'sdl3-libs'], sdlDynamic: true,
  sdlFiles: COSMO_SDL_LIBS[arch],
  runsOn, src: HOSTED_CPP(label),
});

const ALL_TARGETS = [
  // Programs with a C library and libc++.
  linux('x86_64', 'Linux x86-64', 'x86_64-unknown-linux-musl', 'Linux, 64-bit Intel/AMD'),
  linux('i386', 'Linux i386', 'i386-unknown-linux-musl', 'Linux, 32-bit Intel/AMD'),
  linux('aarch64', 'Linux ARM64', 'aarch64-unknown-linux-musl', 'Linux, 64-bit ARM (Raspberry Pi 4/5, AWS Graviton)'),
  linux('arm', 'Linux ARM 32-bit', 'armv7-unknown-linux-musleabihf', 'Linux, 32-bit ARM (Raspberry Pi 2/3)'),
  linux('riscv64', 'Linux RISC-V 64', 'riscv64-unknown-linux-musl', 'Linux, 64-bit RISC-V', RISCV64_FLAGS),
  glibc('x86_64', 'Linux x86-64 (glibc)', 'x86_64-unknown-linux-gnu', 'Linux with glibc 2.35 or newer (Ubuntu 22.04+, Debian 12+, Fedora 36+), 64-bit Intel/AMD'),
  glibc('i386', 'Linux i386 (glibc)', 'i386-unknown-linux-gnu', 'Linux with glibc 2.35 or newer, 32-bit Intel/AMD'),
  glibc('aarch64', 'Linux ARM64 (glibc)', 'aarch64-unknown-linux-gnu', 'Linux with glibc 2.35 or newer, 64-bit ARM (Raspberry Pi 4/5, AWS Graviton)'),
  glibc('arm', 'Linux ARM 32-bit (glibc)', 'armv7-unknown-linux-gnueabihf', 'Linux with glibc 2.35 or newer, 32-bit ARM (Raspberry Pi 2/3)'),
  glibc('riscv64', 'Linux RISC-V 64 (glibc)', 'riscv64-unknown-linux-gnu', 'Linux with glibc 2.35 or newer, 64-bit RISC-V', RISCV64_FLAGS),
  windows('x86_64', 'Windows x86-64', 'x86_64-w64-windows-gnu', 'i386pep', 'Windows, 64-bit Intel/AMD'),
  windows('aarch64', 'Windows ARM64', 'aarch64-w64-windows-gnu', 'arm64pe', 'Windows on ARM'),

  cosmo('x86_64', 'Cosmopolitan x86-64', 'x86_64-unknown-linux-gnu',
        'Linux, macOS, Windows and BSD on Intel/AMD, from one file (Cosmopolitan libc)'),
  cosmo('aarch64', 'Cosmopolitan ARM64', 'aarch64-unknown-linux-gnu',
        'Linux ARM64 (Cosmopolitan libc)'),

  // One file for both architectures: the two Cosmopolitan builds joined by apelink, the
  // Cosmopolitan linker (a "fat" actually portable executable).
  {id: 'cosmo-fat', label: 'Cosmopolitan fat (x86-64 + ARM64)', triple: 'x86_64 + aarch64 (Cosmopolitan)',
   kind: 'hosted', os: 'cosmo', arch: 'fat', parts: ['cosmo-x86_64', 'cosmo-aarch64'], fmt: 'coff',
   sysroots: ['cosmo-headers', 'cosmo-x86_64', 'cosmo-aarch64', 'cosmo-ape'],
   sdl: ['sdl3-cosmo-headers', 'sdl3-cosmo-x86_64', 'sdl3-cosmo-aarch64', 'sdl3-libs'], sdlDynamic: true,
   sdlFiles: COSMO_SDL_LIBS.fat,
   runsOn: 'Linux, macOS, Windows and BSD on Intel/AMD, and Linux and macOS on ARM64, from one file (Cosmopolitan libc, joined with apelink)',
   src: HOSTED_CPP('Cosmopolitan fat')},

  // The same, with a 32-bit DOS program from the same C sources next to it (DJGPP's library). The DOS program is carried at the end of program.com and, with the option "DOS starts program.com by itself" (off by default: the BSDs' shells refuse that header), DOS runs
  // program.com by itself (a DOS header and a stub, see docs/DOS_IN_APE.md); APEDOS.EXE (APEDOS program.com) is the fallback. The DOS file runs on HX's DPMI host (HDPMI32) too, which is offered.
  {id: 'cosmo-fat-dos', label: 'Cosmopolitan fat + DOS (x86-64, ARM64, DOS 32-bit)', triple: 'x86_64 + aarch64 (Cosmopolitan) + i586-pc-msdosdjgpp',
   kind: 'hosted', os: 'cosmo', arch: 'fat', parts: ['cosmo-x86_64', 'cosmo-aarch64'], dosPart: 'dos-i386', fmt: 'coff',
   sysroots: ['cosmo-headers', 'cosmo-x86_64', 'cosmo-aarch64', 'cosmo-ape', 'dos-i386'],
   sdl: ['sdl3-cosmo-headers', 'sdl3-cosmo-x86_64', 'sdl3-cosmo-aarch64', 'sdl3-libs'], sdlDynamic: true,
   sdlFiles: COSMO_SDL_LIBS.fat,
   extraFiles: [{from: '/sysroots/dos-i386/rt/APEDOS.EXE', name: 'APEDOS.EXE',
                 kind: 'Runs the DOS program inside program.com on DOS: APEDOS program.com [arguments] (not needed with the option "DOS starts program.com by itself")'},
                {from: '/sysroots/dos-i386/rt/HDPMI32.EXE', name: 'HDPMI32.EXE',
                 kind: 'HX\'s DPMI host (optional: run "HDPMI32 -r" before the DOS program; HX is free to distribute)'}],
   runsOn: 'Linux, macOS, Windows and BSD on Intel/AMD, Linux and macOS on ARM64 (program.com), and 32-bit DOS (program.exe, C only)',
   src: HOSTED_CPP('Cosmopolitan fat + DOS')},

  dos(),

  macos('x86_64', 'macOS Intel', 'x86_64-apple-macosx10.13.0', 'macOS 10.13 High Sierra or later, Intel (10.13 is the minimum version; tested on 10.14 Mojave)',
        ['-target-cpu', 'penryn', '-mframe-pointer=all']),
  // OS X 10.8 Mountain Lion and later on Intel, C and C++ only: SDL3 needs 10.13. libc++ is built for 10.8 (build/make_macos_legacy.sh);
  // 10.8 is as far back as lld's Mach-O files go (LC_MAIN). The C headers are the same as the 10.13 target's.
  {id: 'macos-legacy-x86_64', label: 'macOS Intel, OS X 10.8+ (no SDL)', triple: 'x86_64-apple-macosx10.8.0', kind: 'hosted', fmt: 'macho', os: 'macos',
   arch: 'x86_64', sysroots: ['macos-headers', 'macos-legacy-x86_64'], minos: '10.8.0',
   cc1Extra: ['-target-cpu', 'core2', '-mframe-pointer=all', '-Wunguarded-availability'],  // (warns about calls newer than 10.8)
   runsOn: 'OS X 10.8 Mountain Lion or later, Intel, including Mojave and later (C and C++; SDL3 needs the macOS Intel target, 10.13 or later)',
   src: HOSTED_CPP('macOS Intel, OS X 10.8+')},
  // OS X 10.6 Snow Leopard and 10.7 Lion (and later) on 64-bit Intel Macs, C and C++, no SDL3: libc++ built for 10.6, a start
  // object of this project's (build/macos-crt1/crt1.S), and LC_UNIXTHREAD instead of LC_MAIN (macho_unixthread.js). 10.6 has no
  // thread-local storage, so clang refuses thread_local and _Thread_local here (the OS X 10.8+ target has them).
  {id: 'macos-legacy106-x86_64', label: 'macOS Intel, OS X 10.6+ (no SDL)', triple: 'x86_64-apple-macosx10.6.0', kind: 'hosted', fmt: 'macho', os: 'macos',
   arch: 'x86_64', sysroots: ['macos-headers', 'macos-legacy106-x86_64'], minos: '10.6.0', unixThread: true,
   cc1Extra: ['-target-cpu', 'core2', '-mframe-pointer=all', '-Wunguarded-availability'],
   runsOn: 'OS X 10.6 Snow Leopard or later on a 64-bit Intel Mac (Core 2 or newer), including 10.7 and later (C and C++, without thread_local; SDL3 needs the macOS Intel target, 10.13 or later)',
   src: HOSTED_CPP('macOS Intel, OS X 10.6+')},
  macos('arm64', 'macOS Apple silicon', 'arm64-apple-macosx11.0.0', 'macOS 11 Big Sur or later, Apple silicon (11.0 is the minimum version)',
        ['-target-cpu', 'apple-m1', '-target-abi', 'darwinpcs', '-mframe-pointer=non-leaf']),

  {id: 'wasi', label: 'WebAssembly (WASI)', triple: 'wasm32-unknown-wasip1', kind: 'wasi', fmt: 'wasm', sdl: 'sdl3-wasi', runsOn: 'any WASI runtime, and this page', src: WASI_SRC},
];

const TARGETS = ALL_TARGETS;
