// local/wasmcc.js: compile, link and run C and C++ from the command line, with no xz program on PATH.
// usage: node wasmcc_test.js [site folder]   (default: this checkout; WASI_KIT_SITE or the argument names the folder with clang.xz ...)
'use strict';
const fs = require('fs'), path = require('path'), os = require('os'), cp = require('child_process');
let fails = 0;
const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fails++; };
const site = path.resolve(process.argv[2] || process.env.WASI_KIT_SITE || path.join(__dirname, '..', '..'));
const wasmcc = [path.join(site, 'local', 'wasmcc.js'), path.join(__dirname, '..', '..', 'local', 'wasmcc.js')].find(f => fs.existsSync(f));
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'wasmcc-'));
const bin = path.join(dir, 'bin'); fs.mkdirSync(bin); fs.symlinkSync(process.execPath, path.join(bin, 'node'));   // a PATH with node and nothing else (no xz)
const env = {...process.env, PATH: bin, WASI_KIT_SITE: site, WASI_KIT_ROOT: site, WASI_KIT_CACHE: path.join(dir, 'cache')};
const run = (args, input = '') => cp.spawnSync(process.execPath, [wasmcc, ...args], {cwd: dir, env, input, encoding: 'utf8', timeout: 600000});
fs.writeFileSync(path.join(dir, 'hello.c'), '#include <stdio.h>\nint main(int c, char **v) { char b[64]; if (!fgets(b, 64, stdin)) b[0] = 0; printf("hello %d %s %s", c, v[1] ? v[1] : "-", b); return 7; }\n');
fs.writeFileSync(path.join(dir, 'a.cpp'), '#include <iostream>\n#include "k.h"\nextern "C" int sq(int);\nint main() { try { throw K; } catch (int e) { std::cout << sq(e) << " caught\\n"; } }\n');
fs.writeFileSync(path.join(dir, 'k.h'), 'const int K = 6;\n');
fs.writeFileSync(path.join(dir, 'b.c'), 'int sq(int x) { return x * x; }\n');
let r = run(['hello.c', '--run', '--', 'world'], 'input\n');
check(r.status === 7 && r.stdout === 'hello 2 world input\n', `C: built and run, exit code 7 and stdin passed (${r.status}) ${JSON.stringify(r.stdout)} ${r.stderr.slice(-200)}`);
check(fs.statSync(path.join(dir, 'hello.wasm')).size > 1000, 'hello.wasm written');
r = run(['a.cpp', 'b.c', '-O2', '--exceptions', '--run']);
check(r.status === 0 && r.stdout === '36 caught\n', `C++ and C together with exceptions and a header: ${JSON.stringify(r.stdout)} ${r.stderr.slice(-300)}`);
r = run(['a.cpp', 'b.c', '--syntax-only']);
check(r.status !== 0 && /exceptions disabled/.test(r.stderr) && /--exceptions/.test(r.stderr), 'a compile error is shown with a hint');
r = run(['run', 'hello.wasm', 'again'], 'x\n');
check(r.status === 7 && r.stdout === 'hello 2 again x\n', 'run: a built program runs on the WASI layer');
check(fs.readdirSync(path.join(dir, 'cache', 'wasi-kit-cache')).includes('clang'), 'clang was unpacked by the built-in decoder');
// the output is a standard WASI program: Node's own WASI runs it too
const nodeWasi = cp.spawnSync(process.execPath, ['--no-warnings', '-e', `const {WASI}=require('node:wasi');const w=new WASI({version:'preview1',args:['h','node'],stdin:0});WebAssembly.instantiate(require('fs').readFileSync('hello.wasm'),w.getImportObject()).then(i=>{try{w.start(i.instance)}catch(e){}})`], {cwd: dir, input: 'q\n', encoding: 'utf8'});
check(/hello 2 node q/.test(nodeWasi.stdout), 'the same hello.wasm runs in Node\'s own WASI: ' + JSON.stringify(nodeWasi.stdout));
console.log(fails ? fails + ' FAILURE(S)' : 'ALL PASSED');
fs.rmSync(dir, {recursive: true, force: true});
process.exit(fails ? 1 : 0);
