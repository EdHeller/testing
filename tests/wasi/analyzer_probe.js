// Does the playground's clang run the static analyzer? usage: WASI_KIT_SITE=<site> node --experimental-wasm-exnref tests/wasi/analyzer_probe.js
'use strict';
const {Toolchain} = require('./toolchain.js');
const SRC = `#include <stdlib.h>
#include <string.h>
int f(int n) {
  int* p = (int*)malloc(sizeof(int) * n);
  if (n > 3) return 1;      // leak of p
  p[0] = 1;
  free(p);
  return p[0];              // use after free
}
int g(int* q) { if (!q) { } return *q; }
int h() { int* z = 0; return *z; }
int d() { int x; return x + 1; }
int main() { char buf[4]; strcpy(buf, "too long"); return f(1) + g(0) + h() + d(); }
`;
(async () => {
  const tc = await Toolchain.create();
  const api = tc.api, memfs = api.memfs;
  const clang = await api.getModule('clang');
  memfs.addFile('a.c', new TextEncoder().encode(SRC));
  const base = api.compileArgs({input: 'a.c', obj: 'a.o', lang: 'c', opt: '0', exceptions: false, includes: ['/']});
  const at = base.indexOf('-emit-obj');
  const head = base.slice(0, at), mid = base.slice(at + 1, base.indexOf('-o'));
  const run = async (name, extra) => {
    tc.log.length = 0;
    const t0 = Date.now(); let err = null;
    try { await api.run(clang, 'clang', ...head, ...extra, '-fmessage-length=0', ...mid, '-x', 'c', 'a.c'); } catch (e) { err = e.message; }
    console.log(`== ${name}: ${Date.now() - t0} ms ${err || ''}`);
    console.log(tc.log.join('').replace(/\x1b\[[0-9;]*m/g, '').split('\n').filter(l => /warning|error|note:/.test(l)).join('\n'));
  };
  await run('analyze', ['-analyze', '-analyzer-checker=core,deadcode,security,unix,alpha.security.ArrayBoundV2', '-analyzer-output=text']);
  await run('list checkers', ['-analyzer-checker-help']);
})().catch(e => { console.error(e); process.exit(1); });
