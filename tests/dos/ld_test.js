// Test of DJGPP's linker as WebAssembly (djld.xz, or one built by build/make_djgpp_ld.sh):
//   node tests/dos/ld_test.js [ld.wasm]     (needs clang, xz, tar; DOSBox-X for the last step)
// Compiles a hello world for i386-pc-windows-gnu, fixes the object (cofffix.js), links it with the DOS sysroot (sysroot-dos-i386.tar.xz) under node's WASI,
// puts CWSDSTUB.EXE in front of the COFF image (as targets_worker.js does) and runs it in DOSBox-X. With a second argument (a reference ld.wasm) the two
// linked files must be identical.
const fs = require('fs'), os = require('os'), path = require('path'), cp = require('child_process'), { WASI } = require('node:wasi');
const root = path.join(__dirname, '..', '..'), runDos = require('./dosbox.js'), cofffix = require(path.join(root, 'cofffix.js'));
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'djld-')); let fails = 0;
const check = (ok, what) => { console.log((ok ? 'ok   ' : 'FAIL ') + what); if (!ok) fails++; };
const sh = (c, a) => cp.spawnSync(c, a, { encoding: 'utf8' });
sh('tar', ['-xJf', path.join(root, 'sysroot-dos-i386.tar.xz'), '-C', work]);
const sys = path.join(work, 'sysroots/dos-i386');
let ld = process.argv[2];
if (!ld) { ld = path.join(work, 'djld.wasm'); fs.writeFileSync(ld, cp.spawnSync('xz', ['-dc', path.join(root, 'djld.xz')], { maxBuffer: 1 << 28 }).stdout); }
fs.writeFileSync(path.join(work, 'hello.c'), '#include <stdio.h>\nint main(int c, char **v) { printf("hello %d\\n", c); return 7; }\n');
const r = sh('clang', ['--target=i386-pc-windows-gnu', '-c', '-O2', '-nostdinc', '-isystem', sys + '/include', '-fno-stack-protector', '-fgnuc-version=4.2.1', '-o', path.join(work, 'h0.o'), path.join(work, 'hello.c')]);
check(r.status === 0, 'hello.c compiled: ' + r.stderr.slice(0, 200));
fs.writeFileSync(path.join(work, 'hello.o'), cofffix(new Uint8Array(fs.readFileSync(path.join(work, 'h0.o')))));
async function link(wasm, out) {
  const w = new WASI({ version: 'preview1', args: ['ld', '-T', sys + '/lib/djgpp.djl', '-o', out, sys + '/lib/crt0.o', '-L' + sys + '/lib', path.join(work, 'hello.o'), '-lgcc', '-lc', '-lgcc'], preopens: { '/': '/' }, returnOnExit: true });
  const inst = await WebAssembly.instantiate(await WebAssembly.compile(fs.readFileSync(wasm)), w.getImportObject());
  try { return w.start(inst); } catch (e) { console.log('   ' + String(e.message).split('\n')[0]); return -1; }
}
(async () => {
  const out = path.join(work, 'linked.exe');
  check(await link(ld, out) === 0 && fs.existsSync(out), 'ld linked hello.o with the DJGPP libraries (' + (fs.existsSync(out) ? fs.statSync(out).size : 0) + ' bytes)');
  if (process.argv[3] && fs.existsSync(out)) {
    const ref = path.join(work, 'ref.exe'); await link(process.argv[3], ref);
    check(fs.existsSync(ref) && Buffer.compare(fs.readFileSync(out), fs.readFileSync(ref)) === 0, 'same bytes as the reference linker');
  }
  if (fs.existsSync(out) && fs.statSync(out).size > 0) {
    const d = fs.readFileSync(out), last = d.readUInt16LE(2), pages = d.readUInt16LE(4), stub = (pages - (last ? 1 : 0)) * 512 + last;
    fs.writeFileSync(path.join(work, 'HELLO.EXE'), Buffer.concat([fs.readFileSync(path.join(sys, 'rt/CWSDSTUB.EXE')), d.subarray(stub)]));
    check(runDos(work, 'HELLO.EXE a', { redir: false }) === 'hello 2\n', 'the linked program runs in DOSBox-X');
  }
  fs.rmSync(work, { recursive: true, force: true });
  console.log(fails ? fails + ' FAILED' : 'all passed'); process.exit(fails ? 1 : 0);
})();
