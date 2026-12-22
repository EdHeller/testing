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

// Worker for the playground's Build: builds a C file for any target clang/lld support,
// and assembles 6502 code with vasm.

self.importScripts('shared.js', 'loader.js', 'wasmfeatures.js', 'targets_data.js', 'ghidra.js', 'wasmdebug.js', 'cofffix.js', 'macho_unixthread.js');
try { self.importScripts('apestub.js'); } catch (e) {}   // DOS in an APE file (apeDosHeaderKeepMagic); without it the DOS program is only reachable with APEDOS.EXE
try { self.importScripts('experimental/targets_experimental.js'); } catch (e) {}   // only in the experimental build of the site

const ANSI = /\x1b\[[0-9;]*m/g;
// Where host output goes: 'log' (tool messages), 'capture' (collected into
// programOutput for the old single-file pages) or 'stream' (sent to the page as
// it's written, for programs that keep running, e.g. animations).
let outputMode = 'log';
let programOutput = '';
let log = '';

// shared.js's canvas_* functions draw on these (see postCanvas below).
let canvas;
let ctx2d;
let canvasNoticed = false;
// Called by shared.js when a program first uses the canvas.
function onCanvasUse() {
  if (canvasNoticed) return;
  canvasNoticed = true;
  self.postMessage({id: 'canvas-used'});
}

const api = new API({
  ...apiFetchOptions,
  hostWrite(s) {
    s = s.replace(ANSI, '');
    if (outputMode === 'capture') {
      programOutput += s;
    } else if (outputMode === 'stream') {
      // Not the "> program.wasm" line API.run writes, nor the exit message,
      // which the page reports itself.
      if (/^> program\.wasm\n?$/.test(s) || /^Error: process exited with code \d+\.\n?$/.test(s)) return;
      self.postMessage({id: 'program-output', text: s});
    } else {
      log += s;
    }
  },
});

// Copy out of memfs: the view would change if memfs reuses the memory.
const readFile = name => api.memfs.getFileContents(name).slice().buffer;

// Runs clang or lld. The program name (argv[0]) picks the lld flavor.
// What the person asked to add to every link (the Linker panel): extra options, and a linker script from the project.
let userLinkArgs = [];
// When set, tool() only records the command (the Linker panel shows what a link would run).
let dryRun = false;
let cosmoShellFixed = false;  // apeShellFirstLine() rewrote the x86-64 program.com (then no program.elf is needed)
const dryLog = [];
// Splits what was typed into the Linker panel like a shell would: spaces separate arguments, "double" and 'single'
// quotes (also in the middle of one) group them. "-Wl,a,b" (the compiler driver's way to pass options to the linker)
// becomes a and b, and "-Xlinker x" becomes x.
function splitArgs(text) {
  // Like a shell: spaces separate, '...' and "..." group, a backslash escapes the next character (inside "..." only \" and \\).
  const out = [];
  let cur = null, quote = null;
  const s = String(text || '');
  for (let i = 0; i < s.length; ++i) {
    const c = s[i];
    if (quote === "'") { if (c === "'") quote = null; else cur += c; }
    else if (quote === '"') {
      if (c === '"') quote = null;
      else if (c === '\\' && (s[i + 1] === '"' || s[i + 1] === '\\')) cur += s[++i];
      else cur += c;
    } else if (c === '"' || c === "'") { quote = c; cur ??= ''; }
    else if (c === '\\' && i + 1 < s.length) { cur = (cur ?? '') + s[++i]; }
    else if (/\s/.test(c)) { if (cur !== null) { out.push(cur); cur = null; } }
    else cur = (cur ?? '') + c;
  }
  if (cur !== null) out.push(cur);
  const result = [];
  for (let i = 0; i < out.length; ++i) {
    if (out[i].startsWith('-Wl,')) result.push(...out[i].slice(4).split(',').filter(Boolean));
    else if (out[i] === '-Xlinker' && i + 1 < out.length) result.push(out[++i]);
    else result.push(out[i]);
  }
  return result;
}
// Files of the project are at /work/<path>; an option that names one ("--version-script=v.map", "-T script.ld",
// "@args.txt") is pointed there so it can be written the way it appears in the Explorer.
function mapProjectPaths(args, paths) {
  const dirs = new Set(['.']);
  for (const p of paths) for (let i = p.indexOf('/'); i >= 0; i = p.indexOf('/', i + 1)) dirs.add(p.slice(0, i));
  return args.map(a => {
    if (paths.has(a)) return `/${WORK}/${a}`;
    const dir = /^-L(.+)$/.exec(a);   // -L. or -Llib: a folder of the project (for -lname with libname.a in it)
    if (dir && dirs.has(dir[1].replace(/\/$/, ''))) return dir[1] === '.' ? `-L/${WORK}` : `-L/${WORK}/${dir[1].replace(/\/$/, '')}`;
    const m = /^(-{1,2}[A-Za-z][\w-]*=|@)(.+)$/.exec(a);
    return m && paths.has(m[2]) ? `${m[1]}/${WORK}/${m[2]}` : a;
  });
}
function setUserLinkArgs(msg, target) {
  const script = msg.linkScript && !(target && target.kind === 'wasi') ? ['-T', `/${WORK}/${msg.linkScript}`] : [];
  const paths = new Set((msg.files || []).map(f => f.path));
  userLinkArgs = [...script, ...mapProjectPaths(splitArgs(msg.linkFlags), paths)];
  userCompile = {tokens: splitArgs(msg.compilerFlags), paths};
}
// ---- Compiler options -------------------------------------------------------------------------------
// What is typed in the Compiler panel is written the way a compiler driver takes it (-fPIC, -O3, -DNAME=1, -std=c++20,
// -Wall, -I., -march=...); the compiler is run as clang -cc1, which has its own spelling of some of them.
let userCompile = {tokens: [], paths: new Set()};
function projectPath(p, paths) {
  if (paths.has(p)) return `/${WORK}/${p}`;
  const dir = p.replace(/\/$/, '');
  if (dir === '.') return `/${WORK}`;
  for (const q of paths) if (q.startsWith(dir + '/')) return `/${WORK}/${dir}`;
  return p;
}
function cc1Flags(tokens, lang, paths) { return API.cc1Flags(tokens, lang, p => projectPath(p, paths)); }
const noEhFlag = () => userCompile.tokens.some(a => a === '-fno-exceptions' || a === '-fno-cxx-exceptions');
const noEh = args => userCompile.tokens.some(a => a === '-fno-exceptions' || a === '-fno-cxx-exceptions') ? args.filter(a => a !== '-fcxx-exceptions' && a !== '-fexceptions') : args;
const compilerArgsFor = lang => cc1Flags(userCompile.tokens, lang, userCompile.paths);

// Files the linker was asked to write that the person will want back: a map file (-Map=file).
function linkerOutputs(files) {
  for (let i = 0; i < userLinkArgs.length; ++i) {
    const m = /^-{1,2}Map(?:=(.*))?$/i.exec(userLinkArgs[i]);
    const name = m && (m[1] || userLinkArgs[i + 1]);
    if (!name) continue;
    try {
      files.push({name: name.split('/').pop(), kind: 'linker map (what the linker put where)', bytes: readFile(name.replace(/^\//, ''))});
    } catch (e) { /* not written */ }
  }
}

async function tool(file, argv0, ...args) {
  if (file === 'lld') args = [...args, ...userLinkArgs];
  if (dryRun) { dryLog.push([argv0, ...args].join(' ')); return; }
  const module = await api.getModule(file);
  await api.run(module, argv0, ...args);
}

// Whether the output has the right magic number for its format.
function sniff(bytes, fmt) {
  const u8 = new Uint8Array(bytes);
  const hex = n => Array.from(u8.slice(0, n), b => b.toString(16).padStart(2, '0')).join('');
  switch (fmt) {
    case 'elf': return hex(4) === '7f454c46';
    case 'coff': return hex(2) === '4d5a';  // "MZ"
    case 'macho': return ['cffaedfe', 'cefaedfe', 'feedface'].includes(hex(4));   // (feedface: big-endian, PowerPC)
    case 'wasm': return hex(4) === '0061736d';
    default: return u8.length > 0;
  }
}

const loadedSysroots = new Set();

// Unpacks sysroot-<name>.tar(.xz) into /sysroots/<name>, once. A name with a folder ('experimental/x') is that folder's
// sysroot-x.tar(.xz), unpacked into /sysroots/x.
async function loadSysroots(names) {
  await api.ready;
  if (loadedSysroots.size === 0) api.memfs.addDirectory('sysroots/');
  for (const name of names) {
    if (loadedSysroots.has(name)) continue;
    await api.untar(api.memfs, name.replace(/[^/]+$/, base => `sysroot-${base}.tar`));
    loadedSysroots.add(name);
  }
}

// The cc1 flags (beyond -triple and the language) for compiling for a hosted
// target. They mirror what clang's own driver passes for these targets.
function hostedCc1(target, cxx) {
  const rt = `/${CLANG_RESOURCE_DIR}/include`;
  const eh = cxx ? ['-fcxx-exceptions', '-fexceptions'] : [];
  let cc1;
  if (target.os === 'linux') {
    const root = `/sysroots/${target.sysroots[0]}`;
    cc1 = ['-mrelocation-model', 'static', '-funwind-tables=2', ...eh,
           '-isysroot', root,
           ...(cxx ? ['-internal-isystem', `${root}/usr/include/c++/v1`] : []),
           '-internal-isystem', rt,
           '-internal-externc-isystem', `${root}/usr/include`];
  } else if (target.os === 'glibc') {
    const root = `/sysroots/glibc-${target.arch}`, common = '/sysroots/glibc-common/usr/include';
    const trip = GLIBC_TRIPLET[target.arch];
    cc1 = ['-mrelocation-model', 'static', '-funwind-tables=2', ...eh,
           ...(cxx ? ['-D_GNU_SOURCE', '-internal-isystem', `${common}/c++/12`,
                      '-internal-isystem', `${root}/usr/include/${trip}/c++/12`,
                      '-internal-isystem', `${common}/c++/12/backward`] : []),
           '-internal-isystem', rt,
           '-internal-externc-isystem', `${root}/usr/include/${trip}`,
           '-internal-externc-isystem', common];
  } else if (target.os === 'cosmo') {
    const root = '/sysroots/cosmo-headers/include';
    cc1 = ['-mrelocation-model', 'static', '-fgnuc-version=4.2.1', ...eh,
           // -mno-tls-direct-seg-refs: _Thread_local code loads the thread pointer with `mov %fs:0,%reg`, which
           // cosmoTlsRewrite() turns into a call to Cosmopolitan's own way of getting it, after the link
           ...(target.arch === 'x86_64' ? ['-disable-red-zone', '-mno-tls-direct-seg-refs'] : []),
           // ARM64: the Cosmopolitan libraries are built with x18 and x28 kept out of use (-ffixed-x18 -ffixed-x28): x28
           // holds the thread pointer, and macOS and Windows may change x18 at any time. User code that kept a value in
           // x28 across a call into the library crashed it. cosmoTlsRewrite() turns `mrs xN,tpidr_el0` into `mov xN,x28`.
           ...(target.arch === 'aarch64' ? ['-target-feature', '+reserve-x18', '-target-feature', '+reserve-x28'] : []),
           '-include', 'libc/integral/normalize.inc',
           '-D__COSMOPOLITAN__', '-D__COSMOCC__',
           ...(cxx ? ['-internal-isystem', `${root}/third_party/libcxx`] : []),
           '-internal-isystem', root];
  } else if (target.os === 'dos') {
    // DJGPP: gcc's predefined macros for it, a Pentium without SSE (the x87 does floating point, like DJGPP's own code), no stack
    // probes (there is one fixed stack), no Windows macros (the object format is Windows', the system is not).
    const root = '/sysroots/dos-i386/include';
    cc1 = ['-mrelocation-model', 'static', '-fgnuc-version=4.2.1', '-target-cpu', 'pentium', '-mno-stack-arg-probe', '-fno-use-cxa-atexit', '-fno-builtin-wcslen',
           '-U_WIN32', '-U__WIN32', '-U__WIN32__', '-UWIN32', '-U__MINGW32__', '-U__MSVCRT__', '-U_X86_', '-U__declspec',
           '-D__DJGPP__=2', '-D__DJGPP=2', '-DDJGPP=2', '-D__DJGPP_MINOR__=5', '-D__GO32__', '-D__GO32', '-DGO32', '-D__MSDOS__', '-D__MSDOS', '-DMSDOS',
           '-D__unix__', '-D__unix', '-Dunix',
           '-internal-isystem', rt, '-internal-externc-isystem', root];
  } else if (target.os === 'macos') {
    const root = `/sysroots/${target.sysroots[0]}`;
    cc1 = ['-mrelocation-model', 'pic', '-pic-level', '2', '-funwind-tables=2',
           '-fdefine-target-os-macros', '-fblocks', '-fmax-type-align=16',
           '-fregister-global-dtors-with-atexit', '-stack-protector', '1', ...eh,
           '-isysroot', root,
           ...(cxx ? ['-internal-isystem', `${root}/usr/include/c++/v1`] : []),
           '-internal-isystem', rt,
           '-internal-externc-isystem', `${root}/usr/include`,
           '-D__GCC_HAVE_DWARF2_CFI_ASM=1'];
  } else {
    const headers = `/sysroots/${target.sysroots[0]}/include`;
    cc1 = ['-mrelocation-model', 'pic', '-pic-level', '2', '-fms-layout-compatibility=microsoft',
           '-funwind-tables=2', '-fno-use-init-array', '-fno-use-cxa-atexit', ...eh,
           '-exception-model=seh',
           '-D_UCRT', '-isysroot', `/sysroots/${target.sysroots[0]}`,
           ...(cxx ? ['-internal-isystem', `${headers}/c++/v1`] : []),
           '-internal-isystem', rt, '-internal-isystem', headers];
  }
  return cc1;
}

// Compiles one file for a hosted (or object-only) target. lang is 'c', 'c++'
// or 'assembler'. |includes| are extra -I directories.
async function compileHosted(target, input, obj, lang, includes = [], warn = [], lint = false) {
  if (target.compile) return target.compile(input, obj, lang, includes, warn, lint);   // a target with its own compiler (experimental/)
  if (lang === 'assembler') {
    await tool('clang', 'clang', '-cc1as', '-triple', target.triple,
               '-filetype', 'obj', '-o', obj, input);
    return;
  }
  const cxx = lang === 'c++';
  if (lang === 'c' && warn.some(w => /^-Wlifetime-safety/.test(w))) warn = [...warn, '-fexperimental-lifetime-safety-c'];   // the lifetime analysis for C (see shared.js)
  if (target.os === 'dos' && cxx) throw new Error('C++ is not available for the DOS target yet (it needs a C++ library built for DOS): use C (.c files).');
  const compile = (more = []) => tool('clang', 'clang', '-cc1', '-triple', target.cc1Triple || target.triple, lint ? '-fsyntax-only' : '-emit-obj',
             ...warn, '-disable-free', '-fgnuc-version=4.2.1', '-fdeprecated-macro',
             ...(target.cc1Extra || []), ...more, ...noEh(hostedCc1(target, cxx)),
             ...includes.flatMap(dir => ['-I', dir]), '-ferror-limit', '19',
             '-fmessage-length=0', '-fcolor-diagnostics', lint ? '-O0' : '-O2', ...compilerArgsFor(lang), ...(lint ? [] : ['-o', obj]),
             '-x', cxx ? 'c++' : 'c', input);
  await compile();
  if (target.os === 'dos' && !lint && !dryRun) {
    // DJGPP's linker reads at most 65535 relocations of a section and leaves the rest as they are (the program then jumps to wrong addresses). A big file
    // has all its code in one section: with one section for each function and variable the limit is no problem (see cofffix.js)
    if (cofffix.relocOverflow(new Uint8Array(readFile(obj)))) await compile(['-ffunction-sections', '-fdata-sections']);
    api.memfs.addFile(obj, cofffix(new Uint8Array(readFile(obj))));
  }
}

// Cosmopolitan (cosmocc 5.0.0's libraries) does not keep the thread pointer where clang's code looks for it.
// x86-64: the thread pointer is at %fs:0x30 on Linux and the BSDs, %gs:0x30 on macOS and in a TLS slot on Windows, and
// the libraries get it by calling __get_tls_<register>, which picks the right one. clang's code reads it with
// `mov %fs:0,%reg` (64 48|4c 8b <modrm> 25 00 00 00 00, with -mno-tls-direct-seg-refs always in that form), which is right
// on Linux at best. This rewrites each one to `call __cosmo_clang_tls_<reg>` plus a 4-byte nop: those helpers
// (COSMO_TLS_STUBS, linked into every x86-64 program) call the library's helper with the flags saved, because clang does
// not expect the flags to change there. The call needs no red zone below the stack pointer: none is used (-disable-red-zone).
// (cosmocc 4.0.2 kept it at %gs:0x30 everywhere and needed `mov %gs:0x30,%reg` instead.)
// ARM64: the thread pointer is x28 (tpidr_el0 is never set), and clang's code reads it with `mrs xN,tpidr_el0`; this
// rewrites those to `mov xN,x28` (orr xN,xzr,x28). The only ones in the libraries are in the OpenMP runtime, which
// needs the same change. Only the executable segments of the linked ELF file are searched. Returns the count.
const COSMO_TLS_REGS = ['rax', 'rcx', 'rdx', 'rbx', null, 'rbp', 'rsi', 'rdi', 'r8', 'r9', 'r10', 'r11', 'r12', 'r13', 'r14', 'r15'];
const COSMO_TLS_STUBS = COSMO_TLS_REGS.filter(Boolean).map(r =>
  `\t.section .text.__cosmo_clang_tls_${r},"ax",@progbits\n\t.globl __cosmo_clang_tls_${r}\n__cosmo_clang_tls_${r}:\n` +
  `\tpushfq\n\tcall __get_tls_${r}\n\tpopfq\n\tret\n`).join('');

function elfSymbols(b, dv) {   // name -> address, from the .symtab of an ELF64 file
  const shoff = Number(dv.getBigUint64(40, true)), shentsize = dv.getUint16(58, true), shnum = dv.getUint16(60, true);
  const syms = new Map(), dec = new TextDecoder();
  for (let i = 0; i < shnum; ++i) {
    const sh = shoff + i * shentsize;
    if (dv.getUint32(sh + 4, true) !== 2) continue;   // SHT_SYMTAB
    const off = Number(dv.getBigUint64(sh + 24, true)), size = Number(dv.getBigUint64(sh + 32, true));
    const str = shoff + dv.getUint32(sh + 40, true) * shentsize, stroff = Number(dv.getBigUint64(str + 24, true));
    for (let p = off; p + 24 <= off + size; p += 24) {
      const nm = stroff + dv.getUint32(p, true); let e = nm; while (b[e]) e++;
      syms.set(dec.decode(b.subarray(nm, e)), Number(dv.getBigUint64(p + 8, true)));
    }
  }
  return syms;
}

function cosmoTlsRewrite(file) {
  const b = new Uint8Array(readFile(file)), dv = new DataView(b.buffer, b.byteOffset, b.byteLength);
  if (dv.getUint32(0) !== 0x7f454c46 || b[4] !== 2) return 0;   // (ELF64 only)
  const arm = dv.getUint16(18, true) === 183;   // EM_AARCH64 (else EM_X86_64)
  const phoff = Number(dv.getBigUint64(32, true)), phentsize = dv.getUint16(54, true), phnum = dv.getUint16(56, true);
  const syms = arm ? null : elfSymbols(b, dv);
  let n = 0;
  for (let i = 0; i < phnum; ++i) {
    const ph = phoff + i * phentsize;
    if (dv.getUint32(ph, true) !== 1 || !(dv.getUint32(ph + 4, true) & 1)) continue;   // PT_LOAD with PF_X
    const start = Number(dv.getBigUint64(ph + 8, true)), end = Math.min(b.length, start + Number(dv.getBigUint64(ph + 32, true)));
    const vaddr = Number(dv.getBigUint64(ph + 16, true));
    if (arm) {
      for (let j = (start + 3) & ~3; j + 4 <= end; j += 4) {
        const w = dv.getUint32(j, true);
        if ((w & ~0x1f) >>> 0 === 0xd53bd040) { dv.setUint32(j, (0xaa1c03e0 | (w & 0x1f)) >>> 0, true); n++; }
      }
      continue;
    }
    for (let j = start; j + 9 <= end; ++j) {
      if (b[j] === 0x64 && (b[j + 1] === 0x48 || b[j + 1] === 0x4c) && b[j + 2] === 0x8b && (b[j + 3] & 0xc7) === 0x04 &&
          b[j + 4] === 0x25 && !b[j + 5] && !b[j + 6] && !b[j + 7] && !b[j + 8]) {
        const reg = COSMO_TLS_REGS[((b[j + 3] >> 3) & 7) | (b[j + 1] === 0x4c ? 8 : 0)];
        const to = reg && syms.get(`__cosmo_clang_tls_${reg}`);
        if (to === undefined || !reg) throw new Error(`thread-local access through an unexpected register in ${file}`);
        b[j] = 0xe8; dv.setInt32(j + 1, to - (vaddr + (j - start) + 5), true);
        b.set([0x0f, 0x1f, 0x40, 0x00], j + 5);   // nopl 0(%rax)
        n++; j += 8;
      }
    }
  }
  if (n) api.memfs.addFile(file, b);
  return n;
}

// Links objects (and archives) into an executable for a hosted target. |cxx|
// says whether to link the C++ library. Returns the output file's name.
async function linkHosted(target, objs, cxx, exe, libs = [], raw = false, dynamic = false) {
  if (target.link) {   // a target with its own linker (experimental/)
    exe = await target.link(objs, cxx, exe, libs);
  } else if (target.os === 'linux') {
    const lib = `/sysroots/${target.sysroots[0]}/usr/lib`;
    const rtdir = `/sysroots/${target.sysroots[0]}/rt`;
    exe = exe || 'program';
    // A position independent executable needs its own start file (and code compiled with -fPIC: see the Compiler panel).
    const pie = userLinkArgs.some(a => a === '-pie' || a === '--pie' || a === '--pic-executable');
    const crt1 = `${lib}/${pie ? (dynamic ? 'Scrt1.o' : 'rcrt1.o') : 'crt1.o'}`;
    if (dynamic) {
      // A musl program that imports libc from the loader and SDL3 from libSDL3.so.0 next to it.
      await tool('lld', 'ld.lld', '-z', 'relro', '--hash-style=gnu', '--eh-frame-hdr',
                 `--dynamic-linker=${target.sdlDyn.interp}`, '-rpath', '$ORIGIN', '-o', exe, crt1,
                 `${lib}/crti.o`, `${rtdir}/crtbegin.o`, `-L${lib}`, ...objs, ...libs,
                 ...(cxx ? ['-lc++', '-lc++abi'] : []), '-lm', '--start-group',
                 `${rtdir}/libclang_rt.builtins.a`, '-l:libunwind.a', target.sdlDyn.libc,
                 '--end-group', `${rtdir}/crtend.o`, `${lib}/crtn.o`);
    } else
    await tool('lld', 'ld.lld', '-z', 'relro', '--hash-style=gnu',
               '--eh-frame-hdr', '-static', ...(pie ? ['-pie'] : []), '-o', exe, crt1,
               `${lib}/crti.o`, `${rtdir}/crtbegin.o`, `-L${lib}`, ...objs,
               ...libs, ...(cxx ? ['-lc++', '-lc++abi'] : []), '-lm', '--start-group',
               `${rtdir}/libclang_rt.builtins.a`, '-l:libunwind.a', '-lc',
               '--end-group', `${rtdir}/crtend.o`, `${lib}/crtn.o`);
  } else if (target.os === 'glibc') {
    // A dynamically linked glibc program: libc, libm and libstdc++ come from the system when it starts.
    // --sysroot makes the absolute paths inside glibc's libc.so linker script point into the sysroot.
    const root = `/sysroots/glibc-${target.arch}`, trip = GLIBC_TRIPLET[target.arch];
    const lib = `${root}/usr/lib/${trip}`, gcc = `${root}/usr/lib/gcc/12`;
    const pie = userLinkArgs.some(a => a === '-pie' || a === '--pie' || a === '--pic-executable');
    exe = exe || 'program';
    await tool('lld', 'ld.lld', `--sysroot=${root}`, '-z', 'relro', '--hash-style=gnu', '--eh-frame-hdr',
               `--dynamic-linker=${GLIBC_INTERP[target.arch]}`, '-rpath', '$ORIGIN', '-o', exe,
               `${lib}/${pie ? 'Scrt1.o' : 'crt1.o'}`, `${lib}/crti.o`, `${gcc}/${pie ? 'crtbeginS.o' : 'crtbegin.o'}`,
               `-L=/usr/lib/${trip}`, `-L=/lib/${trip}`, `-L=/usr/lib/gcc/12`, ...objs, ...libs,
               ...(cxx ? ['-l:libstdc++.so.6'] : []), '-l:libm.so.6', '-lgcc', '--as-needed', '-lgcc_s', '--no-as-needed',
               '-lc', '-lgcc', '--as-needed', '-lgcc_s', '--no-as-needed', `${gcc}/${pie ? 'crtendS.o' : 'crtend.o'}`, `${lib}/crtn.o`);
  } else if (target.os === 'cosmo') {
    // Cosmopolitan's "tiny" libraries and linker scripts (see make_cosmo_sysroots.sh).
    const lib = `/sysroots/cosmo-${target.arch}/lib`;
    const x86 = target.arch === 'x86_64';
    const dbg = x86 ? 'program.com.dbg' : 'program.aarch64.elf';
    const page = x86 ? 4096 : 16384;
    if (x86 && !dryRun) {   // the thread pointer helpers for cosmoTlsRewrite() (-u keeps them through --gc-sections)
      api.memfs.addFile('cosmo_clang_tls.s', new TextEncoder().encode(COSMO_TLS_STUBS));
      await tool('clang', 'clang', '-cc1as', '-triple', target.triple, '-filetype', 'obj', '-o', 'cosmo_clang_tls.o', 'cosmo_clang_tls.s');
    }
    const tlsStubs = x86 && !dryRun ? ['cosmo_clang_tls.o', ...COSMO_TLS_REGS.filter(Boolean).flatMap(r => ['-u', `__cosmo_clang_tls_${r}`])] : [];
    await tool('lld', 'ld.lld', '--no-rosegment', '-static', '--gc-sections',
               '-z', 'noexecstack', '-z', 'norelro', '-z', `common-page-size=${page}`,
               '-z', 'max-page-size=16384', '-o', dbg,
               ...(x86 ? [`${lib}/ape.o`] : []), `${lib}/crt.o`,
               '-T', `${lib}/${x86 ? 'ape' : 'aarch64'}.lds`, ...objs, ...tlsStubs, `-L${lib}`,
               ...libs, ...(cxx ? ['-lcxx'] : []), '-lcosmo');
    if (!dryRun) cosmoTlsRewrite(dbg);
    if (!x86 || raw) {
      exe = dbg;   // ARM64: a plain ELF file; raw: the caller joins it with apelink
    } else {
      // apelink makes the "actually portable executable": the file starts with the shell/MZ
      // header that lets one binary start on Linux, macOS, Windows and the BSDs, and it fills in
      // the Windows PE headers and the macOS Mach-O entry (a bare copy of the segments is not
      // a valid Windows program).
      exe = 'program.com';
      const ape = '/sysroots/cosmo-ape/lib';
      // -s: apelink adds the symbol table to the program's zip when it has one (the time zone data that strftime and
      // localtime pull in is such a zip), and the WebAssembly apelink cannot read symbol tables (build/apelink-wasm/shim.c).
      await tool('apelink', 'apelink', '-V', '-1', '-s', '-l', `${ape}/ape-x86_64.elf`, '-o', exe, dbg);
      cosmoShellFixed = false;
      if (!dryRun) {
        const com = new Uint8Array(readFile(exe));
        cosmoShellFixed = apeShellFirstLine(com);
        if (cosmoShellFixed) api.memfs.addFile(exe, com);
      }
    }
  } else if (target.os === 'dos') {
    // DJGPP's linker (GNU ld, as WebAssembly), with its own linker script and libraries: the result is a DOS .exe (go32 stub + COFF).
    const lib = '/sysroots/dos-i386/lib';
    exe = exe || 'program.exe';
    // The linker options box: -l and -L are handed on (GNU ld takes them as they are: -lemu links DJGPP's x87 emulator, for a PC without an FPU).
    const userLibs = userLinkArgs.filter(a => /^-[lL]./.test(a));
    await tool('djld', 'ld', '-T', `${lib}/djgpp.djl`, '-o', exe, `${lib}/crt0.o`, `-L${lib}`, ...userLibs, ...objs, ...libs, '-lgcc', '-lc', '-lgcc');
    // CWSDSTUB.EXE (CWSDPMI inside a DOS stub) goes where DJGPP's own stub (which loads CWSDPMI.EXE from disk) was: the first
    // `size of the MZ image` bytes. It is what "copy /b cwsdstub.exe+program.coff program.exe" does (see build/dos/Makefile).
    const linked = new Uint8Array(readFile(exe)), dv = new DataView(linked.buffer, linked.byteOffset, linked.byteLength);
    const stubOf = d => { const last = d.getUint16(2, true), pages = d.getUint16(4, true); return (pages - (last ? 1 : 0)) * 512 + last; };
    const cws = new Uint8Array(readFile('sysroots/dos-i386/rt/CWSDSTUB.EXE'));
    const coff = linked.subarray(stubOf(dv));
    const bundled = new Uint8Array(cws.length + coff.length);
    bundled.set(cws, 0); bundled.set(coff, cws.length);
    api.memfs.addFile(exe, bundled);
  } else if (target.os === 'macos') {
    const root = `/sysroots/${target.sysroots[0]}`;
    const lib = `/sysroots/${target.sysroots[1]}/usr/lib`;
    exe = exe || 'program';
    // libSystem is the real system library on the Mac, which this only stubs;
    // symbols from it are looked up when the program starts.
    // OS X 10.6 and 10.7 don't read LC_MAIN: such a target starts at crt1.o's `start`, and LC_MAIN is turned into
    // LC_UNIXTHREAD after the link (macho_unixthread.js), in the room -headerpad leaves.
    const start = target.unixThread ? ['-e', 'start', '-headerpad', '0x200', `${lib}/crt1.o`] : [];
    await tool('lld', 'ld64.lld', '-arch', target.arch, '-platform_version',
               'macos', target.minos || '11.0.0', '11.0.0', '-syslibroot', root, `-L${lib}`,
               '-o', exe, ...start, ...objs, ...libs, `${lib}/libclang_rt.osx.a`,
               ...(cxx ? ['-lc++', '-lc++abi'] : []),
               '-lSystem', '-undefined', 'dynamic_lookup');
    if (target.unixThread && !dryRun) api.memfs.addFile(exe, machoUnixThread(new Uint8Array(readFile(exe))));
  } else {
    const root = `/sysroots/${target.sysroots[1]}`;
    exe = exe || 'program.exe';
    await tool('lld', 'ld.lld', '-m', target.emulation, '-Bstatic', '-o', exe,
               `${root}/lib/crt2.o`, `${root}/lib/crtbegin.o`,
               `-L${root}/lib`, ...objs, ...libs, ...(cxx ? ['-lc++'] : []),
               '--start-group', '-lmingw32', `${root}/rt/libclang_rt.builtins.a`,
               '-l:libunwind.a', '-lmoldname', '-lmingwex', '-lucrt',
               '-ladvapi32', '-lshell32', '-luser32', '-lkernel32',
               '--end-group', `${root}/lib/crtend.o`);
  }
  if (dryRun) return exe;
  const bytes = readFile(exe);
  const fmt = raw ? 'elf' : target.fmt;
  if (!sniff(bytes, fmt)) throw new Error(`${exe} is not a valid ${fmt} file`);
  return exe;
}

// A single C or C++ source file for a hosted target (a single-file build).
async function buildHosted(target, source, lang) {
  await loadSysroots(target.sysroots);
  const cxx = lang === 'c++';
  const input = cxx ? 'program.cc' : 'program.c';
  api.memfs.addFile(input, source);
  await compileHosted(target, input, 'program.o', lang);
  const files = [{name: 'program.o', kind: `object file for ${target.triple}`,
                  bytes: readFile('program.o')}];
  const exe = await linkHosted(target, ['program.o'], cxx);
  files.push({name: exe, kind: `${target.label} executable`, bytes: readFile(exe)});
  for (const f of target.extraFiles || []) files.push({name: f.name, kind: f.kind, bytes: readFile(f.from.replace(/^\//, ''))});
  return {files, output: ''};
}

async function build(target, source, lang, stdin) {
  lang = lang || target.lang || (target.kind === 'hosted' ? 'c++' : 'c');
  if (target.kind === 'hosted') return buildHosted(target, source, lang);
  await api.ready;
  const files = [];
  const input = lang === 'c++' ? 'program.cc' : 'program.c';
  api.memfs.addFile(input, source);

  if (target.kind === 'wasi') {
    // Full C library available: use the regular API.
    await api.compile({input, contents: source, obj: 'program.o', lang});
    api.memfs.setStdinStr(stdin || '');
    await api.link('program.o', 'program.wasm');
    const wasm = readFile('program.wasm');
    programOutput = '';
    outputMode = 'capture';
    let output;
    try {
      await api.run(await WebAssembly.compile(wasm), 'program.wasm');
    } finally {
      output = programOutput.replace(/^> program\.wasm\n/, '');
      outputMode = 'log';
    }
    files.push({name: 'program.o', kind: 'object file', bytes: readFile('program.o')});
    files.push({name: 'program.wasm', kind: 'WebAssembly program (runs in this page)', bytes: wasm});
    return {files, output};
  }

  // Freestanding compile: only clang's own headers (stdint.h etc.), no libc.
  const cc1 = (mode, out) => ['-cc1', '-triple', target.triple, mode,
      '-disable-free', '-ffreestanding', '-internal-isystem',
      `/${CLANG_RESOURCE_DIR}/include`, '-ferror-limit', '19',
      '-fmessage-length=0', '-fcolor-diagnostics', '-O2', '-o', out, '-x', lang, input];

  let obj = 'program.o';
  let objKind = 'object file';
  try {
    await tool('clang', 'clang', ...cc1('-emit-obj', obj));
  } catch (e) {
    if (target.kind !== 'obj') throw e;
    // e.g. NVIDIA PTX is text, not an object file.
    obj = 'program.s';
    objKind = 'assembly';
    await tool('clang', 'clang', ...cc1('-S', obj));
  }
  files.push({name: obj, kind: `${objKind} for ${target.triple}`, bytes: readFile(obj)});
  if (target.kind === 'obj') return {files, output: ''};

  throw new Error(`unsupported target kind: ${target.kind}`);
}

async function assemble6502(source) {
  await api.ready;
  const run = async (name, ...flags) => {
    api.memfs.addFile('program.s', source);
    await tool('vasm6502_oldstyle', 'vasm6502_oldstyle', ...flags, '-o', name, 'program.s');
    return readFile(name);
  };
  const bin = await run('program.bin', '-dotdir', '-Fbin');
  return {files: [{name: 'program.bin', kind: '6502 machine code (32 KB ROM image)', bytes: bin}], output: ''};
}

// ---- Projects: many files in a virtual file system -------------------------
//
// The page keeps the user's files; each build sends them all. They're written
// to /work, headers included, so #include "x.h" finds them. Sources are
// compiled one by one (language from the extension) and linked together with
// any .o or .a files in the project that are marked for the build.

const WORK = 'work';
const SOURCE_LANG = {c: 'c', cc: 'c++', cpp: 'c++', cxx: 'c++', 'c++': 'c++',
                     s: 'assembler', S: 'assembler'};
const extOf = path => (path.match(/\.([^./]+)$/) || [])[1] || '';
// (a name that is not ASCII must stay different from every other: é.c and è.c are two files, so each such character becomes _u<hex>_)
const flatName = path => path.replace(/[^A-Za-z0-9_./-]/gu, c => '_u' + c.codePointAt(0).toString(16) + '_').replace(/\//g, '__');
let writtenPaths = new Set();
let currentApp = null;       // A running wasm program that draws every frame.
let wasiEhLoaded = false;

function makeDirs(path) {
  const parts = path.split('/');
  parts.pop();
  let dir = '';
  for (const part of parts) {
    dir += part + '/';
    api.memfs.addDirectory(dir);
  }
}

// Make /work match the page's files exactly (files it no longer has are
// removed, so a stale header can't be picked up).
function syncProject(files) {
  api.memfs.addDirectory(`${WORK}/`);
  api.memfs.addDirectory('obj/');
  const wanted = new Set();
  for (const file of files) {
    const path = `${WORK}/${file.path}`;
    makeDirs(path);
    api.memfs.addFile(path, new Uint8Array(file.bytes));
    wanted.add(path);
  }
  for (const path of writtenPaths) {
    if (!wanted.has(path)) api.memfs.removeFile(path);
  }
  writtenPaths = wanted;
}

// SDL3 is an add-on to the sysroots, fetched only when a source includes it.
// Returns the extra link arguments for it, or null if the program doesn't use SDL.
// A macOS program that has the line "#define WASMCLANG_SDL_HEADLESS" gets the
// build without Cocoa (software surfaces only, nothing is shown) instead of the
// one with real windows.
const sdlSlots = new Map();  // which add-on is installed where (see loadSdl)
let sdlExtraFiles = [];  // libraries to hand out next to the program (dynamic SDL3)
// The library arguments of a link with SDL3: what is passed after the object files. The Linker panel shows them too.
function sdlLinkLibs(target, dynamic, headless) {
  const linkDynamic = dynamic && target.sdlDyn;
  const choice = linkDynamic ? target.sdlDyn : headless ? target.sdlHeadless : target;
  if (linkDynamic) return [...choice.libs];
  const lib = target.os === 'macos' ? `/sysroots/macos-${target.arch}/usr/lib/libSDL3.a` : target.sdlSo || '-lSDL3';
  return [lib, ...(choice.sdlLibs || [])];
}
async function loadSdl(target, files, dynamic) {
  sdlExtraFiles = [];
  const texts = files.filter(f => f.build && SOURCE_LANG[extOf(f.path)]).map(f => new TextDecoder().decode(f.bytes));
  if (!texts.some(t => /#\s*include\s*[<"]SDL3\//.test(t))) return null;
  const headless = target.sdlHeadless && texts.some(t => /^\s*#\s*define\s+WASMCLANG_SDL_HEADLESS\b/m.test(t));
  const linkDynamic = dynamic && target.sdlDyn;
  const choice = linkDynamic ? target.sdlDyn : headless ? target.sdlHeadless : target;
  if (!choice.sdl) {
    throw new Error(`SDL3 isn't available for ${target.label}.`);
  }
  for (const name of [].concat(choice.sdl)) {
    // The macOS add-ons (Cocoa, headless) unpack to the same libSDL3.a: the one asked for last must be the one
    // that is there, so a variant is unpacked again when the other one replaced it.
    const slot = (/^sdl3-macos-(?:headless-)?(x86_64|arm64)$/.exec(name) || [])[1];
    const key = slot && `macos-static-${slot}`;
    if (loadedSysroots.has(name) && (!key || sdlSlots.get(key) === name)) continue;
    await api.untar(api.memfs, `sysroot-${name}.tar`);
    loadedSysroots.add(name);
    if (key) sdlSlots.set(key, name);
  }
  sdlExtraFiles = linkDynamic ? target.sdlDyn.files : (target.sdlFiles || []);
  // On macOS the archive is named itself: `-lSDL3` would pick libSDL3.dylib (from dynamic linking) over libSDL3.a
  // whenever both are in the folder.
  return sdlLinkLibs(target, dynamic, headless);
}

async function loadWasiEh() {
  if (wasiEhLoaded) return;
  await api.untar(api.memfs, 'sysroot-wasi-eh.tar');
  wasiEhLoaded = true;
}

// NetBSD's /bin/sh (and its ksh) will not read a line that holds a NUL byte ("nul ('\\0') in shell input"), and a .com from
// apelink has NULs on its first line: bytes 8-0x3b are DOS header fields inside the opening MZqFpD='...' string, and the line goes on
// through e_lfanew. Every shell reads and runs one line at a time, so this rewrites bytes 8-0x3b (data fields that only DOS reads;
// Windows reads e_magic and e_lfanew, the APE loader and binfmt the first 8 bytes) into a whole command: close the string, take the
// .com's own shell script (the text from `o=$(command -v "$0")` to `exit 127`) out of the file and run it with eval, and end with #
// so the 'x' of e_lfanew is a comment. That script always ends in exec or exit, so no shell reaches the binary lines. $0 and "$@"
// are the shell's own, as before; command -v finds the file when NetBSD's sh gives only the name it found on PATH.
// Line numbers, not byte offsets, keep it inside the 52 bytes with the path quoted (paths with spaces work).
// Tested on NetBSD 11.1 (sh and ksh, ./name, on PATH, a path with a space), FreeBSD 15.2, Linux bash/dash/zsh/busybox sh,
// the APE loader and --assimilate. Returns false (file unchanged) when the header is not the expected one, or the command does not fit.
function apeShellFirstLine(bytes) {
  const b = bytes, enc = new TextEncoder();
  const find = (s, from = 0) => { const n = enc.encode(s); outer: for (let i = from; i + n.length <= b.length && i < 65536; i++) { for (let j = 0; j < n.length; j++) if (b[i + j] !== n[j]) continue outer; return i; } return -1; };
  if (String.fromCharCode(...b.subarray(0, 8)) !== "MZqFpD='" || b[0x3c] !== 0x78 || b[0x3d] !== 0x0a) return false;
  const start = find('o=$(command -v "$0")'), end = start < 0 ? -1 : find('\nexit 127\n', start);
  if (start < 0 || end < 0 || b[start - 1] !== 0x0a) return false;
  const newlines = (from, to) => { let n = 0; for (let i = from; i < to; i++) if (b[i] === 0x0a) n++; return n; };
  const first = newlines(0x3c, start) + 1, count = newlines(start, end + 10);
  const cmd = `';eval "$(tail -n+${first} "$(command -v "$0")"|sed ${count}q)"`;
  if (cmd.length > 51) return false;
  b.set(enc.encode(cmd.padEnd(51, ' ') + '#'), 8);
  return true;
}

// The x86-64 program as a plain ELF file with the OpenBSD and NetBSD notes (apelink -V elf: one input, Unix systems only), for a .com
// whose first line could not be rewritten (apeShellFirstLine: the fat build with DOS inside needs the DOS header fields).
// It starts by name on Linux, FreeBSD and NetBSD (tested; it has the OpenBSD note too, untested there). Not on Windows or macOS.
async function cosmoUnixElf(files) {
  await tool('apelink', 'apelink', '-V', 'elf', '-s', '-o', 'program.elf', 'program.com.dbg');
  files.push({name: 'program.elf', kind: 'x86-64 ELF for Linux and the BSDs (starts by name on NetBSD, whose shell refuses this program.com)', bytes: readFile('program.elf')});
}

// Builds a project for both Cosmopolitan architectures and joins them into one fat
// "actually portable executable" with apelink (Cosmopolitan's linker, running as
// apelink.wasm), the way cosmocc does.
// Cosmopolitan programs cannot load shared libraries on an Intel Mac (Cosmopolitan has no dlopen() there), so
// a program that uses SDL3 carries a second, native macOS Intel build of itself (with the SDL3 dylib) at the end
// of the file; libSDL3.a's start-up code unpacks and runs that one when it finds itself on an Intel Mac.
async function withMacPayload(com, sources, includeDirs, anyCxx) {
  try {
    const mac = TARGETS.find(t => t.id === 'macos-x86_64');
    await loadSysroots([...mac.sysroots, ...mac.sdlDyn.sdl]);
    api.memfs.addDirectory('obj/mac/');
    const objs = [];
    for (const file of sources) {
      const obj = `obj/mac/${flatName(file.path)}.o`;
      await compileHosted(mac, `${WORK}/${file.path}`, obj, SOURCE_LANG[extOf(file.path)], includeDirs);
      objs.push(obj);
    }
    const native = new Uint8Array(readFile(await linkHosted(mac, objs, anyCxx, 'program.mac', mac.sdlDyn.libs)));
    const dylib = new Uint8Array(readFile('sysroots/macos-x86_64/usr/lib/libSDL3.dylib'));
    const trailer = new Uint8Array(48);
    const dv = new DataView(trailer.buffer);
    trailer.set(new TextEncoder().encode('CSDLNAT1'), 0);
    trailer.set(new TextEncoder().encode('CSDLNAT1'), 40);
    dv.setBigUint64(8, BigInt(com.length), true);
    dv.setBigUint64(16, BigInt(native.length), true);
    dv.setBigUint64(24, BigInt(com.length + native.length), true);
    dv.setBigUint64(32, BigInt(dylib.length), true);
    const out = new Uint8Array(com.length + native.length + dylib.length + 48);
    out.set(com, 0); out.set(native, com.length); out.set(dylib, com.length + native.length);
    out.set(trailer, com.length + native.length + dylib.length);
    return out;
  } catch (e) {
    log += `\n(No native macOS copy of the program was added, so SDL3 will not work on Intel Macs: ${e.message})\n`;
    return com;
  }
}

// Dynamic SDL3: the shared libraries go in the downloads, next to the program.
function addSdlLibraries(files) {
  for (const f of sdlExtraFiles) files.push({name: f.name, kind: f.kind, bytes: readFile(f.from.replace(/^\//, ''))});
}

// The DOS part of "Cosmopolitan fat + DOS": the same C sources, DJGPP's library, one program.exe with CWSDSTUB.EXE in front. C++ sources
// leave the DOS file out, with a note in the log (the Cosmopolitan file is still made).
async function buildDosPart(msg, target, sources, includeDirs, anyCxx) {
  const dos = TARGETS.find(t => t.id === target.dosPart);
  if (anyCxx) { log += '\n(No DOS program: the DOS target builds C only.)\n'; return []; }
  try {
    await loadSysroots(dos.sysroots);
    const usesSdl = msg.files.some(f => f.build && SOURCE_LANG[extOf(f.path)] && /#\s*include\s*[<"]SDL3\//.test(new TextDecoder().decode(f.bytes)));
    if (usesSdl) await loadSysroots(dos.sdl);
    api.memfs.addDirectory('obj/dos/');
    const objs = [];
    for (const file of sources) {
      const obj = `obj/dos/${flatName(file.path)}.o`;
      await compileHosted(dos, `${WORK}/${file.path}`, obj, 'c', includeDirs, msg.warn || []);
      objs.push(obj);
    }
    // The linker options box is written for the Cosmopolitan parts (-lpthread, -ldl ...): DJGPP's ld does not get them.
    const savedLinkArgs = userLinkArgs; userLinkArgs = [];
    let exe;
    try { exe = await linkHosted(dos, objs, false, 'program.exe', usesSdl ? ['-lSDL3', '-lm'] : [], false); }
    finally { userLinkArgs = savedLinkArgs; }
    return [{name: 'program.exe', kind: '32-bit DOS program (DJGPP; CWSDSTUB.EXE, with the DPMI host, is in front of it)', bytes: readFile(exe)}];
  } catch (e) {
    log += `\n(No DOS program was made: ${e.message})\n`;
    return [];
  }
}

async function buildCosmoFat(msg, target) {
  await loadSysroots(target.sysroots);
  syncProject(msg.files);
  const sources = msg.files.filter(f => f.build && SOURCE_LANG[extOf(f.path)]);
  if (msg.files.some(f => f.build && /\.(o|a)$/.test(f.path))) {
    throw new Error('A fat build compiles the sources for both architectures, so it cannot link prebuilt .o or .a files.');
  }
  if (!sources.length) {
    throw new Error('Nothing to build: add a .c or .cpp file, and make sure it is part of the build (files shown dimmed in the Explorer are left out).');
  }
  const incDirs = new Set([`/${WORK}`]);
  for (const f of msg.files) {
    const parts = f.path.split('/');
    for (let i = 0; i < parts.length - 1; ++i) {
      if (parts[i] === 'include' || parts[i] === 'inc') incDirs.add(`/${WORK}/${parts.slice(0, i + 1).join('/')}`);
    }
  }
  const includeDirs = [...incDirs];
  const anyCxx = sources.some(f => SOURCE_LANG[extOf(f.path)] === 'c++');
  const sdl = await loadSdl(target, msg.files, true);
  const files = [];
  for (const id of target.parts) {
    const part = TARGETS.find(t => t.id === id);
    api.memfs.addDirectory(`obj/${part.arch}/`);
    const objs = [];
    for (const file of sources) {
      const lang = SOURCE_LANG[extOf(file.path)];
      const obj = `obj/${part.arch}/${flatName(file.path)}.o`;
      await compileHosted(part, `${WORK}/${file.path}`, obj, lang, includeDirs, msg.warn || [], !!msg.lint);
      if (!msg.lint) objs.push(obj);
    }
    if (msg.lint) continue;
    await linkHosted(part, objs, anyCxx, undefined, sdl || [], true);  // leaves program.com.dbg and program.aarch64.elf behind
  }
  if (msg.lint) return {files: [], ran: false, linted: true};
  const dosFiles = target.dosPart ? await buildDosPart(msg, target, sources, includeDirs, anyCxx) : [];
  const lib = '/sysroots/cosmo-ape/lib';
  // The DOS program goes on the end: the program, then a 48 byte trailer, "CDOSNAT1", offset and size (64 bit little endian each), 16 unused
  // bytes, "CDOSNAT1". The macOS copy, when there is one, is added after it and its trailer stays the last thing in the file.
  const dosExe = dosFiles.find(f => f.name === 'program.exe');
  const link = async (loaders, ...flags) => {
    await tool('apelink', 'apelink', '-V', '-1', '-s', ...flags, '-l', loaders.x86, '-l', loaders.arm, '-M', loaders.m1, '-o', 'program.fat.com', 'program.com.dbg', 'program.aarch64.elf');
    const fat = readFile('program.fat.com');
    if (!sniff(fat, 'coff')) throw new Error('apelink did not produce a valid executable');
    let out = new Uint8Array(fat);
    if (dosExe) {
      const image = new Uint8Array(dosExe.bytes), t = out.length, enc = new TextEncoder();
      const joined = new Uint8Array(t + image.length + 48), dv = new DataView(joined.buffer);
      joined.set(out, 0); joined.set(image, t);
      joined.set(enc.encode('CDOSNAT1'), t + image.length); joined.set(enc.encode('CDOSNAT1'), t + image.length + 40);
      dv.setBigUint64(t + image.length + 8, BigInt(t), true); dv.setBigUint64(t + image.length + 16, BigInt(image.length), true);
      out = joined;
    }
    if (sdl) out = await withMacPayload(out, sources, includeDirs, anyCxx);
    return out;
  };
  let bytes = null, dosAlone = false;
  // DOS runs the file by itself, with the original APE magic MZqFpD=' kept (apestub.js apeDosHeaderKeepMagic: only data fields of the header change, the
  // stub goes into the zero padding; docs/DOS_IN_APE.md). If anything does not fit, the plain APE file is made (APEDOS.EXE runs it).
  if (dosExe && msg.dosInCom && typeof apeDosHeaderKeepMagic === 'function') {
    try {
      const plain = await link({x86: `${lib}/ape-x86_64.elf`, arm: `${lib}/ape-aarch64.elf`, m1: `${lib}/ape-m1.c`});
      bytes = plain.buffer;
      const made = apeDosHeaderKeepMagic(plain);
      if (made) { bytes = made.buffer; dosAlone = true; }
    } catch (e) { log += `\n(DOS cannot start program.com by itself, use APEDOS.EXE: ${e.message})\n`; }
  }
  if (!bytes) bytes = (await link({x86: `${lib}/ape-x86_64.elf`, arm: `${lib}/ape-aarch64.elf`, m1: `${lib}/ape-m1.c`})).buffer;
  const shellFixed = !dosAlone && apeShellFirstLine(new Uint8Array(bytes));   // in place; DOS needs its header fields
  files.push({name: 'program.com', kind: dosAlone ? 'Cosmopolitan fat executable (x86-64, ARM64 and DOS: DOS runs it by itself, with the 32-bit DOS program at its end)' : dosExe ? 'Cosmopolitan fat executable (x86-64 and ARM64, with the DOS program at its end: run it on DOS with APEDOS.EXE)' : 'Cosmopolitan fat executable (x86-64 and ARM64)', bytes, primary: true});
  files.push(...dosFiles);
  if (!shellFixed) await cosmoUnixElf(files);
  for (const f of target.extraFiles || []) files.push({name: f.name, kind: f.kind, bytes: readFile(f.from.replace(/^\//, ''))});
  addSdlLibraries(files);
  linkerOutputs(files);
  if (msg.keepElf) {  // for debugging the toolchain
    files.push({name: 'program.com.dbg', kind: 'x86-64 ELF', bytes: readFile('program.com.dbg')});
    files.push({name: 'program.aarch64.elf', kind: 'ARM64 ELF', bytes: readFile('program.aarch64.elf')});
  }
  // The decompiler reads the two ELF files (they have the symbols; the joined file is a shell script, a PE and a Mach-O at once).
  return {files, ran: false, images: [{label: 'x86-64', bytes: readFile('program.com.dbg')}, {label: 'ARM64', bytes: readFile('program.aarch64.elf')}]};
}

// The LibreSprite pixel editor (libresprite.xz, built from https://github.com/LibreSprite/LibreSprite for wasm32-wasip1;
// see build/libresprite-wasi). It needs JSPI (it has its own blocking event loop) and runs until it is closed or stopped.
let editorDataLoaded = false;
// Converting an image file: LibreSprite in batch mode (no window), reading the project's file and writing the new format.
let convertMode = false;
async function convertRequest(msg) {
  await api.ready;
  if (!editorDataLoaded) { await api.untar(api.memfs, 'libresprite-data.tar'); editorDataLoaded = true; }
  // (the input keeps its own name: raw files carry their size in it)
  const input = `convert_in_${(msg.name || 'file.' + msg.from).replace(/[^A-Za-z0-9._-]/g, '_')}`;
  api.memfs.addDirectory(`${WORK}/`);
  api.memfs.addFile(`${WORK}/${input}`, new Uint8Array(msg.bytes));
  writtenPaths.add(`${WORK}/${input}`);
  const module = await api.getModule('libresprite');
  const run = async output => {
    try { api.memfs.removeFile(`${WORK}/${output}`); } catch (e) {}
    outputMode = 'capture';
    programOutput = '';
    convertMode = true;
    try {
      await api.run(module, 'libresprite', '--batch', `/${WORK}/${input}`, '--save-as', `/${WORK}/${output}`);
    } catch (e) {
      if (!/exited with code 0/.test(e.message)) programOutput += `\n${e.message}`;
    } finally {
      convertMode = false;
      outputMode = 'log';
    }
    let bytes = null;
    try { bytes = readFile(`${WORK}/${output}`); } catch (e) {}
    try { api.memfs.removeFile(`${WORK}/${output}`); } catch (e) {}
    return bytes && bytes.byteLength ? bytes : null;
  };
  const bytes = await run(`convert_out.${msg.to}`);
  let width = 0, height = 0;
  if (bytes && /^(raw|rgb|rgba|gray)$/.test(msg.to)) {   // no header in these: find the size with a PNG of the same picture
    const png = await run('convert_size.png');
    if (png) { const dv = new DataView(png); width = dv.getUint32(16); height = dv.getUint32(20); }
  }
  api.memfs.removeFile(`${WORK}/${input}`); writtenPaths.delete(`${WORK}/${input}`);
  if (!bytes) {
    const why = programOutput.split('\n').filter(l => /error|can't|cannot|not support|must|is/i.test(l)).slice(-3).join(' ');
    throw new Error(`LibreSprite could not write a .${msg.to} file${why ? ': ' + why : ''}`);
  }
  return {files: [], bytes, width, height};
}
async function runEditor(msg) {
  await api.ready;
  outputMode = 'stream';
  if (currentApp) { currentApp.allowRequestAnimationFrame = false; currentApp = null; }
  canvasNoticed = false;
  if (!editorDataLoaded) { await api.untar(api.memfs, 'libresprite-data.tar'); editorDataLoaded = true; }
  syncProject(msg.files || []);
  const module = await api.getModule('libresprite');
  const args = msg.open ? [`/${WORK}/${msg.open}`] : [];
  let exitCode = 0, runError = null;
  try {
    await api.run(module, 'libresprite', ...args);
  } catch (e) {
    const m = /exited with code (\d+)/.exec(e.message);
    if (m) exitCode = +m[1]; else runError = e.message;
  }
  // Hand back what is in the project folder now (the editor saves into it).
  const files = [];
  for (const file of msg.files || []) {
    try { files.push({path: file.path, bytes: readFile(`${WORK}/${file.path}`)}); } catch (e) {}
  }
  if (msg.open) { try { if (!files.some(f => f.path === msg.open)) files.push({path: msg.open, bytes: readFile(`${WORK}/${msg.open}`)}); } catch (e) {} }
  return {files, exitCode, runError};
}

// Decompiles one function of a built executable with Ghidra's decompiler (ghidra_decompiler2.xz, ghidra-specs.tar.xz; see
// build/make_ghidra_decompiler_wasm.sh and ghidra.js). The processor specifications are unpacked into /Processors once.
let ghidraDecompiler = null, ghidraProcessors = null;
async function decompileRequest(msg) {
  await api.ready;
  outputMode = 'log';
  if (!ghidraDecompiler) ghidraDecompiler = await Ghidra.Decompiler.create(await api.getModule('ghidra_decompiler2'));
  if (!ghidraProcessors) {
    await api.untar(api.memfs, 'ghidra-specs.tar');
    ghidraProcessors = JSON.parse(new TextDecoder().decode(api.memfs.getFileContents('Processors/processors.json')));
  }
  const info = Ghidra.parseExecutable(new Uint8Array(msg.bytes));
  const proc = ghidraProcessors.find(p => p.id === info.arch);
  if (!proc) throw new Error(`The decompiler files for ${info.arch} are not included.`);
  const compiler = proc.compilers.find(c => info.compilers.includes(c.id)) || proc.compilers[0];
  const read = path => api.memfs.getFileContents(path);
  const spec = {sla: new Uint8Array(read(proc.sla)).slice(), pspec: new TextDecoder().decode(read(proc.pspec)), cspec: new TextDecoder().decode(read(compiler.spec))};
  const c = ghidraDecompiler.decompile(Ghidra.imageXml(info), spec, msg.func);
  return {files: [], text: c, arch: info.arch, compiler: compiler.id};
}

// ---- Pause and breakpoints ---------------------------------------------------------------------------------
// A program that is run with "Debugging" on is built with line tables and rewritten (wasmdebug.js): it calls check() at the lines that have a
// breakpoint and at every function and loop of the project's own code, and pause() when check() says 1. The page talks to these through
// messages that are handled outside the queue of requests (see onmessage): {id: 'debug', op: 'pause' | 'resume' | 'breakpoints'}.
const debug = {sites: [], active: new Set(), pauseRequested: false, counter: 0, lastYield: 0, resume: null};
const yieldChannel = new MessageChannel();
const yieldToPage = () => new Promise(resolve => { yieldChannel.port1.onmessage = () => resolve(); yieldChannel.port2.postMessage(0); });

async function waitHere(reason, site) {
  self.postMessage({id: 'debug-paused', reason, path: site.path, line: site.line});
  await new Promise(resolve => { debug.resume = resolve; });
  debug.resume = null;
  debug.lastYield = performance.now();
  self.postMessage({id: 'debug-resumed'});
}

const debugHooks = {
  check(id) {
    const site = debug.sites[id];
    if (!site) return 0;
    if (site.kind === 'breakpoint') return debug.active.has(`${site.path}:${site.line}`) ? 1 : 0;
    if (debug.pauseRequested) return 1;
    if ((++debug.counter & 0xfff) !== 0) return 0;
    return performance.now() - debug.lastYield > 10 ? 1 : 0;   // time to let the page's messages through
  },
  async pause(id) {
    const site = debug.sites[id];
    if (!site) return;
    if (site.kind === 'breakpoint') { await waitHere('breakpoint', site); return; }
    if (!debug.pauseRequested) {
      await yieldToPage();
      debug.lastYield = performance.now();
      if (!debug.pauseRequested) return;
    }
    debug.pauseRequested = false;
    await waitHere('pause', site);
  },
};

function debugMessage(data) {
  if (data.op === 'pause') debug.pauseRequested = true;
  else if (data.op === 'resume') { debug.pauseRequested = false; if (debug.resume) debug.resume(); }
  else if (data.op === 'breakpoints') debug.active = new Set(data.lines.map(b => `${b.path}:${b.line}`));
}

// Headers are found from the project root and from any folder named include/inc.
function includeDirsFor(projectFiles) {
  const incDirs = new Set([`/${WORK}`]);
  for (const f of projectFiles) {
    const parts = f.path.split('/');
    for (let i = 0; i < parts.length - 1; ++i) {
      if (parts[i] === 'include' || parts[i] === 'inc') incDirs.add(`/${WORK}/${parts.slice(0, i + 1).join('/')}`);
    }
  }
  return [...incDirs];
}

// Questions to clang for the editor (see cppservice.js): code completion at a position, the overloads of the call at a position (both are what
// clang -code-completion-at prints), and the type of expressions (the file comes with probe statements whose error messages name the types).
// msg: path, lang, text (the file as it is in the editor, probes in it), line, col, files (the project), exceptions, wasm3, compilerFlags.
// clang-tidy over the project's source files (clang-tidy.wasm). The compiler's own settings are turned into driver flags: the same include
// folders, sysroot headers, language standard and exception mode as a build. With msg.fix the fixes it makes are applied to the copies in this
// file system and the changed files go back to the page (it keeps the originals, so the change is one step to undo).
async function tidyProject(msg) {
  const target = TARGETS.find(t => t.id === 'wasi');
  setUserLinkArgs(msg, target);
  await api.ready;
  outputMode = 'log';
  const dec = new TextDecoder();
  const sjlj = msg.files.some(f => f.build && SOURCE_LANG[extOf(f.path)] && /\b(?:sig)?(?:set|long)jmp\b/.test(dec.decode(new Uint8Array(f.bytes))));
  const exceptions = msg.exceptions || (sjlj ? 'exnref' : undefined);
  if (exceptions) await loadWasiEh();
  syncProject(msg.files);
  const sources = msg.files.filter(f => f.build && SOURCE_LANG[extOf(f.path)]);
  if (!sources.length) throw new Error('Nothing to check: add a .c or .cpp file, and make sure it is part of the build.');
  const module = await api.getModule('clang-tidy');
  const changed = [];
  for (const file of sources) {
    const lang = SOURCE_LANG[extOf(file.path)];
    const input = `${WORK}/${file.path}`;
    const cc1 = api.compileArgs({input, obj: 'obj/tidy.o', lang, opt: '0', includes: includeDirsFor(msg.files), exceptions, sjlj, wasm3: msg.wasm3,
                                 warn: [], lint: true, extraArgs: compilerArgsFor(lang), noExceptions: noEhFlag()});
    const drv = [];
    for (let i = 1; i < cc1.length; i++) {
      const a = cc1[i];
      if (a === '-internal-isystem') drv.push('-isystem', cc1[++i]);
      else if (a === '-I') drv.push('-I', cc1[++i]);
      else if (/^-D/.test(a) || /^-std=/.test(a) || a === '-fcxx-exceptions' || a === '-fexceptions') drv.push(a);
    }
    const args = [...(msg.checks ? [`-checks=${msg.checks}`] : []), `--header-filter=^/${WORK}/`, ...(msg.fix ? ['--fix'] : []),
                  `/${input}`, '--', '--target=wasm32-wasip1', '-nostdinc', '-nostdinc++', '-x', lang === 'c++' ? 'c++' : 'c', ...drv];
    try { await api.run(module, 'clang-tidy', ...args); } catch (e) { /* it exits with 1 when it finds errors; the log has what it said */ }
    if (msg.fix) {
      const now = new Uint8Array(readFile(input));
      const before = new Uint8Array(file.bytes);
      if (now.length !== before.length || now.some((b, i) => b !== before[i])) changed.push({path: file.path, bytes: now});
    }
  }
  return {files: [], tidied: true, changed};
}

async function queryProject(msg) {
  const target = TARGETS.find(t => t.id === 'wasi');
  setUserLinkArgs(msg, target);
  await api.ready;
  outputMode = 'log';
  const dec = new TextDecoder();
  const sjlj = msg.files.some(f => f.build && SOURCE_LANG[extOf(f.path)] && /\b(?:sig)?(?:set|long)jmp\b/.test(dec.decode(new Uint8Array(f.bytes))));
  const exceptions = msg.exceptions || (sjlj ? 'exnref' : undefined);
  if (exceptions) await loadWasiEh();
  syncProject(msg.files);
  const input = `${WORK}/${msg.path}`;
  if (typeof msg.text === 'string') api.memfs.addFile(input, new TextEncoder().encode(msg.text));
  const lang = msg.lang === 'c' ? 'c' : 'c++';
  const args = api.compileArgs({input, obj: 'obj/query.o', lang, opt: '0', includes: includeDirsFor(msg.files), exceptions, sjlj, wasm3: msg.wasm3,
                                warn: [], lint: true, extraArgs: compilerArgsFor(lang), noExceptions: noEhFlag()});
  const at = args.lastIndexOf('-x');
  const extra = ['-fmessage-length=0'];
  if (msg.line) extra.push(`-code-completion-at=${input}:${msg.line}:${msg.col}`, '-code-completion-brief-comments');
  const clang = await api.getModule('clang');
  try {
    await api.run(clang, 'clang', ...args.slice(0, at), ...extra, ...args.slice(at));
  } catch (e) { /* errors in the code (or an exit after the completion list): the log has what was asked */ }
  return {files: [], queried: true};
}

async function buildProject(msg) {
  const target = TARGETS.find(t => t.id === msg.target);
  setUserLinkArgs(msg, target);
  await api.ready;
  outputMode = 'log';
  // A previous program that is still animating must stop first.
  if (currentApp) {
    currentApp.allowRequestAnimationFrame = false;
    currentApp = null;
  }
  canvasNoticed = false;
  if (target.parts) return buildCosmoFat(msg, target);
  if (target.sysroots) await loadSysroots(target.sysroots);
  const sdl = await loadSdl(target, msg.files, msg.sdlDynamic);
  // A program that uses setjmp/longjmp needs the exception handling libraries and flags (wasm has no other way to unwind the stack).
  const dec = new TextDecoder();
  const sjlj = target.kind === 'wasi' && msg.files.some(f => f.build && SOURCE_LANG[extOf(f.path)] && /\b(?:sig)?(?:set|long)jmp\b/.test(dec.decode(new Uint8Array(f.bytes))));
  const exceptions = target.kind === 'wasi' ? (msg.exceptions || (sjlj ? 'exnref' : undefined)) : undefined;
  if (exceptions) await loadWasiEh();
  syncProject(msg.files);

  const sources = msg.files.filter(f => f.build && SOURCE_LANG[extOf(f.path)]);
  const prebuilt = msg.files.filter(f => f.build && /\.(o|a)$/.test(f.path));
  if (sources.length + prebuilt.length === 0) {
    throw new Error('Nothing to build: add a .c or .cpp file, and make sure it is part of the build (files shown dimmed in the Explorer are left out).');
  }

  const includeDirs = includeDirsFor(msg.files);
  const files = [];
  const objs = [];
  let anyCxx = false;
  // Run with pause and breakpoints (see above): line tables in the objects, the two imports, and no optimization when there are breakpoints
  // (unless the compiler options say -O), so that the lines of the program are the lines that run.
  const debugging = !!(msg.debug && msg.run && target.kind === 'wasi' && typeof WebAssembly.Suspending === 'function');
  const breakpoints = debugging ? (msg.breakpoints || []) : [];
  const debugArgs = debugging ? ['-debug-info-kind=line-tables-only', '-dwarf-version=5'] : [];
  const debugOpt = breakpoints.length && !userCompile.tokens.some(a => /^-O/.test(a)) ? '0' : undefined;
  let lintError = null;   // (a check goes on to the other files after one has errors, so that every file gets its squiggles)
  for (const file of sources) {
    const lang = SOURCE_LANG[extOf(file.path)];
    anyCxx = anyCxx || lang === 'c++';
    const input = `${WORK}/${file.path}`;
    const obj = `obj/${flatName(file.path)}.o`;
    if (target.kind === 'wasi') {
      try {
        await api.compile({input, contents: new Uint8Array(file.bytes), obj, lang,
                           includes: includeDirs, exceptions, sjlj, wasm3: msg.wasm3, opt: debugOpt,
                           warn: msg.warn, lint: msg.lint || !!msg.analyze, analyze: msg.analyze, hardening: msg.hardening, extraArgs: [...debugArgs, ...(msg.analyze ? ['-fmessage-length=0'] : []), ...(msg.fixits ? ['-fdiagnostics-parseable-fixits'] : []), ...compilerArgsFor(lang)], noExceptions: noEhFlag()});
      } catch (e) {
        if (!msg.lint && !msg.analyze) throw e;
        lintError = lintError || e;
        continue;
      }
    } else {
      await compileHosted(target, input, obj, lang, includeDirs, msg.warn || [], !!msg.lint);
    }
    if (msg.lint || msg.analyze) continue;
    objs.push(obj);
    files.push({name: `${flatName(file.path).replace(/\.[^.]*$/, '')}.o`,
                kind: `object file for ${target.triple}`, bytes: readFile(obj)});
  }
  if (msg.lint || msg.analyze) {
    if (lintError && !msg.analyze) throw lintError;
    return {files: [], ran: false, linted: true};
  }
  if (debugging) {
    await api.compile({input: 'vibe_stub.c', contents: new TextEncoder().encode(WasmDebug.debugStubSource), obj: 'obj/vibe_stub.o', lang: 'c', opt: '0', includes: [], wasm3: msg.wasm3});
    objs.push('obj/vibe_stub.o');
  }
  const inputs = [...objs, ...prebuilt.map(f => `${WORK}/${f.path}`)];
  if (!anyCxx) anyCxx = prebuilt.length > 0;  // Prebuilt code may need libc++.

  if (target.kind === 'obj' || msg.compileOnly) return {files, ran: false};

  if (target.kind === 'wasi') {
    await api.link(inputs, 'program.wasm',
                   {exceptions, sjlj, extraArgs: [...(sdl ? [...sdl, '-lwasi-emulated-signal', '-lwasi-emulated-process-clocks'] : []), ...userLinkArgs]});
    const bytes = readFile('program.wasm');
    files.push({name: 'program.wasm', kind: 'WebAssembly program', bytes});
    linkerOutputs(files);
    const features = WasmFeatures.used(bytes);
    if (!msg.run) return {files, ran: false, features};

    // Run it. Output goes to the page as it's written.
    api.memfs.setStdinStr(msg.stdin || '');
    outputMode = 'stream';
    let exitCode = 0;
    let runError = null;
    let runBytes = bytes;
    if (debugging) {
      // (the line tables have to be in the program: if they are not, or it cannot be rewritten, it runs as it is, and the page is told)
      try {
        const result = WasmDebug.instrument(new Uint8Array(bytes), {projectPaths: sources.map(f => f.path), breakpoints, pause: true});
        runBytes = result.bytes;
        debug.sites = result.sites;
        debug.active = new Set(breakpoints.map(b => `${b.path}:${b.line}`));
        debug.pauseRequested = false;
        debug.counter = 0;
        debug.lastYield = performance.now();
        self.postMessage({id: 'debug-built', bound: result.bound, unbound: result.unbound, optimized: debugOpt === '0', instrumented: result.instrumented});
        API.debugHooks = result.instrumented ? debugHooks : null;
      } catch (e) {
        self.postMessage({id: 'debug-built', failed: e.message, bound: [], unbound: breakpoints});
        runBytes = bytes;
      }
    }
    try {
      // (the project's files are the program's root and working directory, like a folder it was started in)
      currentApp = await api.runIsolated(await WebAssembly.compile(runBytes), msg.files.map(f => ({path: f.path, bytes: new Uint8Array(f.bytes)})), 'program.wasm');
    } catch (e) {
      const m = /exited with code (\d+)/.exec(e.message);
      if (m) exitCode = +m[1]; else runError = e.message;
    } finally {
      API.debugHooks = null;
      debug.sites = [];
    }
    return {files, ran: true, exitCode, runError, animating: !!currentApp, features};
  }

  const exe = await linkHosted(target, inputs, anyCxx, undefined, sdl || [], false, !!(sdl && msg.sdlDynamic && target.os === 'linux' && target.sdlDyn));
  let exeBytes = readFile(exe);
  if (sdl && target.os === 'cosmo' && target.arch === 'x86_64') {
    exeBytes = (await withMacPayload(new Uint8Array(exeBytes), sources, includeDirs, anyCxx)).buffer;
  }
  files.push({name: exe, kind: `${target.label} executable`, bytes: exeBytes, primary: true});
  if (target.os === 'cosmo' && target.arch === 'x86_64' && !cosmoShellFixed) await cosmoUnixElf(files);
  for (const f of target.extraFiles || []) files.push({name: f.name, kind: f.kind, bytes: readFile(f.from.replace(/^\//, ''))});
  addSdlLibraries(files);
  linkerOutputs(files);
  // Cosmopolitan x86-64: the .com is an "actually portable executable"; the decompiler reads the ELF it was made from.
  if (target.os === 'cosmo' && target.arch === 'x86_64') return {files, ran: false, images: [{label: 'x86-64', bytes: readFile('program.com.dbg')}]};
  return {files, ran: false};
}

// Runs a WebAssembly (WASI) program a Makefile built, in a file system of its own: msg.files are at its root, msg.args its arguments, msg.stdin its input.
// What comes back: its output, its exit code, and the files named in msg.wanted as the program left them.
async function execProgram(msg) {
  await api.ready;
  programOutput = ''; outputMode = 'capture';
  const quiet = api.quiet; api.quiet = true;
  api.memfs.setStdinStr(msg.stdin || '');
  let exitCode = 0;
  try {
    await api.runIsolated(await WebAssembly.compile(msg.wasm), msg.files.map(f => ({path: f.path, bytes: new Uint8Array(f.bytes)})), ...msg.args);
  } catch (e) {
    const m = /exited with code (\d+)/.exec(e.message);
    if (m) exitCode = +m[1]; else { programOutput += `${e.message}\n`; exitCode = 1; }
  } finally { outputMode = 'log'; api.quiet = quiet; }
  const files = [];
  for (const path of msg.wanted || []) { try { files.push({name: path, bytes: api.lastIsolated.getFileContents(path).slice().buffer}); } catch (e) { /* not written */ } }
  return {files, output: programOutput.replace(/^> [^\n]*\n/, ''), exitCode};
}

// The link command a build for msg.target would run, with placeholders for the object files and libraries.
async function linkPreview(msg) {
  const target = TARGETS.find(t => t.id === msg.target);
  setUserLinkArgs(msg, target);
  let command;
  if (target.kind === 'wasi') {
    await api.ready;
    const eh = target.kind === 'wasi' ? msg.exceptions : undefined;
    command = api.linkArgs(['<object files>'], 'program.wasm',
        {exceptions: eh, cxx: msg.cxx, extraArgs: [...(msg.sdl ? ['<SDL3 library>', '-lwasi-emulated-signal', '-lwasi-emulated-process-clocks'] : []), ...userLinkArgs]}).join(' ');
  } else if (target.kind === 'obj') {
    command = '(this target only compiles: no link step)';
  } else {
    dryRun = true;
    dryLog.length = 0;
    try {
      const libs = msg.sdl ? (target.parts ? ['<SDL3 library>'] : sdlLinkLibs(target, msg.sdlDynamic, false)) : [];
      if (target.parts) {
        for (const id of target.parts) await linkHosted(TARGETS.find(t => t.id === id), ['<object files>'], !!msg.cxx, undefined, libs, true);
        dryLog.push('apelink -V -1 -s -l ape-x86_64.elf -l ape-aarch64.elf -M ape-m1.c -o program.com program.com.dbg program.aarch64.elf');
      } else {
        await linkHosted(target, ['<object files>'], !!msg.cxx, undefined, libs, false, !!(msg.sdl && msg.sdlDynamic && target.os === 'linux' && target.sdlDyn));
      }
      command = dryLog.join('\n');
    } finally {
      dryRun = false;
    }
  }
  return {files: [], command};
}

// The compile command for one source file, for the Compiler panel.
async function compilePreview(msg) {
  const target = TARGETS.find(t => t.id === msg.target);
  setUserLinkArgs(msg, target);
  const path = msg.path || 'main.cpp';
  const lang = SOURCE_LANG[extOf(path)] || 'c++';
  if (lang === 'assembler') return {files: [], command: '(assembly files are assembled with clang -cc1as; the compiler options do not apply)'};
  let command;
  if (target.kind === 'wasi') {
    await api.ready;
    command = ['clang', ...api.compileArgs({input: `${WORK}/${path}`, obj: 'obj/main.o', lang, includes: [`/${WORK}`],
        exceptions: lang === 'c++' ? msg.exceptions : undefined, wasm3: msg.wasm3, warn: msg.warn,
        extraArgs: compilerArgsFor(lang), noExceptions: noEhFlag()})].join(' ');
  } else {
    dryRun = true;
    dryLog.length = 0;
    try {
      await compileHosted(target.parts ? TARGETS.find(t => t.id === target.parts[0]) : target, `${WORK}/${path}`, 'obj/main.o', lang, [`/${WORK}`], msg.warn || []);
      command = dryLog.join('\n');
    } finally {
      dryRun = false;
    }
  }
  return {files: [], command};
}

// Reformats one file with clang-format (clang-format.wasm). |config| is the text
// of a project's .clang-format file, used instead of |style| when present.
// |lines| is an optional 'first:last' range.
async function formatCode(msg) {
  await api.ready;
  const dir = 'fmt';
  api.memfs.addDirectory(`${dir}/`);
  api.memfs.addFile(`${dir}/${msg.name}`, new TextEncoder().encode(msg.text));
  if (msg.config) api.memfs.addFile(`${dir}/.clang-format`, new TextEncoder().encode(msg.config));
  programOutput = '';
  outputMode = 'capture';
  try {
    await tool('clang-format', 'clang-format', `-style=${msg.config ? 'file' : msg.style || 'LLVM'}`,
               ...(msg.lines ? [`-lines=${msg.lines}`] : []), `/${dir}/${msg.name}`);
  } catch (e) {
    // clang-format's complaints (for example about a bad .clang-format) went to the capture.
    const said = programOutput.split('\n').filter(l => l.trim() && !l.startsWith('> ')).join('\n');
    throw new Error(said || e.message);
  } finally {
    outputMode = 'log';
  }
  // api.run prints "> clang-format ..." first and a newline after the program's output.
  const marker = programOutput.indexOf('> clang-format ');  // (module-fetch messages may come before it)
  const out = programOutput.slice(programOutput.indexOf('\n', marker) + 1, -1);
  return {files: [], formatted: out};
}

// Requests run one at a time: they share the file system and the log, so a
// format request must not overlap a prefetch or a build.
let liveApp = null;   // the program that was started last (see App's constructor in shared.js)
function onAppCreated(app) { liveApp = app; if (typeof convertMode !== 'undefined' && convertMode) app.environ.SDL_VIDEODRIVER = 'canvas'; }
let queue = Promise.resolve();
self.onmessage = event => {
  const {id} = event.data;
  if (id === 'postCanvas') {
    canvas = event.data.canvas;
    ctx2d = canvas.getContext('2d');
    return;
  }
  if (id === 'stopAnimation') {
    if (currentApp) currentApp.allowRequestAnimationFrame = false;
    currentApp = null;
    if (liveApp) { liveApp.allowRequestAnimationFrame = false; liveApp.stopped = true; }   // a program waiting in a sleep ends
    return;
  }
  if (id === 'editorFiles') {   // the files of a running editor as they are now (not queued behind it)
    const files = [];
    for (const path of event.data.paths) { try { files.push({path, bytes: readFile(`${WORK}/${path}`)}); } catch (e) {} }
    self.postMessage({id: 'editor-files', files, requestId: event.data.requestId}, files.map(f => f.bytes));
    return;
  }
  if (id === 'debug') { debugMessage(event.data); return; }   // pause, resume and breakpoint changes reach a program that is running
  if (id === 'input') {   // mouse and keyboard events for the running program; not queued behind requests
    if (liveApp && !liveApp.stopped) {
      liveApp.eventQueue.push(event.data.event);
      if (liveApp.eventQueue.length > 500) liveApp.eventQueue.shift();
    }
    return;
  }
  queue = queue.then(() => handleRequest(event)).catch(() => {});
};

async function handleRequest(event) {
  const {id, requestId} = event.data;
  log = '';
  userLinkArgs = [];  // only project builds and link previews add their own (see setUserLinkArgs)
  userCompile = {tokens: [], paths: new Set()};
  const transfer = [];
  let result;
  try {
    if (id === 'prefetch') {
      // Download and unpack a target's sysroot ahead of a build.
      const target = TARGETS.find(t => t.id === event.data.target);
      if (target.sysroots) await loadSysroots(target.sysroots);
      if (event.data.exceptions && target.kind === 'wasi') await loadWasiEh();
      result = {files: []};
    } else if (id === 'build') {
      const target = TARGETS.find(t => t.id === event.data.target);
      result = await build(target, event.data.source, event.data.lang, event.data.stdin);
    } else if (id === 'convert') {
      result = await convertRequest(event.data);
    } else if (id === 'decompile') {
      result = await decompileRequest(event.data);
    } else if (id === 'editor') {
      result = await runEditor(event.data);
    } else if (id === 'project') {
      result = await buildProject(event.data);
    } else if (id === 'exec') {
      result = await execProgram(event.data);
    } else if (id === 'query') {
      result = await queryProject(event.data);
    } else if (id === 'tidy') {
      result = await tidyProject(event.data);
    } else if (id === 'compilepreview') {
      result = await compilePreview(event.data);
    } else if (id === 'linkpreview') {
      result = await linkPreview(event.data);
    } else if (id === 'format') {
      result = await formatCode(event.data);
    } else if (id === 'assemble6502') {
      result = await assemble6502(event.data.source);
    }
    for (const file of result.files) transfer.push(file.bytes);
    result.ok = true;
  } catch (e) {
    result = {ok: false, files: [], message: e.message, stack: e.stack};
  }
  result.id = 'result';
  result.requestId = requestId;
  result.log = log;
  self.postMessage(result, transfer);

}
