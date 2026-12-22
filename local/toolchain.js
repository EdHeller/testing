// The playground's C/C++ toolchain (clang + lld as WebAssembly, the sysroot tar and the in-memory file system) driven from Node, the way the
// page drives it, plus a way to run what it builds against the playground's WASI layer (wasi_host.js).
//
//   const tc = await Toolchain.create();                         // loads clang, lld and the sysroot (takes a few seconds)
//   const b = await tc.build('int main(){return 0;}', {lang: 'c'});   // b.wasm (Buffer), b.log (compiler output), b.error
//   const r = await tc.run(b.wasm, {args: [...]});               // see wasi_host.js
//   const r = await tc.buildAndRun(source, {lang: 'c++', exceptions: 'exnref', std: 'c++20', opt: '2', run: {args: []}});
'use strict';
const fs = require('fs'), path = require('path'), zlib = require('zlib'), cp = require('child_process');
const {API, ROOT, runProgram} = require('./wasi_host.js');

// The site ships clang.xz (clang and lld in one program) / sysroot.tar.xz; a checkout also has them unpacked. Decompress to a cache when only .xz exists.
function resolveAsset(name) {
  const dirs = [ROOT, process.env.WASI_KIT_SITE].filter(Boolean);
  for (const d of dirs) if (fs.existsSync(path.join(d, name))) return path.join(d, name);
  const found = dirs.map(d => path.join(d, name + '.xz')).find(f => fs.existsSync(f));
  if (!found) throw new Error(`${name}(.xz) not found in ${dirs.join(', ')} (set WASI_KIT_SITE to the site folder)`);
  const xz = found;
  const cache = path.join(process.env.WASI_KIT_CACHE || require('os').tmpdir(), 'wasi-kit-cache');
  fs.mkdirSync(cache, {recursive: true});
  const out = path.join(cache, name);
  if (!fs.existsSync(out) || fs.statSync(out).mtimeMs < fs.statSync(xz).mtimeMs) {
    // the xz program if there is one, else the same decoder the page uses (xzcat.js): this has to work on a machine with nothing but node
    const tmp = out + '.' + process.pid;
    const r = cp.spawnSync('xz', ['-dc', xz], {maxBuffer: 1 << 30});
    if (r.status === 0 && !r.error) fs.writeFileSync(tmp, r.stdout);
    else cp.execFileSync(process.execPath, [path.join(__dirname, 'xzcat.js'), xz, tmp], {stdio: 'inherit'});
    fs.renameSync(tmp, out);
  }
  return out;
}

// The files a toolchain needs, loaded once and shareable with worker threads (compiled modules and shared byte buffers).
function loadAssets() {
  const shared = file => { const b = fs.readFileSync(file); const s = new SharedArrayBuffer(b.length); new Uint8Array(s).set(b); return s; };
  const clangModule = new WebAssembly.Module(fs.readFileSync(resolveAsset('clang')));
  const ehPath = (() => { try { return resolveAsset('sysroot-wasi-eh.tar'); } catch (e) { return null; } })();
  return {
    // clang.xz holds lld too (one multicall program, see shared.js getModule): the same compiled module serves both.
    clang: clangModule,
    lld: clangModule,
    memfs: new WebAssembly.Module(fs.readFileSync(path.join(ROOT, 'memfs'))),
    sysroot: shared(resolveAsset('sysroot.tar')),
    eh: ehPath ? shared(ehPath) : null,
  };
}

class Toolchain {
  static async create(assets = loadAssets()) {
    const t = new Toolchain();
    t.log = [];
    t.assets = assets;
    const mods = {clang: assets.clang, lld: assets.lld, memfs: assets.memfs};
    t.api = new API({
      readBuffer: async () => new Uint8Array(assets.sysroot).slice().buffer,   // (a private copy: text decoding refuses shared memory)
      compileStreaming: async name => mods[name],
      hostWrite: s => t.log.push(s),
    });
    await t.api.ready;
    t.n = 0;
    t.ehLoaded = false;
    return t;
  }

  // The libc++ built with exceptions (exnref) is a second tar that the page loads when exceptions are switched on.
  async loadEh() {
    if (this.ehLoaded) return;
    if (!this.assets.eh) throw new Error('sysroot-wasi-eh.tar(.xz) not found (set WASI_KIT_SITE to the site folder)');
    new API.Tar(new Uint8Array(this.assets.eh).slice().buffer).untar(this.api.memfs);
    this.ehLoaded = true;
  }

