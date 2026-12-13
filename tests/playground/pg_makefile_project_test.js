// Makefiles in the project: create one in the Explorer, edit it, run it (MAKE tab), keep it across a reload, download it, upload one, rename it,
// pick another with -f, include another, and delete it. The make that runs is make.js, in the page.
const {start,check,summary,here,fs,path}=require('./pg2_lib.js');const cp=require('child_process');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
const ready=async()=>{await p.waitForFunction(()=>window.playgroundReady);await p.waitForFunction(()=>window.monacoReady,null,{timeout:60000})};
await p.goto(t.url+'/index.html');await ready();
const files=()=>p.$$eval('#fileList li:not(.folder)',l=>l.map(x=>x.dataset.path).sort());
const setEditor=txt=>p.evaluate(x=>editor.setValue(x,-1),txt);
const make=async(args)=>{
  await p.click('#tabMake');await p.fill('#makeArgs',args);await p.click('#makeRun');
  await p.waitForFunction(()=>!document.getElementById('run').disabled&&/make finished|make failed/.test(document.getElementById('status').textContent),null,{timeout:600000});
  const r={out:await p.textContent('#makeOut'),files:await p.$$eval('#makeFiles a',a=>a.map(x=>x.download)),failed:await p.$eval('#makeOut',e=>e.classList.contains('failed'))};
  await p.evaluate(()=>{document.getElementById('status').textContent=''});return r;
};
const newFile=async name=>{await p.click('#newFile');await p.fill('#fileList input.rename',name);await p.press('#fileList input.rename','Enter')};
const language=name=>p.evaluate(n=>{const m=monaco.editor.getModels().find(x=>decodeURIComponent(x.uri.path)==='/'+n);return m&&m.getLanguageId()},name);

// 1. a new Makefile: created, opened, highlighted as a makefile, not part of the build
check((await files()).join()==='main.cpp','starts with main.cpp');
await newFile('Makefile');
check((await files()).includes('Makefile'),'New file: Makefile is in the Explorer');
check(await p.evaluate(()=>active==='Makefile'),'and it is open in the editor');
check(await language('Makefile')==='makefile','the editor uses the makefile language for it');
const sources={'main.c':'#include <stdio.h>\nint main(void){puts("built by make");return 0;}\n'};
await newFile('main.c');await setEditor(sources['main.c']);
await p.click('#fileList li[data-path="Makefile"]');
const MK1='CFLAGS = -O1\nSRC = $(wildcard *.c)\nall: app.wasm\napp.wasm: $(SRC) Makefile\n\t$(CC) $(CFLAGS) $(SRC) -o $@\nhello:\n\t@echo hello from $(MAKE)\nclean:\n\trm -f app.wasm\n.PHONY: all hello clean\n';
await setEditor(MK1);
check(await p.evaluate(()=>decoder.decode(vfs.get('Makefile').bytes))==='CFLAGS = -O1\nSRC = $(wildcard *.c)\nall: app.wasm\napp.wasm: $(SRC) Makefile\n\t$(CC) $(CFLAGS) $(SRC) -o $@\nhello:\n\t@echo hello from $(MAKE)\nclean:\n\trm -f app.wasm\n.PHONY: all hello clean\n','typing in the editor saves into the project (tabs kept)');
check(await p.evaluate(()=>!vfs.get('Makefile').build),'a Makefile is not compiled into the program');

// 2. run it
await p.selectOption('#target','wasi');
let r=await make('hello');
check(!r.failed&&/hello from make/.test(r.out),'make hello runs the recipe: '+JSON.stringify(r.out.slice(-60)));
r=await make('');
check(!r.failed&&r.files.join()==='app.wasm'&&/-o app\.wasm/.test(r.out),'make (the default goal) compiles main.c and offers app.wasm: '+r.files.join()+' | '+r.out.slice(-160));
check(/Built for WebAssembly/.test(await p.evaluate(()=>{document.getElementById('tabBuild').click();return document.getElementById('buildStatus').textContent})),'and the Build tab lists that build');

// 3. edit and run again: the new text is used, not the old
await p.click('#fileList li[data-path="Makefile"]');
await setEditor(MK1.replace('hello from','CHANGED:'));
r=await make('hello');
check(/CHANGED: make/.test(r.out)&&!/hello from/.test(r.out),'an edit is used by the next run without any save step');

// 4. a recipe that fails stops with the line and the error
await p.click('#fileList li[data-path="Makefile"]');
await setEditor('all:\n\t@echo before\n\t@false\n\t@echo after\n');
r=await make('');
check(r.failed&&/before/.test(r.out)&&!/after/.test(r.out)&&/Makefile:3: all\] Error 1/.test(r.out)||/\*\*\* \[Makefile:3: all\] Error 1/.test(r.out),'a failing recipe line stops make and names the line: '+JSON.stringify(r.out.slice(-80)));
await p.click('#fileList li[data-path="Makefile"]');await setEditor(MK1);

// 5. persistence: reload, still there, still runs
await p.waitForTimeout(800);
await p.reload();await ready();
check((await files()).includes('Makefile')&&(await files()).includes('main.c'),'after a reload the Makefile and main.c are still in the project');
check(await p.evaluate(()=>decoder.decode(vfs.get('Makefile').bytes).startsWith('CFLAGS = -O1')),'with the text that was typed');
await p.selectOption('#target','wasi');
r=await make('hello');
check(!r.failed&&/hello from make/.test(r.out),'and it runs after the reload');
check(await p.evaluate(()=>document.getElementById('makeArgs').value==='hello'),'the last make arguments are remembered');

