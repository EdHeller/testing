#!/usr/bin/env node
// Builds each program in programs/ (C or C++) with the playground's clang + lld and runs it on the WASI layer; a program passes when it prints "ok"
// as its last line and exits with 0.   node run_programs.js [filter]
'use strict';
const fs = require('fs'), path = require('path');
const {Toolchain} = require('./toolchain.js');
(async () => {
  const filter = process.argv[2] || '';
  const dir = path.join(__dirname, 'programs');
  const tc = await Toolchain.create();
  let pass = 0, fail = 0;
  for (const f of fs.readdirSync(dir).filter(f => /\.(c|cc|cpp)$/.test(f) && f.includes(filter)).sort()) {
    const lang = f.endsWith('.c') ? 'c' : 'c++';
    for (const [label, opt, exceptions] of lang === 'c' ? [['-O0', '0', false], ['-O2', '2', false]] : [['-O2', '2', false], ['-O2 exceptions', '2', 'exnref']]) {
      const t0 = Date.now();
      const b = await tc.build(fs.readFileSync(path.join(dir, f)), {lang, opt, exceptions, std: lang === 'c' ? 'gnu17' : 'c++20'});
      let problem = null;
      if (!b.wasm) problem = 'did not build: ' + b.log.split('\n').filter(l => /error/.test(l)).slice(0, 3).join(' | ');
      else {
        const r = await tc.run(b.wasm, {timeout: 120000});
        const out = r.stdout.toString().trim().split('\n').pop();
        if (r.exit !== 0 || out !== 'ok') problem = `exit ${r.exit} ${r.trap || ''} output ${JSON.stringify(r.stdout.toString().slice(0, 400))} ${r.stderr.toString().slice(0, 200)}`;
      }
      if (problem) { ++fail; console.log(`FAIL ${f} (${label}): ${problem}`); } else { ++pass; console.log(`PASS ${f} (${label}) ${Date.now() - t0} ms`); }
    }
  }
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
