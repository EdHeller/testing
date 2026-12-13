// make.js (the make that runs in the playground page) against GNU make on this machine: the same Makefiles must print the same.
const cp = require('child_process'), fs = require('fs'), os = require('os'), path = require('path');
const Make = require('../make.js');
let failures = 0;
const check = (ok, what, detail) => { console.log((ok ? 'PASS ' : 'FAIL ') + what); if (!ok) { ++failures; if (detail) console.log(detail); } };
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mk-'));
const fixtures = path.join(__dirname, 'make');
for (const f of ['Makefile', 'sdl3.ld', 'features.mk', 'shell.mk', 'shell2.mk', 'define.mk', 'shell3.mk']) fs.copyFileSync(path.join(fixtures, f), path.join(dir, f));
for (const f of ['a.c', 'd.c', 'x.c', 'main.c']) fs.writeFileSync(path.join(dir, f), 'int main(void){return 0;}\n');
fs.writeFileSync(path.join(dir, 'b.cc'), '');
const memfs = () => {
  const files = new Map(fs.readdirSync(dir).filter(n => fs.statSync(path.join(dir, n)).isFile()).map(n => [n, fs.readFileSync(path.join(dir, n), 'utf8')]));
  return {exists: n => files.has(n) || (n.includes('/') && [...files.keys()].some(k => k.startsWith(n + '/'))), read: n => files.get(n), write: (n, c) => files.set(n, String(c)), remove: n => files.delete(n), list: () => [...files.keys()]};
};
const host = {
  triple(argv) { const r = cp.spawnSync(argv[0], argv.slice(1).filter(a => a !== '2>/dev/null'), {encoding: 'utf8'}); return r.error ? '' : r.stdout.trim(); },
  compile: async argv => ({status: 0, stdout: '', stderr: ''}),
};
async function mine(args, file) {
  let out = '', err = '';
  const status = await Make.run({files: memfs(), host, args: file ? ['-f', file, ...args] : args, out: s => { out += s; }, err: s => { err += s; }, defaultCC: 'cc', env: {HOME: process.env.HOME}});
  return {status, out, err};
}
function gnu(args, file) {
  const r = cp.spawnSync('make', file ? ['-f', file, ...args] : args, {cwd: dir, encoding: 'utf8'});
  return {status: r.status, out: r.stdout, err: r.stderr};
}
(async () => {
  // the SDL3 Makefile of the samples: what it prints for every compiler and both ways
  const ccs = ['cc', 'clang --target=x86_64-w64-windows-gnu', 'clang --target=aarch64-w64-windows-gnu', 'clang --target=arm64-apple-macosx11.0.0', 'clang --target=x86_64-apple-macosx10.13.0',
               'clang --target=x86_64-linux-musl', 'clang --target=aarch64-linux-gnu', 'clang --target=wasm32-wasip1', 'cosmocc'];
  for (const cc of ccs) for (const sdl of ['static', 'dynamic']) {
    const args = ['-s', 'info', 'CC=' + cc, 'SDL=' + sdl];
    const a = await mine(args), b = gnu(args);
    check(a.out === b.out && (a.status === 0) === (b.status === 0), `Makefile info: CC="${cc}" SDL=${sdl}`, `mine ${a.status}: ${a.out}${a.err}\ngnu  ${b.status}: ${b.out}${b.err}`);
  }
  for (const args of [['-s', 'info', 'SDL=both'], ['-s', 'info', 'CC=cosmocc', 'SDL=static'], ['-s', 'info', 'SDL_DIR=/opt/sdl', 'APP=demo', 'CFLAGS=-O0'], ['-n', 'SDL=static', 'CC=clang --target=x86_64-linux-musl'], ['-n', 'clean'], ['-f', 'nope.mk'], ['-s', '-f', 'features.mk', 'show', 'X=cli']]) {
    const a = await mine(args), b = gnu(args);
    const norm = s => s.replace(/Makefile:\d+: \*\*\* /g, '').replace(/\.  Stop\./g, '').trim();
    check(norm(a.out + a.err) === norm(b.out + b.err) && (a.status === 0) === (b.status === 0), `Makefile ${args.join(' ')}`, `mine ${a.status}: ${a.out}${a.err}\ngnu  ${b.status}: ${b.out}${b.err}`);
  }
  // general features
  const a = await mine([], 'features.mk'), b = gnu([], 'features.mk');
  check(a.status === 0 && a.out === b.out, 'features.mk prints what GNU make prints', `mine:\n${a.out}${a.err}\ngnu:\n${b.out}${b.err}`);
  for (const target of ['show', 'nothing-here']) {
    const x = await mine([target], 'features.mk'), y = gnu([target], 'features.mk');
    const norm = s => s.replace(/make: \*\*\*/g, '***').trim();
    check((x.status === 0) === (y.status === 0) && (target !== 'show' || x.out === y.out), `features.mk ${target}: same outcome (${x.status} / ${y.status})`, `${x.out}${x.err}|${y.out}${y.err}`);
  }
  { const x = await mine([], 'shell.mk'), y = gnu([], 'shell.mk'); check(x.status === 0 && x.out === y.out, 'shell.mk (expr, sh -c, backticks, groups, AR) prints what GNU make prints', `mine:\n${x.out}${x.err}\ngnu:\n${y.out}${y.err}`); }
  { const x = await mine([], 'shell2.mk'), y = gnu([], 'shell2.mk'); check(x.status === 0 && x.out === y.out && x.err === y.err, 'shell2.mk (for, while, if, $(...), ${x:-y}, $((n)), sed, grep, tr, md5sum, mktemp) prints what GNU make prints', `mine:\n${x.out}${x.err}\ngnu:\n${y.out}${y.err}`); }
  for (const t of [[], ['other']]) { const x = await mine(t, 'define.mk'), y = gnu(t, 'define.mk'); check(x.status === 0 && x.out === y.out, `define.mk ${t.join(' ') || 'all'} (define/endef, override, target-specific variables, wordlist, flavor, MAKECMDGOALS)`, `mine:\n${x.out}${x.err}\ngnu:\n${y.out}${y.err}`); }
  { const x = await mine([], 'shell3.mk'), y = gnu([], 'shell3.mk'); check(x.status === 0 && x.out === y.out, 'shell3.mk (${v%%x}, ${v#x}, assignment of quoted values) prints what GNU make prints', `mine:\n${x.out}${x.err}\ngnu:\n${y.out}${y.err}`); }
  fs.rmSync(dir, {recursive: true, force: true});
  console.log(failures ? failures + ' FAILURE(S)' : 'ALL PASSED');
  process.exit(failures ? 1 : 0);
})();
