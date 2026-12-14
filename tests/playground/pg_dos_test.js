// The DOS (DJGPP) target: builds in the page (clang + DJGPP's linker as WebAssembly), then runs the programs in DOSBox-X.
//   node pg_dos_test.js [site folder]      (needs dosbox-x)
const lib = require('./pg2_lib.js'), {check, summary, fs, path} = lib, runDos = require('../dos/dosbox.js'), os = require('os');
(async () => {
  const site = process.argv[2] || path.resolve(lib.here, '../..');
  const t = await lib.start(site), p = t.page, tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'dos-'));
  await p.goto(t.url + '/index.html'); await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 120000});
  await p.selectOption('#target', 'dos-i386');
  const build = async (files) => {
    await p.evaluate(fs0 => { for (const k of [...vfs.keys()]) { dropModel(k); vfs.delete(k); } for (const [f, c] of Object.entries(fs0)) vfs.set(f, {bytes: new TextEncoder().encode(c), build: /\.c$/.test(f)}); renderFiles(); openFile(Object.keys(fs0)[0]); }, files);
    await p.waitForFunction(() => !document.getElementById('build').disabled, null, {timeout: 60000});
    await p.evaluate(() => { document.getElementById('buildStatus').textContent = ''; document.getElementById('filesBody').textContent = ''; });
    await p.click('#build');
    await p.waitForFunction(() => /Built for|failed/i.test(document.getElementById('buildStatus').textContent), null, {timeout: 600000});
    const status = await p.textContent('#buildStatus');
    const got = await p.evaluate(async () => { const out = {}; for (const a of document.querySelectorAll('#filesBody a.download')) out[a.download] = Array.from(new Uint8Array(await (await fetch(a.href)).arrayBuffer())); return out; });
    return {status, got};
  };
  const save = got => { for (const [n, b] of Object.entries(got)) fs.writeFileSync(path.join(tmp, n.toUpperCase()), Buffer.from(b)); };

  // the sample program that comes with the target: no CWSDPMI.EXE in the folder, the program brings its own DPMI host
  const sample = await p.evaluate(() => TARGETS.find(x => x.id === 'dos-i386').src);
  let r = await build({'main.c': sample});
  check(/Built for .*DOS 32-bit/.test(r.status), 'sample builds: ' + r.status.slice(0, 100));
  check(r.got['program.exe'] && !r.got['CWSDPMI.EXE'], 'program.exe is offered, with CWSDPMI inside (no CWSDPMI.EXE): ' + Object.keys(r.got));
  check(r.got['program.exe'].length > 22528 && r.got['program.exe'][0] === 0x4d, 'program.exe starts with CWSDSTUB.EXE');
  save(r.got);
  let out = runDos(tmp, 'PROGRAM.EXE one two', {redir: false});
  check(/Hello from 32-bit DOS!/.test(out) && /3 argument/.test(out) && /largest free block/.test(out), 'the sample runs in DOSBox-X: ' + out.slice(0, 160).replace(/\n/g, '|'));

  // a broader program: floating point, 64-bit integers, libc, files, several source files
  r = await build({
    'main.c': `#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <setjmp.h>
#include <time.h>
#include "util.h"
static int cmp(const void*a,const void*b){return *(const int*)a-*(const int*)b;}
struct P{char c;double d;short s;};
int main(int argc,char**argv){
  char buf[64]; double x=sqrt(2.0)*100; long long big=1LL<<40; unsigned long long u=0xFFFFFFFFFFFFFFFFULL;
  int a[6]={5,3,9,1,7,2}; qsort(a,6,sizeof a[0],cmp);
  printf("sqrt %.4f sin %.4f pow %.1f\\n",x,sin(1.0),pow(2,10));
  printf("big %lld u %llu div %lld mod %lld\\n",big,u,big/1000,big%1000);
  printf("sorted %d %d %d %d %d %d\\n",a[0],a[1],a[2],a[3],a[4],a[5]);
  snprintf(buf,sizeof buf,"%s-%05d-%x","fmt",42,255); puts(buf);
  printf("sizeof %d %d %d %d %d\\n",(int)sizeof(long),(int)sizeof(long double),(int)sizeof(struct P),(int)sizeof(void*),(int)sizeof(size_t));
  printf("util %d %s\\n",twice(21),name());
  jmp_buf jb; if(!setjmp(jb)){ puts("jumping"); longjmp(jb,1);} else puts("jumped");
  char*m=malloc(100000); memset(m,'x',99999); m[99999]=0; printf("malloc %d\\n",(int)strlen(m)); free(m);
  FILE*f=fopen("T.TMP","w"); fprintf(f,"line %d\\n",7); fclose(f); f=fopen("T.TMP","r"); fgets(buf,64,f); fclose(f); printf("file: %s",buf); remove("T.TMP");
  printf("float %f %e %g\\n",3.14159f,12345.678,0.0001);
  (void)argc; (void)argv;
  return 3;
}
`, 'util.h': 'int twice(int); const char*name(void);\n', 'util.c': '#include "util.h"\nint twice(int x){return x*2;}\nconst char*name(void){return "util";}\n'});
  check(/Built for .*DOS 32-bit/.test(r.status), 'multi-file program builds: ' + r.status.slice(0, 160));
  save(r.got);
  out = runDos(tmp, 'PROGRAM.EXE', {redir: false});
  const want = ['sqrt 141.4214 sin 0.8415 pow 1024.0', 'big 1099511627776 u 18446744073709551615 div 1099511627 mod 776', 'sorted 1 2 3 5 7 9', 'fmt-00042-ff',
    'sizeof 4 12 24 4 4', 'util 42 util', 'jumping', 'jumped', 'malloc 99999', 'file: line 7', 'float 3.141590 1.234568e+04 0.0001'];
  for (const w of want) check(out.includes(w), 'output has "' + w + '"' + (out.includes(w) ? '' : '\n   got: ' + out.slice(0, 600)));

  // SDL3: the sample builds, and draws into the VESA framebuffer (screenshot of DOSBox-X: the animation shows several colours)
  const sdlSample = await p.evaluate(() => SAMPLES['SDL3 graphics, DOS (C)']['main.c']);
  r = await build({'main.c': sdlSample});
  check(/Built for .*DOS 32-bit/.test(r.status), 'SDL3 sample builds: ' + r.status.slice(0, 160));
  save(r.got);
  const shot = path.join(tmp, 'shot.png');
  await require('../dos/screenshot.js')(tmp, 'PROGRAM.EXE', shot, {after: 6, keys: [['mousemove', '320', '240'], ['mousemove_relative', '--', '60', '40']]});
  const colours = parseInt(require('child_process').spawnSync('identify', ['-format', '%k', shot]).stdout.toString() || '0', 10);
  check(colours >= 6, 'SDL3 sample draws (colours in the screenshot: ' + colours + ')');
  // SDL3 code written for the other systems builds for DOS unchanged: the tour includes SDL.h before stdlib.h, and SDL_stdinc.h makes
  // alloca a macro for __builtin_alloca (DJGPP's stdlib.h used to declare it again with a conflicting type)
  const tour = await p.evaluate(() => SAMPLES['SDL3 tour, fat Cosmopolitan (C)']['main.c']);
  r = await build({'main.c': tour});
  check(/Built for .*DOS 32-bit/.test(r.status), 'the SDL3 tour (portable SDL3 code) builds for DOS: ' + r.status.slice(0, 160));
  save(r.got);
  const tourShot = path.join(tmp, 'tour.png');
  await require('../dos/screenshot.js')(tmp, 'PROGRAM.EXE', tourShot, {after: 8, keys: [['mousemove', '320', '240']]});
  const tourColours = parseInt(require('child_process').spawnSync('identify', ['-format', '%k', tourShot]).stdout.toString() || '0', 10);
  check(tourColours >= 100, 'the SDL3 tour draws in DOS (colours in the screenshot: ' + tourColours + ')');
  // a compile error is reported
  r = await build({'main.c': 'int main(void){ return nope; }\n'});
  check(/failed/i.test(r.status) && /nope/.test(r.status + await p.evaluate(() => document.body.innerText)), 'a compile error is shown');
  check(t.errs.length === 0, 'no page errors: ' + t.errs.join('|').slice(0, 200));
  await t.close(); process.exit(summary() ? 1 : 0);
})();
