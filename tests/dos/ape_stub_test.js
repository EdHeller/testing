// Test of the DOS stub of an APE file (build/dos/apestub.asm): one file that DOS runs by itself and that the shells read as a script.
//   node tests/dos/ape_stub_test.js   (needs nasm, python3, dosbox-x, qemu-system-i386 + mtools + FreeDOS images, and DJGPP: DJGPP_BIN, CWSDSTUB)
const fs = require('fs'), os = require('os'), path = require('path'), cp = require('child_process');
const runDos = require('./dosbox.js'), { runFreeDos } = require('./freedos.js');
const root = path.join(__dirname, '..', '..');
const DJGPP = process.env.DJGPP_BIN || '/home/user/kit/dj/djgpp/bin';
const CWSDSTUB = process.env.CWSDSTUB || '/home/user/kit/cw/BIN/CWSDSTUB.EXE';
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'apestub-'));
let fails = 0;
const check = (ok, what) => { console.log((ok ? 'ok   ' : 'FAIL ') + what); if (!ok) fails++; };
const sh = (c, a, o = {}) => cp.spawnSync(c, a, { encoding: 'latin1', ...o });

fs.writeFileSync(path.join(work, 'hello.c'), '#include <stdio.h>\n#include <stdlib.h>\nint main(int c,char**v){printf("hello from DJGPP argc=%d",c);for(int i=1;i<c;i++)printf(" [%s]",v[i]);printf("\\n");return c>1?atoi(v[1]):0;}\n');
let r = sh('make', ['-f', path.join(root, 'build/dos/Makefile'), 'APP=hello', 'SRC=hello.c', 'CWSDSTUB=' + CWSDSTUB, '-C', work], { env: { ...process.env, PATH: DJGPP + ':' + process.env.PATH } });
check(fs.existsSync(path.join(work, 'hello.exe')), 'DJGPP program with CWSDSTUB built');
r = sh('nasm', ['-f', 'bin', path.join(root, 'build/dos/apestub.asm'), '-o', path.join(work, 'apestub.bin')]);
check(r.status === 0, 'stub assembled (' + fs.statSync(path.join(work, 'apestub.bin')).size + ' bytes)');
const mk = (out, ...more) => sh('python3', [path.join(__dirname, 'ape_stub_build.py'), path.join(work, 'apestub.bin'), path.join(work, 'hello.exe'), out, ...more]);
check(!/quote/.test(mk(path.join(work, 'PROGRAM.COM')).stderr), 'no quote byte in the stub');

// DOSBox-X: .COM and the same file as .EXE, in another directory too, with arguments
const d1 = path.join(work, 'd1'); fs.mkdirSync(d1); fs.mkdirSync(path.join(d1, 'SUB'));
fs.copyFileSync(path.join(work, 'PROGRAM.COM'), path.join(d1, 'PROGRAM.COM'));
fs.copyFileSync(path.join(work, 'PROGRAM.COM'), path.join(d1, 'PROG.EXE'));
fs.copyFileSync(path.join(work, 'PROGRAM.COM'), path.join(d1, 'SUB', 'SUBPROG.COM'));
let o = runDos(d1, 'PROGRAM.COM 7 x', { redir: false });
check(o === 'hello from DJGPP argc=3 [7] [x]\n', 'DOSBox-X: PROGRAM.COM with arguments: ' + JSON.stringify(o));
o = runDos(d1, 'PROG.EXE 0', { redir: false });
check(o === 'hello from DJGPP argc=2 [0]\n', 'DOSBox-X: the same file as .EXE');
o = runDos(d1, 'SUB\\SUBPROG.COM 3', { redir: false });
check(o === 'hello from DJGPP argc=2 [3]\n', 'DOSBox-X: from another directory');
check(fs.readdirSync(d1).every(f => !/^AP[A-P]{4}\.EXE$/i.test(f)), 'DOSBox-X: no temporary file left');

// the program's place filled in by the linker (no trailer; a zip archive follows the program)
mk(path.join(d1, 'FIELDS.COM'), '--fields');
o = runDos(d1, 'FIELDS.COM 2', { redir: false });
check(o === 'hello from DJGPP argc=2 [2]\n', 'DOSBox-X: program found by the fields in the stub, other data after it: ' + JSON.stringify(o));
fs.unlinkSync(path.join(d1, 'FIELDS.COM'));

// FreeDOS: exit code, temp file removed, TMP directory, run twice
const d2 = path.join(work, 'd2'); fs.mkdirSync(d2);
fs.copyFileSync(path.join(work, 'PROGRAM.COM'), path.join(d2, 'PROGRAM.COM'));
const res = runFreeDos(d2, ['mkdir T', 'PROGRAM.COM 7 x > R1.TXT', 'echo e=%ERRORLEVEL% >> R1.TXT', 'set TMP=C:\\T', 'PROGRAM.COM 0 >> R1.TXT', 'echo e=%ERRORLEVEL% >> R1.TXT',
  'dir /b > L1.TXT', 'dir /b T > L2.TXT']);
const t1 = fs.readFileSync(path.join(d2, 'R1.TXT'), 'latin1').replace(/\r/g, '');
check(t1 === 'hello from DJGPP argc=3 [7] [x]\ne=7 \nhello from DJGPP argc=2 [0]\ne=0 \n', 'FreeDOS: arguments and exit codes: ' + JSON.stringify(t1));
const l1 = fs.readFileSync(path.join(d2, 'L1.TXT'), 'latin1');
check(!/AP[A-P]{4}/i.test(l1) && !/AP[A-P]{4}/i.test(fs.readFileSync(path.join(d2, 'L2.TXT'), 'latin1')), 'FreeDOS: temporary files removed (current directory and TMP)');

// the shells read the same file as a script
fs.chmodSync(path.join(work, 'PROGRAM.COM'), 0o755);
for (const s of ['sh', 'bash', 'dash', 'zsh']) {
  const x = sh(s, [path.join(work, 'PROGRAM.COM'), 'a', 'b']);
  check(x.stdout === 'shell side ran, args: a b\n', s + ' runs the shell text');
}
fs.rmSync(work, { recursive: true, force: true });
console.log(fails ? fails + ' FAILED' : 'all passed');
process.exit(fails ? 1 : 0);
