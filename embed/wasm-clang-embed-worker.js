// Worker for wasm-clang-embed.js: compiles one C or C++ source with clang, links it
// with lld and runs the WebAssembly program, streaming what it prints.
//
// Messages in:  {requestId, source, lang: 'c' | 'c++', exceptions, wasm3: [features], stdin, args: [..], env: {NAME: value}, files: {path: text}}
// Messages out: {id: 'output', requestId, text}                       (while the program runs)
//               {id: 'result', requestId, ok, diagnostics, exitCode, runError, features, stage}

self.importScripts('shared.js', 'loader.js', 'wasmfeatures.js');

const ANSI = /\x1b\[[0-9;]*m/g;
let log = '';
let streaming = false;
let currentRequest = 0;

const api = new API({
  ...apiFetchOptions,
  hostWrite(s) {
    s = s.replace(ANSI, '');
    if (streaming) {
      // Not the "> program.wasm" line API.run writes, nor the exit message.
      // (the JavaScript error text and stack of a trap are not for the reader: the result says how the program ended)
      if (/^Error: /.test(s)) return;
      if (/^> program\.wasm( [^\n]*)?\n?$/.test(s) || /^Error: process exited with code \d+\.\n?$/.test(s)) return;
      self.postMessage({id: 'output', requestId: currentRequest, text: s});
    } else {
      log += s;
    }
  },
});

api.quiet = true;   // no "> program.wasm" line or blank line around the program's output
let ehLoaded = false;
async function loadEh() {
  if (ehLoaded) return;
  await api.untar(api.memfs, 'sysroot-wasi-eh.tar');
  ehLoaded = true;
}

// Compiler messages without the progress lines the tools print.
const diagnostics = text =>
    text.split('\n').filter(line => !line.startsWith('>') && !/^\s*done\./.test(line) && line.trim() !== '').join('\n');

async function build(msg) {
  const cxx = msg.lang !== 'c';
  const exceptions = cxx && msg.exceptions ? 'exnref' : undefined;
  await api.ready;
  if (exceptions) await loadEh();
  const input = cxx ? 'main.cc' : 'main.c';
  await api.compile({input, contents: new TextEncoder().encode(msg.source), obj: 'main.o',
                     lang: cxx ? 'c++' : 'c', exceptions, wasm3: msg.wasm3 || []});
  await api.link('main.o', 'program.wasm', {exceptions, cxx});
  return api.memfs.getFileContents('program.wasm').slice();
}

self.onmessage = async event => {
  const msg = event.data;
  currentRequest = msg.requestId;
  log = '';
  streaming = false;
  let bytes;
  try {
    bytes = await build(msg);
  } catch (e) {
    self.postMessage({id: 'result', requestId: msg.requestId, ok: false, stage: 'compile',
                      diagnostics: diagnostics(log) || e.message});
    return;
  }
  const diag = diagnostics(log);
  let exitCode = 0, runError = null;
  try {
    // The program runs in a WASI file system of its own: the block's files (//@ file) are its working directory, there is a /tmp, standard
    // input is |stdin|, the arguments and environment are the block's.
    api.memfs.setStdinStr(msg.stdin || '');
    api.environ = msg.env || {};
    const enc = new TextEncoder();
    const files = Object.entries(msg.files || {}).map(([path, text]) => ({path, bytes: enc.encode(text)}));
    streaming = true;
    await api.runIsolated(await WebAssembly.compile(bytes), files, 'program.wasm', ...(msg.args || []));
  } catch (e) {
    const m = /exited with code (\d+)/.exec(e.message);
    if (m) exitCode = +m[1]; else runError = e.message;
  }
  streaming = false;
  self.postMessage({id: 'result', requestId: msg.requestId, ok: true, diagnostics: diag, exitCode, runError,
                    features: WasmFeatures.used(bytes)});
};
