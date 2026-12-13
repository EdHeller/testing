#!/usr/bin/env node
// gcc.c-torture/execute: ~1700 small C programs from the GCC test suite that check code generation and the C library.
//   node run_c_torture.js <dir with the .c files> [--opt 0|1|2|3|s] [--jobs N] [--filter text] [--limit N] [--every N] [--write-baseline] [--timeout ms]
// Each test is classified: pass, compile-error (clang refuses it: GNU extensions or tests for GCC itself), link-error (something this wasi-libc lacks),
// trap/exit-N (it ran and failed) or timeout. baseline_c_torture.json lists what is known to fail with the reason; a result that differs
// from the baseline is reported, so a change in the compiler, the library or the WASI layer shows.
'use strict';
const fs = require('fs'), path = require('path');
const {runPool} = require('./pool.js');
(async () => {
  const argv = process.argv.slice(2);
  const opt = n => { const i = argv.indexOf(n); return i >= 0 ? argv[i + 1] : undefined; };
  const dir = argv.find(a => !a.startsWith('--') && fs.existsSync(a) && fs.statSync(a).isDirectory());
  if (!dir) { console.error('usage: run_c_torture.js <dir> [options]'); process.exit(2); }
  const o = opt('--opt') || '2', filter = opt('--filter') || '', limit = +(opt('--limit') || 1e9), workers = +(opt('--jobs') || 4), timeout = +(opt('--timeout') || 120000);
  const baselineFile = path.join(__dirname, `baseline_c_torture_O${o}.json`);
  const notes = JSON.parse(fs.readFileSync(path.join(__dirname, 'c_torture_notes.json'), 'utf8'));
  const baseline = fs.existsSync(baselineFile) ? JSON.parse(fs.readFileSync(baselineFile, 'utf8')) : {};
  const every = +(opt('--every') || 1);
  const files = fs.readdirSync(dir).filter(f => f.endsWith('.c') && f.includes(filter)).sort().filter((_, i) => i % every === 0).slice(0, limit);
  const jobs = files.map(file => ({dir, file, opt: o}));
  let n = 0;
  const results = await runPool({handler: require.resolve('./c_torture_handler.js'), jobs, workers, timeoutMs: timeout, init: {dir},
    onResult: r => { if (++n % 50 === 0) console.error(`  ${n}/${jobs.length}`); }});
  const counts = {}, changed = [], now = {};
  for (const r of results) {
    counts[r.status] = (counts[r.status] || 0) + 1;
    now[r.job.file] = r.status === 'pass' ? 'pass' : `${r.status}: ${r.detail || ''}`.slice(0, 160);
    const was = baseline[r.job.file] || 'pass';
    if (was.split(':')[0] !== r.status) changed.push(`${r.job.file}: ${was.split(':')[0]} -> ${r.status}${r.detail ? ' (' + r.detail.slice(0, 120) + ')' : ''}`);
  }
  console.log(`\ngcc.c-torture/execute at -O${o}: ${results.length} tests`);
  for (const [k, v] of Object.entries(counts).sort((a, b) => b[1] - a[1])) console.log(`  ${k}: ${v}`);
  if (argv.includes('--write-baseline')) {
    const out = {}; for (const [k, v] of Object.entries(now)) if (v !== 'pass') out[k] = notes[k] ? `${v.split(':')[0]}: ${notes[k]}` : v;
    fs.writeFileSync(baselineFile, JSON.stringify(out, null, 1)); console.log(`baseline written to ${baselineFile}`);
  } else if (changed.length) { console.log(`\n${changed.length} differ from the baseline:`); for (const c of changed) console.log('  ' + c); }
  else console.log('same as the baseline');
  process.exit(argv.includes('--write-baseline') || !changed.length ? 0 : 1);
})();
