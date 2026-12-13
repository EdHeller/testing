#!/usr/bin/env node
// Runs GCC's c-torture "execute" tests with the C compiler of THIS machine and logs every result. Meant for the systems the playground cannot
// run its own output on: a real Mac, a real Windows PC, a BSD, a real ARM or RISC-V board. It needs only Node and a C compiler (clang, gcc or cc);
// the tests come from samples/c-torture.json.gz (the same ones as the playground sample), so no GCC checkout is needed.
//
//   node tests/run_c_torture_here.js [--cc clang] [--opt 2] [--jobs 4] [--only text] [--limit N] [--timeout ms] [--log file] [--keep dir]
//        [--run 'wine64'] [--exe .exe]      (run the programs with another program, and name them with a suffix: a Windows compiler's output under Wine)
//
// Each test is built (-w -O<opt> -std=... plus the flags the test asks for, -lm) and run; exit status 0 is a pass. A failure that is on the sample's
// "expected" list (GCC extensions, tests of GCC's optimizer: the same ones that fail on WebAssembly) is printed "expected"; anything else is "NEW",
// and the script exits 1 if there is a NEW one. The log has one line per test, the compiler and system, and the totals; the JSON next to it has the results.
'use strict';
const fs = require('fs'), os = require('os'), path = require('path'), zlib = require('zlib'), cp = require('child_process');

const argv = process.argv.slice(2);
const opt = n => { const i = argv.indexOf('--' + n); return i < 0 ? undefined : argv[i + 1]; };
const optLevel = opt('opt') || '2', jobs = +(opt('jobs') || Math.max(1, os.cpus().length)), only = opt('only') || '', limit = +(opt('limit') || 0);
const timeoutMs = +(opt('timeout') || 20000);
const stamp = new Date().toISOString().replace(/[:T]/g, '-').slice(0, 19);
const logFile = path.resolve(opt('log') || `c_torture_${os.platform()}_${os.arch()}_O${optLevel}_${stamp}.log`);
const isWin = os.platform() === 'win32';
const runWith = (opt('run') || '').split(/\s+/).filter(Boolean), exeSuffix = opt('exe') !== undefined ? opt('exe') : (isWin ? '.exe' : '');

function findCompiler() {
  const cands = opt('cc') ? [opt('cc')] : [process.env.CC, 'clang', 'gcc', 'cc'].filter(Boolean);
  for (const c of cands) {
    const r = cp.spawnSync(c, ['--version'], {encoding: 'utf8', shell: isWin});
    if (!r.error && r.status === 0) return {cc: c, version: r.stdout.split('\n')[0]};
  }
  console.error('No C compiler found (tried ' + cands.join(', ') + '). Install clang or gcc, or pass --cc <compiler>.'); process.exit(2);
}
const {cc, version} = findCompiler();

// ---- the tests ----------------------------------------------------------------------------------------------------------------------------------
const files = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, '..', 'samples', 'c-torture.json.gz'))).toString('utf8')).files;
const mk = files['tests.mk'];
const words = name => ((new RegExp('^' + name + ' := (.*)$', 'm')).exec(mk) || [, ''])[1].trim().split(/\s+/).filter(Boolean);
const ALL = words('ALL'), KNOWN = new Set(words('KNOWN'));
const std = {}, extra = {};
for (const m of mk.matchAll(/^STD_(\S+) := (.*)$/gm)) std[m[1]] = m[2].trim();
// (the sample spells the flags the way the page's compiler takes them; a normal driver wants -fno-strict-aliasing)
for (const m of mk.matchAll(/^FLAGS_(\S+) := (.*)$/gm)) extra[m[1]] = m[2].trim().split(/\s+/).filter(Boolean).map(f => f === '-relaxed-aliasing' ? '-fno-strict-aliasing' : f);
// failures that are about the target and not about GCC (tests/wasi/c_torture_target_notes.json), with the reason
let targetNotes = {};
try { targetNotes = JSON.parse(fs.readFileSync(path.join(__dirname, 'wasi', 'c_torture_target_notes.json'), 'utf8')); } catch (e) { /* not in this copy */ }
const noteFor = n => { const t = targetNotes[n + '.c']; return t ? Object.entries(t).map(([k, v]) => (k === '*' ? '' : `[${k}] `) + v).join(' | ') : ''; };
const work = path.resolve(opt('keep') || fs.mkdtempSync(path.join(os.tmpdir(), 'ctorture-')));
fs.mkdirSync(work, {recursive: true});
for (const [p, text] of Object.entries(files)) if (p.startsWith('tests/')) { fs.mkdirSync(path.dirname(path.join(work, p)), {recursive: true}); fs.writeFileSync(path.join(work, p), text); }

