// Experimental targets: only in the experimental build of the site (build/package_experimental.sh). The normal site has no
// experimental/ folder (.gitattributes keeps it out of `git archive`), and the page and its worker go on without this file.
//
//   Mac OS X 10.4+ Intel 32-bit   clang (as for the other targets) to assembly, stubifyI386 below, clang's assembler, and
//                                 Apple's classic ld (cctools-921) as WebAssembly. C only. build/ld-classic/README.md.
//   Mac OS X 10.3+ / 10.4+ PowerPC  GCC 14.2's cc1 and cc1plus as WebAssembly, Apple's PowerPC assembler (cctools-port 921)
//                                 and the classic ld. C and C++ (libstdc++). build/ppc-darwin/README.md.
//   Linux OpenRISC                GCC 14.2's cc1 and cc1plus, GNU as and ld (binutils 2.42), all WebAssembly, musl 1.2.5.
//                                 C and C++, static programs. build/openrisc/README.md.
//
// Each target carries its own compile and link steps (compileHosted and linkHosted in targets_worker.js call them), which
// use the worker's tool(), readFile() and api. Their tools and sysroots are files of experimental/, fetched like the others
// (getModule('experimental/<tool>') reads experimental/<tool>.xz; sysroot 'experimental/<name>' is
// experimental/sysroot-<name>.tar.xz, unpacked under /sysroots/<name>).

