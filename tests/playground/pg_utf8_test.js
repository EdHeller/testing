// UTF-8 in the page: files and folders with accents, CJK and emoji in their names, in the sources, in what the program prints and reads, in the
// compiler's messages, in the .tar that is downloaded, and in the files the running program opens.
const {start,check,summary}=require('./pg2_lib.js');const cp=require('child_process'),fs=require('fs'),os=require('os'),path=require('path');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
const src=`#include <stdio.h>
#include <string.h>
#include "ヘッダー.h"
int main(void) {
  printf("héllo wörld 日本語 😀 %s\\n", GREETING);
  FILE* f = fopen("データ/入力 ✓.txt", "r");
  char buf[100] = {0};
  if (!f) { puts("input file missing"); return 1; }
  fgets(buf, sizeof buf, f); fclose(f);
  printf("read: %s", buf);
  printf("names ok: %d\\n", strlen("日本語") == 9);
  return 0;
}
`;
await p.evaluate(async s=>{
  const enc=new TextEncoder();
  for(const k of [...vfs.keys()])vfs.delete(k);
  vfs.set('日本語/メイン.c',{bytes:enc.encode(s),build:true});
  vfs.set('ヘッダー.h',{bytes:enc.encode('#define GREETING "grüße ✓"\n'),build:false});
  vfs.set('データ/入力 ✓.txt',{bytes:enc.encode('ファイルの中身 é😀\\n'),build:false});
  vfs.set('é.c',{bytes:enc.encode('int e1(void){return 1;}\n'),build:true});
  vfs.set('è.c',{bytes:enc.encode('int e2(void){return 2;}\nint main2(void){return e2();}\n'),build:true});
  renderFiles();openFile('日本語/メイン.c');
},src);
const rows=()=>p.$$eval('#fileList li',l=>l.map(x=>x.dataset.path));
const names=await rows();
check(names.includes('日本語/メイン.c')&&names.includes('データ/入力 ✓.txt')&&names.includes('é.c'),'the explorer lists UTF-8 names: '+names.join(','));
await p.click('#run');
await p.waitForFunction(()=>!document.getElementById('run').disabled&&/names ok|input file missing|error/.test(document.getElementById('output').textContent+document.getElementById('diagnostics').textContent),null,{timeout:240000});
const out=await p.textContent('#output');
check(/héllo wörld 日本語 😀 grüße ✓/.test(out),'a program prints UTF-8: '+out.trim().split('\n').slice(-3).join(' | '));
check(/read: ファイルの中身 é😀/.test(out),'it reads a project file with a UTF-8 name from its working directory (fopen with a relative name)');
check(/names ok: 1/.test(out),'and the compiler took the UTF-8 literal as bytes');
// two files whose names only differ by an accent must both be built (one used to overwrite the other's object file)
const diag=await p.textContent('#diagnostics');
check(!/duplicate symbol|error/.test(diag+out.replace(/error: /,'')),'é.c and è.c both build and link: '+diag.trim().slice(0,200));
// the .tar that is downloaded
const [dl]=await Promise.all([p.waitForEvent('download'),p.evaluate(()=>{const f=[...document.querySelectorAll('#downloadAll')][0];f&&f.click();})]);
const f=path.join(os.tmpdir(),'pg_utf8.tar');await dl.saveAs(f);
const names2=cp.execFileSync('python3',['-I','-c','import tarfile,sys;print("\\n".join(m.name for m in tarfile.open(sys.argv[1])))',f],{encoding:'utf8'}).split('\n').filter(Boolean);
check(names2.includes('日本語/メイン.c')&&names2.includes('データ/入力 ✓.txt')&&names2.includes('ヘッダー.h'),'the downloaded .tar has the UTF-8 names: '+names2.join(','));
// a compiler error mentions the UTF-8 name
await p.evaluate(()=>{const enc=new TextEncoder();for(const [k,f] of vfs)f.build=false;vfs.set('エラー.c',{bytes:enc.encode('int main(void){return ünbekannt;}\n'),build:true});renderFiles();openFile('エラー.c');});
await p.click('#run');
await p.waitForFunction(()=>!document.getElementById('run').disabled&&/ünbekannt/.test(document.getElementById('output').textContent+document.getElementById('diagnostics').textContent),null,{timeout:240000});
const msg=(await p.textContent('#diagnostics'))+(await p.textContent('#output'));
check(/エラー\.c:1:/.test(msg)&&/ünbekannt/.test(msg),'the compiler message shows the UTF-8 path and identifier: '+msg.trim().slice(0,160).replace(/\n/g,' | '));
check(t.errs.length===0,'no page errors '+t.errs.join(' | '));
const code=summary();await t.close();process.exit(code?1:0);
})();
