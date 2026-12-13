#!/usr/bin/env node
// The libc++ test suite (libcxx/test/std and libcxx/test/libcxx from llvm-project), built by the playground's clang + lld and run on its WASI layer.
// Use the suite checkout that matches the library (the tag of the same LLVM release): a newer main has tests for headers the sysroot does not have yet.
//   node run_libcxx.js <libcxx/test dir> [--dir std/strings] [--filter text] [--std c++23] [--no-exceptions] [--opt 0|2] [--jobs N] [--limit N] [--sample N]
//                      [--write-baseline] [--timeout ms]
// The lit comments of each test (UNSUPPORTED, REQUIRES, XFAIL, ADDITIONAL_COMPILE_FLAGS ...) are evaluated against the features of this setup
// (found out with the compiler, the way libc++'s own test configuration does it), so a test that cannot apply is reported as unsupported, not failed.
// baseline_libcxx_<std>.json lists the results that are not "pass" with their reason; a difference from it is reported.
'use strict';
const fs = require('fs'), path = require('path');
const {runPool} = require('./pool.js');
const {Toolchain, loadAssets} = require('./toolchain.js');
(async () => {
  const argv = process.argv.slice(2);
  const opt = n => { const i = argv.indexOf(n); return i >= 0 ? argv[i + 1] : undefined; };
  const root = argv.find(a => !a.startsWith('--') && fs.existsSync(a) && fs.existsSync(path.join(a, 'std')));
  if (!root) { console.error('usage: run_libcxx.js <libcxx/test dir> [options]'); process.exit(2); }
  const R = path.resolve(root);
  const std = opt('--std') || 'c++23', sub = opt('--dir') || 'std', filter = opt('--filter') || '', workers = +(opt('--jobs') || 4), timeout = +(opt('--timeout') || 180000);
  const exceptions = !argv.includes('--no-exceptions'), optLevel = opt('--opt') || '0';
  const tag = `${std}${exceptions ? '' : '_noexc'}`;
  const baselineFile = path.join(__dirname, `baseline_libcxx_${tag}.json`);
  const baseline = fs.existsSync(baselineFile) ? JSON.parse(fs.readFileSync(baselineFile, 'utf8')) : {};

  // the features of this configuration (what lit's libc++ config probes for)
  const assets = loadAssets();
  const tc = await Toolchain.create(assets);
  if (exceptions) await tc.loadEh();
  const macros = await tc.macros('__config', ['-std=' + std]);
  const f = new Set();
  const maj = macros.__clang_major__, min = macros.__clang_minor__, pat = macros.__clang_patchlevel__;
  f.add('clang'); f.add(`clang-${maj}`); f.add(`clang-${maj}.${min}`); f.add(`clang-${maj}.${min}.${pat}`); f.add('gcc-style-warnings');
  f.add('target=wasm32-unknown-wasip1'); f.add('stdlib=libc++'); f.add('stdlib=llvm-libc++'); f.add('long_tests'); f.add('diagnose-if-support'); f.add('verify-support');
  f.add('can-create-symlinks'); f.add('has-fconstexpr-steps'); f.add('has-no-zdump'); f.add('wasi');
  for (const k of ['libcpp-has-no-incomplete-pstl', 'libcpp-has-no-experimental-optional-iterator', 'libcpp-has-no-experimental-tzdb', 'libcpp-has-no-experimental-syncstream', 'libcpp-has-no-experimental-hardening-observe-semantic']) f.add(k);
  const inverted = {_LIBCPP_HAS_TIME_ZONE_DATABASE: 'no-tzdb', _LIBCPP_HAS_FILESYSTEM: 'no-filesystem', _LIBCPP_HAS_LOCALIZATION: 'no-localization', _LIBCPP_HAS_THREADS: 'no-threads',
    _LIBCPP_HAS_MONOTONIC_CLOCK: 'no-monotonic-clock', _LIBCPP_HAS_WIDE_CHARACTERS: 'no-wide-characters', _LIBCPP_HAS_VENDOR_AVAILABILITY_ANNOTATIONS: 'libcpp-has-no-availability-markup',
    _LIBCPP_HAS_RANDOM_DEVICE: 'no-random-device', _LIBCPP_HAS_UNICODE: 'libcpp-has-no-unicode'};
  for (const [m, name] of Object.entries(inverted)) if (macros[m] === '0') f.add(name);
  for (const [m, name] of Object.entries({_LIBCPP_HAS_THREAD_API_EXTERNAL: 'libcpp-has-thread-api-external', _LIBCPP_HAS_THREAD_API_PTHREAD: 'libcpp-has-thread-api-pthread'})) if (macros[m] === '1') f.add(name);
  if (macros._LIBCPP_ABI_VERSION !== undefined) f.add(`libcpp-abi-version=${macros._LIBCPP_ABI_VERSION}`);
  for (const [m, name] of Object.entries({_LIBCPP_ABI_NO_COMPRESSED_PAIR_PADDING: 'libcpp-abi-no-compressed-pair-padding', _LIBCPP_ABI_BOUNDED_ITERATORS: 'libcpp-has-abi-bounded-iterators'})) if (m in macros) f.add(name);
  const mode = macros._LIBCPP_HARDENING_MODE, modes = {none: macros._LIBCPP_HARDENING_MODE_NONE, fast: macros._LIBCPP_HARDENING_MODE_FAST, extensive: macros._LIBCPP_HARDENING_MODE_EXTENSIVE, debug: macros._LIBCPP_HARDENING_MODE_DEBUG};
  for (const [k, v] of Object.entries(modes)) if (v !== undefined && v === mode) f.add(`libcpp-hardening-mode=${k}`);
  // probes that are programs
  const probe = async (src, flags = []) => { const b = await tc.build(src, {lang: 'c++', hardening: 'none', std, exceptions: exceptions ? 'exnref' : false, cc1: flags}); return !!b.wasm; };
  if (await probe('#include <unistd.h>\n#include <sys/wait.h>\nint main(int, char**) { int fd[2]; return pipe(fd); }\n')) f.add('has-unix-headers');
  if (await probe('#include <atomic>\nstruct Large { char storage[64/8]; };\nstd::atomic<Large> x;\nint main(int, char**) { (void)x.load(); (void)x.is_lock_free(); return 0; }\n')) f.add('has-64-bit-atomics');
  if (await probe('#include <atomic>\nstruct Large { char storage[1024/8]; };\nstd::atomic<Large> x;\nint main(int, char**) { (void)x.load(); (void)x.is_lock_free(); return 0; }\n')) f.add('has-1024-bit-atomics');
  console.error(`features: ${[...f].sort().join(' ')}`);

  // the tests
  const files = [];
  (function walk(d) {
    for (const e of fs.readdirSync(d, {withFileTypes: true}).sort((a, b) => a.name < b.name ? -1 : 1)) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) walk(p);
      else if (/\.(pass|fail|verify)\.cpp$/.test(e.name) || /\.compile\.pass\.cpp$/.test(e.name) || /\.link\.pass\.cpp$/.test(e.name)) files.push(path.relative(R, p));
    }
  })(path.join(R, sub));
  let sel = files.filter(x => x.includes(filter));
  if (opt('--sample')) { const n = +opt('--sample'); sel = sel.filter((_, i) => i % Math.max(1, Math.floor(sel.length / n)) === 0).slice(0, n); }
  sel = sel.slice(0, +(opt('--limit') || 1e9));
  const jobs = sel.map(file => ({file, std, exceptions, opt: optLevel}));
  console.error(`${jobs.length} tests, ${workers} workers`);
  let n = 0;
  const results = await runPool({handler: require.resolve('./libcxx_handler.js'), jobs, workers, timeoutMs: timeout, assets, init: {root: R, features: [...f]},
    onResult: () => { if (++n % 100 === 0) console.error(`  ${n}/${jobs.length}`); }});
  const counts = {}, changed = [], now = {}, byDir = {};
  for (const r of results) {
    counts[r.status] = (counts[r.status] || 0) + 1;
    const dir = path.dirname(r.job.file).split('/').slice(0, 3).join('/');
    byDir[dir] = byDir[dir] || {}; byDir[dir][r.status] = (byDir[dir][r.status] || 0) + 1;
    if (r.status !== 'pass' && r.status !== 'unsupported') now[r.job.file] = `${r.status}: ${r.detail || ''}`.slice(0, 200);
    const was = (baseline[r.job.file] || 'pass').split(':')[0];
    if (r.status !== 'unsupported' && was !== r.status) changed.push(`${r.job.file}: ${was} -> ${r.status}${r.detail ? ' (' + r.detail.slice(0, 140) + ')' : ''}`);
  }
  console.log(`\nlibc++ tests (${sub}, -std=${std}${exceptions ? ', exceptions' : ', no exceptions'}, -O${optLevel}): ${results.length}`);
  for (const [k, v] of Object.entries(counts).sort((a, b) => b[1] - a[1])) console.log(`  ${k}: ${v}`);
  if (argv.includes('--by-dir')) for (const [d, c] of Object.entries(byDir).sort()) console.log(`  ${d}: ${JSON.stringify(c)}`);
  if (argv.includes('--write-baseline')) { const merged = Object.fromEntries(Object.entries(baseline).filter(([k]) => !k.startsWith(sub + '/'))); fs.writeFileSync(baselineFile, JSON.stringify(Object.assign(merged, now), null, 1)); console.log('baseline written: ' + baselineFile); }
  else if (changed.length) { console.log(`\n${changed.length} differ from the baseline:`); for (const c of changed.slice(0, 200)) console.log('  ' + c); }
  else console.log('same as the baseline');
  process.exit(argv.includes('--write-baseline') || !changed.length ? 0 : 1);
})();
