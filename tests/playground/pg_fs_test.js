const {start,check,summary,here,fs,path}=require('./pg2_lib.js');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady);await p.waitForFunction(()=>window.monacoReady,null,{timeout:60000});
const files=()=>p.$$eval('#fileList li:not(.folder)',l=>l.map(x=>x.dataset.path));
const rows=()=>p.$$eval('#fileList li',l=>l.map(x=>(x.classList.contains('folder')?'[dir] ':'')+x.dataset.path));
const out=()=>p.textContent('#output');
const run=async(match)=>{await p.click('#run');await p.waitForFunction(m=>!document.getElementById('run').disabled&&new RegExp(m).test(document.getElementById('output').textContent+document.getElementById('diagnostics').textContent),match,{timeout:240000})};
const editorText=()=>p.evaluate(()=>editor.getValue());
const setEditor=txt=>p.evaluate(t=>editor.setValue(t,-1),txt);

// 1. default project and run
check(JSON.stringify(await files())==='["main.cpp"]','starts with main.cpp in the file list');
check((await editorText()).includes('std::sort'),'the editor shows main.cpp');
await run('clang has 5 letters');check(/clang has 5 letters/.test(await out()),'Run builds and runs the project');

// 2. several files: C + C++ + header linked together
p.once('dialog',d=>d.accept());
await p.selectOption('#sample','Several files (C and C++)');
check((await files()).join()==='add.c,main.cpp,shapes.cpp,shapes.h','sample loads four files: '+(await files()).join());
await run('perimeter');const o2=await out();
check(/2 \+ 3 = 5/.test(o2)&&/square has 4 sides, perimeter 8/.test(o2)&&/triangle has 3 sides, perimeter 6/.test(o2),'main.cpp + shapes.cpp + add.c (C) linked into one program');

// 3. unticking a file removes it from the link
await p.hover('#fileList li[data-path="add.c"]');await p.click('#fileList li[data-path="add.c"] .file-build');
await p.click('#run');await p.waitForFunction(()=>!document.getElementById('run').disabled&&document.getElementById('diagnostics').textContent.length>0,null,{timeout:240000});
check(/undefined symbol: add/.test(await p.textContent('#diagnostics')),'with add.c unticked the link fails: undefined symbol add');
await p.hover('#fileList li[data-path="add.c"]');await p.click('#fileList li[data-path="add.c"] .file-build');

// 4. new file
await p.click('#newFile');await p.fill('#fileList input.rename','util/extra.cpp');await p.press('#fileList input.rename','Enter');
check((await rows()).includes('[dir] util')&&(await files()).includes('util/extra.cpp'),'New file creates util/extra.cpp (and its folder)');
check((await p.textContent('#filename'))==='util/extra.cpp','the new file is open in the editor');
await setEditor('#include <iostream>\nvoid hello() { std::cout << "hello from util/extra.cpp\\n"; }\n');
// use it from main.cpp via another file
await p.click('#fileList li[data-path="main.cpp"]');
await setEditor('#include <iostream>\nvoid hello();\nint main(){ hello(); return 0; }\n');
await run('hello from util/extra.cpp');check(/hello from util\/extra.cpp/.test(await out())&&!/perimeter/.test(await out()),'a file in a folder is compiled and linked (and edits to main.cpp are used)');

// 5. rename (a file, and its folder)
await p.hover('#fileList li[data-path="util/extra.cpp"]');await p.click('#fileList li[data-path="util/extra.cpp"] .file-rename');await p.fill('#fileList input.rename','renamed.cpp');await p.press('#fileList input.rename','Enter');
check((await files()).includes('util/renamed.cpp')&&!(await files()).includes('util/extra.cpp'),'rename a file');
await p.hover('#fileList li[data-path="util"]');await p.click('#fileList li[data-path="util"] .file-rename');await p.fill('#fileList input.rename','lib');await p.press('#fileList input.rename','Enter');
check((await files()).includes('lib/renamed.cpp')&&!(await rows()).includes('[dir] util'),'rename a folder moves what is inside it');
await run('hello from util/extra.cpp');check(/hello from util\/extra.cpp/.test(await out()),'the renamed files still build and run');
await p.hover('#fileList li[data-path="shapes.cpp"]');await p.click('#fileList li[data-path="shapes.cpp"] .file-rename');await p.fill('#fileList input.rename','main.cpp');await p.press('#fileList input.rename','Enter');
check((await files()).includes('shapes.cpp')&&/already exists/.test(await p.textContent('#status')),'renaming onto an existing name is refused (with a message)');
// escape cancels, F2 starts a rename, tabs follow renames, folders fold
await p.click('#fileList li[data-path="shapes.cpp"]');await p.focus('#fileList');await p.keyboard.press('F2');await p.keyboard.type('zzz.cpp');await p.keyboard.press('Escape');
check((await files()).includes('shapes.cpp')&&!(await files()).includes('zzz.cpp'),'Escape cancels a rename');
check((await p.$$eval('#tabbar .tabfile',t=>t.map(x=>x.dataset.path))).includes('shapes.cpp'),'open files have tabs');
await p.click('#fileList li[data-path="lib"]');check(!(await files()).includes('lib/renamed.cpp'),'clicking a folder folds it');
await p.click('#fileList li[data-path="lib"]');check((await files()).includes('lib/renamed.cpp'),'... and unfolds it');
await p.hover('#tabbar .tabfile[data-path="lib/renamed.cpp"]');await p.click('#tabbar .tabfile[data-path="lib/renamed.cpp"] button');check(!(await p.$$eval('#tabbar .tabfile',t=>t.map(x=>x.dataset.path))).includes('lib/renamed.cpp'),'closing a tab keeps the file');

