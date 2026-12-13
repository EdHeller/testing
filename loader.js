/*
 * Copyright 2020 WebAssembly Community Group participants
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

// Helpers for web workers to fetch the big files (clang, lld, sysroot.tar).
// They're stored xz-compressed as <name>.xz, which is several times smaller than
// what gzip would give. Falls back to the uncompressed file if there is no .xz.

self.importScripts('xz-decompress.min.js');
const {XzReadableStream} = self['xz-decompress'];

async function fetchBuffer(filename) {
  const compressed = await fetch(`${filename}.xz`);
  if (compressed.ok) {
    return new Response(new XzReadableStream(compressed.body)).arrayBuffer();
  }
  const response = await fetch(filename);
  if (!response.ok) throw new Error(`failed to fetch ${filename}`);
  return response.arrayBuffer();
}

// Served by the native app (a Wasmtime program, see native/wasmtime-app/)? It answers /_native/info; then the tools run there, as native code, on real
// files, and this worker only sends requests to it (see NativeFS and API.runNative in shared.js).
const nativeApp = (() => {
  try {
    if (!/^https?:$/.test(self.location.protocol)) return false;
    const x = new XMLHttpRequest();
    x.open('GET', '/_native/info', false);
    x.send();
    return x.status === 200 && JSON.parse(x.responseText).native === true;
  } catch (e) { return false; }
})();

const apiFetchOptions = {
  native: nativeApp,
  readBuffer: fetchBuffer,
  // TODO: use WebAssembly.compileStreaming when files are served uncompressed
  // with the application/wasm mimetype.
  async compileStreaming(filename) {
    return WebAssembly.compile(await fetchBuffer(filename));
  },
};
