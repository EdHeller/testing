// DOS builds of big files and of files with function sections (cofffix.js, targets_worker.js compileHosted):
//   node tests/dos/reloc_overflow_test.js [site folder]     (needs DOSBox-X)
// 1. A C file whose code section has more than 65534 relocations (a COFF section counts them in 16 bits; DJGPP's linker reads at most 65535 and leaves the
//    rest unrelocated, which made gcc.c-torture's memclr.c jump to wrong addresses): the build must retry with one section per function and variable, and
//    the program must run correctly.
// 2. Two files each with a `static` function (and variable) of the same name, built with -ffunction-sections -fdata-sections: both must stay (static
//    COMDAT sections are not merged by name).
// 3. cofffix.js itself: relocOverflow() finds a section with the overflow flag, cofffix() refuses it.
const fs = require('fs'), os = require('os'), path = require('path');
const root = path.resolve(process.argv[2] || path.join(__dirname, '..', '..'));
process.env.WASI_KIT_SITE = root;
const { createHost } = require(path.join(root, 'tests', 'wasi', 'targets_host.js'));
const runDos = require('./dosbox.js'), cofffix = require(path.join(root, 'cofffix.js'));
let fails = 0;
const check = (ok, what) => { console.log((ok ? 'ok   ' : 'FAIL ') + what); if (!ok) fails++; };

// COFF object with one section whose header says "relocation count overflowed"
function fake(overflow) {
  const b = new Uint8Array(20 + 40 + 16), dv = new DataView(b.buffer);
  dv.setUint16(0, 0x14c, true); dv.setUint16(2, 1, true);   // one section, no symbols
  const sh = 20; b.set([0x2e, 0x74, 0x65, 0x78, 0x74], sh);   // ".text"
  dv.setUint32(sh + 16, 4, true); dv.setUint32(sh + 20, 60, true); dv.setUint32(sh + 24, 64, true);
  dv.setUint16(sh + 32, overflow ? 0xffff : 1, true); dv.setUint32(sh + 36, 0x60000020 | (overflow ? 0x01000000 : 0), true);
  dv.setUint32(64, 70000, true);   // the first record: the real count
  dv.setUint32(8, 100, true); dv.setUint32(12, 0, true);   // symbol table pointer, no symbols
  return b;
}
check(cofffix.relocOverflow(fake(true)) && !cofffix.relocOverflow(fake(false)), 'relocOverflow() finds the overflow flag');
let threw = ''; try { cofffix(fake(true)); } catch (e) { threw = e.message; }
check(/relocations: the DOS linker reads at most 65534/.test(threw), 'cofffix() refuses an object with an overflowed section: ' + threw.slice(0, 60));

(async () => {
  const host = await createHost();
  const work = fs.mkdtempSync(path.join(os.tmpdir(), 'reloc-'));
  const run = (exe, name = 'T.EXE') => { fs.writeFileSync(path.join(work, name), Buffer.from(exe)); return runDos(work, name, { redir: false, timeout: 120 }); };

  // 1. 70000 increments of a global array (one relocation each) in 100 functions
  const N = 70000, M = 1000, F = 100;
  let src = `#include <stdio.h>\nint v[${M}];\n`;
  for (let f = 0; f < F; f++) {
    src += `static void __attribute__((noinline)) f${f}(void) {\n`;
    for (let k = f * (N / F); k < (f + 1) * (N / F); k++) src += `  v[${k % M}]++;\n`;
    src += '}\n';
  }
  src += 'int main(void) {\n';
  for (let f = 0; f < F; f++) src += `  f${f}();\n`;
  src += `  { int i, bad = 0, sum = 0; for (i = 0; i < ${M}; i++) { if (v[i] != ${N / M}) bad++; sum += v[i]; } printf("%s %d %d\\n", bad ? "BAD" : "ok", sum, bad); }\n  return 0;\n}\n`;
  const t0 = Date.now();
  const r = await host.project('dos-i386', [{ path: 'main.c', bytes: src }], { compilerFlags: '-w' });
  const obj = r.files.find(f => f.name.endsWith('.o'));
  check(!!obj && !cofffix.relocOverflow(new Uint8Array(obj.bytes)), `the big file builds without an overflowed section (${((Date.now() - t0) / 1000).toFixed(1)} s)`);
  check(run(r.files.find(f => f.primary).bytes) === `ok ${N} 0\n`, 'and the program runs correctly in DOSBox-X');

  // 1b. one function that alone has more than 65534 relocations cannot be split: the build says so (it used to produce a program that crashes)
  let big = `int v[${M}];\nint main(void) {\n`;
  for (let k = 0; k < N; k++) big += `  v[${k % M}]++;\n`;
  big += '  return v[0];\n}\n';
  let msg = '';
  try { await host.project('dos-i386', [{ path: 'main.c', bytes: big }], { compilerFlags: '-w' }); } catch (e) { msg = e.message; }
  check(/relocations: the DOS linker reads at most 65534/.test(msg), 'a single function with too many relocations is refused with a message: ' + msg.slice(0, 70));

  // 2. static functions of the same name in two files, with function sections
  const a = '#include <stdio.h>\nstatic int helper(void) { return 1; }\nstatic int counter = 5;\nint from_a(void) { return helper() + counter; }\nint from_b(void);\nint main(void) { printf("%d %d\\n", from_a(), from_b()); return 0; }\n';
  const b = 'static int helper(void) { return 2; }\nstatic int counter = 7;\nint from_b(void) { return helper() + counter; }\n';
  const r2 = await host.project('dos-i386', [{ path: 'a.c', bytes: a }, { path: 'b.c', bytes: b }], { compilerFlags: '-w -ffunction-sections -fdata-sections' });
  check(run(r2.files.find(f => f.primary).bytes) === '6 9\n', 'static functions and variables of the same name in two files stay separate with -ffunction-sections');

  fs.rmSync(work, { recursive: true, force: true });
  console.log(fails ? fails + ' FAILED' : 'all passed'); process.exit(fails ? 1 : 0);
})().catch(e => { console.log('FAIL ' + e.message + '\n' + (e.log || '').slice(-400)); process.exit(1); });
