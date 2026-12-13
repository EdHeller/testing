#!/usr/bin/env node
// gcc.c-torture/execute on the playground's native targets: every test is built by the page's own Build code (targets_worker.js, loaded by
// targets_host.js) for one target and run where that target runs:
//   linux-x86_64    run directly on this machine (musl, static)
//   linux-aarch64, linux-i386, linux-arm, linux-riscv64   run with qemu-<arch>-static (user mode; the default CPU model of each)
//   windows-x86_64  run with Wine (wine64; Wine 9 aborts in a very large environment, so it gets a small one)
//   dos-i386        run in DOSBox-X (DJGPP libc, CWSDSTUB; many programs per DOSBox-X start)
//
//   node run_c_torture_targets.js <dir with the .c files> --target <id> [--opt 0|1|2|3|s] [--jobs N] [--filter text] [--limit N] [--every N]
//        [--out dir] [--keep] [--write-baseline] [--timeout ms]
// Each test: pass, compile-error (clang refuses it: GNU extensions or tests for GCC itself), link-error, build-crash, or what the program did when it ran:
// exit-N, trap: SIGNAL, timeout. The WASI results (baseline_c_torture_O<opt>.json) tell which failures are GCC-specific: a test that passes on WASI and
// fails here is the interesting one. baseline_c_torture_<target>_O<opt>.json lists what is known to fail on the target; a differing result is reported.
'use strict';
const fs = require('fs'), path = require('path'), os = require('os'), cp = require('child_process');
const {Worker, isMainThread, parentPort, workerData} = require('worker_threads');

// ---- the options a test asks for ------------------------------------------------------------------------------------------------------------------
const {dgFlags} = require('./ctorture_dg.js');

