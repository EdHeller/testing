#!/usr/bin/env node
// wasmcc: compile and link C and C++ to WebAssembly (WASI) on your own machine, with the playground's clang and lld,
// and run the result. Needs only Node 24 or newer (Windows, macOS, Linux), no other tools, no network.
//
//   node wasmcc.js hello.c -o hello.wasm            compile + link
//   node wasmcc.js hello.cpp --run -- arg1 arg2     compile and run it (arguments after --)
//   node wasmcc.js a.cpp b.c util.h... -O2 -std=c++23 --exceptions
//   node wasmcc.js run hello.wasm arg1 arg2         run any WASI program on the playground's WASI layer
//
// The .wasm files it makes are plain WASI preview 1 programs: they also run in wasmtime, wasmer, WasmEdge, Node's own
// WASI, and so on (except with --exceptions, which uses the new exnref exception handling: wasmtime 25+ with -W exceptions).
'use strict';
const fs = require('fs'), path = require('path'), cp = require('child_process');

// Programs that use exnref exceptions need this flag in Node 24; start again with it when it is missing.
if (!process.execArgv.includes('--experimental-wasm-exnref') && !process.env.WASMCC_CHILD) {
  const r = cp.spawnSync(process.execPath, ['--experimental-wasm-exnref', '--no-warnings', __filename, ...process.argv.slice(2)], {stdio: 'inherit', env: {...process.env, WASMCC_CHILD: '1'}});
  process.exit(r.status === null ? 1 : r.status);
}

// This file sits in <site>/local/ (or <repo>/local/): the site's clang, lld, sysroot and memfs are one folder up.
const site = path.resolve(__dirname, '..');
process.env.WASI_KIT_ROOT = process.env.WASI_KIT_ROOT || site;
process.env.WASI_KIT_SITE = process.env.WASI_KIT_SITE || site;
// unpacked clang and lld (once): next to this file, or in the user's cache folder when that folder cannot be written (Program Files, a read-only disk)
if (!process.env.WASI_KIT_CACHE) {
  const beside = path.join(__dirname, '.cache');
  try { fs.mkdirSync(beside, {recursive: true}); fs.accessSync(beside, fs.constants.W_OK); process.env.WASI_KIT_CACHE = beside; }
  catch (e) { process.env.WASI_KIT_CACHE = path.join(process.env.LOCALAPPDATA || process.env.XDG_CACHE_HOME || path.join(require('os').homedir(), '.cache'), 'wasmcc'); }
}
const kit = [path.join(__dirname, 'toolchain.js'), path.join(site, 'tests', 'wasi', 'toolchain.js')].find(f => fs.existsSync(f));
const {Toolchain} = require(kit);
const {runProgram} = require(path.join(path.dirname(kit), 'wasi_host.js'));

const usage = () => {
  console.error(fs.readFileSync(__filename, 'utf8').split('\n').slice(1, 11).map(l => l.replace(/^\/\/ ?/, '')).join('\n'));
  console.error('options: -o file  -O0|1|2|3|s|z  -std=name  -Dname[=value]  -Idir  --exceptions[=exnref|legacy]  --run  --syntax-only  --mount dir (with --run: that folder is the program\'s file system)\n         --hardening=none|fast|extensive|debug  (C++ library checks; default debug)  -Wl,<flag>  (a linker flag)  --verbose');
  process.exit(2);
};

async function runWasm(file, args, mount) {
  const bytes = fs.readFileSync(file);
  let stdin;   // what is piped in (nothing when it is a terminal or there is no input)
  if (!process.stdin.isTTY) { try { stdin = fs.readFileSync(0); } catch (e) { stdin = undefined; } }
  const r = await runProgram(bytes, {args, name: path.basename(file), root: mount, stdin, timeout: 3600000});
  process.stdout.write(r.stdout); process.stderr.write(r.stderr);
  if (r.trap) console.error('trap: ' + r.trap);
  return r.exit === null ? 1 : r.exit;
}

