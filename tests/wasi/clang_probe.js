// What can the playground's clang answer for editor help? Tries -ast-dump=json (with a filter), -code-completion-at and the static analyzer.
// usage: WASI_KIT_SITE=<site folder> node --experimental-wasm-exnref tests/wasi/clang_probe.js
'use strict';
const {Toolchain} = require('./toolchain.js');
const SRC = `#include <iostream>
#include <vector>
struct Counter {
  int value = 0;
  int bump(int by) { value += by; return value; }
};
int add(int a, int b) { return a + b; }
int main() {
  Counter c;
  std::vector<int> v = {1, 2, 3};
  auto total = add(1, 2);
  c.bump(total);
  v.
  int* p = nullptr;
  *p = 3;
  return 0;
}
`;
(async () => {
  const tc = await Toolchain.create();
  const api = tc.api, memfs = api.memfs;
  const clang = await api.getModule('clang');
  const enc = new TextEncoder();
  memfs.addFile('probe.cc', enc.encode(SRC));
  const base = api.compileArgs({input: 'probe.cc', obj: 'probe.o', lang: 'c++', opt: '0', exceptions: false, includes: ['/']});
  // the arguments up to -emit-obj ... -o ... -x c++ input: replace the action and the output
  const head = base.slice(0, base.indexOf('-emit-obj')), mid = base.slice(base.indexOf('-emit-obj') + 1, base.indexOf('-o'));
  const attempt = async (name, actionArgs, input = 'probe.cc') => {
    tc.log.length = 0;
    const t0 = Date.now();
    let error = null;
    try { await api.run(clang, 'clang', ...head, ...actionArgs, ...mid, '-x', 'c++', input); } catch (e) { error = e.message; }
    const out = tc.log.join('').replace(/\x1b\[[0-9;]*m/g, '');
    console.log(`== ${name}: ${Date.now() - t0} ms, ${out.length} chars${error ? ', ' + error : ''}`);
    return out;
  };
  memfs.addFile('probe2.cc', enc.encode(`#include <cstdio>
#include <string>
int add(int a, int b) { return a + b; }
int add(int a, int b, int c) { return a + b + c; }
/// Counts things.
struct Counter { int value = 0; /// Adds by.
  int bump(int by) { value += by; return value; } };
int main() {
  Counter c;
  add(1, 2);
  c.bump(1);
  std::string s = "x";
  s.append("y");
  std::printf("%d", 1);
  int total = 3;
  auto n = total + 1;
  return 0;
}
`));
  let out;
  out = await attempt('overloads add( (line 10 col 7)', ['-fsyntax-only', '-code-completion-at=probe2.cc:10:7'], 'probe2.cc');
  console.log(out.split('\n').filter(l => /^(OVERLOAD|COMPLETION)/.test(l)).slice(0, 6).join('\n'));
  out = await attempt('overloads c.bump( (line 11 col 10)', ['-fsyntax-only', '-code-completion-at=probe2.cc:11:10'], 'probe2.cc');
  console.log(out.split('\n').filter(l => /^(OVERLOAD|COMPLETION)/.test(l)).slice(0, 6).join('\n'));
  out = await attempt('overloads s.append( (line 13 col 12)', ['-fsyntax-only', '-code-completion-at=probe2.cc:13:12'], 'probe2.cc');
  console.log(out.split('\n').filter(l => /^(OVERLOAD|COMPLETION)/.test(l)).length, out.split('\n').filter(l => /^OVERLOAD/.test(l)).slice(0, 3).join('\n'));
  out = await attempt('overloads printf( (line 14 col 14)', ['-fsyntax-only', '-code-completion-at=probe2.cc:14:14'], 'probe2.cc');
  console.log(out.split('\n').filter(l => /^OVERLOAD/.test(l)).slice(0, 2).join('\n'));
  out = await attempt('completion at the start of an identifier in main (line 16 col 15)', ['-fsyntax-only', '-code-completion-at=probe2.cc:16:15', '-code-completion-brief-comments'], 'probe2.cc');
  const lines = out.split('\n').filter(l => /^COMPLETION/.test(l));
  console.log(lines.length, 'items;', lines.filter(l => /total|Counter|add|bump|printf/.test(l)).slice(0, 8).join('\n'));
  // probes: types through error messages
  memfs.addFile('probe3.cc', enc.encode(`#include <vector>
#include <string>
struct Counter { int value = 0; };
int main() {
  Counter c;
  std::vector<int> v = {1};
  auto total = v.size();
  int arr[3] = {1, 2, 3};
  { __typeof__(c) *__vibe_p1 = 0; (void)(*__vibe_p1).__vibe; }
  { __typeof__(v) *__vibe_p2 = 0; (void)(*__vibe_p2).__vibe; }
  { __typeof__(total) *__vibe_p3 = 0; (void)(*__vibe_p3).__vibe; }
  { __typeof__(arr) *__vibe_p4 = 0; (void)(*__vibe_p4).__vibe; }
  { __typeof__(c.value) *__vibe_p5 = 0; (void)(*__vibe_p5).__vibe; }
  { __typeof__(v.size()) *__vibe_p6 = 0; (void)(*__vibe_p6).__vibe; }
  { __typeof__(main) *__vibe_p7 = 0; (void)(*__vibe_p7).__vibe; }
  { __typeof__(std::string("a") + "b") *__vibe_p8 = 0; (void)(*__vibe_p8).__vibe; }
  return 0;
}
`));
  out = await attempt('type probes', ['-fsyntax-only'], 'probe3.cc');
  console.log(out.split('\n').filter(l => /error:/.test(l)).join('\n'));
})().catch(e => { console.error(e); process.exit(1); });
