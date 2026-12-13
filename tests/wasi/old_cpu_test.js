// What CPU does a program built by the playground need? Builds a program (floating point, 64-bit integers, qsort, printf, atomics) for the
// targets, reads the machine instructions of the finished executable, and runs it on the oldest CPU models that QEMU (user mode) and DOSBox-X offer.
// It documents what is true today and guards it:
//   * Linux i386: the default and -march=i486 / -march=pentium build code without SSE, CMOV and MMX; the C library in the sysroot is Pentium class;
//     -march=pentium4 really does need SSE (so the checks below can fail at all).
//   * x86-64: SSE2 is part of the 64-bit ABI; nothing newer is used. ARM64, RISC-V 64, ARM (ARMv7) run on the oldest CPU models of their architectures.
//   * DOS: -march=i386 runs on a 386; the linker box passes -l/-L to DJGPP's ld (-lemu links DJGPP's FPU emulator).
//   * KNOWN lines are limits that are not fixed (they do not fail the test): see "Old computers" in the README.
//
//   node tests/wasi/old_cpu_test.js [target filter]        (needs the site folder like the other tests; qemu-*-static, dosbox-x, llvm-objdump when present)
'use strict';
const fs = require('fs'), os = require('os'), path = require('path'), cp = require('child_process');
const {createHost} = require('./targets_host.js');

let failed = 0;
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };
const known = msg => console.log('KNOWN ' + msg);
const skip = msg => console.log('SKIP ' + msg);
const have = cmd => cp.spawnSync('sh', ['-c', `command -v ${cmd}`]).status === 0;
const objdump = ['llvm-objdump', 'llvm-objdump-20', 'llvm-objdump-19', 'llvm-objdump-18'].find(have);

const SRC = `
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdint.h>
static int cmp(const void*a,const void*b){double x=*(const double*)a,y=*(const double*)b;return (x>y)-(x<y);}
volatile double vd = 3.5; volatile float vf = 2.25f; volatile long long vl = 123456789012345LL; volatile int vi = 7;
int main(void){
  double d[8]; for(int i=0;i<8;i++) d[i]=sin(i*vd)+sqrt(i+vd)+fmod(i*vd,3.0);
  qsort(d,8,sizeof d[0],cmp);
  float f=vf*vf+sqrtf(vf); long long q=vl/vi+vl%vi; uint64_t m=(uint64_t)vl*(uint64_t)vi;
  long long a=5;
#ifndef NO_A64
  __atomic_fetch_add(&a,vl,__ATOMIC_SEQ_CST);
#endif
  int z=0; __atomic_fetch_add(&z,vi,__ATOMIC_SEQ_CST);
  char buf[64], s[64]; snprintf(buf,sizeof buf,"%.3f %lld %llu %s",d[3],q,(unsigned long long)m,"x");
  strcpy(s,buf); size_t n=strlen(s); memset(s,'a',2); memcpy(s+2,"bb",2);
  long k=(long)(vd*1000)+(long)strtod("2.5e3",0)+(long)(f*100)+(long)(a)+z+(int)n;
  printf("OK %s %ld\\n",buf,k);
  return 0;
}`;

// Instruction families in an x86 executable's disassembly -> number of instructions
function families(file) {
  const od = cp.spawnSync(objdump, ['-d', '--no-show-raw-insn', file], {maxBuffer: 1 << 30, encoding: 'utf8'});
  const fam = {sse: /\bxmm\d+/, avx: /\b[yz]mm\d+/, mmx: /\bmm[0-7]\b/, cmov: /\bcmov/, cmpxchg8b: /\bcmpxchg8b\b/, popcnt: /\b(popcnt|lzcnt|tzcnt)\b/, bmi: /\b(andn|bextr|blsi|blsr|shlx|shrx|sarx|rorx|mulx|movbe)\b/};
  const n = {}; for (const k of Object.keys(fam)) n[k] = 0;
  for (const line of od.stdout.split('\n')) if (/^\s+[0-9a-f]+:/.test(line)) for (const [k, re] of Object.entries(fam)) if (re.test(line)) n[k]++;
  return n;
}

function runQemu(qemu, cpu, file) {
  const q = cp.spawnSync(qemu, ['-cpu', cpu, file], {encoding: 'utf8', timeout: 60000});
  return {ok: q.status === 0 && /^OK /.test(q.stdout), ill: /Illegal instruction/.test(q.stderr || '')};
}

