#!/usr/bin/env node
// Builds one C/C++ file for one of the playground's targets with the page's own Build code (targets_worker.js) and writes the program.
//   node tests/build_target_program.js <target id, e.g. macos-arm64> <source file> <output file> [compiler flags]
'use strict';
const fs = require('fs'), path = require('path');
const {createHost} = require('./wasi/targets_host.js');
const [target, src, out, flags] = process.argv.slice(2);
if (!out) { console.error('usage: build_target_program.js <target> <source> <output> [flags]'); process.exit(2); }
(async () => {
  const host = await createHost();
  try {
    const r = await host.project(target, [{path: path.basename(src), bytes: fs.readFileSync(src), build: true}], {compilerFlags: flags || ''});
    const exe = r.files.find(f => f.primary);
    fs.writeFileSync(out, Buffer.from(exe.bytes), {mode: 0o755});
    console.log(`${target}: ${src} -> ${out} (${exe.bytes.byteLength} bytes)`);
    process.exit(0);
  } catch (e) { console.error(`${target}: build failed\n${String(e.log || e.message).slice(0, 3000)}`); process.exit(1); }
})();
