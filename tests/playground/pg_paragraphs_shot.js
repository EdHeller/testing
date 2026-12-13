// Screenshots of the three paragraph styles. usage: node pg_paragraphs_shot.js <url> <out prefix>
const {chromium} = require('playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({viewport: {width: 1100, height: 1500}});
  await p.goto(process.argv[2]); await p.waitForTimeout(800);
  await p.click('#mdbook-formatting-toggle');
  for (const t of ['Double Spaced', 'Indented', 'Both']) {
    if (!(await p.$('#mdbook-formatting-popup:not(.hidden)'))) await p.click('#mdbook-formatting-toggle');
    await p.evaluate(t => [...document.querySelectorAll('#mdbook-formatting-popup .mf-seg button')].find(x => x.textContent.trim() === t).click(), t);
    await p.waitForTimeout(200);
    await p.mouse.click(1050, 700); await p.waitForTimeout(150);
    await (await p.$('.content main')).screenshot({path: process.argv[3] + t.split(' ')[0] + '.png'});
  }
  await b.close();
})();
