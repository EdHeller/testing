#!/usr/bin/env node
// Packs tests/mac_c_test.c and tests/win_c_test.c as the playground's "C self-test" samples: samples/c-selftest.json.gz and c-selftest-windows.json.gz ({files: {path: text}}).
//   node build/make_c_selftest_sample.js [out dir, default samples/]
'use strict';
const fs = require('fs'), path = require('path'), zlib = require('zlib');
const outDir = path.resolve(process.argv[2] || path.join(__dirname, '..', 'samples'));
const src = fs.readFileSync(path.join(__dirname, '..', 'tests', 'mac_c_test.c'), 'utf8');
const note = `// C self-test: a wide check of C and libc that prints one line per area and exits non-zero if anything fails (0 = all good).
// Build it for a POSIX target (Linux, macOS, Cosmopolitan), download the program and run it there; the macOS-only checks are skipped elsewhere.
// It needs processes, sockets, threads and dlopen, so it is not for the WebAssembly (WASI) or DOS targets.
// Under Darling (macOS on Linux) run it with MAC_C_SKIP_CHILD_SIGNAL=1 MAC_C_SKIP_SOCKETS=1.

`;
const winSrc = fs.readFileSync(path.join(__dirname, '..', 'tests', 'win_c_test.c'), 'utf8');
const winNote = `// C self-test for Windows x86-64: a check of C and libc (types, printf/scanf, strings, math, files, time, setjmp, threads, wide chars, LoadLibrary)
// that prints one line per area and exits non-zero if anything fails. Choose the target Windows x86-64, build, download program.exe and run it on Windows (or under Wine).
// The Linux, macOS and Cosmopolitan version of this check (processes, signals, sockets, dlopen) is the sample "C self-test (C, Linux/macOS/Cosmopolitan)".

`;
fs.mkdirSync(outDir, {recursive: true});
for (const [name, text] of [['c-selftest', note + src], ['c-selftest-windows', winNote + winSrc]]) {
  const out = path.join(outDir, name + '.json.gz');
  fs.writeFileSync(out, zlib.gzipSync(Buffer.from(JSON.stringify({files: {'main.c': text}})), {level: 9}));
  console.log(`${text.length} bytes of C -> ${out} (${fs.statSync(out).size} bytes)`);
}
