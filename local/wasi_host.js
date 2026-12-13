// Runs WebAssembly programs against the playground's own WASI implementation (shared.js: App + the in-memory file system in memfs)
// from Node, without a browser. The same code the page uses is loaded, so what passes here passes in the playground.
//
//   const {runProgram} = require('./wasi_host.js');
//   const r = await runProgram(bytes, {args, env, files: {'dir/a.txt': 'x'}, stdin: 'text', name: 'prog.wasm'});
//   r.exit (exit code, or null when it trapped), r.stdout / r.stderr (Buffers), r.trap (error text), r.fs(path) (read a file afterwards)
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm');
// shared.js reports every program exit on the console ("Disallowing rAF ..."), which is noise here.
if (!process.env.WASI_KIT_VERBOSE) { const log = console.log; console.log = (...a) => { if (!(typeof a[0] === 'string' && /rAF/.test(a[0]))) log(...a); }; }
const ROOT = process.env.WASI_KIT_ROOT || (fs.existsSync(path.join(__dirname, 'shared.js')) ? __dirname : path.resolve(__dirname, '..', '..'));
const sharedSrc = fs.readFileSync(path.join(ROOT, 'shared.js'), 'utf8');
const API = new vm.Script(sharedSrc + '\n;API;', {filename: 'shared.js'}).runInThisContext();   // (shared.js declares `const API`)
const memfsBytes = fs.readFileSync(path.join(ROOT, 'memfs'));
const memfsModule = new WebAssembly.Module(memfsBytes);

// Put a directory tree from the host disk into the program's file system (as UTF-8 names). Entries: Map-like object path -> string|Buffer|null (null = directory)
function loadTree(memfs, dir, prefix = '') {
  for (const e of fs.readdirSync(dir, {withFileTypes: true})) {
    const p = path.join(dir, e.name), name = prefix + e.name;
    if (e.isDirectory()) { memfs.addDirectory(name + '/'); loadTree(memfs, p, name + '/'); }
    else if (e.isFile()) memfs.addFile(name, fs.readFileSync(p));
  }
}

async function runProgram(bytes, opts = {}) {
  const out = [[], [], []];
  const logs = [];
  const memfs = new API.MemFS({
    compileStreaming: async () => memfsModule,
    hostWrite: s => { logs.push(s); if (opts.textMode) out[1].push(Buffer.from(s, 'utf8')); },
    // (textMode: what the page does, the program's output is decoded as UTF-8 and handed over as text)
    hostWriteBytes: opts.textMode ? undefined : (fd, u8) => out[fd].push(Buffer.from(u8)),
    memfsFilename: 'memfs',
  });
  await memfs.ready;
  if (opts.root) loadTree(memfs, opts.root);
  for (const [p, c] of Object.entries(opts.files || {})) {
    const parts = p.split('/');
    for (let i = 1; i < parts.length; ++i) memfs.addDirectory(parts.slice(0, i).join('/') + '/');
    if (c === null) memfs.addDirectory(p.replace(/\/?$/, '/'));
    else memfs.addFile(p, typeof c === 'string' ? new TextEncoder().encode(c) : c);
  }
  if (opts.stdin !== undefined) { memfs.stdinBytes = typeof opts.stdin === 'string' ? new TextEncoder().encode(opts.stdin) : new Uint8Array(opts.stdin); memfs.stdinStrPos = 0; }
  if (opts.noPreopen) memfs.exports.fd_close(3);   // a program started without any directory: fd 3 does not exist
  const module = bytes instanceof WebAssembly.Module ? bytes : new WebAssembly.Module(bytes);
  const app = new API.App(module, memfs, opts.name || 'prog.wasm', ...(opts.args || []));
  if (opts.env) app.environ = opts.env;
  let exit = 0, trap = null;
  const timeout = opts.timeout || 60000;
  try {
    await Promise.race([app.run(), new Promise((_, rej) => setTimeout(() => rej(new Error('timeout after ' + timeout + ' ms')), timeout).unref())]);
  } catch (e) {
    if (e instanceof API.ProcExit) exit = e.code; else { exit = null; trap = String(e && e.message || e); }
  }
  return {exit, trap, stdout: Buffer.concat(out[1]), stderr: Buffer.concat(out[2]), logs: logs.join(''), memfs,
          fs: p => { try { const u = memfs.getFileContents(p); return Buffer.from(u); } catch (e) { return null; } }};
}
module.exports = {runProgram, API, ROOT, loadTree};
