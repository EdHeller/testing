// "Cosmopolitan fat + DOS": program.com runs on DOS by itself (no APEDOS.EXE), and is still an ordinary APE file everywhere else.
// Builds in the playground, then runs the downloaded program.com on: DOSBox-X, FreeDOS 1.3 (QEMU; exit code, temporary file removed), Linux x86-64
// (natively: sh, bash, dash, busybox, zsh), ARM64 (qemu-aarch64-static with the loader that the file carries), checks the PE headers and the macOS
// trailer (SDL3 sample), and that a build for the plain "Cosmopolitan fat" target is byte for byte what the version before the DOS header
// (git rev DOS_BASE_REV, default: the last one without apestub) makes.   node pg_cosmo_dos_self_test.js <site folder>
const checkPE = require('./pecheck.js');
const {start, check, summary, path, fs} = require('./pg2_lib.js'), runDos = require('../dos/dosbox.js'), {runFreeDos} = require('../dos/freedos.js');
const cp = require('child_process'), os = require('os'), zlib = require('zlib');
const sh = (c, a, o = {}) => cp.spawnSync(c, a, {encoding: 'latin1', ...o});
const sitePath = process.argv[2];

async function buildIn(site, target, files, extra = ['program.com']) {
  const t = await start(site), p = t.page;
  if (process.env.PG_DEBUG) p.on('framenavigated', f => console.log('nav', f.url()));
  try {
    await p.goto(t.url + '/index.html'); await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.selectOption('#target', target);
    await p.waitForTimeout(1500);   // (a sample or a target can reload the page)
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.check('#dosInCom');   // the option "DOS starts program.com by itself" (off by default)
    if (files === 'sdl') files = {'main.c': await p.evaluate(() => SAMPLES['SDL3 graphics, DOS (C)']['main.c'])};
    await p.evaluate(fs0 => { for (const k of [...vfs.keys()]) { dropModel(k); vfs.delete(k); } for (const [f, c] of Object.entries(fs0)) vfs.set(f, {bytes: new TextEncoder().encode(c), build: /\.c$/.test(f)}); renderFiles(); openFile(Object.keys(fs0)[0]); }, files);
    await p.waitForFunction(() => !document.getElementById('build').disabled, null, {timeout: 60000});
    await p.evaluate(() => { document.getElementById('buildStatus').textContent = ''; document.getElementById('filesBody').textContent = ''; });
    await p.click('#build');
    await p.waitForFunction(() => /Built for|failed/i.test(document.getElementById('buildStatus').textContent), null, {timeout: 600000});
    const status = await p.textContent('#buildStatus');
    const got = await p.evaluate(async () => { const o = {}; for (const a of document.querySelectorAll('#filesBody a.download')) if (/^(program\.|APEDOS|HDPMI)/.test(a.download)) o[a.download] = Array.from(new Uint8Array(await (await fetch(a.href)).arrayBuffer())); return o; });
    return {status, got, errs: t.errs};
  } finally { await t.close(); }
}

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cdos-self-')), home = path.join(tmp, 'home'); fs.mkdirSync(home);
  const env = {...process.env, HOME: home, TMPDIR: home};   // the loader that the file unpacks goes here, not into a shared place
  const src = {'main.c': '#include <stdio.h>\nint main(int c, char **v) { for (int i = 1; i < c; i++) printf("[%s]", v[i]); printf(" one source, %d arg(s)\\n", c); return c == 3 ? 5 : 0; }\n'};
  const r = await buildIn(sitePath, 'cosmo-fat-dos', src);
  check(/Built for/.test(r.status), 'build: ' + r.status.replace(/\s+/g, ' ').slice(-200));
  const comBytes = Buffer.from(r.got['program.com']);
  const com = path.join(tmp, 'program.com'); fs.writeFileSync(com, comBytes); fs.chmodSync(com, 0o755);
  check(!!r.got['APEDOS.EXE'], 'APEDOS.EXE is still offered (fallback)');
  check(!!r.got['program.elf'], 'program.elf is offered (NetBSD\'s shell refuses this .com: its first line holds the DOS fields)');

  // 1. the header: the ORIGINAL APE magic MZqFpD=' + newline (byte 9, the second newline, is 0x0f: e_cparhdr = 0x0f0a); the PE header offset stays
  check(comBytes.toString('latin1', 0, 9) === "MZqFpD='\n" && comBytes[9] === 0x0f, 'header starts with the original magic MZqFpD=\' + newline');
  check(comBytes.readUInt32LE(0x3c) !== 0 && comBytes[0x28] === 0x27 && comBytes.readUInt16LE(0x18) === 0x1000, 'e_lfanew is where it was, the first string still ends at 0x28');
  check(checkPE(comBytes).length === 0, 'Windows PE headers of program.com are well formed: ' + checkPE(comBytes).join('; '));
  const tr = comBytes.subarray(comBytes.length - 48);
  check(tr.toString('latin1', 0, 8) === 'CDOSNAT1' && tr.toString('latin1', 40, 48) === 'CDOSNAT1', 'trailer CDOSNAT1');
  const off = Number(tr.readBigUInt64LE(8)), len = Number(tr.readBigUInt64LE(16));
  check(Buffer.compare(comBytes.subarray(off, off + len), Buffer.from(r.got['program.exe'])) === 0 && off + len === comBytes.length - 48, 'the trailer points at program.exe');

  // 2. Linux x86-64: directly, and by every shell
  let a = sh(com, ['x', 'y'], {env});
  check(a.status === 5 && a.stdout === '[x][y] one source, 3 arg(s)\n', 'runs natively (exec) with arguments and exit code: ' + JSON.stringify(a.stdout) + ' ' + a.status);
  for (const s of [['sh'], ['bash'], ['dash'], ['busybox', 'sh'], ['zsh']]) {
    a = sh(s[0], [...s.slice(1), com, 'p', 'q'], {env});
    check(a.status === 5 && a.stdout === '[p][q] one source, 3 arg(s)\n', `${s.join(' ')} file: ${JSON.stringify(a.stdout)} ${a.status} ${a.stderr.slice(0, 80)}`);
  }
  for (const s of ['bash', 'zsh', 'dash', 'sh']) {   // dash -c is what system() and make run: it refuses a file with a control character in its first line
    a = sh(s, ['-c', `${com} u v`], {env});
    check(a.status === 5 && a.stdout === '[u][v] one source, 3 arg(s)\n', `${s} -c ./program.com (exec by the shell): ${JSON.stringify(a.stdout)} ${a.status}`);
  }
  // the original magic: the stock loader name (.ape-1.10) is used, it is shared with all other APE files
  check(fs.readdirSync(home).includes('.ape-1.10') && !fs.readdirSync(home).includes('.ape-d.10'), 'the stock loader name is used: ' + fs.readdirSync(home));

  // 3. ARM64: the loader that is in the file (gzip, found through the script's dd lines), under qemu-aarch64-static
  const script = comBytes.toString('latin1', 0, 4096);
  let arm = null;
  for (const m of script.matchAll(/skip=(\d+)\s+count=(\d+)/g)) {
    try { const e = zlib.gunzipSync(comBytes.subarray(+m[1], +m[1] + +m[2])); if (e.readUInt16LE(18) === 0xb7 && e[0] === 0x7f) arm = e; } catch (e) { /* not gzip */ }
  }
  if (sh('which', ['qemu-aarch64-static']).status !== 0) console.log('skip ARM64: qemu-aarch64-static is not installed');
  else {
    check(!!arm, 'the ARM64 loader is in the file');
    if (arm) {
      fs.writeFileSync(path.join(tmp, 'ape-arm64'), arm, {mode: 0o755});
      a = sh('qemu-aarch64-static', [path.join(tmp, 'ape-arm64'), com, 'k', 'l'], {env});
      check(a.status === 5 && a.stdout === '[k][l] one source, 3 arg(s)\n', 'ARM64 half runs under qemu-aarch64-static: ' + JSON.stringify(a.stdout) + ' ' + a.status + a.stderr.slice(0, 100));
    }
  }

  // 4. DOS by itself: DOSBox-X (arguments, same file as .COM and .EXE, in a directory), FreeDOS (exit code, temporary file gone, TMP)
  const d1 = path.join(tmp, 'd1'); fs.mkdirSync(d1);
  fs.copyFileSync(com, path.join(d1, 'PROGRAM.COM')); fs.copyFileSync(com, path.join(d1, 'PROG.EXE'));
  let out = runDos(d1, 'PROGRAM.COM x y', {redir: false});
  check(out === '[x][y] one source, 3 arg(s)\n', 'DOSBox-X runs PROGRAM.COM by itself: ' + JSON.stringify(out));
  out = runDos(d1, 'PROG.EXE z', {redir: false});
  check(out === '[z] one source, 2 arg(s)\n', 'DOSBox-X runs the same file as PROG.EXE: ' + JSON.stringify(out));
  check(!fs.readdirSync(d1).some(f => /^AP[A-P]{4}\.EXE$/i.test(f)), 'DOSBox-X: no temporary file left');
  const d2 = path.join(tmp, 'd2'); fs.mkdirSync(d2); fs.copyFileSync(com, path.join(d2, 'PROGRAM.COM'));
  runFreeDos(d2, ['ver /r > VER.TXT', 'mkdir T', 'PROGRAM.COM x y > R1.TXT', 'echo e=%ERRORLEVEL% >> R1.TXT', 'set TMP=C:\\T', 'PROGRAM.COM 1 >> R1.TXT', 'echo e=%ERRORLEVEL% >> R1.TXT',
    'dir /b > L1.TXT', 'dir /b T > L2.TXT']);
  check(/DOS version 7\.10/.test(fs.readFileSync(path.join(d2, 'VER.TXT'), 'latin1')), 'the DOS under test reports itself as DOS 7.10 (FreeDOS 1.3, kernel 2043)');
  const t1 = fs.readFileSync(path.join(d2, 'R1.TXT'), 'latin1').replace(/\r/g, '');
  check(t1 === '[x][y] one source, 3 arg(s)\ne=5 \n[1] one source, 2 arg(s)\ne=0 \n', 'FreeDOS: arguments and exit codes: ' + JSON.stringify(t1));
  check(!/AP[A-P]{4}/i.test(fs.readFileSync(path.join(d2, 'L1.TXT'), 'latin1') + fs.readFileSync(path.join(d2, 'L2.TXT'), 'latin1')), 'FreeDOS: temporary files removed');
  // APEDOS.EXE still works with the new header (the trailer is what it reads)
  fs.writeFileSync(path.join(d1, 'APEDOS.EXE'), Buffer.from(r.got['APEDOS.EXE']));
  out = runDos(d1, 'APEDOS.EXE PROGRAM.COM p q', {redir: false});
  check(/one source, 3 arg/.test(out), 'APEDOS.EXE still runs it: ' + JSON.stringify(out));

  // 5. the SDL3 sample: the macOS trailer (CSDLNAT1) comes last; DOS finds the DOS trailer in front of it and the program draws
  const s = await buildIn(sitePath, 'cosmo-fat-dos', 'sdl');
  check(/Built for/.test(s.status) && s.got['program.com'], 'SDL3 sample builds: ' + s.status.replace(/\s+/g, ' ').slice(0, 100));
  if (s.got['program.com']) {
    const sb = Buffer.from(s.got['program.com']), st = sb.subarray(sb.length - 48);
    check(sb.toString('latin1', 0, 9) === "MZqFpD='\n" && st.toString('latin1', 0, 8) === 'CSDLNAT1', 'SDL3 program.com: DOS header and the macOS trailer is still last');
    const mac = Number(st.readBigUInt64LE(8));
    check(sb.toString('latin1', mac - 48, mac - 40) === 'CDOSNAT1', 'the DOS trailer is in front of the macOS copy');
    check(checkPE(sb).length === 0, 'SDL3 program.com: PE headers well formed');
    const d3 = path.join(tmp, 'd3'); fs.mkdirSync(d3); fs.writeFileSync(path.join(d3, 'PROGRAM.COM'), sb);
    const shot = path.join(d3, '..', 'shot.png');
    await require('../dos/screenshot.js')(d3, 'PROGRAM.COM', shot, {after: 6});
    const colours = parseInt(sh('identify', ['-format', '%k', shot]).stdout || '0', 10);
    check(colours >= 6, 'the SDL3 DOS program starts from program.com by itself and draws (colours: ' + colours + ')');
  }

  // 6. the plain fat target is unchanged: same bytes as the version before (a copy of the site with the old targets_worker.js, no apestub.js)
  const gitTop = sh('git', ['-C', sitePath, 'rev-parse', '--show-prefix']).stdout.trim();
  const workerAt = r => sh('git', ['-C', sitePath, 'show', `${r}:${gitTop}targets_worker.js`], {maxBuffer: 1 << 28}).stdout;
  const rev = process.env.DOS_BASE_REV || sh('git', ['-C', sitePath, 'log', '--format=%H', '--', 'targets_worker.js']).stdout.split('\n').filter(Boolean).find(h => !/apestub/.test(workerAt(h)));
  if (!rev) {   // (a repository whose history starts after apestub.js was added has no such version)
    console.log('SKIP plain fat byte comparison: no version of targets_worker.js without apestub in the git history (set DOS_BASE_REV)');
    fs.rmSync(tmp, {recursive: true, force: true});
    process.exit(summary() ? 1 : 0);
  }
  const old = path.join(tmp, 'oldsite'); fs.mkdirSync(old);
  for (const n of fs.readdirSync(sitePath)) if (n !== 'targets_worker.js' && n !== 'apestub.js' && n !== 'tests' && n !== '.git') fs.symlinkSync(path.join(sitePath, n), path.join(old, n));
  fs.writeFileSync(path.join(old, 'targets_worker.js'), workerAt(rev), 'latin1');
  {
    const n1 = await buildIn(sitePath, 'cosmo-fat', src), n0 = await buildIn(old, 'cosmo-fat', src);
    check(/Built for/.test(n1.status) && /Built for/.test(n0.status), 'plain fat builds (new and old)');
    const b1 = Buffer.from(n1.got['program.com'] || []), b0 = Buffer.from(n0.got['program.com'] || []);
    check(b1.length > 0 && Buffer.compare(b1, b0) === 0 && b1.toString('latin1', 0, 8) === "MZqFpD='", 'cosmo-fat program.com is byte for byte the same as before (' + b1.length + ' bytes)');
  }
  fs.rmSync(tmp, {recursive: true, force: true});
  process.exit(summary() ? 1 : 0);
})();
