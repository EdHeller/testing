#!/usr/bin/env node
// Builds programs for 32-bit Intel Mac OS X 10.4 and 10.5 with build/ld-classic (Apple's classic ld, built for Linux) and
// checks them: Mach-O i386 with LC_UNIXTHREAD, LC_LOAD_DYLINKER and libSystem.B; on 10.4 no symbol name 10.4 lacks
// ($UNIX2003, $DARWIN_EXTSN, the stack protector); functions newer than the version are weak references; no instruction
// newer than the Yonah (Core Solo and Core Duo: SSE3, no SSSE3). With DARLING=1 they also run under Darling, whose
// libraries have i386 code: hello's output, a constructor and atexit, and tests/mac_c_test.c with no failures.
//
// Usage: ROOT=<make_macos_i386.sh output> [DARLING=1] node tests/macos_i386_test.js
// Darling runs current macOS libraries, not 10.4's or 10.5's: what it shows is that the linking is right, not that every
// function exists on those versions (the import checks above are for that).
'use strict';
const cp = require('child_process'), fs = require('fs'), os = require('os'), path = require('path');
const HERE = __dirname, CC = path.join(HERE, '..', 'build', 'ld-classic', 'cc_macos_i386.sh');
const OBJDUMP = process.env.OBJDUMP || 'llvm-objdump-20', NM = process.env.NM || 'llvm-nm-20';
const W = fs.mkdtempSync(path.join(os.tmpdir(), 'macos-i386-'));
let fails = 0, n = 0;
const check = (ok, what) => { n++; if (!ok) fails++; console.log((ok ? 'ok   ' : 'FAIL ') + what); };
const sh = (cmd) => cp.execSync(cmd, {encoding: 'utf8', maxBuffer: 1 << 28});

const NEWER_THAN_YONAH = /^(v[a-z0-9]+|pshufb|ph(add|sub)[a-z]*|pmaddubsw|pmulhrsw|psign[bwd]|pabs[bwd]|palignr|ptest|pblend[a-z]*|pmin[su][dw]|pmax[su][dw]|round[sp][sd]|popcnt|crc32|pinsr[bdq]|pextr[bdq]|pmulld|pcmpeqq|blendv?p[sd]|dpp[sd]|insertps|extractps|movntdqa|pcmp[ei]str[im]|lzcnt|tzcnt|andn|bextr|shlx|shrx|sarx|rorx|bzhi|pdep|pext|movbe|aes[a-z]+|pclmulqdq)$/;
// newer than 10.5: each must be a weak reference when a 10.4 or 10.5 program uses it
const NEWER = ['_posix_memalign', '_arc4random_buf', '_arc4random_uniform', '_clock_gettime', '_strnlen', '_getline'];

fs.writeFileSync(path.join(W, 'hello.c'), `#include <stdio.h>
#include <stdlib.h>
int main(int c, char **v) {
  unsigned long long a = strtoull(c > 1 ? v[1] : "0", 0, 10) + 12345678901ULL;   /* 64-bit division: ___udivdi3 */
  printf("hello from i386, %d args, %llu\\n", c, a / 7);
  return 3;
}
`);
fs.writeFileSync(path.join(W, 'ctor.c'), `#include <stdio.h>
#include <stdlib.h>
static int inited;
__attribute__((constructor)) static void init(void) { inited = 42; }
static void bye(void) { puts("atexit ran"); }
int main(void) { atexit(bye); printf("ctor %d\\n", inited); return inited == 42 ? 0 : 1; }
`);

for (const v of ['10.4', '10.5']) {
  for (const [name, src] of [['hello', path.join(W, 'hello.c')], ['ctor', path.join(W, 'ctor.c')], ['mac_c_test', path.join(HERE, 'mac_c_test.c')]]) {
    const exe = path.join(W, `${name}_${v}`), what = `${name} for ${v}`;
    try { sh(`${CC} ${v} ${exe} ${src} 2>&1`); } catch (e) { check(false, what + ' builds: ' + e.stdout); continue; }
    const hdr = sh(`${OBJDUMP} --macho --private-headers ${exe}`);
    check(/MH_MAGIC\s+I386/.test(hdr) && /EXECUTE/.test(hdr), what + ': a Mach-O i386 executable');
    check(/LC_UNIXTHREAD/.test(hdr) && !/LC_MAIN/.test(hdr), what + ': LC_UNIXTHREAD');
    check(/LC_LOAD_DYLINKER[\s\S]*?name \/usr\/lib\/dyld/.test(hdr), what + ': LC_LOAD_DYLINKER /usr/lib/dyld');
    check(/LC_LOAD_DYLIB[\s\S]*?name \/usr\/lib\/libSystem\.B\.dylib/.test(hdr), what + ': links /usr/lib/libSystem.B.dylib');
    const und = sh(`${NM} -m ${exe}`).split('\n').filter(l => /\(undefined\)/.test(l));
    const names = und.map(l => l.trim().split(/\s+/).find(w => /^_|^\$/.test(w))).filter(Boolean);
    if (v === '10.4') {
      const bad = names.filter(s => /\$/.test(s) || /stack_chk/.test(s));
      check(bad.length === 0, what + ': no name 10.4 lacks ' + bad.join(' '));
    }
    const strong = und.filter(l => !/weak/.test(l)).map(l => l.trim().split(/\s+/).find(w => /^_/.test(w)));
    const notWeak = NEWER.filter(s => strong.includes(s));
    check(notWeak.length === 0, what + ': functions newer than 10.5 are weak references ' + notWeak.join(' '));
    const insns = sh(`${OBJDUMP} -d --no-show-raw-insn ${exe}`).split('\n').map(l => (l.split('\t')[1] || '').trim().split(/\s+/)[0]).filter(Boolean);
    const newer = [...new Set(insns.filter(i => NEWER_THAN_YONAH.test(i)))];
    check(newer.length === 0, what + ': no instruction newer than the Yonah ' + newer.join(' '));
    if (process.env.DARLING === '1') {
      const run = cp.spawnSync('darling', ['shell', '/bin/sh', '-c', `/Volumes/SystemRoot${exe} 99`], {encoding: 'utf8', timeout: 300000});
      const out = run.stdout || '';
      if (name === 'hello') check(run.status === 3 && out.includes('hello from i386, 2 args, 1763668428'), what + ' runs under Darling: ' + out.trim());
      if (name === 'ctor') check(run.status === 0 && /ctor 42\natexit ran/.test(out), what + ' runs under Darling: ' + out.trim().replace(/\n/g, ' / '));
      if (name === 'mac_c_test') check(run.status === 0 && / checks, 0 failed/.test(out), what + ' runs under Darling: ' + (out.trim().split('\n').pop() || '') + ' ' + (run.stderr || '').slice(0, 200));
    }
  }
}
fs.rmSync(W, {recursive: true, force: true});
console.log(fails ? `${fails} of ${n} checks FAILED` : `ALL PASSED (${n} checks)`);
process.exit(fails ? 1 : 0);