let list = ALL.filter(n => n.includes(only));
if (limit) list = list.slice(0, limit);

const run = (cmd, args, o) => new Promise(resolve => {
  const t0 = Date.now();
  cp.execFile(cmd, args, {timeout: o.timeout, maxBuffer: 1 << 22, killSignal: 'SIGKILL', cwd: o.cwd, windowsHide: true}, (err, stdout, stderr) =>
    resolve({err, stdout: String(stdout || ''), stderr: String(stderr || ''), ms: Date.now() - t0}));
});

async function one(name) {
  const src = path.join(work, 'tests', name + '.c'), exe = path.join(work, 'tests', 't-' + name + exeSuffix);
  const flags = ['-w', '-O' + optLevel, ...(extra[name] || []), '-o', exe, src, '-lm'];
  let c = await run(cc, ['-std=' + (std[name] || 'gnu17'), ...flags], {timeout: 120000, cwd: work});
  if (c.err) c = await run(cc, ['-std=gnu89', ...flags], {timeout: 120000, cwd: work});   // (older tests are K&R style)
  let status, detail = '';
  if (c.err) { status = 'compile-error'; detail = (c.stderr || String(c.err.message)).split('\n').find(l => /error/.test(l)) || ''; }
  else {
    const r = await run(runWith.length ? runWith[0] : exe, runWith.length ? [...runWith.slice(1), exe] : [], {timeout: timeoutMs, cwd: path.join(work, 'tests')});
    if (!r.err) status = 'pass';
    else if (r.err.killed) status = 'timeout';
    else if (r.err.signal) { status = 'signal'; detail = r.err.signal; }
    else { status = 'exit-' + r.err.code; detail = r.stderr.split('\n')[0]; }
  }
  try { fs.rmSync(exe, {force: true}); } catch (e) { /* ignore */ }
  return {name, status, detail: detail.slice(0, 160).replace(/\s+/g, ' '), expected: KNOWN.has(name), note: noteFor(name)};
}

(async () => {
  const log = fs.createWriteStream(logFile);
  const out = s => { log.write(s + '\n'); };
  const head = `c-torture on ${os.type()} ${os.release()} ${os.arch()}, ${version} (${cc}), -O${optLevel}, ${list.length} tests, ${jobs} jobs, ${new Date().toISOString()}`;
  console.log(head); out(head);
  const results = new Array(list.length);
  let next = 0, done = 0;
  const worker = async () => {
    while (next < list.length) {
      const i = next++;
      const r = results[i] = await one(list[i]);
      const tag = r.status === 'pass' ? 'PASS' : r.expected ? 'FAIL (expected)' : r.note ? 'FAIL (known on some target)' : 'FAIL NEW';
      out(`${tag} ${r.name}${r.status === 'pass' ? '' : ' ' + r.status + (r.detail ? ': ' + r.detail : '')}`);
      if (++done % 100 === 0) console.log(`  ${done}/${list.length}`);
    }
  };
  await Promise.all(Array.from({length: Math.min(jobs, list.length)}, worker));
  const pass = results.filter(r => r.status === 'pass').length;
  const exp = results.filter(r => r.status !== 'pass' && r.expected);
  const targetKnown = results.filter(r => r.status !== 'pass' && !r.expected && r.note);
  const fresh = results.filter(r => r.status !== 'pass' && !r.expected && !r.note);
  const fixed = results.filter(r => r.status === 'pass' && r.expected);   // fails on WebAssembly, passes here
  const by = {}; for (const r of results) by[r.status] = (by[r.status] || 0) + 1;
  const summary = [`${pass} pass, ${exp.length} expected failures, ${targetKnown.length} known on some target, ${fresh.length} NEW failures, of ${results.length}`,
    ...targetKnown.map(r => `  known: ${r.name}: ${r.note}`),
    'by result: ' + Object.entries(by).map(([k, v]) => `${k} ${v}`).join(', '),
    `${fixed.length} tests that fail on WebAssembly pass here`,
    ...(fresh.length ? ['NEW failures:', ...fresh.map(r => `  ${r.name}: ${r.status}${r.detail ? ' (' + r.detail + ')' : ''}`)] : [])];
  for (const l of summary) { console.log(l); out(l); }
  await new Promise(r => log.end(r));
  fs.writeFileSync(logFile.replace(/\.log$/, '') + '.json', JSON.stringify({host: `${os.type()} ${os.release()} ${os.arch()}`, compiler: version, opt: optLevel, results}, null, 1));
  console.log('log: ' + logFile);
  if (!opt('keep')) fs.rmSync(work, {recursive: true, force: true});
  process.exit(fresh.length ? 1 : 0);
})();