// 6. drag and drop: a header, a data file, and a folder with a source file
await p.evaluate(()=>{
  const dt=new DataTransfer();
  dt.items.add(new File(['#define ANSWER 42\n'],'consts.h',{type:'text/plain'}));
  dt.items.add(new File([new Uint8Array([0,1,2,255,254])],'blob.bin',{type:'application/octet-stream'}));
  const target=document.getElementById('fileList');
  for(const type of ['dragenter','dragover','drop'])target.dispatchEvent(new DragEvent(type,{dataTransfer:dt,bubbles:true,cancelable:true}));
});
await p.waitForFunction(()=>document.querySelector('#fileList li[data-path="consts.h"]'));
check((await files()).includes('consts.h')&&(await files()).includes('blob.bin'),'dropping files adds them to the file system');
const builds=await p.$$eval('#fileList li:not(.folder)',l=>Object.fromEntries(l.map(x=>[x.dataset.path,!x.classList.contains('off')])));
check(builds['consts.h']===false&&builds['blob.bin']===false,'dropped headers/data are not compiled (shown dimmed)');
await p.click('#fileList li[data-path="blob.bin"]');
check(/binary file/.test(await p.textContent('#binaryNote')),'binary files are shown as binary, not as text');
await p.click('#fileList li[data-path="main.cpp"]');
await setEditor('#include <iostream>\n#include "consts.h"\nint main(){ std::cout << "answer=" << ANSWER << "\\n"; }\n');
await run('answer=42');check(/answer=42/.test(await out()),'a dropped header is found by #include');

// 7. download one file, and everything
const [d1]=await Promise.all([p.waitForEvent('download'),(async()=>{await p.hover('#fileList li[data-path="consts.h"]');await p.click('#fileList li[data-path="consts.h"] .file-download')})()]);
const f1=path.join(here,'dl','pg_consts.h');await d1.saveAs(f1);
check(d1.suggestedFilename()==='consts.h'&&fs.readFileSync(f1,'utf8')==='#define ANSWER 42\n','download one file (name and contents)');
const [d2]=await Promise.all([p.waitForEvent('download'),p.click('#downloadAll')]);
const f2=path.join(here,'dl','pg_project.tar');await d2.saveAs(f2);
const names=require('child_process').execFileSync('tar',['tf',f2],{encoding:'utf8'}).trim().split('\n').sort();
check(names.join()===['add.c','blob.bin','consts.h','lib/renamed.cpp','main.cpp','shapes.cpp','shapes.h'].sort().join(),'download all (.tar) lists every file: '+names.join(' '));
const mainInTar=require('child_process').execFileSync('tar',['xOf',f2,'main.cpp'],{encoding:'utf8'});
check(mainInTar.includes('ANSWER'),'the .tar holds the edited contents');

// 8. delete
p.once('dialog',d=>d.accept());await p.hover('#fileList li[data-path="blob.bin"]');await p.click('#fileList li[data-path="blob.bin"] .file-delete');
check(!(await files()).includes('blob.bin'),'delete a file');
p.once('dialog',d=>d.accept());await p.hover('#fileList li[data-path="lib"]');await p.click('#fileList li[data-path="lib"] .file-delete');
check(!(await files()).some(f=>f.startsWith('lib/'))&&!(await rows()).includes('[dir] lib'),'delete a folder removes what is inside it');
p.once('dialog',d=>d.dismiss());await p.hover('#fileList li[data-path="shapes.h"]');await p.click('#fileList li[data-path="shapes.h"] .file-delete');
check((await files()).includes('shapes.h'),'cancelling the confirmation keeps the file');
await run('answer=42');check(/answer=42/.test(await out()),'deleted files are really gone from the build (still builds without them)');

// 9. persistence across reload
await p.waitForTimeout(800);
await p.reload();await p.waitForFunction(()=>window.playgroundReady);await p.waitForFunction(()=>window.monacoReady,null,{timeout:60000});
const after=await files();
check(after.join()==='add.c,consts.h,main.cpp,shapes.cpp,shapes.h','the project is still there after a reload: '+after.join());
check((await editorText()).includes('ANSWER'),'... including edits to open files');

check(t.errs.length===0,'no page errors'+(t.errs.length?': '+t.errs.join(' | '):''));
await t.close();process.exit(summary()?1:0)})();
