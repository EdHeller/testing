#!/usr/bin/env node
// Makes a zip to run on a real Windows PC, with nothing to install there: the Windows C self-test (tests/win_c_test.c, x64 and ARM64) and GCC's
// c-torture tests (samples/c-torture.json.gz) at -O2 and -O0, all built for windows-x86_64 by the page's own Build code, plus run.cmd/run.ps1.
//   node tests/windows_bundle/make_bundle.js [work dir] [--opts 2,0] [--jobs 4]
// The work dir keeps the sources, the builds and the bundle; a step whose output is already there is skipped. The result is <work>/windows-test.zip
// (needs the zip command; without it, the folder <work>/windows-test is the bundle). On Windows: extract it, double-click run.cmd, send back results-*.txt.
// Each c-torture line of the manifest carries the test's result under Wine (tests/wasi/baseline_c_torture_windows-x86_64_O*.json), so run.ps1 can
// tell a failure that is new on real Windows from one Wine has too.
'use strict';
const fs = require('fs'), path = require('path'), os = require('os'), cp = require('child_process'), zlib = require('zlib');
const argv = process.argv.slice(2);
const opt = n => { const i = argv.indexOf(n); return i >= 0 ? argv[i + 1] : undefined; };
const work = path.resolve(argv.find((a, i) => !a.startsWith('--') && !(i > 0 && argv[i - 1].startsWith('--'))) || path.join(os.tmpdir(), 'windows-test'));
const opts = (opt('--opts') || '2,0').split(',');
const jobs = opt('--jobs') || String(Math.max(1, os.cpus().length));
const root = path.join(__dirname, '..', '..');
const node = (args, cwd) => { const r = cp.spawnSync(process.execPath, args, {cwd: cwd || root, stdio: 'inherit'}); if (r.status !== 0) throw new Error('failed: node ' + args.join(' ')); };

const src = path.join(work, 'src'), bundle = path.join(work, 'windows-test');
fs.mkdirSync(bundle, {recursive: true});

// the c-torture sources, from the page's sample
if (!fs.existsSync(src)) {
  const files = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(root, 'samples', 'c-torture.json.gz'))).toString('utf8')).files;
  for (const [p, text] of Object.entries(files)) if (p.startsWith('tests/')) {
    const f = path.join(src, p.slice('tests/'.length)); fs.mkdirSync(path.dirname(f), {recursive: true}); fs.writeFileSync(f, text);
  }
}

// the self-test, for x64 and ARM64 (run.ps1 runs the ARM64 one only on an ARM64 PC)
for (const [target, name] of [['windows-x86_64', 'win_c_test-x64.exe'], ['windows-aarch64', 'win_c_test-arm64.exe']])
  if (!fs.existsSync(path.join(bundle, name))) node(['tests/build_target_program.js', target, 'tests/win_c_test.c', path.join(bundle, name)]);

// c-torture: built by run_c_torture_targets.js (the same flags as the Wine baseline), kept, and listed with the Wine result
const tests = fs.readdirSync(src).filter(f => f.endsWith('.c')).sort();   // (the same order run_c_torture_targets.js numbers them in)
for (const o of opts) {
  const ct = path.join(work, 'ct-O' + o), exeDir = path.join(ct, 'exe');
  if (!fs.existsSync(exeDir)) node(['run_c_torture_targets.js', src, '--target', 'windows-x86_64', '--opt', o, '--jobs', jobs, '--out', ct, '--keep'], path.join(root, 'tests', 'wasi'));
  const baselineFile = path.join(root, 'tests', 'wasi', `baseline_c_torture_windows-x86_64_O${o}.json`);
  const wine = fs.existsSync(baselineFile) ? JSON.parse(fs.readFileSync(baselineFile, 'utf8')) : {};
  const out = path.join(bundle, 'O' + o);
  fs.mkdirSync(out, {recursive: true});
  const lines = [`# exe<TAB>test<TAB>result under Wine (baseline_c_torture_windows-x86_64_O${o}.json), built for windows-x86_64 at -O${o}`];
  tests.forEach((file, i) => {
    const exe = `t${String(i + 1).padStart(4, '0')}.exe`;
    if (!fs.existsSync(path.join(exeDir, exe))) return;   // (did not compile)
    fs.copyFileSync(path.join(exeDir, exe), path.join(out, exe));
    lines.push([exe, file, (wine[file] || 'pass').replace(/[\t\r\n]+/g, ' ')].join('\t'));
  });
  fs.writeFileSync(path.join(out, 'manifest.tsv'), lines.join('\r\n') + '\r\n');
  console.log(`-O${o}: ${lines.length - 1} programs of ${tests.length} tests`);
}

for (const f of ['run.ps1', 'run.cmd']) fs.copyFileSync(path.join(__dirname, f), path.join(bundle, f));
fs.writeFileSync(path.join(bundle, 'README.txt'), [
  'Windows tests for the wasm-clang playground: programs its own Build made for Windows.',
  '',
  '1. Extract this zip (right-click > Extract All).',
  '2. Double-click run.cmd. If Windows says it protected your PC: More info > Run anyway.',
  '   It runs the C self-test, then GCC\'s c-torture programs at -O2 and -O0 (a few minutes).',
  '3. Send back the file results-<date>.txt it writes in this folder (it has no user or computer name).',
  ''].join('\r\n'));

const zipFile = path.join(work, 'windows-test.zip');
fs.rmSync(zipFile, {force: true});
const z = cp.spawnSync('zip', ['-9', '-q', '-r', zipFile, 'windows-test'], {cwd: work, stdio: 'inherit'});
if (z.error || z.status !== 0) console.log(`no zip made (${z.error ? 'zip not found' : 'zip failed'}); the bundle is ${bundle}`);
else console.log(`bundle: ${zipFile}`);
