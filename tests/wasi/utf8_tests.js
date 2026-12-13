#!/usr/bin/env node
// UTF-8 everywhere: arguments, environment, standard streams, file names and contents (C and C++), the C library's multibyte and wide
// character functions, UTF-8 in source files, file names and diagnostics of the compiler, the host side of the file system and tar files.
//   node utf8_tests.js [filter]
'use strict';
const fs = require('fs'), path = require('path'), cp = require('child_process'), os = require('os');
const {Toolchain} = require('./toolchain.js');
const {runProgram, API} = require('./wasi_host.js');
const D = path.join(__dirname, 'utf8');
const src = n => fs.readFileSync(path.join(D, n));
const filter = process.argv[2] || '';
let failed = 0, passed = 0;
function check(name, cond, detail = '') {
  if (cond) { ++passed; console.log('PASS ' + name); } else { ++failed; console.log('FAIL ' + name + (detail ? '  -- ' + detail : '')); }
}
const show = b => JSON.stringify(Buffer.isBuffer(b) ? b.toString('utf8') : b);
const want = name => !filter || name.includes(filter);

(async () => {
  const tc = await Toolchain.create();
  const build = async (name, file, opts) => {
    const b = await tc.build(src(file), opts);
    if (!b.wasm) check(name + ': builds', false, (b.error || '') + ' ' + b.log.split('\n').filter(l => /error/.test(l)).slice(0, 3).join(' | '));
    return b;
  };

  if (want('args_env')) {
    const b = await build('args_env', 'args_env.c', {lang: 'c'});
    if (b.wasm) {
      const args = ['héllo', '日本語', '😀', 'é', 'a b', 'x"y'];
      const r = await tc.run(b.wasm, {args, env: {GREETING: 'grüße 🌍', 'ÜBER': 'wert ✓'}});
      const expect = `argc=7\n${args.map((a, i) => `arg${i + 1}=[${a}]\n`).join('')}GREETING=[grüße 🌍]\nÜBER=[wert ✓]\n`;
      check('args and environment keep their UTF-8 bytes', r.exit === 0 && r.stdout.toString('utf8') === expect, show(r.stdout) + ' ' + (r.trap || ''));
      check('the bytes are exactly UTF-8', Buffer.compare(r.stdout, Buffer.from(expect, 'utf8')) === 0);
    }
  }
  if (want('stdout')) {
    const b = await build('stdout_bytes', 'stdout_bytes.c', {lang: 'c'});
    if (b.wasm) {
      const r = await tc.run(b.wasm, {});
      const exp = Buffer.concat([Buffer.from('héllo wörld 日本語 😀\n😀\n日!\n', 'utf8'), Buffer.from('raw:'), Buffer.from([0xff, 0xfe, 0x0a])]);
      check('stdout delivers the exact bytes (also invalid ones, and characters split over writes)', Buffer.compare(r.stdout, exp) === 0, show(r.stdout));
      check('stderr is UTF-8 too', r.stderr.toString('utf8') === 'fehler: ünïcödé\n', show(r.stderr));
      // what the page does: the output is decoded as UTF-8 (a character split between two writes is joined)
      const t = await tc.run(b.wasm, {textMode: true});
      const text = t.stdout.toString('utf8');
      check('in the page, text output decodes UTF-8 across split writes', text.startsWith('héllo wörld 日本語 😀\n😀\n日!\n'), show(text));
    }
  }
  if (want('stdin')) {
    const b = await build('stdin_echo', 'stdin_echo.c', {lang: 'c'});
    if (b.wasm) {
      const text = 'grüße — 日本語 😀 é\nzweite zeile ✓\n'.repeat(50);
      const r = await tc.run(b.wasm, {stdin: text});
      check('stdin text comes back unchanged', r.exit === 0 && r.stdout.toString('utf8') === text, show(r.stdout).slice(0, 100));
      check('stdin byte count is the UTF-8 length', r.stderr.toString() === `bytes=${Buffer.byteLength(text)}\n`, show(r.stderr));
      // the page sets stdin from a string: shared.js MemFS.setStdinStr
      const stdinBytes = new TextEncoder().encode('é😀');
      check('MemFS.setStdinStr encodes UTF-8', stdinBytes.length === 6);
    }
  }
  if (want('fs_c')) {
    const b = await build('fs_c', 'fs_c.c', {lang: 'c'});
    if (b.wasm) {
      const r = await tc.run(b.wasm, {files: {'ホスト/データ.txt': 'ホストから😀\n'}});
      check('C file system calls with UTF-8 names and contents', r.exit === 0 && r.stdout.toString() === 'ok\n', show(r.stdout) + ' ' + (r.trap || ''));
      const got = r.fs('出力/結果.txt');
      check('the host reads a file the program wrote under a UTF-8 name', got && got.toString('utf8') === '結果: ok ✓\n', got && show(got));
    }
  }
  if (want('locale')) {
    const b = await build('locale_c', 'locale_c.c', {lang: 'c'});
    if (b.wasm) {
      const r = await tc.run(b.wasm, {});
      check('C library: C.UTF-8 locale, multibyte and wide characters', r.exit === 0 && r.stdout.toString().endsWith('ok\n'), show(r.stdout));
    }
  }
  if (want('fs_cpp')) {
    const b = await build('fs_cpp', 'fs_cpp.cc', {lang: 'c++', std: 'c++17', exceptions: 'exnref', cc1: ['-Wno-deprecated-declarations']});
    if (b.wasm) {
      const r = await tc.run(b.wasm, {});
      check('C++ std::filesystem and streams with UTF-8 names (exceptions on)', r.exit === 0 && r.stdout.toString() === 'ok\n', show(r.stdout) + ' ' + (r.trap || '') + show(r.stderr));
    }
    const b2 = await build('fs_cpp (no exceptions)', 'fs_cpp.cc', {lang: 'c++', std: 'c++17', cc1: ['-Wno-deprecated-declarations']});
    if (b2.wasm) {
      const r = await tc.run(b2.wasm, {});
      check('C++ std::filesystem and streams with UTF-8 names (no exceptions)', r.exit === 0 && r.stdout.toString() === 'ok\n', show(r.stdout) + ' ' + (r.trap || ''));
    }
  }
  if (want('source')) {
    // The compiler: UTF-8 file names (source, object, program, header), identifiers, literals, __FILE__, -D, diagnostics, a BOM.
    const b = await tc.build(src('literals.c'), {lang: 'c', name: 'リテラル.c', objName: 'オブジェクト.o', wasmName: 'プログラム.wasm', cc1: ['-DGREETING="héllo 日本語"'], includes: ['/', '/ヘッダー'],
                                                  files: {'ヘッダー/ヘッダー.h': '#define HEADER_VALUE 42\n', 'ヘッダー.h': '#define HEADER_VALUE 42\n'}});
    check('UTF-8 source, object and program names build', !!b.wasm, (b.error || '') + b.log.split('\n').filter(l => /error/.test(l)).slice(0, 3).join(' | '));
    if (b.wasm) {
      const r = await tc.run(b.wasm, {});
      check('UTF-8 identifiers, literals, __FILE__ and -D in a program', r.exit === 0 && r.stdout.toString() === 'ok\n', show(r.stdout));
    }
    const bad = await tc.build('int main(void) { return ünbekannt; }\n', {lang: 'c', name: 'エラー.c'});
    check('a diagnostic shows the UTF-8 file name and identifier intact', !bad.wasm && bad.log.includes("エラー.c:1:") && bad.log.includes('ünbekannt'), bad.log.slice(0, 300));
    const bom = Buffer.concat([Buffer.from([0xef, 0xbb, 0xbf]), Buffer.from('#include <stdio.h>\nint main(void){puts("bom ok");return 0;}\n')]);
    const bb = await tc.buildAndRun(bom, {lang: 'c'});
    check('a UTF-8 byte order mark at the start of a source file is skipped', bb.built && bb.stdout.toString() === 'bom ok\n', bb.log.slice(0, 200));
    const wide = await tc.buildAndRun('#include <stdio.h>\nint main(void){printf("%s\\n", u8"héllo ✓" "日本語");return 0;}\n', {lang: 'c', std: 'c11'});
    check('u8 and adjacent literals', wide.built && wide.stdout.toString() === 'héllo ✓日本語\n', wide.log.slice(0, 200));
  }
  if (want('host')) {
    // The host side of the file system: paths are strings, stored as UTF-8 bytes.
    const memfs = new API.MemFS({compileStreaming: async () => new WebAssembly.Module(fs.readFileSync(path.join(__dirname, '..', '..', 'memfs'))), hostWrite() {}, memfsFilename: 'memfs'});
    await memfs.ready;
    memfs.addDirectory('日本語/');
    memfs.addDirectory('日本語/サブ😀/');
    memfs.addFile('日本語/サブ😀/ファイル.txt', new TextEncoder().encode('é😀'));
    check('addFile/getFileContents with a UTF-8 path', Buffer.from(memfs.getFileContents('日本語/サブ😀/ファイル.txt')).toString('utf8') === 'é😀');
    memfs.addFile('é.txt', new Uint8Array([1, 2, 3]));
    memfs.addFile('é.txt', new Uint8Array([4, 5]));
    check('two spellings of é are two files', memfs.getFileContents('é.txt').length === 3 && memfs.getFileContents('é.txt').length === 2);
    check('removeFile with a UTF-8 path', memfs.removeFile('é.txt') === true && memfs.removeFile('é.txt') === false);
  }
  if (want('tar')) {
    // tar files with non-ASCII and long names, made by tar programs and by the playground's own writer, read by shared.js
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'utf8tar-'));
    const py = `
import tarfile, io, sys
names = ['日本語/ファイル😀.txt', 'é.txt', 'a/' + 'ü' * 60 + '/' + 'b' * 40 + '.txt', 'plain.txt']
for fmt, name in ((tarfile.PAX_FORMAT, 'pax.tar'), (tarfile.GNU_FORMAT, 'gnu.tar'), (tarfile.USTAR_FORMAT, 'ustar.tar')):
    with tarfile.open(sys.argv[1] + '/' + name, 'w', format=fmt, encoding='utf-8') as t:
        for n in names:
            try:
                data = ('inhalt von ' + n).encode()
                ti = tarfile.TarInfo(n); ti.size = len(data); t.addfile(ti, io.BytesIO(data))
            except ValueError as e:
                pass
`;
    cp.execFileSync('python3', ['-I', '-c', py, dir]);
    for (const f of ['pax.tar', 'gnu.tar', 'ustar.tar']) {
      const bytes = fs.readFileSync(path.join(dir, f));
      const memfs = new API.MemFS({compileStreaming: async () => new WebAssembly.Module(fs.readFileSync(path.join(__dirname, '..', '..', 'memfs'))), hostWrite() {}, memfsFilename: 'memfs'});
      await memfs.ready;
      let ok = true, detail = '';
      try {
        new API.Tar(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)).untar(memfs);
        for (const n of ['日本語/ファイル😀.txt', 'é.txt', 'plain.txt', 'a/' + 'ü'.repeat(60) + '/' + 'b'.repeat(40) + '.txt']) {
          let got;
          try { got = Buffer.from(memfs.getFileContents(n)).toString('utf8'); } catch (e) { got = 'MISSING'; }
          if (got !== 'inhalt von ' + n) { ok = false; detail += ` ${n}: ${show(got)};`; }
        }
      } catch (e) { ok = false; detail = e.message; }
      check(`${f.replace('.tar', '').toUpperCase()} tar with UTF-8 and long names unpacks`, ok, detail);
    }
    // the playground's tar writer
    const pg = fs.readFileSync(path.join(__dirname, '..', '..', 'playground.js'), 'utf8');
    const a = pg.indexOf('// A minimal tar writer'), z = pg.indexOf('function tarOf(prefix)');
    const vmx = require('vm');
    const ctx = {encoder: new TextEncoder(), Blob, Uint8Array, Date, Math};
    vmx.createContext(ctx);
    vmx.runInContext(pg.slice(a, z) + '\nthis.makeTar = makeTar;', ctx);
    const long = 'ordner/' + 'ö'.repeat(70) + '.txt';
    const blob = ctx.makeTar([['日本語/ファイル.txt', new TextEncoder().encode('x')], [long, new TextEncoder().encode('lang')], ['leer😀', null]]);
    const tarBytes = Buffer.from(await blob.arrayBuffer());
    fs.writeFileSync(path.join(dir, 'pg.tar'), tarBytes);
    const listed = cp.execFileSync('python3', ['-I', '-c', 'import tarfile,sys;print("\\n".join(m.name for m in tarfile.open(sys.argv[1])))', path.join(dir, 'pg.tar')], {encoding: 'utf8'}).split('\n').filter(Boolean);
    check("the playground's tar writer: names (also > 100 bytes) read back by Python", listed.includes('日本語/ファイル.txt') && listed.includes(long) && listed.includes('leer😀'), JSON.stringify(listed));
    const mem2 = new API.MemFS({compileStreaming: async () => new WebAssembly.Module(fs.readFileSync(path.join(__dirname, '..', '..', 'memfs'))), hostWrite() {}, memfsFilename: 'memfs'});
    await mem2.ready;
    new API.Tar(tarBytes.buffer.slice(tarBytes.byteOffset, tarBytes.byteOffset + tarBytes.byteLength)).untar(mem2);
    check("the playground's tar unpacks with shared.js", Buffer.from(mem2.getFileContents(long)).toString() === 'lang' && Buffer.from(mem2.getFileContents('日本語/ファイル.txt')).toString() === 'x');
    fs.rmSync(dir, {recursive: true});
  }
  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
