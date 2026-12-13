const {start,check,summary}=require('./pg2_lib.js');
(async()=>{
// 1. supported browser (Chromium)
let t=await start(process.argv[2]);let p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
check(await p.isVisible('#ehLabel'),'supported: the C++ exceptions option is shown');
await p.keyboard.press('Control+Shift+P');await p.keyboard.type('capabilities');await p.keyboard.press('Enter');
const rep=await p.textContent('#output');console.log(rep);
check(/validates:\s+yes/.test(rep)&&/instantiates:\s+yes/.test(rep)&&/caught by try_table:\s+yes/.test(rep)&&/available/.test(rep),'capability report: exnref validates, instantiates and catches');
await p.keyboard.press('Control+Shift+P');await p.keyboard.type('toggle c++ exc');
check(await p.isVisible('#paletteList li:has-text("Toggle C++ Exceptions")'),'palette offers the toggle');
await p.keyboard.press('Escape');await t.close();
// 2. browser without exnref: stub validate for modules containing try_table (0x1f)
t=await start(process.argv[2]);p=t.page;
await p.addInitScript(()=>{const v=WebAssembly.validate;WebAssembly.validate=function(b){const u=new Uint8Array(b.buffer||b);if(u.includes(0x1f)&&u.includes(0x0d))return false;return v.call(this,b)};
  const M=WebAssembly.Module;});
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
check(!(await p.isVisible('#ehLabel'))&&!(await p.isVisible('#exceptions')),'unsupported: the option is hidden entirely');
check(await p.evaluate(()=>document.getElementById('ehLabel').hidden===true&&!document.getElementById('exceptions').checked),'unsupported: it is also unchecked');
await p.keyboard.press('Control+Shift+P');await p.keyboard.type('toggle c++ exc');
check(!(await p.isVisible('#paletteList li:has-text("Toggle C++ Exceptions")')),'palette has no exceptions toggle');
await p.keyboard.press('Escape');
await p.evaluate(()=>editor.setValue('#include <stdexcept>\nint main(){ try{ throw std::runtime_error("x"); }catch(...){} }\n'));
await p.click('#run');await p.waitForFunction(()=>!document.getElementById('run').disabled&&document.getElementById('diagnostics').textContent.length>0,null,{timeout:200000});
check(/doesn't support WebAssembly exception handling/.test(await p.textContent('#diagnostics')),'a try/throw program gets a clear explanation');
// non-throwing code still runs
await p.evaluate(()=>editor.setValue('#include <iostream>\nint main(){ std::cout<<"ok\\n"; }\n'));
await p.click('#run');await p.waitForFunction(()=>!document.getElementById('run').disabled&&/ok/.test(document.getElementById('output').textContent),null,{timeout:200000});
check(true,'ordinary programs still run');
await p.keyboard.press('Control+Shift+P');await p.keyboard.type('capabilities');await p.keyboard.press('Enter');
check(/validates:\s+NO/.test(await p.textContent('#output'))&&/hidden/.test(await p.textContent('#output')),'report says the option is hidden');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