  // Builds one source file. options: lang ('c' | 'c++'), opt ('0'..'3','s','z'), exceptions (false | 'legacy' | 'exnref'), std ('c++17', 'c11' ...),
  // defines (['X=1']), cc1 (more clang -cc1 flags), ld (more wasm-ld flags), name (source file name, UTF-8 allowed), sources ({name: text} extra files in /),
  // files (the same as sources, bytes allowed).
  async build(source, options = {}) {
    const lang = options.lang || 'c++';
    if ((options.exceptions && lang !== 'c') || options.sjlj) await this.loadEh();
    const id = ++this.n;
    const input = options.name || `t${id}.${lang === 'c' ? 'c' : 'cc'}`;
    const obj = options.objName || `t${id}.o`, wasm = options.wasmName || `t${id}.wasm`;
    this.log.length = 0;
    const memfs = this.api.memfs;
    for (const [p, c] of Object.entries(options.files || {})) {
      const parts = p.split('/');
      for (let i = 1; i < parts.length; ++i) memfs.addDirectory(parts.slice(0, i).join('/') + '/');
      memfs.addFile(p, typeof c === 'string' ? new TextEncoder().encode(c) : c);
    }
    const extra = [];
    if (options.std) extra.push(`-std=${options.std}`);
    for (const d of options.defines || []) extra.push('-D' + d);
    extra.push(...(options.cc1 || []));
    // The page asks for exceptions of the exnref kind with these (see API.compileArgs); without them C++ is built with -fno-exceptions semantic of libc++ "noeh".
    const copts = {hardening: options.hardening, input, obj, contents: typeof source === 'string' ? new TextEncoder().encode(source) : source, lang, opt: String(options.opt ?? '2'),
                   exceptions: lang === 'c' ? false : (options.exceptions || false), includes: options.includes || ['/'], extraArgs: extra, sjlj: !!options.sjlj, noExceptions: !!options.noExceptions, lint: !!options.syntaxOnly};
    let error = null, wasmBytes = null;
    try {
      await this.api.compile(copts);
      // more source files of the same program: [{name, contents}] (the language comes from the extension)
      const objs = [obj];
      let cxx = lang !== 'c';
      for (const [i, s] of (options.extraSources || []).entries()) {
        const l = /\.c$/i.test(s.name) ? 'c' : 'c++';
        cxx = cxx || l !== 'c';
        const o = `t${id}_${i}.o`;
        await this.api.compile({...copts, input: s.name, obj: o, lang: l, contents: typeof s.contents === 'string' ? new TextEncoder().encode(s.contents) : s.contents,
                                exceptions: l === 'c' ? false : copts.exceptions});
        objs.push(o);
      }
      if (options.syntaxOnly) return {wasm: null, log: this.log.join('').replace(/\x1b\[[0-9;]*m/g, ''), error: null, ok: true};
      await this.api.link(objs, wasm, {exceptions: (!!copts.exceptions && cxx) || !!options.sjlj, cxx, sjlj: !!options.sjlj, extraArgs: options.ld || []});
      wasmBytes = Buffer.from(memfs.getFileContents(wasm));
    } catch (e) {
      error = (e && e.message) || String(e);
    } finally {
      for (const f of [input, obj, wasm]) { try { memfs.removeFile(f); } catch (e) {} }
    }
    const log = this.log.join('').replace(/\x1b\[[0-9;]*m/g, '');
    return {wasm: wasmBytes, log, error};
  }

  // The macros the compiler (and libc++'s <__config>) defines for a C++ file that includes |header|: {NAME: 'value'}
  async macros(header = '__config', flags = []) {
    const input = `macros${++this.n}.cc`;
    this.log.length = 0;
    const memfs = this.api.memfs;
    memfs.addFile(input, new TextEncoder().encode(`#include <${header}>\n`));
    const args = this.api.compileArgs({input, obj: 'macros.txt', lang: 'c++', opt: '0', exceptions: false, includes: [], extraArgs: flags}).map(a => a === '-emit-obj' ? '-E' : a);
    args.splice(args.indexOf('-E') + 1, 0, '-dM');
    const clang = await this.api.getModule('clang');
    await this.api.run(clang, 'clang', ...args);
    const text = Buffer.from(memfs.getFileContents('macros.txt')).toString('utf8');
    memfs.removeFile(input); memfs.removeFile('macros.txt');
    const out = {};
    for (const l of text.split('\n')) { const m = /^#define (\S+)(?: (.*))?$/.exec(l); if (m) out[m[1]] = m[2] ?? ''; }
    return out;
  }

  run(wasm, opts = {}) { return runProgram(wasm, opts); }

  async buildAndRun(source, options = {}) {
    const b = await this.build(source, options);
    if (!b.wasm) return {built: false, ...b};
    const r = await this.run(b.wasm, options.run || {});
    return {built: true, ...b, ...r};
  }
}
module.exports = {Toolchain, loadAssets};
