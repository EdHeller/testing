// "Cosmopolitan fat + DOS": one build makes program.com (x86-64 + ARM64, with the DOS program at its end) and program.exe (32-bit DOS).
// The .com runs natively here (Linux); the .exe in DOSBox-X: alone (CWSDPMI inside) and on HX's DPMI host (HDPMI32 -r first); and APEDOS.EXE
// runs the DOS program out of the .com.   node pg_cosmo_dos_test.js [site folder]
const checkPE = require('./pecheck.js');
const {start, check, summary, path, fs} = require('./pg2_lib.js'), runDos = require('../dos/dosbox.js'), cp = require('child_process'), os = require('os');
(async () => {
  const t = await start(process.argv[2]), p = t.page, tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cdos-'));
  await p.goto(t.url + '/index.html'); await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
  await p.selectOption('#target', 'cosmo-fat-dos');
  const buildAll = async files => {
    await p.evaluate(fs0 => { for (const k of [...vfs.keys()]) { dropModel(k); vfs.delete(k); } for (const [f, c] of Object.entries(fs0)) vfs.set(f, {bytes: new TextEncoder().encode(c), build: /\.c$/.test(f)}); renderFiles(); openFile(Object.keys(fs0)[0]); }, files);
    await p.waitForFunction(() => !document.getElementById('build').disabled, null, {timeout: 60000});
    await p.evaluate(() => { document.getElementById('buildStatus').textContent = ''; document.getElementById('filesBody').textContent = ''; });
    await p.click('#build');
    await p.waitForFunction(() => /Built for|failed/i.test(document.getElementById('buildStatus').textContent), null, {timeout: 600000});
    const status = await p.textContent('#buildStatus');
    const got = await p.evaluate(async () => { const o = {}; for (const a of document.querySelectorAll('#filesBody a.download')) if (/^(program\.|APEDOS|HDPMI)/.test(a.download)) o[a.download] = Array.from(new Uint8Array(await (await fetch(a.href)).arrayBuffer())); return o; });
    return {status, got};
  };
  let r = await buildAll({'main.c': '#include <stdio.h>\nint main(int c, char **v) { (void)v; printf("one source, %d arg(s)\\n", c); return c == 3 ? 5 : 0; }\n'});
  const got = r.got;
  check(/Built for/.test(r.status), 'build: ' + r.status.replace(/\s+/g, ' ').slice(-300));
  check(got['program.com'] && got['program.exe'] && got['HDPMI32.EXE'] && got['APEDOS.EXE'], 'program.com, program.exe, APEDOS.EXE and HDPMI32.EXE are offered: ' + Object.keys(got));
  const line1 = Buffer.from(got['program.com']).subarray(0, Buffer.from(got['program.com']).indexOf(10));
  check(!line1.includes(0) && !got['program.elf'], 'by default the first line holds no NUL (the BSDs start it by name) and no program.elf is given: ' + JSON.stringify(line1.toString('latin1')));
  check(await p.evaluate(() => !document.getElementById('dosInComLabel').hidden && !document.getElementById('dosInCom').checked), 'the option "DOS starts program.com by itself" is shown, off');
  const com = path.join(tmp, 'program.com'); fs.writeFileSync(com, Buffer.from(got['program.com'])); fs.chmodSync(com, 0o755);
  const a = cp.spawnSync(com, {encoding: 'utf8'});
  check(a.status === 0 && /one source, 1 arg/.test(a.stdout), 'program.com runs natively: ' + JSON.stringify(a.stdout));
  check(checkPE(fs.readFileSync(com)).length === 0, 'the Windows PE headers of program.com are still well formed with the payload');
  for (const n of ['program.exe', 'HDPMI32.EXE']) fs.writeFileSync(path.join(tmp, n.toUpperCase()), Buffer.from(got[n]));
  let out = runDos(tmp, 'PROGRAM.EXE x', {redir: false});
  check(/one source, 2 arg/.test(out), 'program.exe runs in DOSBox-X by itself: ' + JSON.stringify(out));
  out = runDos(tmp, 'PROGRAM.EXE x y', {redir: false, extraConf: 'hdpmi32 -r\n'});
  check(/one source, 3 arg/.test(out), 'program.exe runs on HX\'s DPMI host: ' + JSON.stringify(out));
  // the DOS program is also at the end of program.com: the trailer, and APEDOS.EXE runs it from there (with the option off DOS cannot start the .com itself)
  const comBytes = fs.readFileSync(com), tr = comBytes.subarray(comBytes.length - 48);
  check(tr.toString('latin1', 0, 8) === 'CDOSNAT1' && tr.toString('latin1', 40, 48) === 'CDOSNAT1', 'program.com ends with the DOS trailer');
  const off = Number(tr.readBigUInt64LE(8)), len = Number(tr.readBigUInt64LE(16));
  check(Buffer.compare(comBytes.subarray(off, off + len), Buffer.from(got['program.exe'])) === 0 && off + len === comBytes.length - 48, 'the payload is program.exe, byte for byte');
  fs.copyFileSync(com, path.join(tmp, 'PROGRAM.COM')); fs.writeFileSync(path.join(tmp, 'APEDOS.EXE'), Buffer.from(got['APEDOS.EXE']));
  out = runDos(tmp, 'APEDOS.EXE PROGRAM.COM p q', {redir: false});
  check(/one source, 3 arg/.test(out), 'APEDOS runs the DOS program from program.com: ' + JSON.stringify(out));
  check(!fs.readdirSync(tmp).some(f => /^APE\d+\.EXE$/i.test(f)), 'APEDOS removed its temporary file');

  // a project with folders and an include directory, and the SDL3 sample: both build for all three halves
  r = await buildAll({'src/main.c': '#include <stdio.h>\n#include "util.h"\nint main(void){ printf("util %d\\n", twice(21)); return 0; }\n', 'src/util.c': '#include "util.h"\nint twice(int x){return x*2;}\n', 'include/util.h': 'int twice(int);\n'});
  check(/Built for/.test(r.status) && r.got['program.exe'], 'a project with folders builds for the DOS half too: ' + r.status.slice(0, 150));
  if (r.got['program.exe']) { fs.writeFileSync(path.join(tmp, 'PROGRAM.EXE'), Buffer.from(r.got['program.exe'])); out = runDos(tmp, 'PROGRAM.EXE', {redir: false}); check(/util 42/.test(out), 'its DOS program runs: ' + JSON.stringify(out)); }
  const sdlSample = await p.evaluate(() => SAMPLES['SDL3 graphics, DOS (C)']['main.c']);
  r = await buildAll({'main.c': sdlSample});
  check(/Built for/.test(r.status) && r.got['program.exe'] && r.got['program.com'], 'the SDL3 sample builds for all halves: ' + r.status.slice(0, 200));
  if (r.got['program.exe']) {
    fs.writeFileSync(path.join(tmp, 'PROGRAM.EXE'), Buffer.from(r.got['program.exe']));
    const shot = path.join(tmp, 'shot.png');
    await require('../dos/screenshot.js')(tmp, 'PROGRAM.EXE', shot, {after: 6});
    const colours = parseInt(cp.spawnSync('identify', ['-format', '%k', shot]).stdout.toString() || '0', 10);
    check(colours >= 6, 'the SDL3 DOS program draws (colours in the screenshot: ' + colours + ')');
  }
  check(t.errs.length === 0, 'no page errors ' + t.errs.join('|'));
  await t.close(); process.exit(summary() ? 1 : 0);
})();
