// Screenshots + layout probes of index.html / playground.html on desktop and phone emulation.
// usage: node site_shots.js <repo> <outdir> [build]
const {start}=require('../playground/pg2_lib.js');const {devices}=require('playwright');
const [repo,out,doBuild]=process.argv.slice(2);
const profiles={desktop:{viewport:{width:1280,height:800},deviceScaleFactor:2},pixel7:devices['Pixel 7'],iphone13:devices['iPhone 13']};
(async()=>{
for(const [name,opts] of Object.entries(profiles)){
  const o={...opts};delete o.defaultBrowserType;
  const t=await start(repo,o);const p=t.page;
  for(const pg of ['index.html','playground.html']){
    await p.goto(t.url+'/'+pg);
    if(pg==='index.html')await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});else await p.waitForTimeout(1500);
    await p.screenshot({path:`${out}/${name}_${pg.replace('.html','')}.png`});
    if(pg==='index.html'){
      const m=await p.evaluate(()=>{const de=document.documentElement;const bad=[];for(const el of document.querySelectorAll('button,select,a,input')){const r=el.getBoundingClientRect();if(r.width&&(r.right>innerWidth+1||r.left<-1))bad.push((el.id||el.className||el.tagName)+':'+Math.round(r.left)+'-'+Math.round(r.right))}
        return {iw:innerWidth,sw:de.scrollWidth,bodySW:document.body.scrollWidth,offscreen:bad.slice(0,15)}});
      console.log(name,JSON.stringify(m));
      if(doBuild){
        if(!await p.isVisible('#target'))await p.click('#abExplorer');
        for(const [tg,fn] of [['linux-x86_64','main.c'],['cosmo-fat','main.c']]){
          if(!await p.isVisible('#target'))await p.click('#abExplorer');await p.selectOption('#target',tg);
          await p.evaluate(()=>editor.setValue('#include <stdio.h>\nint main(void){ puts("hello"); return 0; }\n'));
          if(await p.$('#fileList li[data-path="main.cpp"]')){await p.hover('#fileList li[data-path="main.cpp"]');await p.click('#fileList li[data-path="main.cpp"] .file-rename');await p.fill('#fileList input.rename','main.c');await p.press('#fileList input.rename','Enter');}
          if(!await p.isVisible('#build'))await p.click('#abExplorer');await p.click('#build').catch(e=>console.log(name,tg,'click build failed:',e.message.split('\n')[0]));
          await p.waitForFunction(()=>/Built for|failed/.test(document.getElementById('buildStatus').textContent),null,{timeout:300000}).catch(()=>{});
          console.log(name,tg,(await p.textContent('#buildStatus')).slice(0,100));
          await p.screenshot({path:`${out}/${name}_build_${tg}.png`});
        }
      }
    }
  }
  console.log(name,'errors',t.errs.join('|'));
  await t.close();
}})();
