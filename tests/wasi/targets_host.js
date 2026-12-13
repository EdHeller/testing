// Runs the playground's own targets_worker.js in Node (no browser): the Linux, DOS, Windows, macOS and Cosmopolitan builds of the page, from a script.
// The worker's code is loaded unchanged into this thread (it expects a worker's globals: self, importScripts, postMessage); only the way it fetches the
// big files (clang, lld, the sysroots, djld) is replaced by reading them from the site folder. One host per thread (the code keeps its state in globals).
//
//   const {createHost} = require('./targets_host.js');
//   const host = await createHost();                              // site folder: WASI_KIT_SITE, else this repository
//   const r = await host.project('linux-x86_64', [{path: 'main.c', bytes: Buffer.from('int main(){return 3;}')}], {compilerFlags: '-O2'});
//   r.files: [{name: 'program', bytes, primary: true}, ...]       r.log: the tools' messages        (a failed build throws, with the log in e.log)
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm'), os = require('os'), cp = require('child_process');

const SITE = process.env.WASI_KIT_SITE || path.resolve(__dirname, '..', '..');

// A file of the site as bytes: <name> itself, else <name>.xz (decompressed once into a cache shared by every thread and run).
function siteFile(name) {
  const plain = path.join(SITE, name);
  if (fs.existsSync(plain)) return plain;
  const xz = plain + '.xz';
  if (!fs.existsSync(xz)) throw new Error(`failed to fetch ${name}: not in ${SITE}`);
  const cache = path.join(process.env.WASI_KIT_CACHE || os.tmpdir(), 'wasi-kit-cache');
  fs.mkdirSync(cache, {recursive: true});
  const out = path.join(cache, name.replace(/\//g, '_'));
  if (!fs.existsSync(out) || fs.statSync(out).mtimeMs < fs.statSync(xz).mtimeMs) {
    const tmp = out + '.' + process.pid + '.' + (require('worker_threads').threadId || 0);
    const r = cp.spawnSync('xz', ['-dc', xz], {maxBuffer: 1 << 30});
    if (r.status !== 0 || r.error) throw new Error(`xz failed for ${xz}`);
    fs.writeFileSync(tmp, r.stdout);
    fs.renameSync(tmp, out);
  }
  return out;
}
const bufferOf = name => { const b = fs.readFileSync(siteFile(name)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength); };

let hostPromise = null;
function createHost() {
  if (hostPromise) return hostPromise;
  hostPromise = (async () => {
    const waiting = new Map();
    let nextId = 1;
    const g = globalThis;
    g.self = g;
    g.postMessage = msg => {
      if (msg && msg.id === 'result' && waiting.has(msg.requestId)) { const w = waiting.get(msg.requestId); waiting.delete(msg.requestId); w(msg); }
    };
    const scripts = {};
    g.importScripts = (...names) => {
      for (const name of names) {
        if (name === 'xz-decompress.min.js') { g['xz-decompress'] = {XzReadableStream: class {}}; continue; }   // (files are decompressed by xz here)
        new vm.Script(fs.readFileSync(path.join(SITE, name), 'utf8'), {filename: name}).runInThisContext();
        if (name === 'loader.js') {
          // loader.js fetches over HTTP: read from the site folder instead
          g.__hostBuffer = bufferOf;
          new vm.Script('apiFetchOptions.readBuffer = async n => __hostBuffer(n); apiFetchOptions.compileStreaming = async n => WebAssembly.compile(__hostBuffer(n));',
                        {filename: 'host-patch'}).runInThisContext();
        }
      }
    };
    // shared.js reports every program exit on the console, which is noise here
    const log = console.log; console.log = (...a) => { if (!(typeof a[0] === 'string' && /rAF/.test(a[0]))) log(...a); };
    const src = fs.readFileSync(path.join(SITE, 'targets_worker.js'), 'utf8');
    new vm.Script(src, {filename: 'targets_worker.js'}).runInThisContext();
    if (typeof g.onmessage !== 'function') throw new Error('targets_worker.js did not set onmessage');
    const request = data => new Promise(res => {
      const requestId = nextId++;
      waiting.set(requestId, res);
      g.onmessage({data: {...data, requestId}});
    });
    return {
      request,
      // Builds the project like the Build button: files [{path, bytes, build?}] (build defaults to true for sources), opts: compilerFlags, linkFlags, ...
      async project(target, files, opts = {}) {
        const msg = {id: 'project', target, files: files.map(f => ({path: f.path, bytes: f.bytes instanceof Uint8Array ? f.bytes : new TextEncoder().encode(f.bytes),
                                                                      build: f.build !== false})),
                     compilerFlags: '', linkFlags: '', ...opts};
        const r = await request(msg);
        if (!r.ok) { const e = new Error(r.message); e.log = r.log; e.stack = r.stack; throw e; }
        return r;
      },
      async prefetch(target) { const r = await request({id: 'prefetch', target}); if (!r.ok) throw new Error(r.message); },
    };
  })();
  return hostPromise;
}
module.exports = {createHost, SITE};