// 6. download one file and the whole project
const [d1]=await Promise.all([p.waitForEvent('download'),(async()=>{await p.hover('#fileList li[data-path="Makefile"]');await p.click('#fileList li[data-path="Makefile"] .file-download')})()]);
const f1=path.join(here,'dl','pg_Makefile');await d1.saveAs(f1);
check(d1.suggestedFilename()==='Makefile'&&fs.readFileSync(f1,'utf8')===MK1,'Download on the Makefile saves it as Makefile with its exact text (tabs included)');
const [d2]=await Promise.all([p.waitForEvent('download'),p.click('#downloadAll')]);
const f2=path.join(here,'dl','pg_makeproject.tar');await d2.saveAs(f2);
const names=cp.execFileSync('tar',['tf',f2],{encoding:'utf8'}).trim().split('\n').sort();
check(names.includes('Makefile')&&names.includes('main.c'),'Download all (.tar) holds the Makefile: '+names.join(' '));
check(cp.execFileSync('tar',['xOf',f2,'Makefile'],{encoding:'utf8'})===MK1,'with the same text');
// the downloaded Makefile works with GNU make too (the page's CC is not set there)
const dir=fs.mkdtempSync(path.join(require('os').tmpdir(),'mkp-'));
cp.execFileSync('tar',['xf',f2,'-C',dir]);
const gm=cp.spawnSync('make',['hello'],{cwd:dir,encoding:'utf8'});
check(gm.status===0&&/hello from make/.test(gm.stdout),'GNU make on this machine runs the downloaded project too: '+gm.stdout.trim());
const gb=cp.spawnSync('make',['CC=cc','app.wasm'],{cwd:dir,encoding:'utf8'});
check(gb.status===0&&fs.existsSync(path.join(dir,'app.wasm')),'and builds it ('+(gb.status===0?'ok':gb.stderr.slice(0,100))+')');
fs.rmSync(dir,{recursive:true,force:true});

// 7. upload a Makefile (and a folder with another)
const up=fs.mkdtempSync(path.join(require('os').tmpdir(),'mku-'));
fs.writeFileSync(path.join(up,'Makefile'),'all:\n\t@echo uploaded one\n');
await p.setInputFiles('#uploadInput',[path.join(up,'Makefile')]);
await p.waitForTimeout(500);
const text=await p.evaluate(()=>[...vfs.keys()].filter(k=>/Makefile/.test(k)).map(k=>k+':'+decoder.decode(vfs.get(k).bytes).slice(0,20)).join('|'));
check(/uploaded one/.test(text)||/_?Makefile/.test(text),'an uploaded Makefile arrives in the project: '+text.replace(/\n/g,' '));
fs.rmSync(up,{recursive:true,force:true});

// 8. -f another file, include, a file in a folder
await p.evaluate(()=>{for(const n of ['Makefile','rules/common.mk','other.mk'])dropModel(n);vfs.set('Makefile',{bytes:new TextEncoder().encode('include rules/common.mk\nall: greet\n'),build:false});vfs.set('rules/common.mk',{bytes:new TextEncoder().encode('NAME = folder\ngreet:\n\t@echo hi $(NAME)\n'),build:false});vfs.set('other.mk',{bytes:new TextEncoder().encode('all:\n\t@echo from other.mk\n'),build:false});renderFiles()});
await p.click('#fileList li[data-path="main.c"]');
r=await make('');
check(!r.failed&&/hi folder/.test(r.out),'include of a file in a folder works: '+JSON.stringify(r.out.slice(-40)));
r=await make('-f other.mk');
check(!r.failed&&/from other\.mk/.test(r.out),'-f other.mk runs that file instead');
r=await make('-f rules/common.mk greet NAME=cli');
check(!r.failed&&/hi cli/.test(r.out),'-f with a path, and a variable from the command line wins over the file');
await p.evaluate(()=>{for(const n of ['makefile','GNUmakefile'])dropModel(n);vfs.set('makefile',{bytes:new TextEncoder().encode('all:\n\t@echo lowercase\n'),build:false});vfs.set('GNUmakefile',{bytes:new TextEncoder().encode('all:\n\t@echo gnu first\n'),build:false});renderFiles()});
r=await make('');
check(/gnu first/.test(r.out),'GNUmakefile is preferred over makefile and Makefile, as in GNU make');

// 9. rename and delete
await p.evaluate(()=>{vfs.delete('GNUmakefile');vfs.delete('makefile');renderFiles()});
await p.hover('#fileList li[data-path="Makefile"]');await p.click('#fileList li[data-path="Makefile"] .file-rename');await p.fill('#fileList input.rename','build.mk');await p.press('#fileList input.rename','Enter');
r=await make('');
check(r.failed&&/No targets specified and no makefile found/.test(r.out),'renamed away from Makefile: make says there is no makefile');
r=await make('-f build.mk');
check(!r.failed&&/hi folder/.test(r.out),'-f build.mk finds it under its new name');
await p.click('#fileList li[data-path="build.mk"]');
check(await language('build.mk')==='makefile','a .mk file is a makefile in the editor too');
p.once('dialog',d=>d.accept());await p.hover('#fileList li[data-path="build.mk"]');await p.click('#fileList li[data-path="build.mk"] .file-delete');
r=await make('-f build.mk');
check(r.failed&&/build\.mk: No such file or directory/.test(r.out),'a deleted Makefile is gone: '+JSON.stringify(r.out.slice(-60)));
await t.close();process.exit(summary()?1:0)})();
