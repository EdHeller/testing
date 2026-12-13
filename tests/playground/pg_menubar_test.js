// The menu bar must stay at the top of the window while scrolling (up, down, fast), with the table of contents closed and open.
// usage: node pg_menubar_test.js http://localhost:8000/paragraphs.html   (a long page)
const {chromium} = require('playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({viewport: {width: 1300, height: 700}});
  await p.goto(process.argv[2]); await p.mouse.move(900, 400); await p.waitForTimeout(1000);   // the pointer away from the top: over the top edge mdBook shows the bar by hover
  let bad = 0;
  const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
  for (const open of [false, true]) {
    if (open) { await p.click('#mdbook-sidebar-toggle'); await p.waitForTimeout(400); }
    const h = await p.evaluate(() => document.scrollingElement.scrollHeight - innerHeight);
    check(h > 500, `the page scrolls (${h}px)`);
    const tops = new Set();
    const seq = [0, 200, 650, 400, 1200, 300, 900, 100, h, h - 300, 50, 0].map(x => Math.min(x, h));
    for (const y of seq) {
      await p.evaluate(y => document.scrollingElement.scrollTo(0, y), y);
      for (const wait of [0, 16, 120]) {   // right after the event, a frame later, settled
        await p.waitForTimeout(wait);
        tops.add(Math.round(await p.$eval('#mdbook-menu-bar', e => e.getBoundingClientRect().top)));
      }
    }
    check(tops.size === 1 && tops.has(0), `table of contents ${open ? 'open' : 'closed'}: the bar is always at top 0 (saw ${[...tops]})`);
    await p.mouse.wheel(0, 400); await p.mouse.wheel(0, -150); await p.mouse.wheel(0, 700); await p.waitForTimeout(100);
    check(Math.round(await p.$eval('#mdbook-menu-bar', e => e.getBoundingClientRect().top)) === 0, '  and after mouse-wheel scrolling');
  }
  await b.close();
  process.exit(bad ? 1 : 0);
})();