// ---- building (in a worker thread: one host each) -------------------------------------------------------------------------------------------------
if (!isMainThread) {
  const {createHost} = require('./targets_host.js');
  const {dir, target, opt, outDir} = workerData;
  const headers = {};
  for (const f of fs.readdirSync(dir)) if (/\.h$/.test(f)) headers[f] = fs.readFileSync(path.join(dir, f));
  const clean = s => String(s || '').replace(/\x1b\[[0-9;]*m/g, '');
  (async () => {
    const host = await createHost();
    parentPort.postMessage({ready: true});
    parentPort.on('message', async job => {
      const src = fs.readFileSync(path.join(dir, job.file));
      const text = src.toString('latin1');
      const dg = dgFlags(text);
      const siblings = {...headers};
      for (const m of text.matchAll(/#\s*include\s+"([^"]+)"/g)) {
        const p = path.join(dir, m[1]);
        if (!siblings[m[1]] && fs.existsSync(p)) siblings[m[1]] = fs.readFileSync(p);
      }
      const files = [{path: 'test.c', bytes: src, build: true}, ...Object.entries(siblings).map(([n, b]) => ({path: n, bytes: b, build: false}))];
      const t0 = Date.now();
      const build = std => host.project(target, files, {compilerFlags: ['-w', `-O${opt}`, `-std=${std}`, ...dg.flags].join(' ')});
      let r = null, err = null;
      try {
        try { r = await build(dg.std || 'gnu17'); } catch (e) {
          err = e;
          // GCC's torture tests are older C (implicit int, K&R definitions): clang takes those in gnu89 mode
          if (/error:/.test(clean(e.log))) { try { r = await build('gnu89'); err = null; } catch (e2) { err = e2; } }
        }
      } catch (e) { err = e; }
      if (r) {
        const exe = r.files.find(f => f.primary);
        fs.writeFileSync(path.join(outDir, job.name), Buffer.from(exe.bytes));
        parentPort.postMessage({job, status: 'built', ms: Date.now() - t0});
      } else {
        const log = clean(err && err.log), msg = clean(err && err.message);
        const line = log.split('\n').find(l => /error:|fatal error:|undefined (symbol|reference)|cannot find|ld\.lld: error|ld: |relocation/i.test(l) && !/^>/.test(l)) || msg.split('\n')[0];
        const crashed = !/process exited with code/.test(msg) && !log;
        const linkErr = /undefined (symbol|reference)|ld\.lld: error|\bld: /i.test(log) && !/(^|\n)[^\n>]*[ :]error: (?!undefined)/.test(log.replace(/ld\.lld: error/g, ''));
        parentPort.postMessage({job, status: crashed ? 'build-crash' : linkErr ? 'link-error' : 'compile-error', detail: line.slice(0, 200), ms: Date.now() - t0, restart: crashed});
      }
    });
  })().catch(e => { parentPort.postMessage({fatal: String(e && e.stack || e)}); });
  return;
}

// ---- running ----------------------------------------------------------------------------------------------------------------------------------------
const argv = process.argv.slice(2);
const opt = n => { const i = argv.indexOf(n); return i >= 0 ? argv[i + 1] : undefined; };
const dir = argv.find(a => !a.startsWith('--') && fs.existsSync(a) && fs.statSync(a).isDirectory());
const target = opt('--target');
if (!dir || !target) { console.error('usage: run_c_torture_targets.js <dir> --target linux-x86_64|linux-aarch64|linux-i386|linux-arm|linux-riscv64|windows-x86_64|dos-i386|cosmo-x86_64|cosmo-aarch64 [options]'); process.exit(2); }
const o = opt('--opt') || '2', filter = opt('--filter') || '', limit = +(opt('--limit') || 1e9), every = +(opt('--every') || 1);
const jobsN = +(opt('--jobs') || 4), runTimeout = +(opt('--timeout') || 20000);
const isDos = target === 'dos-i386';
const outDir = path.resolve(opt('--out') || path.join(os.tmpdir(), `ctorture-${target}-O${o}`));
const wasiBaselineFile = path.join(__dirname, `baseline_c_torture_O${o}.json`);
const baselineFile = path.join(__dirname, `baseline_c_torture_${target}_O${o}.json`);
const notes = JSON.parse(fs.readFileSync(path.join(__dirname, 'c_torture_notes.json'), 'utf8'));
const targetNotes = JSON.parse(fs.readFileSync(path.join(__dirname, 'c_torture_target_notes.json'), 'utf8'));   // {test: {target or '*': why it fails here}}
const noteFor = k => (targetNotes[k] && (targetNotes[k][target] || targetNotes[k]['*'])) || notes[k];
const files = fs.readdirSync(dir).filter(f => f.endsWith('.c') && f.includes(filter)).sort().filter((_, i) => i % every === 0).slice(0, limit);
fs.rmSync(outDir, {recursive: true, force: true});
fs.mkdirSync(path.join(outDir, 'exe'), {recursive: true});
const exeDir = path.join(outDir, 'exe');
const isWin = target === 'windows-x86_64';
const nameOf = i => isDos ? `T${String(i).padStart(4, '0')}.EXE` : `t${String(i).padStart(4, '0')}${isWin ? '.exe' : ''}`;
const jobs = files.map((file, i) => ({file, name: nameOf(i + 1)}));
const result = {};   // file -> {status, detail}

function buildAll() {
  return new Promise(resolve => {
    const queue = [...jobs]; let active = 0, done = 0, started = 0;
    const spawn = () => {
      const w = new Worker(__filename, {workerData: {dir, target, opt: o, outDir: exeDir}, resourceLimits: {maxOldGenerationSizeMb: 4096}});
      let current = null, alive = true;
      const next = () => {
        if (!alive) return;
        current = queue.shift();
        if (!current) { alive = false; w.terminate(); if (--active === 0) resolve(); return; }
        w.postMessage(current);
      };
      const guard = () => setTimeout(() => {   // a build that never ends
        if (alive && current && !current.__done) { current.__done = true; result[current.file] = {status: 'build-timeout', detail: 'no answer for 180 s'}; ++done; w.terminate(); }
      }, 180000);
      let timer = null;
      w.on('message', m => {
        if (m.fatal) { console.error('worker failed: ' + m.fatal); process.exit(1); }
        if (m.ready) { next(); timer = guard(); return; }
        clearTimeout(timer);
        if (current && !current.__done) {
          current.__done = true;
          result[m.job.file] = m.status === 'built' ? {status: 'built'} : {status: m.status, detail: m.detail};
          if (++done % 100 === 0) console.error(`  built ${done}/${jobs.length}`);
        }
        if (m.restart) { alive = false; w.terminate(); active--; if (queue.length) { active++; spawn(); } else if (active === 0) resolve(); return; }
        next(); timer = guard();
      });
      w.on('exit', () => {
        clearTimeout(timer);
        if (alive) {   // died while building (out of memory, crash): the test is lost, go on with a new worker
          alive = false;
          if (current && !current.__done) { current.__done = true; result[current.file] = {status: 'build-crash', detail: 'worker died'}; ++done; }
          active--;
          if (queue.length) { active++; spawn(); } else if (active === 0) resolve();
        }
      });
      w.on('error', e => { console.error('worker error: ' + e.message); });
    };
    for (let i = 0; i < Math.min(jobsN, jobs.length); ++i) { active++; spawn(); }
  });
}

function pool(items, n, fn) {
  return new Promise(resolve => {
    let i = 0, active = 0, finished = 0;
    if (!items.length) return resolve();
    const go = () => {
      while (active < n && i < items.length) {
        const item = items[i++]; active++;
        Promise.resolve(fn(item)).catch(e => console.error(e)).finally(() => { active--; finished++; if (finished === items.length) resolve(); else go(); });
      }
    };
    go();
  });
}

// Linux: run the program (under qemu for every architecture but this machine's)
// Cosmopolitan: x86-64 programs are APE files, which the kernel does not start by itself: sh runs their shell header, which starts the loader;
// ARM64 programs are plain ELF files
const QEMU = {'linux-aarch64': 'qemu-aarch64-static', 'linux-i386': 'qemu-i386-static', 'linux-arm': 'qemu-arm-static', 'linux-riscv64': 'qemu-riscv64-static',
              'cosmo-aarch64': 'qemu-aarch64-static', 'cosmo-x86_64': 'sh'};
function runNative(job) {
  return new Promise(resolve => {
    const exe = path.join(exeDir, job.name);
    fs.chmodSync(exe, 0o755);
    const cmd = isWin ? '/usr/lib/wine/wine64' : QEMU[target] || exe;
    const args = isWin || QEMU[target] ? [exe] : [];
    const cwd = fs.mkdtempSync(path.join(outDir, 'cwd-'));
    const env = isWin ? {HOME: process.env.HOME, PATH: process.env.PATH, WINEPREFIX: process.env.WINEPREFIX || '/tmp/wineprefix', WINEDEBUG: '-all', WINEARCH: 'win64'} : process.env;
    const child = cp.execFile(cmd, args, {cwd, env, timeout: runTimeout, maxBuffer: 1 << 20, killSignal: 'SIGKILL'}, (err, stdout, stderr) => {
      fs.rmSync(cwd, {recursive: true, force: true});
      let r;
      if (!err) r = {status: 'pass'};
      else if (err.killed) r = {status: 'timeout'};
      else if (err.signal) r = {status: 'trap', detail: err.signal};
      else r = {status: 'exit-' + err.code, detail: String(stderr).slice(0, 100).replace(/\s+/g, ' ')};
      resolve({job, ...r});
    });
    child.stdin.end();   // (a program that reads its input sees the end of it at once)
  });
}

// DOS: many programs per DOSBox-X start. The batch file logs START before and DONE/FAIL after every program, so a program that never ends is found.
const LADDER = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 16, 32, 64, 127, 128, 129, 130, 131, 255];
function dosBatch(batch, tmo) {
  const d = fs.mkdtempSync(path.join(outDir, 'dos-'));
  for (const j of batch) fs.copyFileSync(path.join(exeDir, j.name), path.join(d, j.name));
  const bat = ['@echo off'];
  for (const j of batch) {
    const n = j.name.replace('.EXE', '');
    bat.push(`echo START ${n}>>LOG.TXT`, `${n}.EXE > ${n}.OUT`, `if errorlevel 1 goto F${n}`, `echo DONE ${n}>>LOG.TXT`, `del ${n}.OUT`, `goto N${n}`, `:F${n}`, `echo FAIL ${n}>>LOG.TXT`);
    for (const k of LADDER) bat.push(`if errorlevel ${k} echo GE ${k} ${n}>>LOG.TXT`);
    bat.push(`:N${n}`, `del ${n}.EXE`);
  }
  fs.writeFileSync(path.join(d, 'RUN.BAT'), bat.join('\r\n') + '\r\n');
  fs.writeFileSync(path.join(d, 'dosbox.conf'), `[sdl]\noutput=surface\n[dosbox]\nmemsize=64\n[cpu]\ncore=normal\ncputype=pentium\n[autoexec]\nmount c ${d}\nc:\ncall RUN.BAT\nexit\n`);
  const t0 = Date.now();
  const r = cp.spawnSync('dosbox-x', ['-conf', path.join(d, 'dosbox.conf'), '-nogui', '-fastlaunch', '-exit'],
    {env: {...process.env, SDL_VIDEODRIVER: 'dummy', SDL_AUDIODRIVER: 'dummy'}, timeout: tmo, stdio: 'ignore', killSignal: 'SIGKILL'});
  const timedOut = !!(r.error && r.error.code === 'ETIMEDOUT') || r.signal === 'SIGKILL';
  let log = ''; try { log = fs.readFileSync(path.join(d, 'LOG.TXT'), 'latin1').replace(/\r/g, ''); } catch (e) { /* none */ }
  const outs = new Map();
  for (const j of batch) { const n = j.name.replace('.EXE', ''); try { const t = fs.readFileSync(path.join(d, n + '.OUT'), 'latin1'); if (t) { const u = t.replace(/\r/g, '').replace(/\s+/g, ' '); outs.set(n, u.length > 130 ? u.slice(0, 50) + ' ... ' + u.slice(-70) : u); } } catch (e) { /* passed, or no output */ } }
  fs.rmSync(d, {recursive: true, force: true});
  const res = new Map(), ge = new Map(); let last = null;
  for (const line of log.split('\n')) {
    let m;
    if ((m = /^START (T\d+)/.exec(line))) last = m[1];
    else if ((m = /^DONE (T\d+)/.exec(line))) { res.set(m[1], {status: 'pass'}); last = null; }
    else if ((m = /^FAIL (T\d+)/.exec(line))) res.set(m[1], {status: 'fail'});
    else if ((m = /^GE (\d+) (T\d+)/.exec(line))) ge.set(m[2], Math.max(ge.get(m[2]) || 0, +m[1]));
  }
  for (const [n, r2] of res) if (r2.status === 'fail') { const g = ge.get(n) || 1; r2.status = 'exit-' + g + (LADDER.includes(g + 1) || g === 255 ? '' : '+'); }   // (exit-12+: 12 to 15, the ladder has no step between)
  for (const [n, r2] of res) if (r2.status !== 'pass' && outs.has(n)) r2.detail = 'stdout: ' + outs.get(n);
  return {res, hung: timedOut ? last : null, timedOut, outs, ms: Date.now() - t0};
}

async function runDos(list) {
  const BATCH = 40;
  let todo = [...list];
  let n = 0;
  while (todo.length) {
    const batch = todo.slice(0, BATCH); todo = todo.slice(BATCH);
    const {res, hung, timedOut, outs} = dosBatch(batch, 60000 + batch.length * 4000);
    const unfinished = [];
    for (const j of batch) {
      const key = j.name.replace('.EXE', '');
      if (res.has(key)) result[j.file] = {...result[j.file], ...res.get(key), ran: true};
      else if (hung === key) result[j.file] = {...result[j.file], status: 'timeout', detail: outs.has(key) ? 'stdout: ' + outs.get(key) : undefined, ran: true};
      else unfinished.push(j);
    }
    if (unfinished.length) {
      if (!timedOut && unfinished.length === batch.length) for (const j of unfinished) result[j.file] = {...result[j.file], status: 'no-result', detail: 'DOSBox-X ended without running it', ran: true};
      else todo = [...unfinished, ...todo];   // after a hang: the programs behind it go in a new batch
    }
    n += batch.length - unfinished.length;
    console.error(`  ran ${n}/${list.length}${hung ? ' (a program did not end: ' + hung + ')' : ''}`);
  }
}

(async () => {
  console.error(`${target} -O${o}: building ${jobs.length} tests with ${jobsN} workers`);
  const tb = Date.now();
  await buildAll();
  console.error(`built in ${((Date.now() - tb) / 1000).toFixed(0)} s`);
  const built = jobs.filter(j => result[j.file] && result[j.file].status === 'built');
  const tr = Date.now();
  if (isDos) await runDos(built);
  else await pool(built, 4, async j => { const r = await runNative(j); result[j.file] = {status: r.status, detail: r.detail}; });
  console.error(`ran in ${((Date.now() - tr) / 1000).toFixed(0)} s`);

  const hasWasi = fs.existsSync(wasiBaselineFile);   // (there are WASI baselines for -O0 and -O2 only)
  const wasi = hasWasi ? JSON.parse(fs.readFileSync(wasiBaselineFile, 'utf8')) : {};
  const baseline = fs.existsSync(baselineFile) ? JSON.parse(fs.readFileSync(baselineFile, 'utf8')) : null;
  const counts = {}, changed = [], now = {}, targetOnly = [], fixedHere = [];
  for (const file of files) {
    const r = result[file] || {status: 'missing'};
    const status = r.status === 'built' ? 'no-result' : r.status;
    counts[status] = (counts[status] || 0) + 1;
    now[file] = status === 'pass' ? 'pass' : `${status}: ${r.detail || ''}`.slice(0, 160);
    const wasiStatus = (wasi[file] || 'pass').split(':')[0];
    if (hasWasi && status !== 'pass' && wasiStatus === 'pass') targetOnly.push(`${file}: ${status}${r.detail ? ' (' + r.detail.slice(0, 100) + ')' : ''}`);
    if (hasWasi && status === 'pass' && wasiStatus !== 'pass') fixedHere.push(`${file}: WASI ${wasiStatus}`);
    if (baseline) { const was = (baseline[file] || 'pass').split(':')[0]; if (was !== status) changed.push(`${file}: ${was} -> ${status}${r.detail ? ' (' + r.detail.slice(0, 100) + ')' : ''}`); }
  }
  fs.writeFileSync(path.join(outDir, 'results.json'), JSON.stringify(now, null, 1));
  console.log(`\ngcc.c-torture/execute on ${target} at -O${o}: ${files.length} tests`);
  for (const [k, v] of Object.entries(counts).sort((a, b) => b[1] - a[1])) console.log(`  ${k}: ${v}`);
  if (!hasWasi) console.log(`\n(no WASI baseline for -O${o}: compare with the -O2 baseline of ${target}, baseline_c_torture_${target}_O2.json)`);
  else {
    console.log(`\n${targetOnly.length} fail here but pass on WASI (target-specific):`); for (const t of targetOnly) console.log('  ' + t);
    console.log(`\n${fixedHere.length} pass here but fail on WASI`);
  }
  if (argv.includes('--write-baseline')) {
    const out = {}; for (const [k, v] of Object.entries(now)) if (v !== 'pass') out[k] = noteFor(k) ? `${v.split(':')[0]}: ${noteFor(k)}` : v;
    fs.writeFileSync(baselineFile, JSON.stringify(out, null, 1)); console.log(`baseline written to ${baselineFile}`);
  } else if (baseline) {
    if (changed.length) { console.log(`\n${changed.length} differ from the baseline:`); for (const c of changed) console.log('  ' + c); } else console.log('same as the baseline');
  }
  if (!argv.includes('--keep')) fs.rmSync(exeDir, {recursive: true, force: true});
  process.exit(0);
})();
