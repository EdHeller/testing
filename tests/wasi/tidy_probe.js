// Does clang-tidy run in the playground's WASI host? usage: WASI_KIT_ROOT=<kit> WASI_KIT_SITE=<kit> TIDY=<clang-tidy.wasm> node --experimental-wasm-exnref tests/wasi/tidy_probe.js
'use strict';
const fs = require('fs');
const {Toolchain} = require('./toolchain.js');
const SRC = `#include <vector>
#include <string>
#include <iostream>
struct Widget { int v; Widget(int x) : v(x) {} };
int main() {
  std::vector<int> v = {1, 2, 3};
  for (unsigned i = 0; i < v.size(); i++) std::cout << v[i] << "\\n";
  Widget* w = new Widget(3);
  if (w != NULL) { std::string s = "a"; s = s + "b"; }
  return 0;
}
`;
(async () => {
  const tc = await Toolchain.create();
  const api = tc.api, memfs = api.memfs;
  api.moduleCache['clang-tidy'] = new WebAssembly.Module(fs.readFileSync(process.env.TIDY));
  memfs.addFile('work/a.cpp', new TextEncoder().encode(SRC));
  const cc1 = api.compileArgs({input: 'work/a.cpp', obj: 'a.o', lang: 'c++', opt: '0', exceptions: false, includes: ['/work']});
  const drv = [];
  for (let i = 1; i < cc1.length; i++) {
    const a = cc1[i];
    if (a === '-internal-isystem') drv.push('-isystem', cc1[++i]);
    else if (a === '-I') drv.push('-I', cc1[++i]);
    else if (/^-D/.test(a) || /^-std=/.test(a) || a === '-fcxx-exceptions' || a === '-fexceptions') drv.push(a);
  }
  console.log('driver args:', drv.join(' '));
  const run = async (checks) => {
    tc.log.length = 0; const t0 = Date.now(); let err = '';
    const clang = api.moduleCache['clang-tidy'];
    try { await api.run(clang, 'clang-tidy', `-checks=${checks}`, '/work/a.cpp', '--', '--target=wasm32-wasip1', '-nostdinc', '-nostdinc++', '-x', 'c++', ...drv); } catch (e) { err = e.message; }
    console.log(`== ${checks}: ${Date.now() - t0} ms ${err}`);
    console.log(tc.log.join('').replace(/\x1b\[[0-9;]*m/g, '').split('\n').filter(l => !/^> /.test(l)).slice(0, 40).join('\n'));
  };
  await run('-*,modernize-*,readability-*,bugprone-*,performance-*');
})().catch(e => { console.error(e); process.exit(1); });
