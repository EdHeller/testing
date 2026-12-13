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

// Worker for demo.html: compiles each source file with the right language,
// links the objects together, runs the result, and hands every file back.

self.importScripts('shared.js', 'loader.js');

const ANSI = /\x1b\[[0-9;]*m/g;
let capturing = false;
let programOutput = '';

const api = new API({
  ...apiFetchOptions,
  hostWrite(s) {
    s = s.replace(ANSI, '');
    if (capturing) {
      programOutput += s;
    } else {
      self.postMessage({id: 'log', text: s});
    }
  },
});

const LANGS = {
  c: {lang: 'c', label: 'C'},
  cc: {lang: 'c++', label: 'C++'},
  cpp: {lang: 'c++', label: 'C++'},
  s: {lang: 'assembler', label: 'wasm assembly'},
};

// Copy out of memfs: the view would change if memfs reuses the memory.
const readFile = name => api.memfs.getFileContents(name).slice().buffer;

async function build(sources) {
  const files = [];
  const objs = [];
  for (const {name, contents} of sources) {
    const ext = name.split('.').pop();
    const kind = LANGS[ext];
    if (!kind) throw new Error(`don't know how to compile ${name}`);
    const obj = name.replace(/\.[^.]*$/, '') + '.o';
    // A compile error makes clang exit non-zero, which throws.
    await api.compile({input: name, contents, obj, lang: kind.lang});
    files.push({name: obj, kind: `object file (from ${kind.label})`,
                bytes: readFile(obj)});
    objs.push(obj);
  }

  await api.link(objs, 'program.wasm');
  const wasm = readFile('program.wasm');
  files.push({name: 'program.wasm', kind: 'linked WebAssembly program',
              bytes: wasm});

  capturing = true;
  programOutput = '';
  try {
    const module = await WebAssembly.compile(wasm);
    await api.run(module, 'program.wasm');
  } finally {
    capturing = false;
  }
  return {files, output: programOutput.replace(/^> program\.wasm\n/, '')};
}

self.onmessage = async event => {
  if (event.data.id !== 'build') return;
  const transfer = [];
  let result;
  try {
    result = await build(event.data.sources);
    for (const file of result.files) transfer.push(file.bytes);
    result.id = 'result';
  } catch (e) {
    result = {id: 'error', message: e.message};
  }
  self.postMessage(result, transfer);
};
