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

const SOURCE_6502 = ` .org $8000

reset:
 lda #$ff
 sta $6000

 lda #$50
 sta $6000

loop:
 ror
 sta $6000
 jmp loop

 .org $fffc
 .word reset
 .word 0
`;

const $ = id => document.getElementById(id);
const formatSize = n =>
    n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB`
                                      : `${(n / 1048576).toFixed(1)} MB`;

// Talk to the worker with promises.
const worker = new Worker('targets_worker.js');
let nextRequestId = 0;
const pending = new Map();
worker.onmessage = event => {
  const request = pending.get(event.data.requestId);
  pending.delete(event.data.requestId);
  $('log').textContent += event.data.log || '';
  request(event.data);
};
const request = message => new Promise(resolve => {
  const requestId = nextRequestId++;
  pending.set(requestId, resolve);
  worker.postMessage({...message, requestId});
});

const urls = [];
function downloadLink(file) {
  const url = URL.createObjectURL(
      new Blob([file.bytes], {type: 'application/octet-stream'}));
  urls.push(url);
  const link = document.createElement('a');
  link.className = 'download';
  link.href = url;
  link.download = file.name;  // Makes the browser save it as a file.
  link.textContent = 'Download';
  return link;
}

function fillFiles(tbody, files) {
  tbody.textContent = '';
  for (const file of files) {
    const row = tbody.insertRow();
    row.insertCell().textContent = file.name;
    row.insertCell().textContent = file.kind;
    const size = row.insertCell();
    size.className = 'size';
    size.textContent = formatSize(file.bytes.byteLength);
    row.insertCell().append(downloadLink(file));
  }
}

function setStatus(el, text, isError = false) {
  el.textContent = text;
  el.className = isError ? 'error' : '';
}

// One target.
const select = $('target');
for (const [label, kinds] of [['Programs', ['hosted', 'wasi']], ['Object files', ['obj']]]) {
  const group = document.createElement('optgroup');
  group.label = label;
  for (const t of TARGETS.filter(t => kinds.includes(t.kind))) {
    const option = document.createElement('option');
    option.value = t.id;
    option.textContent = t.label;
    group.append(option);
  }
  select.append(group);
}
const currentTarget = () => TARGETS.find(t => t.id === select.value);
function selectTarget() {
  const t = currentTarget();
  $('source').value = t.src;
  $('runsOn').textContent = `${t.triple} — ${t.runsOn}`;
  $('note').textContent = t.kind === 'hosted' ? 'C++ (libc++)' : t.kind === 'obj' ? 'C (object file only)' : 'C';
}
select.addEventListener('change', selectTarget);
selectTarget();
$('source6502').value = SOURCE_6502;

function setBusy(busy) {
  for (const id of ['build', 'buildAll', 'build6502']) $(id).disabled = busy;
}

$('build').addEventListener('click', async () => {
  setBusy(true);
  setStatus($('status'), 'Building…');
  $('log').textContent = '';
  const result = await request(
      {id: 'build', target: select.value, source: $('source').value});
  if (result.ok) {
    $('output').textContent = result.output;
    $('output').hidden = !result.output;
    fillFiles($('files'), result.files);
    $('results').hidden = false;
    setStatus($('status'), 'Done.');
  } else {
    setStatus($('status'), `Build failed: ${result.message}`, true);
    $('log').textContent += `\n${result.message}\n`;
    document.querySelector('details').open = true;
  }
  setBusy(false);
});

// Every target.
$('buildAll').addEventListener('click', async () => {
  setBusy(true);
  $('log').textContent = '';
  $('matrix').hidden = false;
  const tbody = $('matrixBody');
  tbody.textContent = '';
  let passed = 0;
  for (const [i, t] of TARGETS.entries()) {
    setStatus($('allStatus'), `Building ${i + 1} of ${TARGETS.length}: ${t.label}…`);
    const row = tbody.insertRow();
    row.insertCell().textContent = t.label;
    row.insertCell().textContent = t.triple;
    const resultCell = row.insertCell();
    const sizeCell = row.insertCell();
    sizeCell.className = 'size';
    const linkCell = row.insertCell();
    const result = await request({id: 'build', target: t.id, source: t.src});
    if (result.ok) {
      passed++;
      const main = result.files[result.files.length - 1];
      resultCell.textContent = '✓ ' + (t.kind === 'obj' ? main.name : 'linked');
      sizeCell.textContent = formatSize(main.bytes.byteLength);
      linkCell.append(downloadLink(main));
    } else {
      resultCell.textContent = '✗ ' + result.message;
      resultCell.className = 'error';
    }
    row.dataset.ok = result.ok;
  }
  setStatus($('allStatus'), `${passed} of ${TARGETS.length} targets built.`, passed !== TARGETS.length);
  setBusy(false);
});

// 6502.
$('build6502').addEventListener('click', async () => {
  setBusy(true);
  setStatus($('status6502'), 'Assembling…');
  const result = await request({id: 'assemble6502', source: $('source6502').value});
  if (result.ok) {
    fillFiles($('files6502'), result.files);
    $('table6502').hidden = false;
    setStatus($('status6502'), 'Done.');
  } else {
    setStatus($('status6502'), `Failed: ${result.message}`, true);
  }
  setBusy(false);
});

setBusy(false);
setStatus($('status'), 'Ready. The compiler loads on first build.');
