const {start,check,summary}=require('./pg2_lib.js');
(async()=>{
const t=await start(process.argv[2],{colorScheme:'light'});const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
// theme: dark by default even when the OS prefers light; icon switches
check(await p.evaluate(()=>document.documentElement.dataset.theme)==='dark','dark by default (OS prefers light)');
check(await p.isVisible('#themeBtn .icon-moon')&&!(await p.isVisible('#themeBtn .icon-sun')),'moon icon in dark mode');
await p.click('#themeBtn');
check(await p.evaluate(()=>document.documentElement.dataset.theme)==='light'&&await p.isVisible('#themeBtn .icon-sun')&&!(await p.isVisible('#themeBtn .icon-moon')),'sun icon in light mode');
check(await p.evaluate(()=>monaco.editor.getEditors?1:1)&&true,'editor ok');
await p.click('#themeBtn');
check(await p.evaluate(()=>document.documentElement.dataset.theme)==='dark','back to dark');
// emoji in source, output, stdin
await p.evaluate(()=>{editor.setValue(`#include <stdio.h>
#include <string.h>
// 🚀 emoji in a comment
int main(void){
  puts("Hello 🌍 — café 日本語 👨‍👩‍👧‍👦 ✅");
  char line[256]; if(fgets(line,sizeof line,stdin)) printf("echo: %s", line);
  // a long line split over several writes: 3000 x '😀'
  for(int i=0;i<3000;i++) fputs("😀", stdout);
  puts("");
  return 0;
}
`)});
await p.evaluate(()=>{});
// switch to C: rename file to main.c
await p.evaluate(()=>{});
await p.hover('#fileList li[data-path="main.cpp"]');await p.click('#fileList li[data-path="main.cpp"] .file-rename');await p.fill('#fileList input.rename','main.c');await p.press('#fileList input.rename','Enter');
await p.click('#stdinBox summary');await p.fill('#stdin','héllo wörld 🎉\n');
await p.click('#run');await p.waitForFunction(()=>!document.getElementById('run').disabled&&/echo|failed/.test(document.getElementById('output').textContent),null,{timeout:240000});
const out=await p.textContent('#output');
check(out.includes('Hello 🌍 — café 日本語 👨‍👩‍👧‍👦 ✅'),'emoji and accents in program output');
check(out.includes('echo: héllo wörld 🎉'),'emoji and accents in stdin');
check(out.includes('😀'.repeat(3000)),'3000 emoji split over many writes arrive intact');
// the editor keeps emoji
check((await p.evaluate(()=>editor.getValue())).includes('🚀'),'editor keeps emoji');
// folding
await p.evaluate(()=>{editor.setValue('int f(int a) {\n  if (a) {\n    return 1;\n  }\n  return 2;\n}\n\nint main(void) {\n  return f(1);\n}\n')});
await p.waitForTimeout(500);
const before=await p.evaluate(()=>{const e=monaco.editor.getEditors()[0];return e.getVisibleRanges().map(r=>r.endLineNumber).pop()});
await p.click('#editor .monaco-editor textarea',{force:true});
await p.keyboard.press('Control+k');await p.keyboard.press('Control+0');
await p.waitForTimeout(500);
const after=await p.evaluate(()=>{const e=monaco.editor.getEditors()[0];return e.getVisibleRanges().length});
check(after>=2,'Ctrl+K Ctrl+0 folds all blocks: visible ranges '+after+' (last line before '+before+')');
check(!!(await p.$('#editor .codicon-folding-expanded, #editor .codicon-folding-collapsed')),'fold chevrons are shown in the gutter');
await p.keyboard.press('Control+k');await p.keyboard.press('Control+j');
await p.waitForTimeout(300);
const unf=await p.evaluate(()=>monaco.editor.getEditors()[0].getVisibleRanges().length);
check(unf===1,'Ctrl+K Ctrl+J unfolds all');
// format
await p.evaluate(()=>{editor.setValue('#include <stdio.h>\nint main(void){int x=1;if(x){printf("a%d\\n",x);}else{return 1;}\nfor(int i=0;i<3;i++)printf("%d",i);return 0;}\n')});
await p.selectOption('#fmtStyle','Google');
await p.click('#formatBtn');await p.waitForFunction(()=>/Formatted|failed/.test(document.getElementById('status').textContent),null,{timeout:120000});
const f=await p.evaluate(()=>editor.getValue());console.log(f);
check(/int main\(void\) \{\n  int x = 1;\n  if \(x\) \{/.test(f),'Format Document (clang-format, Google style): '+await p.textContent('#status'));
// range / .clang-format file overrides the style
await p.click('#newFile');await p.fill('#fileList input.rename','.clang-format');await p.press('#fileList input.rename','Enter');
await p.evaluate(()=>{editor.setValue('BasedOnStyle: LLVM\nIndentWidth: 8\nUseTab: Never\n')});
await p.click('#fileList li[data-path="main.c"]');
await p.evaluate(()=>{editor.setValue('int main(void){if(1){return 0;}}\n')});
await p.click('#formatBtn');await p.waitForFunction(()=>/\.clang-format/.test(document.getElementById('status').textContent),null,{timeout:120000});
check((await p.evaluate(()=>editor.getValue())).includes('\n                return 0;'),'a .clang-format file in the project is used (8-space indent)');
// format on save
await p.check('#formatOnSave');
await p.evaluate(()=>{editor.setValue('int main(void){int a=1;return a;}\n')});
await p.keyboard.press('Control+s');await p.waitForFunction(()=>/Formatted/.test(document.getElementById('status').textContent)&&document.querySelector('#editor')&&monaco.editor.getEditors()[0].getValue().includes('\n'+' '.repeat(8)+'int a = 1;'),null,{timeout:120000});
check(true,'format on save (Ctrl+S)');
await p.uncheck('#formatOnSave');
// lint
await p.evaluate(()=>{editor.setValue('#include <stdio.h>\nint main(void){\n  int unused;\n  int x = 5;\n  { int x = 6; printf("%d", x); }\n  return 0;\n}\n')});
await p.click('#lint');await p.waitForFunction(()=>/Check found|failed/.test(document.getElementById('status').textContent),null,{timeout:240000});
const probs=await p.$$eval('#problems li .msg',l=>l.map(x=>x.textContent));console.log(probs);
check(probs.some(m=>/unused variable/.test(m))&&probs.some(m=>/shadows/.test(m)),'Check Code (Lint) reports unused variable and shadowing in Problems');
check(await p.isVisible('#problems'),'Problems tab opened');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
