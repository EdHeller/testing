// One test of gcc.c-torture/execute (C programs that return 0 when the compiler and the library did the right thing, and abort() or exit(1)
// when not): built by the playground's clang at the given optimisation level, run on the playground's WASI layer.
'use strict';
const fs = require('fs'), path = require('path');
let headers = {};
module.exports.init = async (tc, init) => {
  for (const f of fs.readdirSync(init.dir)) if (/\.h$/.test(f)) headers[f] = fs.readFileSync(path.join(init.dir, f));
};
// The options a GCC test asks for in its dg-options comments, as clang -cc1 flags (those that have no meaning for clang are dropped)
function dgFlags(text) {
  const map = {'-fwrapv': ['-fwrapv'], '-fno-strict-aliasing': ['-relaxed-aliasing'], '-ffast-math': ['-ffast-math'], '-fno-math-errno': ['-fno-math-errno'],
               '-fno-builtin': ['-fno-builtin'], '-fno-common': ['-fno-common'], '-fno-inline': ['-fno-inline'], '-funsigned-char': ['-fno-signed-char'],
               '-fsigned-char': [], '-fno-delete-null-pointer-checks': ['-fno-delete-null-pointer-checks'], '-fgnu89-inline': ['-fgnu89-inline'],
               '-fno-trapping-math': [], '-ftrapping-math': ['-ftrapping-math'], '-fno-strict-overflow': ['-fwrapv'], '-fsanitize=undefined': []};
  const flags = [];
  let std = null;
  for (const m of text.matchAll(/dg-(?:additional-)?options\s*\{?\s*\{?\s*"([^"]*)"/g)) {
    for (const f of m[1].split(/\s+/)) {
      if (f.startsWith('-std=')) std = f.slice(5);
      else if (map[f]) flags.push(...map[f]);
    }
  }
  return {flags, std};
}

module.exports.handle = async (job, tc) => {
  const src = fs.readFileSync(path.join(job.dir, job.file));
  const t0 = Date.now();
  // sibling files the test includes ("#include "20040629-1.c"")
  const files = {...headers};
  for (const m of src.toString('latin1').matchAll(/#\s*include\s+"([^"]+)"/g)) {
    const p = path.join(job.dir, m[1]);
    if (!files[m[1]] && fs.existsSync(p)) files[m[1]] = fs.readFileSync(p);
  }
  // setjmp/longjmp needs the exception handling proposal (exnref) and the sjlj lowering
  const dg = dgFlags(src.toString('latin1'));
  const sjlj = /setjmp|longjmp/.test(src.toString('latin1'));
  const build = std => tc.build(src, {lang: 'c', opt: job.opt, name: 'test.c', files, includes: ['/'], std,
    cc1: ['-w', ...dg.flags, ...(job.cc1 || [])],
    exceptions: false, sjlj});
  let b = await build(job.std || dg.std || 'gnu17');
  // GCC's torture tests are older C: implicit int, K&R definitions. Clang accepts those in gnu89 mode.
  if (!b.wasm && /error:/.test(b.log) && !job.std) { const b89 = await build('gnu89'); if (b89.wasm) b = b89; }
  if (!b.wasm) {
    const err = b.log.split('\n').find(l => /error:|fatal error:|undefined symbol|wasm-ld: error/.test(l)) || b.error || 'no wasm';
    return {status: /undefined symbol|wasm-ld: error/.test(b.log) && !/error:/.test(b.log.replace(/wasm-ld: error/g, '')) ? 'link-error' : 'compile-error', detail: err.replace(/\x1b\[[0-9;]*m/g, '').slice(0, 200), ms: Date.now() - t0};
  }
  const r = await tc.run(b.wasm, {timeout: 20000});
  if (r.exit === 0) return {status: 'pass', ms: Date.now() - t0};
  return {status: r.exit === null ? 'trap' : 'exit-' + r.exit, detail: (r.trap || '').split('\n')[0] + (r.stderr.length ? ' | ' + r.stderr.toString().slice(0, 100) : ''), ms: Date.now() - t0};
};
