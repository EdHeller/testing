const {start,check,summary}=require('./pg2_lib.js');const cp=require('child_process'),fs=require('fs');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
const rows=()=>p.$$eval('#fileList li',l=>l.map(x=>(x.classList.contains('folder')?'[dir] ':'')+x.dataset.path));
// sample with folders
p.once('dialog',x=>x.accept());await p.selectOption('#sample','Project with folders (C++)');
await p.waitForFunction(()=>document.querySelector('#fileList li[data-path="src/main.cpp"]'));
check((await rows()).join()==='[dir] include,[dir] include/geometry,include/geometry/circle.h,[dir] src,[dir] src/geometry,src/geometry/circle.cpp,src/main.cpp','tree is nested, folders first: '+(await rows()).join());
await p.click('#run');await p.waitForFunction(()=>!document.getElementById('run').disabled&&/area/.test(document.getElementById('output').textContent+document.getElementById('diagnostics').textContent),null,{timeout:240000});
const out=await p.textContent('#output');check(/radius 1: area 3\.14159/.test(out)&&/radius 2\.5: area 19\.6/.test(out),'folders build and run (include/ is searched): '+out.trim().replace(/\n/g,' | '));
// new empty subfolder inside the selected folder
await p.click('#fileList li[data-path="src"]');
await p.click('#newFolder');await p.fill('#fileList input.rename','empty/deeper');await p.press('#fileList input.rename','Enter');
check((await rows()).includes('[dir] src/empty')&&(await rows()).includes('[dir] src/empty/deeper'),'New Folder inside the selected folder, with a/b nesting');
// new file via context menu inside src/empty
await p.click('#fileList li[data-path="src/empty"]',{button:'right'});
await p.click('#ctxMenu .mi:has-text("New File")');await p.fill('#fileList input.rename','note.txt');await p.press('#fileList input.rename','Enter');
check((await rows()).includes('src/empty/note.txt'),'context menu: New File in that folder');
// exclusion via context menu (folder)
await p.click('#fileList li[data-path="src/geometry"]',{button:'right'});
await p.click('#ctxMenu .mi:has-text("Leave Everything Out")');
check(await p.$('#fileList li[data-path="src/geometry/circle.cpp"].off'),'folder context menu excludes everything below it (dimmed)');
await p.click('#fileList li[data-path="src/geometry/circle.cpp"]',{button:'right'});
await p.click('#ctxMenu .mi:has-text("Include in the Build")');
check(!(await p.$('#fileList li[data-path="src/geometry/circle.cpp"].off')),'file context menu includes it again');
// drag a file into a folder
await p.evaluate(()=>{const dt=new DataTransfer();dt.setData('application/x-wasmclang-path','src/empty/note.txt');
 const row=document.querySelector('#fileList li[data-path="include"]');
 for(const type of ['dragenter','dragover','drop'])row.dispatchEvent(new DragEvent(type,{dataTransfer:dt,bubbles:true,cancelable:true}));});
check((await rows()).includes('include/note.txt'),'drag a file onto a folder moves it');
// drop an external file onto a folder row
await p.evaluate(()=>{const dt=new DataTransfer();dt.items.add(new File(['x'],'dropped.h'));
 const row=document.querySelector('#fileList li[data-path="src/geometry"]');
 for(const type of ['dragenter','dragover','drop'])row.dispatchEvent(new DragEvent(type,{dataTransfer:dt,bubbles:true,cancelable:true}));});
await p.waitForFunction(()=>document.querySelector('#fileList li[data-path="src/geometry/dropped.h"]'));
check(true,'dropping files on a folder puts them inside it');
// cannot move folder into itself / collisions
await p.evaluate(()=>{const dt=new DataTransfer();dt.setData('application/x-wasmclang-path','src');
 const row=document.querySelector('#fileList li[data-path="src/geometry"]');
 for(const type of ['dragenter','dragover','drop'])row.dispatchEvent(new DragEvent(type,{dataTransfer:dt,bubbles:true,cancelable:true}));});
check((await rows()).includes('[dir] src')&&!(await rows()).some(r=>r.startsWith('[dir] src/geometry/src')),'a folder cannot be moved into itself');
// .tar has directory entries for empty folders
const [d]=await Promise.all([p.waitForEvent('download'),p.click('#downloadAll')]);
const f='/tmp/_proj.tar';await d.saveAs(f);
const names=cp.execFileSync('tar',['tf',f],{encoding:'utf8'}).trim().split('\n');
check(names.includes('src/empty/deeper/')&&names.includes('src/main.cpp'),'download all (.tar) includes empty folders: '+names.join(' '));
// reload keeps empty folders
await p.waitForTimeout(800);await p.reload();await p.waitForFunction(()=>window.playgroundReady);
check((await rows()).includes('[dir] src/empty/deeper'),'empty folders survive a reload');
// delete folder
p.once('dialog',x=>x.accept());await p.hover('#fileList li[data-path="src/empty"]');await p.click('#fileList li[data-path="src/empty"] .file-delete');
check(!(await rows()).some(r=>r.includes('src/empty')),'deleting a folder removes it and its subfolders');
// problems panel + status bar
await p.click('#fileList li[data-path="src/main.cpp"]');
await p.evaluate(()=>{editor.setValue('int main(){ return undefined_name; }\n')});
await p.click('#run');await p.waitForFunction(()=>!document.getElementById('run').disabled&&document.getElementById('diagnostics').textContent.length>0,null,{timeout:240000});
await p.waitForFunction(()=>document.querySelectorAll('#problems li').length>0);
check(/⊗ 1/.test(await p.textContent('#sbErrors')),'status bar shows the error count: '+await p.textContent('#sbErrors'));
await p.click('#tabProblems');
check(await p.isVisible('#problems li'),'Problems panel lists the error');
await p.click('#problems li');
check(/Ln 1, Col /.test(await p.textContent('#sbPos')),'clicking a problem moves the cursor: '+await p.textContent('#sbPos'));
await p.screenshot({path:'vs5.png'});
// palette: go to file, run command
await p.keyboard.press('Control+p');await p.keyboard.type('circle.h');await p.keyboard.press('Enter');
check((await p.textContent('#projectName')).includes('circle.h'),'Ctrl+P opens a file');
await p.keyboard.press('Control+Shift+P');await p.keyboard.type('toggle panel');await p.keyboard.press('Enter');
check(!(await p.isVisible('#bottom')),'Command palette: Toggle Panel hides the panel');
await p.keyboard.press('Control+j');check(await p.isVisible('#bottom'),'Ctrl+J shows it again');
await p.keyboard.press('Control+b');check(!(await p.isVisible('#filesPanel')),'Ctrl+B hides the side bar');await p.keyboard.press('Control+b');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
