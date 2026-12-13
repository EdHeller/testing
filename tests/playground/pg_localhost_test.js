// Opens an already served book (e.g. python3 -m http.server 8000) and runs every C/C++ block.
// usage: node pg_localhost_test.js http://localhost:8000/features.html
const {chromium} = require('playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(e.message));
  p.on('response', r => { if (r.status() >= 400) errs.push(r.status() + ' ' + r.url()); });
  await p.goto(process.argv[2]);
  await p.waitForSelector('.wc-block');
  const n = (await p.$$('.wc-block')).length;
  let bad = 0;
  for (let i = 0; i < n; i++) {
    const blk = (await p.$$('.wc-block'))[i];
    await blk.hover();
    await blk.$$eval('.wc-bar button', bs => bs.find(x => x.textContent.includes('Run')).click());
    try {
      await p.waitForFunction(i => {
        const k = document.querySelectorAll('.wc-block')[i];
        const o = k.querySelector('.wc-out');
        return o && !o.hidden && !/Compiling|Loading/.test(o.textContent) && o.textContent.trim() && k.querySelector('.wc-stop').hidden;
      }, i, {timeout: 240000});
      console.log('block', i, JSON.stringify((await blk.$eval('.wc-out', x => x.textContent)).slice(0, 80)));
    } catch (e) { bad++; console.log('block', i, 'TIMEOUT'); }
  }
  console.log(n + ' blocks, errors:', errs);
  await b.close();
  process.exit(bad || errs.length ? 1 : 0);
})();
