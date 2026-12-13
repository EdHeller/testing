// A Makefile that runs a program it just built (a code generator, then a test): works when the program is a WebAssembly (WASI) one.
const {start,check,summary}=require('./pg2_lib.js');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
const enc=s=>new TextEncoder().encode(s);
const put=files=>p.evaluate(fs=>{for(const [n,c] of Object.entries(fs)){dropModel(n);vfs.set(n,{bytes:new TextEncoder().encode(c),build:false})}renderFiles()},files);
await put({
 'Makefile':'CC ?= cc\nall: check\ngen: gen.c\n\t$(CC) -o gen gen.c\ntable.h: gen\n\t./gen > table.h\nmain: main.c table.h\n\t$(CC) -o main main.c\ncheck: main\n\t./main\n\techo main exited $$?\n',
 'gen.c':'#include <stdio.h>\nint main(void){printf("static const int table[] = {");for(int i=0;i<5;i++)printf("%d,",i*i);printf("};\\n");return 0;}\n',
 'main.c':'#include <stdio.h>\n#include "table.h"\nint main(void){int s=0;for(int i=0;i<5;i++)s+=table[i];printf("sum %d\\n",s);return s==30?0:1;}\n'});
const make=async(args,target)=>{
  if(target)await p.selectOption('#target',target);
  await p.click('#tabMake');await p.fill('#makeArgs',args);await p.click('#makeRun');
  await p.waitForFunction(()=>!document.getElementById('run').disabled&&/make finished|make failed/.test(document.getElementById('status').textContent),null,{timeout:600000});
  return {out:await p.textContent('#makeOut'),failed:await p.$eval('#makeOut',e=>e.classList.contains('failed'))};
};
let r=await make('','wasi');
check(!r.failed&&/sum 30/.test(r.out)&&/main exited 0/.test(r.out),'WASI: ./gen writes table.h, main is built with it, ./main runs and prints its sum: '+r.out.slice(-300));
r=await make('','linux-x86_64');
check(r.failed&&/cannot run a 64-bit ELF program here/.test(r.out),'Linux target: the page says it cannot run the ELF program it made: '+r.out.slice(-200));
await t.close();process.exit(summary()?1:0)})();
