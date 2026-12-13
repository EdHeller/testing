// Tests of wasmdebug.js (pause and breakpoints): a program is built with line tables, rewritten, and run with the hooks the playground uses.
// usage: WASI_KIT_SITE=<site folder> node --experimental-wasm-exnref --experimental-wasm-jspi tests/wasi/debug_tests.js
'use strict';
const path = require('path');
const {Toolchain} = require('./toolchain.js');
const {API, ROOT} = require('./wasi_host.js');
const {runProgram} = require('./wasi_host.js');
const WasmDebug = require(path.join(ROOT, 'wasmdebug.js'));

let fails = 0;
const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fails++; };

const SRC = `#include <stdio.h>
static int sq(int x) { return x * x; }
int main(void) {
  int total = 0;
  for (int i = 1; i <= 3; i++) {
    total += sq(i);
  }
  printf("total %d\\n", total);
  return 0;
}
`;

(async () => {
  const tc = await Toolchain.create();
  const api = tc.api, memfs = api.memfs;
  const build = async (source, {name = 't.c', lang = 'c', opt = '0', exceptions = false} = {}) => {
    const enc = new TextEncoder();
    if (exceptions && lang !== 'c') await tc.loadEh();
    await api.compile({input: name, contents: enc.encode(source), obj: 'main.o', lang, opt, includes: ['/'], exceptions,
                       extraArgs: ['-debug-info-kind=line-tables-only', '-dwarf-version=5']});
    await api.compile({input: 'vibe_stub.c', contents: enc.encode(WasmDebug.debugStubSource), obj: 'stub.o', lang: 'c', opt: '0', includes: ['/']});
    await api.link(['main.o', 'stub.o'], 'out.wasm', {exceptions: !!exceptions && lang !== 'c', cxx: lang !== 'c'});
    return Buffer.from(memfs.getFileContents('out.wasm'));
  };
  const runWith = async (bytes, hooks, args = []) => {
    API.debugHooks = hooks;
    try { return await runProgram(bytes, {args, timeout: 20000}); } finally { API.debugHooks = null; }
  };

  // 1. breakpoints at -O0
  let wasm = await build(SRC);
  let r = WasmDebug.instrument(wasm, {projectPaths: ['t.c'], breakpoints: [{path: 't.c', line: 6}, {path: 't.c', line: 8}, {path: 't.c', line: 7}, {path: 't.c', line: 1}], pause: false});
  check(r.instrumented && r.bytes.length > wasm.length, `instrumented: ${wasm.length} -> ${r.bytes.length} bytes`);
  check(r.bound.map(b => b.line).join() === '6,8', 'lines with code are bound: ' + r.bound.map(b => b.line));
  check(r.unbound.map(b => b.line).join() === '7,1', 'lines without code are not: ' + r.unbound.map(b => b.line));
  let hits = [];
  let out = await runWith(r.bytes, {check: id => { const s = r.sites[id]; if (s && s.kind === 'breakpoint') { hits.push(s.line); return 1; } return 0; }, pause: async () => {}});
  check(out.exit === 0 && out.stdout.toString() === 'total 14\n', 'the program still runs and prints: ' + JSON.stringify(out.stdout.toString()) + ' ' + (out.trap || ''));
  check(hits.join() === '6,6,6,8', 'the breakpoints are hit in order: ' + hits.join());

  // 2. a pause waits, then the program goes on
  hits = [];
  let waiting = 0, resume;
  out = await runWith(r.bytes, {check: id => (r.sites[id].line === 8 ? 1 : 0), pause: id => new Promise(res => { waiting++; hits.push(r.sites[id].line); setTimeout(res, 50); })});
  check(out.exit === 0 && out.stdout.toString() === 'total 14\n' && waiting === 1 && hits[0] === 8, 'the program waits in pause and then goes on (stopped at line ' + hits[0] + ')');
  void resume;

  // 3. checks at functions and loops: a loop that never ends can be stopped
  const LOOP = `#include <stdio.h>
int spin(int n) {
  volatile int x = 0;
  while (1) {
    x += n;
  }
  return x;
}
int main(void) {
  puts("start");
  fflush(stdout);
  return spin(1);
}
`;
  wasm = await build(LOOP);
  r = WasmDebug.instrument(wasm, {projectPaths: ['t.c'], breakpoints: [], pause: true});
  const kinds = r.sites.filter(Boolean);
  check(kinds.length >= 3 && kinds.every(s => s.kind === 'check' && s.path === 't.c' && s.line > 0), `checks at the functions and the loop of the project: ${kinds.map(s => s.line)}`);
  let calls = 0, stoppedAt = null;
  out = await runWith(r.bytes, {check: () => (++calls === 100000 ? 1 : 0), pause: async id => { stoppedAt = r.sites[id]; throw new API.ProcExit(7); }});
  check(out.exit === 7 && stoppedAt && stoppedAt.line >= 4 && stoppedAt.line <= 6 && out.stdout.toString() === 'start\n', `an endless loop is stopped after ${calls} checks, at line ${stoppedAt && stoppedAt.line}`);

  // 4. optimised code and C++ with exceptions
  const CXX = `#include <iostream>
#include <stdexcept>
#include <vector>
int f(int n) {
  if (n > 2) throw std::runtime_error("big");
  return n;
}
int main() {
  std::vector<int> v;
  for (int i = 0; i < 5; i++) {
    try { v.push_back(f(i)); } catch (const std::exception& e) { std::cout << e.what() << "\\n"; }
  }
  std::cout << v.size() << "\\n";
}
`;
  for (const opt of ['0', '2']) {
    wasm = await build(CXX, {name: 't.cc', lang: 'c++', opt, exceptions: 'exnref'});
    r = WasmDebug.instrument(wasm, {projectPaths: ['t.cc'], breakpoints: [{path: 't.cc', line: 11}, {path: 't.cc', line: 5}], pause: true});
    let n = 0;
    out = await runWith(r.bytes, {check: id => { n++; return r.sites[id].kind === 'breakpoint' ? 1 : 0; }, pause: async () => { await new Promise(res => setTimeout(res, 0)); }});
    check(out.exit === 0 && out.stdout.toString() === 'big\nbig\n3\n', `C++ with exceptions, -O${opt}: ${JSON.stringify(out.stdout.toString())} (${n} checks, bound lines ${r.bound.map(b => b.line)}, ${out.trap || ''})`);
  }
  // library code is not instrumented: the sites are all in the project file
  check(r.sites.filter(Boolean).every(s => s.path === 't.cc'), 'only the project\'s own code has checks (no libc++ templates)');

  console.log(fails ? fails + ' FAILURE(S)' : 'ALL PASSED');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