(async () => {
  const filter = process.argv[2] || '';
  const host = await createHost();
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'oldcpu-'));
  const build = async (target, flags, extra = {}) => {
    const r = await host.project(target, [{path: 'main.c', bytes: Buffer.from(SRC), build: true}], {compilerFlags: flags, ...extra});
    const exe = r.files.find(f => f.primary), file = path.join(tmp, `${target}-${flags.replace(/[^A-Za-z0-9]+/g, '_')}-${Object.values(extra).join('')}.bin`);
    fs.writeFileSync(file, Buffer.from(exe.bytes)); fs.chmodSync(file, 0o755);
    return {file, size: exe.bytes.byteLength};
  };
  const want = name => !filter || name.includes(filter);
  const qemu = n => have(`qemu-${n}-static`) ? `qemu-${n}-static` : have(`qemu-${n}`) ? `qemu-${n}` : null;

  if (want('i386')) {
    const q = qemu('i386');
    if (!q || !objdump) skip('Linux i386: needs qemu-i386-static and llvm-objdump');
    else {
      let b = await build('linux-i386', '-O2');
      let f = families(b.file);
      check(!f.sse && !f.mmx && !f.cmov && !f.avx, `Linux i386, default flags: no SSE/MMX/CMOV in the executable (${JSON.stringify(f)})`);
      check(runQemu(q, 'pentium', b.file).ok, 'Linux i386, default flags: runs on a Pentium (QEMU -cpu pentium)');
      b = await build('linux-i386', '-O2 -march=i486 -DNO_A64');
      f = families(b.file);
      check(!f.sse && !f.mmx && !f.cmov && !f.cmpxchg8b && !f.avx, `Linux i386, -march=i486: no SSE, MMX, CMOV or CMPXCHG8B (${JSON.stringify(f)})`);
      check(runQemu(q, '486', b.file).ok, 'Linux i386, -march=i486: runs on a 486 (QEMU -cpu 486)');
      b = await build('linux-i386', '-O2 -march=i386 -DNO_A64');
      check(runQemu(q, '486', b.file).ok, 'Linux i386, -march=i386: runs (QEMU has no 386 model, the 486 is the oldest)');
      b = await build('linux-i386', '-O2 -march=pentium4');
      f = families(b.file);
      check(f.sse > 0 && runQemu(q, 'pentium', b.file).ill,
            `Linux i386, -march=pentium4: uses SSE2 (${f.sse} instructions) and stops with SIGILL on a Pentium: the checks above can fail`);
      check(runQemu(q, 'max', b.file).ok, 'Linux i386, -march=pentium4: runs on a modern CPU');
      if (!have('xz')) skip('library scan needs xz');
      else {
        // the C library of the sysroot (musl, from Alpine's x86 = i586 packages) is clean; the LLVM runtime libraries are not
        const lib = fs.mkdtempSync(path.join(tmp, 'sys-'));
        cp.spawnSync('sh', ['-c', `xz -dc "${path.resolve(__dirname, '../..')}/sysroot-linux-i386.tar.xz" | tar -x -C "${lib}"`]);
        const scan = a => { const od = cp.spawnSync(objdump, ['-d', '--no-show-raw-insn', path.join(lib, 'sysroots/linux-i386', a)], {maxBuffer: 1 << 30, encoding: 'utf8'}).stdout;
                            return {sse: /\bxmm\d+/.test(od), cmov: /\bcmov/.test(od), nop: /\bnop[wl]\b/.test(od)}; };
        const libc = scan('usr/lib/libc.a');
        check(!libc.sse && !libc.cmov && !libc.nop, `Linux i386: libc.a has no SSE, CMOV or multi-byte NOP (${JSON.stringify(libc)})`);
        for (const a of ['usr/lib/libc++.a', 'usr/lib/libc++abi.a', 'usr/lib/libunwind.a', 'rt/libclang_rt.builtins.a']) {
          const s = scan(a);
          if (s.sse || s.cmov || s.nop) known(`Linux i386: ${a} uses ${[s.sse && 'SSE2', s.cmov && 'CMOV', s.nop && 'multi-byte NOP (Pentium Pro and later)'].filter(Boolean).join(', ')}`);
        }
        known('Linux i386: those are Alpine\'s builds of the LLVM runtimes, so a C++ program (libc++, libc++abi, libunwind) needs an SSE2 CPU (Pentium 4, Athlon 64 and later) and a C program that divides 64-bit integers or uses the soft-float helpers links compiler-rt code with a Pentium Pro instruction; C programs without those run on a Pentium (a 486 with -march=i486 and no 64-bit atomics)');
      }
    }
  }
  if (want('x86_64')) {
    const q = qemu('x86_64');
    if (!q || !objdump) skip('Linux x86-64: needs qemu-x86_64-static and llvm-objdump');
    else {
      const b = await build('linux-x86_64', '-O2'), f = families(b.file);
      check(!f.avx && !f.popcnt && !f.bmi, `Linux x86-64: no AVX, POPCNT or BMI in the executable (${JSON.stringify(f)})`);
      check(runQemu(q, 'qemu64', b.file).ok && runQemu(q, 'Opteron_G1', b.file).ok, 'Linux x86-64: runs on the first 64-bit CPUs (QEMU qemu64, Opteron_G1: SSE2, no SSE3)');
    }
  }
  if (want('arm')) {
    const q = qemu('arm');
    if (!q) skip('Linux ARM: needs qemu-arm-static');
    else {
      const b = await build('linux-arm', '-O2');
      check(runQemu(q, 'cortex-a8', b.file).ok && runQemu(q, 'cortex-a9', b.file).ok, 'Linux ARM: runs on ARMv7 CPUs (QEMU cortex-a8, cortex-a9)');
      if (!runQemu(q, 'arm1176', b.file).ok) known('Linux ARM is ARMv7 (Alpine armv7 libraries): it stops with SIGILL on an ARMv6 CPU such as the first Raspberry Pi and the Zero (QEMU arm1176)');
    }
  }
  if (want('aarch64')) {
    const q = qemu('aarch64');
    if (!q) skip('Linux ARM64: needs qemu-aarch64-static');
    else { const b = await build('linux-aarch64', '-O2'); check(runQemu(q, 'cortex-a53', b.file).ok, 'Linux ARM64: runs on an ARMv8.0 CPU (QEMU cortex-a53)'); }
  }
  if (want('riscv64')) {
    const q = qemu('riscv64');
    if (!q) skip('Linux RISC-V 64: needs qemu-riscv64-static');
    else { const b = await build('linux-riscv64', '-O2'); check(runQemu(q, 'rv64', b.file).ok, 'Linux RISC-V 64: runs on the base rv64 CPU model (QEMU rv64)'); }
  }
  if (want('dos')) {
    if (!have('dosbox-x')) skip('DOS: needs dosbox-x');
    else {
      const dosSrc = SRC.replace('#include <stdio.h>', '#include <stdio.h>\n#include <unistd.h>');
      const runDos = (file, cpu) => {
        const dir = fs.mkdtempSync(path.join(tmp, 'dos-')); fs.copyFileSync(file, path.join(dir, 'T.EXE'));
        fs.writeFileSync(path.join(dir, 'dosbox.conf'), `[sdl]\noutput=surface\n[dosbox]\nmemsize=32\n[cpu]\ncore=normal\ncputype=${cpu}\n[autoexec]\nmount c ${dir}\nc:\nT.EXE > OUT.TXT\nexit\n`);
        cp.spawnSync('dosbox-x', ['-conf', path.join(dir, 'dosbox.conf'), '-nogui', '-fastlaunch', '-exit'], {env: {...process.env, SDL_VIDEODRIVER: 'dummy', SDL_AUDIODRIVER: 'dummy'}, timeout: 60000, stdio: 'ignore'});
        try { return /^OK /.test(fs.readFileSync(path.join(dir, 'OUT.TXT'), 'latin1')); } catch (e) { return false; }
      };
      const dosBuild = async (flags, link) => {
        const r = await host.project('dos-i386', [{path: 'main.c', bytes: Buffer.from(dosSrc), build: true}], {compilerFlags: flags, linkFlags: link || ''});
        const exe = r.files.find(f => f.primary), file = path.join(tmp, `dos-${flags.replace(/[^A-Za-z0-9]+/g, '_')}${link || ''}.exe`);
        fs.writeFileSync(file, Buffer.from(exe.bytes)); return {file, size: exe.bytes.byteLength};
      };
      let b = await dosBuild('-O2 -DNO_A64');
      check(runDos(b.file, '486') && runDos(b.file, 'pentium'), 'DOS, default flags (Pentium code, no SSE): runs on cputype 486 and pentium in DOSBox-X');
      b = await dosBuild('-O2 -march=i386 -DNO_A64');
      check(runDos(b.file, '386'), 'DOS, -march=i386: runs on cputype 386 in DOSBox-X');
      const e = await dosBuild('-O2 -march=i386 -DNO_A64', '-lemu');
      check(e.size > b.size + 20000 && runDos(e.file, '386'), `DOS, linker box -lemu: DJGPP's FPU emulator is linked (${b.size} -> ${e.size} bytes) and the program still runs`);
      known('DOS: the FPU emulator (-lemu) could not be tried here without a PC that has no FPU: DOSBox-X and QEMU always present one. Try it on a 386SX/486SX, or in PCem or 86Box');
    }
  }
  fs.rmSync(tmp, {recursive: true, force: true});
  console.log(failed ? `${failed} FAILED` : 'ALL PASSED');
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e.message, e.log || ''); process.exit(1); });
