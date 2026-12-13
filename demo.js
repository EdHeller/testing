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

// One file of each kind; main.c calls into the other two.
const SOURCES = [
  {name: 'main.c', label: 'C', contents: `#include <stdio.h>

int add(int a, int b);        // written in wasm assembly (add.s)
void greet(const char* name); // written in C++ (greet.cc)

int main(void) {
  greet("wasm-clang");
  printf("add(2, 3) = %d\\n", add(2, 3));
  return 0;
}
`},
  {name: 'greet.cc', label: 'C++', contents: `#include <iostream>
#include <string>

extern "C" void greet(const char* name) {
  std::cout << "Hello, " + std::string(name) + "!" << std::endl;
}
`},
  {name: 'add.s', label: 'WebAssembly assembly', contents: `	.text
	.globl	add
	.type	add,@function
add:
	.functype	add (i32, i32) -> (i32)
	local.get	0
	local.get	1
	i32.add
	end_function
`},
];

const $ = id => document.getElementById(id);
const buildButton = $('build');
const statusEl = $('status');
const logEl = $('log');
let downloadUrls = [];

// Editable source boxes.
const textareas = SOURCES.map(source => {
  const card = document.createElement('div');
  card.className = 'source';
  const header = document.createElement('header');
  header.innerHTML = '<b></b><span></span>';
  header.firstChild.textContent = source.name;
  header.lastChild.textContent = source.label;
  const textarea = document.createElement('textarea');
  textarea.value = source.contents;
  textarea.spellcheck = false;
  card.append(header, textarea);
  $('sources').append(card);
  return textarea;
});

const formatSize = n =>
    n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB`
                                      : `${(n / 1048576).toFixed(1)} MB`;

function setStatus(text, isError = false) {
  statusEl.textContent = text;
  statusEl.className = isError ? 'error' : '';
}

const worker = new Worker('demo_worker.js');
worker.onmessage = event => {
  const data = event.data;
  switch (data.id) {
    case 'log':
      logEl.textContent += data.text;
      break;
    case 'error':
      buildButton.disabled = false;
      setStatus('Build failed, see the build log below.', true);
      logEl.textContent += `\n${data.message}\n`;
      document.querySelector('details').open = true;
      break;
    case 'result':
      showResult(data);
      buildButton.disabled = false;
      setStatus('Done.');
      break;
  }
};

function showResult({files, output}) {
  downloadUrls.forEach(url => URL.revokeObjectURL(url));
  downloadUrls = [];
  $('output').textContent = output;
  const tbody = $('files');
  tbody.textContent = '';
  for (const file of files) {
    const url = URL.createObjectURL(
        new Blob([file.bytes], {type: 'application/octet-stream'}));
    downloadUrls.push(url);
    const row = tbody.insertRow();
    row.insertCell().textContent = file.name;
    row.insertCell().textContent = file.kind;
    const size = row.insertCell();
    size.className = 'size';
    size.textContent = formatSize(file.bytes.byteLength);
    const link = document.createElement('a');
    link.className = 'download';
    link.href = url;
    link.download = file.name;  // Makes the browser save it as a file.
    link.textContent = 'Download';
    row.insertCell().append(link);
  }
  $('results').hidden = false;
}

buildButton.addEventListener('click', () => {
  buildButton.disabled = true;
  setStatus('Building…');
  logEl.textContent = '';
  const sources = SOURCES.map(
      (source, i) => ({name: source.name, contents: textareas[i].value}));
  worker.postMessage({id: 'build', sources});
});

buildButton.disabled = false;
setStatus('Ready. The compiler (a few MB, compressed) loads on first build.');
