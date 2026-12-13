// Core playground flows on the project-based UI. Usage: node pg_main_test.js <siteDir>
const {start,check,summary,here,fs,path}=require('./pg2_lib.js');const cp=require('child_process');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady);await p.waitForFunction(()=>window.monacoReady,null,{timeout:60000});
fs.mkdirSync(path.join(here,'dl'),{recursive:true});
const out=()=>p.textContent('#output');
const load=async n=>{p.once('dialog',d=>d.accept());await p.selectOption('#sample',n)};
const setCode=c=>p.evaluate(c=>editor.setValue(c,-1),c);
const runDone=async(re)=>{await p.click('#run');await p.waitForFunction(m=>!document.getElementById('run').disabled&&new RegExp(m).test(document.getElementById('output').textContent),re,{timeout:240000})};
await load('Hello (C++)');await runDone('clang has 5 letters');
check(/clang has 5 letters[\s\S]*wasm has 4 letters/.test(await out()),'C++ sample runs as WebAssembly');
await load('Hello (C)');await runDone('fib\\(10\\) = 55');check(/fib\(10\) = 55/.test(await out()),'C sample runs');
await setCode('#include <stdio.h>\nint main(void){char n[64];if(scanf("%63s",n)==1)printf("Hello, %s!\\n",n);return 0;}\n');
await p.evaluate(()=>{document.getElementById('stdinBox').open=true});await p.fill('#stdin','Ada\n');
await runDone('Hello, Ada');check(/Hello, Ada!/.test(await out()),'stdin reaches the program');
check(await p.isChecked('#exceptions'),'C++ exceptions are on by default');
await p.uncheck('#exceptions');
await load('Hello (C++)');await setCode('#include <stdexcept>\nint main(){throw std::runtime_error("boom");}\n');
await p.click('#run');await p.waitForFunction(()=>document.getElementById('diagnostics').textContent.length>0||document.getElementById('output').classList.contains('failed'),null,{timeout:120000});
check(/exceptions disabled/.test(await p.textContent('#diagnostics')+await out()),'throw with exceptions off gives a clear error');
await p.check('#exceptions');
await setCode('int main(){ return missing_symbol; }\n');await p.click('#run');
await p.waitForFunction(()=>/missing_symbol/.test(document.getElementById('diagnostics').textContent),null,{timeout:120000});
check(/use of undeclared identifier 'missing_symbol'/.test(await p.textContent('#diagnostics')),'compile errors are shown');
const dl=async(id,code,lang)=>{await p.evaluate(([c])=>{editor.setValue(c,-1)},[code]);await p.selectOption('#target',id);await p.click('#build');
  await p.waitForFunction(()=>document.getElementById('build').disabled,null,{timeout:20000}).catch(()=>{});
  await p.waitForFunction(()=>!document.getElementById('build').disabled,null,{timeout:400000});
  const st=await p.textContent('#buildStatus');if(/failed/i.test(st)){check(false,`${id}: ${st.slice(0,300)}`);return null}
  const names=await p.$$eval('#filesBody a.download',a=>a.map(x=>x.download));const last=names[names.length-1];
  const [d]=await Promise.all([p.waitForEvent('download'),p.click(`#filesBody a.download[download="${last}"]`)]);const f=path.join(here,'dl','pgm_'+id+'_'+last);await d.saveAs(f);return f};
await load('Hello (C++)');
const cxx='#include <iostream>\n#include <vector>\nint main(){std::vector<int> v{3,1,2};int s=0;for(int x:v)s+=x;std::cout<<"sum="<<s<<"\\n";}\n';
let f=await dl('linux-x86_64',cxx);if(f){fs.chmodSync(f,0o755);const r=cp.spawnSync(f,{encoding:'utf8'});check(r.stdout==='sum=6\n','Linux x86-64 (C++) built and ran natively')}
f=await dl('linux-aarch64',cxx);if(f){fs.chmodSync(f,0o755);const r=cp.spawnSync('qemu-aarch64-static',[f],{encoding:'utf8'});check(r.stdout==='sum=6\n','Linux ARM64 ran under qemu')}
f=await dl('windows-x86_64',cxx);if(f){const r=cp.spawnSync('/usr/lib/wine/wine64',[f],{encoding:'utf8',env:{HOME:process.env.HOME,PATH:process.env.PATH,WINEPREFIX:'/tmp/wineprefix',WINEDEBUG:'-all',WINEARCH:'win64'},timeout:200000});check(r.stdout.replace(/\r\n/g,'\n')==='sum=6\n','Windows x86-64 ran under Wine')}
for(const id of ['macos-arm64','macos-x86_64']){f=await dl(id,'#include <cstdio>\n#include <iostream>\n#include <string>\nint main(){std::string s="mac";std::cout<<s<<"\\n";fwrite("x",1,1,stdout);std::fprintf(stderr,"e");}\n');if(f){const b=fs.readFileSync(f);const un=cp.spawnSync('llvm-nm-20',['-u','-j',f],{encoding:'utf8'}).stdout.split('\n').filter(x=>/UNIX2003|\$1050|\$NOCANCEL/.test(x));check(b.slice(0,4).toString('hex')==='cffaedfe'&&un.length===0,id+' is a Mach-O executable with no legacy $UNIX2003-style symbols '+un.join(' '))
if(id==='macos-x86_64'){fs.chmodSync(f,0o755);const r=cp.spawnSync('darling',['shell','/Volumes/SystemRoot'+f],{encoding:'utf8',timeout:200000});check(r.stdout==='mac\nx'&&r.status===0,'macOS x86-64 (C++ iostream + fwrite) ran under Darling -> '+JSON.stringify(r.stdout)+' '+(r.stderr||'').slice(0,120))}}}
f=await dl('wasi',cxx);if(f){check(fs.readFileSync(f).slice(0,4).toString('hex')==='0061736d','WASI build is a wasm module')}
await load('Hello (C)');await setCode('int main(void){ for(;;){} }\n');await p.click('#run');
await p.waitForSelector('#stop:not([hidden])',{timeout:120000});await p.waitForTimeout(3000);await p.click('#stop');
await p.waitForTimeout(500);check(/Stopped/.test(await out()+await p.textContent('#status')),'Stop interrupts an infinite loop');
await setCode('#include <stdio.h>\nint main(void){puts("again");return 0;}\n');await runDone('again');check(/again/.test(await out()),'running again after Stop works');
check(t.errs.length===0,'no page errors'+(t.errs.length?': '+t.errs.join('|'):''));
await t.close();process.exit(summary()?1:0)})();
