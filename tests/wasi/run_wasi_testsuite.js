#!/usr/bin/env node
// Runs the WebAssembly/wasi-testsuite (prebuilt tests for WASI preview 1: C, Rust, AssemblyScript) against the playground's WASI layer.
//   node run_wasi_testsuite.js <wasi-testsuite checkout (branch prod/testsuite-base)> [name-filter] [--expect expected.json] [--write-expect file]
// A test passes when the exit code, stdout and stderr match its .json (see doc/specification.md in the testsuite). Known failures are kept
// in expected_failures.json (name -> reason) so that a new failure (or an unexpected pass) is reported.
'use strict';
const fs = require('fs'), path = require('path');
const {runProgram} = require('./wasi_host.js');
(async () => {
  const argv = process.argv.slice(2), pos = [];
  let expectFile = path.join(__dirname, 'expected_failures.json'), writeExpect = null;
  for (let i = 0; i < argv.length; ++i) {
    if (argv[i] === '--expect') expectFile = argv[++i]; else if (argv[i] === '--write-expect') writeExpect = argv[++i]; else pos.push(argv[i]);
  }
  const suite = pos[0], filter = pos[1] || '';
  if (!suite) { console.error('usage: run_wasi_testsuite.js <checkout> [filter]'); process.exit(2); }
  const expected = fs.existsSync(expectFile) ? JSON.parse(fs.readFileSync(expectFile, 'utf8')) : {};
  const dirs = [];
  for (const lang of fs.readdirSync(path.join(suite, 'tests'))) {
    const d = path.join(suite, 'tests', lang, 'testsuite', 'wasm32-wasip1');
    if (fs.existsSync(d)) dirs.push([lang, d]);
  }
  const results = {}; let pass = 0, fail = 0, xfail = 0, xpass = 0, newFail = [];
  for (const [lang, d] of dirs) {
    for (const f of fs.readdirSync(d).filter(f => f.endsWith('.wasm')).sort()) {
      const name = `${lang}/${f.replace(/\.wasm$/, '')}`;
      if (filter && !name.includes(filter)) continue;
      let spec = {};
      const jf = path.join(d, f.replace(/\.wasm$/, '.json'));
      if (fs.existsSync(jf)) spec = JSON.parse(fs.readFileSync(jf, 'utf8'));
      const t = Date.now();
      const r = await runProgram(fs.readFileSync(path.join(d, f)), {
        name: f, args: spec.args || [], env: spec.env || {}, root: spec.root ? path.join(d, spec.root) : null, noPreopen: !spec.root, stdin: '' });
      const wantExit = spec.exit_code || 0, wantOut = spec.stdout || '', wantErr = spec.stderr || '';
      const problems = [];
      if (r.exit !== wantExit) problems.push(`exit ${r.exit}${r.trap ? ' (' + r.trap.split('\n')[0] + ')' : ''}, expected ${wantExit}`);
      if (spec.stdout !== undefined && r.stdout.toString('utf8') !== wantOut) problems.push(`stdout ${JSON.stringify(r.stdout.toString('utf8').slice(0, 120))} != ${JSON.stringify(wantOut.slice(0, 120))}`);
      if (spec.stderr !== undefined && r.stderr.toString('utf8') !== wantErr) problems.push(`stderr ${JSON.stringify(r.stderr.toString('utf8').slice(0, 120))}`);
      const ok = problems.length === 0;
      results[name] = ok ? null : problems.join('; ');
      if (ok && !expected[name]) { ++pass; console.log(`PASS ${name} (${Date.now() - t} ms)`); }
      else if (!ok && expected[name]) { ++xfail; console.log(`XFAIL ${name}: ${problems[0]}   [known: ${expected[name]}]`); }
      else if (ok) { ++xpass; console.log(`XPASS ${name}: passes now, remove it from the known failures`); newFail.push(name); }
      else { ++fail; newFail.push(name); console.log(`FAIL ${name}: ${problems.join('; ')}`); }
    }
  }
  console.log(`\n${pass} passed, ${xfail} known failures, ${fail} new failures, ${xpass} unexpected passes`);
  if (writeExpect) { const o = {}; for (const [k, v] of Object.entries(results)) if (v) o[k] = v; fs.writeFileSync(writeExpect, JSON.stringify(o, null, 1)); }
  process.exit(fail || xpass ? 1 : 0);
})();
