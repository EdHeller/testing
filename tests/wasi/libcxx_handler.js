// One test of the libc++ test suite (libcxx/test/std, libcxx/test/libcxx): read the lit directives, decide whether the test applies to this
// configuration, build it with the playground's clang + lld, and run it on the playground's WASI layer.
'use strict';
const fs = require('fs'), path = require('path');
const lit = require('./lit_lite.js');
const {API} = require('./wasi_host.js');

let ctx = null;            // {root, features: Set}
const added = new Set();   // test-tree files already in this worker's file system
const MEM = '/T';          // where the test tree lives in the file system

module.exports.init = async (tc, init) => { ctx = {root: init.root, features: new Set(init.features)}; };

// quoted/angle includes in |text| that name files in the test tree (the file's own folder, then test/support)
function findIncludes(file, text) {
  const out = [];
  for (const m of text.matchAll(/^\s*#\s*include\s*([<"])([^>"]+)[>"]/gm)) {
    const name = m[2];
    const candidates = [path.join(path.dirname(file), name), path.join(ctx.root, 'support', name)];
    for (const c of candidates) {
      const n = path.normalize(c);
      if (n.startsWith(ctx.root) && fs.existsSync(n) && fs.statSync(n).isFile()) { out.push(n); break; }
    }
  }
  return out;
}
function collect(file, files, seen = new Set()) {
  if (seen.has(file)) return;
  seen.add(file);
  const rel = path.relative(ctx.root, file);
  const bytes = fs.readFileSync(file);
  files[`${MEM.slice(1)}/${rel}`] = bytes;
  const text = bytes.toString('latin1');
  for (const inc of findIncludes(file, text)) collect(inc, files, seen);
  // support headers pull in their .ipp/.inc companions through quotes too, covered above
}

module.exports.handle = async (job, tc) => {
  const file = path.join(ctx.root, job.file);
  const text = fs.readFileSync(file, 'utf8');
  const features = new Set(ctx.features);
  const stds = ['c++03', 'c++11', 'c++14', 'c++17', 'c++20', 'c++23', 'c++26'];
  const std = job.std || 'c++23';
  features.add(std);
  for (const s of stds) { if (stds.indexOf(s) <= stds.indexOf(std)) features.add('std-at-least-' + s); if (stds.indexOf(s) >= stds.indexOf(std)) features.add('std-at-most-' + s); }
  if (!job.exceptions) features.add('no-exceptions');
  const d = lit.parseDirectives(text);
  const dec = lit.decide(d, features);
  const base = path.basename(file);
  const kind = /\.sh\.cpp$/.test(base) ? 'sh' : /\.compile\.pass\.cpp$/.test(base) ? 'compile-pass' : /\.link\.pass\.cpp$/.test(base) ? 'link-pass' : /\.verify\.cpp$/.test(base) ? 'verify'
             : /\.fail\.cpp$/.test(base) ? 'fail' : /\.pass\.cpp$/.test(base) ? 'pass' : 'other';
  if (kind === 'sh' || kind === 'other') return {status: 'unsupported', detail: 'test kind not supported by this runner (' + kind + ')'};
  if (dec.kind === 'unsupported') return {status: 'unsupported', detail: dec.why};

  const files = {};
  collect(file, files);
  for (const k of Object.keys(files)) { if (added.has(k)) delete files[k]; else added.add(k); }
  // FILE_DEPENDENCIES: files next to the test that the program opens while it runs
  const runFiles = {};
  for (const dep of d.fileDeps) {
    const p = path.join(path.dirname(file), dep);
    if (fs.existsSync(p) && fs.statSync(p).isFile()) runFiles[dep] = fs.readFileSync(p);
  }
  // flags
  const tokens = [];
  for (const cf of d.compileFlags) if (!cf.when || lit.evalExpr(cf.when, features)) tokens.push(...cf.flags);
  const noExc = tokens.includes('-fno-exceptions') || !job.exceptions;
  const cc1 = API.cc1Flags(tokens.filter(t => t !== '-fno-exceptions' && !/^-f(no-)?modules/.test(t)), 'c++');
  const ld = d.linkFlags;
  const rel = path.relative(ctx.root, file);
  const name = `${MEM.slice(1)}/${rel}`;
  // (the libc++ tests are written for the library's own default, no hardening; the playground's default, Debug checks, would change what they see)
  const options = {lang: 'c++', hardening: 'none', opt: job.opt || '0', std, name, files, includes: [`${MEM}/support`], cc1: [...(kind === 'verify' ? ['-Wall', '-Wextra', '-verify', '-verify-ignore-unexpected=note,remark'] : ['-w']), ...cc1],
                   ld, exceptions: noExc ? false : 'exnref', noExceptions: noExc && tokens.includes('-fno-exceptions'), syntaxOnly: kind === 'compile-pass' || kind === 'verify' || kind === 'fail',
                   objName: 'a.o', wasmName: 'a.wasm'};
  const t0 = Date.now();
  const b = await tc.build(fs.readFileSync(file), options);
  const failExpected = dec.kind === 'xfail';
  const errLine = () => (b.log.split('\n').find(l => /error:|fatal error:|wasm-ld: error|undefined symbol/.test(l)) || b.error || '').replace(/\/T\/[^ :]*\//g, '').trim().slice(0, 220);
  const result = (ok, status, detail) => {
    if (failExpected) return ok ? {status: 'xpass', detail: dec.why} : {status: 'xfail', detail: `${dec.why} (${status}: ${detail || ''})`.slice(0, 220)};
    return ok ? {status: 'pass', ms: Date.now() - t0} : {status, detail, ms: Date.now() - t0};
  };
  if (kind === 'fail') return result(!b.ok && !b.wasm, 'accepted', 'compiled although it must not');
  if (kind === 'verify' || kind === 'compile-pass') return result(!!b.ok, 'compile-error', errLine());
  if (!b.wasm) return result(false, /undefined symbol|wasm-ld: error/.test(b.log) && !/error:/.test(b.log.replace(/wasm-ld: error/g, '')) ? 'link-error' : 'compile-error', errLine());
  if (kind === 'link-pass') return result(true);
  const r = await tc.run(b.wasm, {timeout: 30000, files: runFiles, env: {TMPDIR: '/tmp'}, name: 'a.wasm'});
  if (r.exit === 0) return result(true);
  return result(false, r.exit === null ? 'trap' : 'exit-' + r.exit, ((r.trap || '').split('\n')[0] + ' ' + r.stderr.toString().split('\n').slice(0, 2).join(' ')).trim().slice(0, 200));
};
