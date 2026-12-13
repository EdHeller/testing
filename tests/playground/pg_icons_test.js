// Menu-bar icons of a served mdBook: size of every icon button's glyph, and a screenshot of the bar.
// usage: node pg_icons_test.js http://localhost:8000/chapter_1.html [screenshot.png]
const {chromium} = require('playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({viewport: {width: 1400, height: 700}, deviceScaleFactor: 3});
  await p.goto(process.argv[2]);
  await p.waitForTimeout(1500);
  const rows = await p.$$eval('#mdbook-menu-bar .icon-button, .menu-bar .icon-button', bs => bs.map(x => {
    const g = x.querySelector('svg, .fa-svg'), s = x.querySelector('svg');
    const r = (s || g || x).getBoundingClientRect(), br = x.getBoundingClientRect();
    return {id: x.id || x.className, button: Math.round(br.width) + 'x' + Math.round(br.height), glyph: r.width.toFixed(1) + 'x' + r.height.toFixed(1), viewBox: s && s.getAttribute('viewBox'), fontSize: getComputedStyle(x).fontSize};
  }));
  console.table(rows);
  if (process.argv[3]) await (await p.$('#mdbook-menu-bar')).screenshot({path: process.argv[3]});
  await b.close();
})();
