// The MAKE tab: the project's Makefile runs in the page (make.js); its compiler command builds the project for the system the command names.
const {start,check,summary}=require('./pg2_lib.js');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
p.once('dialog',d=>d.accept());await p.selectOption('#sample','SDL3 graphics (C)');
await p.waitForFunction(()=>document.querySelector('#fileList li[data-path="Makefile"]'));
const make=async(args,target)=>{
  if(target)await p.selectOption('#target',target);
  await p.click('#tabMake');await p.fill('#makeArgs',args);await p.click('#makeRun');
  await p.waitForFunction(()=>!document.getElementById('run').disabled&&/make finished|make failed/.test(document.getElementById('status').textContent),null,{timeout:600000});
  return {out:await p.textContent('#makeOut'),files:await p.$$eval('#makeFiles a',a=>a.map(x=>x.download)),failed:await p.$eval('#makeOut',e=>e.classList.contains('failed'))};
};
let r=await make('SDL=dynamic info','windows-x86_64');
check(!r.failed&&/target windows \(x86_64-w64-windows-gnu\), SDL3 dynamic/.test(r.out)&&/-o program\.exe[^\n]*-lSDL3\s/.test(r.out+' '),'make info: the target comes from the chosen "Build for" system (Windows)');
r=await make('SDL=static','windows-x86_64');
check(!r.failed&&r.files.join()==='program.exe','make SDL=static for Windows builds program.exe and nothing else: '+r.files.join()+' | '+r.out.slice(-200));
check(/-static -lSDL3 -lgdi32/.test(r.out),'the command that ran is the static one');
r=await make('SDL=dynamic');
check(!r.failed&&r.files.includes('program.exe')&&r.files.includes('SDL3.dll'),'make SDL=dynamic: program.exe and SDL3.dll: '+r.files.join());
r=await make('CC="clang --target=arm64-apple-macosx11.0.0" SDL=static');
check(!r.failed&&r.files.join()==='program'&&/libSDL3\.a -framework Cocoa/.test(r.out),'CC="clang --target=arm64-apple-macosx11.0.0" builds for macOS whatever "Build for" says: '+r.files.join());
check(/Built for macOS Apple silicon/.test(await p.evaluate(()=>{document.getElementById('tabBuild').click();return document.getElementById('buildStatus').textContent})),'and the Build tab shows that build');
r=await make('CC=cosmocc SDL=static');
check(r.failed&&/not possible for Cosmopolitan/.test(r.out),'SDL=static with cosmocc stops with the Makefile\'s message');
r=await make('nothing');
check(r.failed&&/No rule to make target 'nothing'/.test(r.out),'an unknown target is reported');
r=await make('CC="clang --target=wasm32-wasip1"');
check(!r.failed&&r.files.some(f=>/program\.wasm$/.test(f)),'wasm32-wasip1 builds program.wasm (SDL3 static): '+r.files.join()+r.out.slice(-200));
r=await make('clean SDL=static','linux-x86_64');
check(!r.failed,'make clean runs the rm builtin');
// the Run menu has it
check(await p.evaluate(()=>!!document.getElementById('tabMake')),'the MAKE tab exists');
await t.close();process.exit(summary()?1:0)})();