// stubify.py (build/ld-classic) in JavaScript: rewrites clang's i386 Mach-O assembly so Apple's classic ld can link it.
// Calls to symbols the file does not define go through local stubs and non-lazy pointers, weak definitions go into coalesced
// sections, 16-byte literals become constant data, CoreFoundation's __builtin_available check function and .cfi_ directives
// are dropped. osver '10.4' also turns $DARWIN_EXTSN names into the plain ones 10.4 has.
function stubifyI386(text, osver) {
  if (osver === '10.4') text = text.split('$DARWIN_EXTSN').join('');
  const src = text.split('\n');
  const labelRe = /^\s*("[^"]+"|[A-Za-z_.$][\w.$]*):/;
  const defined = new Set(), weak = new Set();
  for (const line of src) {
    let m = labelRe.exec(line);
    if (m) defined.add(m[1]);
    m = /^\s*\.(?:set|equ)\s+([^,\s]+)/.exec(line);
    if (m) defined.add(m[1]);
    m = /^\s*\.(?:weak_definition|weak_def_can_be_hidden)\s+("[^"]+"|\S+)/.exec(line);
    if (m) weak.add(m[1]);
  }
  const SHORT = {'.text': '__TEXT,__text,regular,pure_instructions', '.data': '__DATA,__data', '.const': '__TEXT,__const',
                 '.const_data': '__DATA,__const', '.cstring': '__TEXT,__cstring,cstring_literals'};
  const COAL = {'__TEXT,__text': '__TEXT,__textcoal_nt,coalesced,pure_instructions', '__TEXT,__const': '__TEXT,__const_coal,coalesced',
                '__TEXT,__literal4': '__TEXT,__const_coal,coalesced', '__TEXT,__literal8': '__TEXT,__const_coal,coalesced',
                '__TEXT,__literal16': '__TEXT,__const_coal,coalesced', '__DATA,__data': '__DATA,__datacoal_nt,coalesced',
                '__DATA,__const': '__DATA,__datacoal_nt,coalesced', '__DATA,__bss': '__DATA,__datacoal_nt,coalesced'};
  const seckey = spec => spec.split(',').slice(0, 2).join(',').replace(/ /g, '');
  const branchRe = /^(\s*)(call[lw]?|jmp[lw]?|j(?:a|ae|b|be|c|e|g|ge|l|le|na|nae|nb|nbe|nc|ne|ng|nge|nl|nle|no|np|ns|nz|o|p|pe|po|s|z))(\s+)("[^"]+"|_[\w.$]+)\s*(?:#.*)?$/;
  const sectionRe = /^\s*\.section\s+(.*?)\s*(?:##.*)?$/;
  const lit16 = /^(\s*\.section\s+__TEXT,)__literal16,16byte_literals\s*$/;
  const unquote = s => s.replace(/^"+|"+$/g, '');
  const used = [], out = [];
  let cur = null, emitted = null, pending = 0, skipping = false;
  const CFTRAP = '___clang_at_available_requires_core_foundation_framework';
  for (let line of src) {
    const s = line.trim();
    if (s.includes(CFTRAP) && !skipping && !s.startsWith('call')) skipping = true;
    if (skipping) { if (s.includes('End function')) skipping = false; continue; }
    if (s.startsWith('.cfi_')) continue;
    line = line.replace(lit16, (all, head) => head + '__const');
    const bare = s.split('#')[0].trim();
    let m = sectionRe.exec(line);
    if (m || Object.prototype.hasOwnProperty.call(SHORT, bare)) {
      cur = m ? m[1] : SHORT[bare];
      emitted = cur;
      out.push(line);
      pending = out.length;
      continue;
    }
    m = labelRe.exec(line);
    if (m && !/^"*[Ll]/.test(m[1]) && cur !== null) {
      const want = weak.has(m[1]) ? (COAL[seckey(cur)] || cur) : cur;
      if (want !== emitted) { out.splice(pending, 0, '\t.section\t' + want); emitted = want; }
    }
    m = branchRe.exec(line);
    if (m && !defined.has(m[4])) {
      const sym = m[4];
      if (!used.includes(sym)) used.push(sym);
      line = m[1] + m[2] + m[3] + '"L_stub$' + unquote(sym) + '"';
    }
    out.push(line);
    if (s && !s.startsWith('.') && !s.startsWith('#')) pending = out.length;
  }
  if (used.length) {
    const tail = [];   // .subsections_via_symbols stays last
    const last = () => out[out.length - 1].trim();
    while (out.length && (last() === '' || last() === '.subsections_via_symbols')) tail.unshift(out.pop());
    for (const sym of used) {
      const name = unquote(sym);
      out.push('\t.section\t__TEXT,__text,regular,pure_instructions', '"L_stub$' + name + '":', '\tjmpl\t*"L_stubptr$' + name + '"',
               '\t.section\t__IMPORT,__pointers,non_lazy_symbol_pointers', '"L_stubptr$' + name + '":', '\t.indirect_symbol\t' + sym, '\t.long\t0');
    }
    out.push(...tail);
  }
  return out.join('\n') + '\n';
}

// What was typed in the Compiler panel, for GCC: GCC takes the driver's own spelling, so only the project paths change
// (-I. or -Iinclude point into the project).
function gccUserFlags() {
  const out = [], toks = userCompile.tokens;
  for (let i = 0; i < toks.length; i++) {
    const t = toks[i];
    if (t === '-I' && i + 1 < toks.length) out.push('-I', projectPath(toks[++i], userCompile.paths));
    else if (/^-I./.test(t)) out.push('-I' + projectPath(t.slice(2), userCompile.paths));
    else out.push(t);
  }
  return out;
}

// cc1 or cc1plus of one GCC target, to assembly (or only checking, for the editor's squiggles), then that target's assembler.
async function gccCompile(target, input, obj, lang, includes, warn, lint) {
  const cxx = lang === 'c++';
  if (lang === 'assembler') {
    await target.assemble(input, obj);
    return;
  }
  const s = obj.replace(/\.o$/, '') + '.s';
  await tool(`experimental/${cxx ? 'cc1plus' : 'cc1'}-${target.gcc}`, cxx ? 'cc1plus' : 'cc1', '-quiet', '-nostdinc',
             ...target.gccIncludes(cxx).flatMap(d => ['-isystem', d]), ...target.gccFlags, ...(cxx && target.gccCxxFlags || []),
             ...includes.flatMap(d => ['-I', d]), '-fdiagnostics-color=never', '-fmax-errors=19',
             ...warn.filter(w => /^-W/.test(w) && !/^-Wlifetime-safety/.test(w)), lint ? '-O0' : '-O2', ...gccUserFlags(), ...(lint ? ['-fsyntax-only'] : []),   // (-Wlifetime-safety is clang's; GCC has no such warning)
             input, '-o', lint ? '/dev/null' : s);
  if (!lint) await target.assemble(s, obj);
}

const CLASSIC_LD = 'experimental/ld_classic';
const PPC = '/sysroots/ppc-darwin';
const ppcMac = (ver) => ({
  id: `exp-ppc-macos-${ver}`, label: `Mac OS X ${ver}+ PowerPC (GCC, experimental)`, triple: 'powerpc-apple-darwin8', kind: 'hosted',
  fmt: 'macho', os: 'ppc-darwin', arch: 'ppc', experimental: true, sysroots: ['experimental/ppc-darwin'], gcc: 'powerpc-apple-darwin8',
  runsOn: `Mac OS X ${ver} or later on a PowerPC Mac (G3 or newer), through 10.5 Leopard, and Rosetta on Intel Macs up to 10.6 (C and C++; not run on a PowerPC Mac yet)`,
  gccIncludes: cxx => [...(cxx ? [`${PPC}/c++`, `${PPC}/c++/powerpc-apple-darwin8`, `${PPC}/c++/backward`] : []),
                       `${PPC}/gcc/include`, `${PPC}/gcc/include-fixed`, `${PPC}/usr/include`],
  // what the gcc driver passes cc1 (build/ppc-darwin/cc_macos_ppc.sh's flags)
  gccFlags: ['-D__DYNAMIC__', '-D__DARWIN_UNIX03=0', '-fPIC', '-mlong-double-64', '-msymbol-stubs', '-mcpu=750', `-mmacosx-version-min=${ver}`],
  assemble: (s, obj) => tool('experimental/as_ppc', 'as', '-arch', 'ppc', s, '-o', obj),
  compile(input, obj, lang, includes, warn, lint) { return gccCompile(this, input, obj, lang, includes, warn, lint); },
  async link(objs, cxx, exe) {
    const L = `${PPC}/lib`;
    exe = exe || 'program';
    await tool(CLASSIC_LD, 'ld', '-arch', 'ppc', '-macosx_version_min', ver, '-dynamic', '-o', exe, `${L}/crt1.${ver}.o`, ...objs,
               ...(cxx ? [`${L}/libstdc++.a`] : []), `${L}/dyld`, `-L${L}/${ver}`, `${L}/libppc_compat.a`, '-lSystem',
               `${L}/libgcc.a`, `${L}/libef_ppc.a`, '-lSystem');
    return exe;
  },
  runHint: exe => `Copy ${exe} to the Mac (a disc image works: build/ppc-darwin/make_test_iso.sh) and run it in Terminal: chmod +x ${exe} && ./${exe}`,
  src: HOSTED_CPP(`Mac OS X ${ver}+ PowerPC`),
});

const MACI386 = '/sysroots/macos-i386/lib';
const MACI386_C = `#include <stdio.h>
#include <sys/utsname.h>

int main(void) {
  struct utsname u;
  uname(&u);
  printf("Hello from Mac OS X on Intel, 32-bit: %s %s (%s)\\n", u.sysname, u.release, u.machine);
  return 0;
}
`;
const i386Mac = {
  id: 'exp-macos-i386-10.4', label: 'Mac OS X 10.4+ Intel 32-bit (classic ld, experimental)', triple: 'i386-apple-macosx10.4.0', kind: 'hosted',
  fmt: 'macho', os: 'macos-i386', arch: 'i386', experimental: true, lang: 'c', sysroots: ['macos-headers', 'experimental/macos-i386'],
  runsOn: 'Mac OS X 10.4 Tiger or later on an Intel Mac, through macOS 10.14 Mojave (the last with 32-bit programs); C only',
  async compile(input, obj, lang, includes, warn, lint) {
    if (lang === 'c++') throw new Error('C++ is not available for this target: the classic ld cannot read clang\'s unwind tables (use C, .c files).');
    const root = '/sysroots/macos-headers', rt = `/${CLANG_RESOURCE_DIR}/include`;
    const s = obj.replace(/\.o$/, '') + '.s';
    if (lang !== 'assembler') {
      // as clang's driver runs cc1 for build/ld-classic/cc_macos_i386.sh's flags (-march=yonah, no unwind tables, frame pointers,
      // no stack protector, the legacy names of 10.4)
      await tool('clang', 'clang', '-cc1', '-triple', this.triple, lint ? '-fsyntax-only' : '-S', '-disable-free',
                 '-mrelocation-model', 'pic', '-pic-level', '2', '-mframe-pointer=all', '-fdefine-target-os-macros',
                 '-target-cpu', 'yonah', '-isysroot', root, '-D__DARWIN_UNIX03=0', '-internal-isystem', rt,
                 '-internal-externc-isystem', `${root}/usr/include`, '-Wunguarded-availability', ...warn,
                 '-fblocks', '-fgnuc-version=4.2.1', '-fmax-type-align=16', ...includes.flatMap(d => ['-I', d]),
                 '-ferror-limit', '19', '-fmessage-length=0', '-fcolor-diagnostics', lint ? '-O0' : '-O2',
                 ...compilerArgsFor('c'), ...(lint ? [] : ['-o', s]), '-x', 'c', input);
      if (lint) return;
    } else if (!dryRun) {
      api.memfs.addFile(s, new Uint8Array(readFile(input)));
    }
    if (!dryRun) api.memfs.addFile(s + 't.s', new TextEncoder().encode(stubifyI386(new TextDecoder().decode(readFile(s)), '10.4')));
    await tool('clang', 'clang', '-cc1as', '-triple', this.triple, '-target-cpu', 'yonah', '-filetype', 'obj', '-o', obj, s + 't.s');
  },
  async link(objs, cxx, exe) {
    exe = exe || 'program';
    await tool(CLASSIC_LD, 'ld', '-arch', 'i386', '-macosx_version_min', '10.4', '-dynamic', '-o', exe, `${MACI386}/crt1.10.4.o`, ...objs,
               `${MACI386}/dyld`, `-L${MACI386}/10.4`, '-lSystem', `${MACI386}/libclang_rt.i386.a`);
    return exe;
  },
  runHint: exe => `Copy ${exe} to the Mac and run it in Terminal: chmod +x ${exe} && ./${exe}`,
  src: MACI386_C,
};

const OR1K = '/sysroots/or1k-linux';
const or1kLinux = {
  id: 'exp-linux-or1k', label: 'Linux OpenRISC (GCC, experimental)', triple: 'or1k-linux-musl', kind: 'hosted', fmt: 'elf',
  os: 'or1k-linux', arch: 'or1k', experimental: true, sysroots: ['experimental/or1k-linux'], gcc: 'or1k-linux-musl',
  runsOn: 'Linux on OpenRISC 1000 (32-bit, big-endian), static: no libraries needed; on a PC: qemu-or1k (QEMU user mode)',
  // (GCC's own headers after musl's, as the driver of this configuration searches them)
  gccIncludes: cxx => [...(cxx ? [`${OR1K}/c++`, `${OR1K}/c++/or1k-linux-musl`, `${OR1K}/c++/backward`] : []),
                       `${OR1K}/usr/include`, `${OR1K}/gcc/include`],
  gccFlags: [],
  gccCxxFlags: ['-D_GNU_SOURCE'],
  assemble: (s, obj) => tool('experimental/or1k-as', 'as', s, '-o', obj),
  compile(input, obj, lang, includes, warn, lint) { return gccCompile(this, input, obj, lang, includes, warn, lint); },
  async link(objs, cxx, exe) {
    const L = `${OR1K}/usr/lib`, G = `${OR1K}/gcc/lib`;
    exe = exe || 'program';
    // (what the gcc driver runs for -static)
    await tool('experimental/or1k-ld', 'ld', '-Bstatic', '-o', exe, `${L}/crt1.o`, `${L}/crti.o`, `${G}/crtbeginT.o`, `-L${G}`, `-L${L}`,
               ...objs, ...(cxx ? ['-lstdc++', '-lm'] : []), '--start-group', '-lgcc', '-latomic', '-lc', '--end-group', `${G}/crtend.o`, `${L}/crtn.o`);
    return exe;
  },
  runHint: exe => `On OpenRISC Linux: chmod +x ${exe} && ./${exe}. On a PC with QEMU: qemu-or1k ./${exe} (Debian/Ubuntu: package qemu-user)`,
  src: HOSTED_CPP('Linux OpenRISC'),
};

const EXPERIMENTAL_TARGETS = [i386Mac, ppcMac('10.3'), ppcMac('10.4'), or1kLinux];
TARGETS.push(...EXPERIMENTAL_TARGETS);