(async () => {
  const argv = process.argv.slice(2);
  if (!argv.length || argv.includes('--help') || argv.includes('-h')) usage();
  if (argv[0] === 'run') {
    if (!argv[1]) usage();
    const mi = argv.indexOf('--mount');
    process.exit(await runWasm(argv[1], argv.slice(2).filter((a, i, all) => a !== '--mount' && all[i - 1] !== '--mount'), mi >= 0 ? argv[mi + 1] : undefined));
  }
  const dd = argv.indexOf('--');
  const own = dd >= 0 ? argv.slice(0, dd) : argv, progArgs = dd >= 0 ? argv.slice(dd + 1) : [];
  const o = {files: [], opt: '2', defines: [], includes: [], ld: [], std: undefined, exceptions: false, out: undefined, run: false, syntaxOnly: false, mount: undefined, hardening: undefined, verbose: false};
  for (let i = 0; i < own.length; i++) {
    const a = own[i];
    if (a === '-o') o.out = own[++i];
    else if (/^-O([0-3sz])$/.test(a)) o.opt = a[2];
    else if (a.startsWith('-std=')) o.std = a.slice(5);
    else if (a.startsWith('-D')) o.defines.push(a.length > 2 ? a.slice(2) : own[++i]);
    else if (a.startsWith('-I')) o.includes.push(a.length > 2 ? a.slice(2) : own[++i]);
    else if (a === '--exceptions') o.exceptions = 'exnref';
    else if (a.startsWith('--exceptions=')) o.exceptions = a.slice(13);
    else if (a.startsWith('--hardening=')) o.hardening = a.slice(12);
    else if (a.startsWith('-Wl,')) o.ld.push(...a.slice(4).split(','));
    else if (a === '--run') o.run = true;
    else if (a === '--syntax-only' || a === '-fsyntax-only') o.syntaxOnly = true;
    else if (a === '--mount') o.mount = own[++i];
    else if (a === '--verbose') o.verbose = true;
    else if (a.startsWith('-')) { console.error('unknown option ' + a); usage(); }
    else o.files.push(a);
  }
  const sources = o.files.filter(f => /\.(c|cc|cpp|cxx|c\+\+)$/i.test(f));
  if (!sources.length) { console.error('no source file given'); usage(); }
  for (const f of sources) if (!fs.existsSync(f)) { console.error('no such file: ' + f); process.exit(2); }

  // The project folder (headers next to the sources, and -I folders) is put in the compiler's file system, under its own names.
  const files = {};
  const addDir = (dir, prefix) => {
    for (const e of fs.readdirSync(dir, {withFileTypes: true})) {
      if (e.name.startsWith('.') || e.name === 'node_modules') continue;
      const p = path.join(dir, e.name);
      if (e.isDirectory()) addDir(p, prefix + e.name + '/');
      else if (e.isFile() && /\.(h|hh|hpp|hxx|inc|inl|tcc|c|cc|cpp|cxx)$/i.test(e.name) && fs.statSync(p).size < 4e6 && Object.keys(files).length < 5000) files[prefix + e.name] = fs.readFileSync(p);
    }
  };
  const dirs = new Set(sources.map(f => path.dirname(path.resolve(f))));
  for (const d of dirs) addDir(d, '');
  const incs = ['/'];
  for (const d of o.includes) { const name = '__inc/' + path.basename(path.resolve(d)); addDir(path.resolve(d), name + '/'); incs.push('/' + name); }
  const first = path.resolve(sources[0]);
  const rel = f => path.relative(path.dirname(first), path.resolve(f)).split(path.sep).join('/');
  const lang = f => /\.c$/i.test(f) ? 'c' : 'c++';

  const started = Date.now();
  const tc = await Toolchain.create();
  if (o.verbose) console.error(`toolchain ready in ${Date.now() - started} ms`);
  const b = await tc.build(fs.readFileSync(sources[0]), {
    lang: lang(sources[0]), name: rel(sources[0]), opt: o.opt, std: o.std, defines: o.defines, exceptions: o.exceptions, includes: incs, files,
    extraSources: sources.slice(1).map(f => ({name: rel(f), contents: fs.readFileSync(f)})), ld: o.ld, hardening: o.hardening, syntaxOnly: o.syntaxOnly,
  });
  if (b.log.trim()) process.stderr.write(b.log.replace(/^> .*\n/gm, o.verbose ? '$&' : '').trimEnd() + '\n');
  if (/exceptions disabled/.test(b.log) && !o.exceptions) console.error('hint: add --exceptions to use try, catch and throw');
  if (b.error || (!b.wasm && !o.syntaxOnly)) { console.error('build failed' + (b.error ? ': ' + b.error : '')); process.exit(1); }
  if (o.syntaxOnly) process.exit(0);
  const out = o.out || path.basename(sources[0]).replace(/\.[^.]*$/, '') + '.wasm';
  fs.writeFileSync(out, b.wasm);
  console.error(`${out}: ${b.wasm.length} bytes, built in ${((Date.now() - started) / 1000).toFixed(1)} s`);
  if (o.run) process.exit(await runWasm(out, progArgs, o.mount));
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });
