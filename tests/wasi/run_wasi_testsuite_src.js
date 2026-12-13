#!/usr/bin/env node
// The C tests of the WebAssembly/wasi-testsuite, built from source by the playground's own clang + lld (WebAssembly) and then run on the
// playground's WASI layer: this checks the compiler, wasi-libc and the file system together ("do the programs we generate behave?").
//   node run_wasi_testsuite_src.js <wasi-testsuite checkout, main branch (has tests/c/src)> [filter]
'use strict';
const fs = require('fs'), path = require('path');
const {Toolchain} = require('./toolchain.js');
(async () => {
  const [suite, filter = ''] = process.argv.slice(2);
  if (!suite) { console.error('usage: run_wasi_testsuite_src.js <checkout> [filter]'); process.exit(2); }
  const src = path.join(suite, 'tests', 'c', 'src');
  const expectFile = path.join(__dirname, 'expected_failures_src.json');
  const expected = fs.existsSync(expectFile) ? JSON.parse(fs.readFileSync(expectFile, 'utf8')) : {};
  const tc = await Toolchain.create();
  let pass = 0, fail = 0, xfail = 0, xpass = 0;
  for (const f of fs.readdirSync(src).filter(f => f.endsWith('.c')).sort()) {
    const name = f.replace(/\.c$/, '');
    if (filter && !name.includes(filter)) continue;
    const jf = path.join(src, name + '.json');
    const spec = fs.existsSync(jf) ? JSON.parse(fs.readFileSync(jf, 'utf8')) : {};
    // some tests need a directory in the root: the testsuite keeps them next to the sources
    const root = spec.root ? path.join(src, spec.root) : null;
    const r = await tc.buildAndRun(fs.readFileSync(path.join(src, f)), {lang: 'c', opt: '2', run: {name: name + '.wasm', args: spec.args || [], env: spec.env || {}, root: root && fs.existsSync(root) ? root : null, noPreopen: !spec.root}});
    const problems = [];
    if (!r.built) problems.push('did not build: ' + (r.error || '') + r.log.split('\n').filter(l => /error/.test(l)).slice(0, 2).join(' | '));
    else {
      if (r.exit !== (spec.exit_code || 0)) problems.push(`exit ${r.exit}${r.trap ? ' (' + r.trap.split('\n')[0] + ')' : ''}, expected ${spec.exit_code || 0}`);
      if (spec.stdout !== undefined && r.stdout.toString() !== spec.stdout) problems.push('stdout differs');
    }
    const ok = !problems.length;
    if (ok && !expected[name]) { ++pass; console.log(`PASS ${name}`); }
    else if (!ok && expected[name]) { ++xfail; console.log(`XFAIL ${name}: ${problems[0]}  [known: ${expected[name]}]`); }
    else if (ok) { ++xpass; console.log(`XPASS ${name}`); }
    else { ++fail; console.log(`FAIL ${name}: ${problems.join('; ')}`); }
  }
  console.log(`\n${pass} passed, ${xfail} known failures, ${fail} new failures, ${xpass} unexpected passes`);
  process.exit(fail || xpass ? 1 : 0);
})();
