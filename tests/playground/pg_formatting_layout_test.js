// Page width and paragraph style of the Formatting button, through its popup, on a served mdBook.
// usage: node pg_formatting_layout_test.js http://localhost:8000/chapter_1.html   (the page needs at least 3 paragraphs)
const {chromium} = require('playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({viewport: {width: 1800, height: 1000}});
  await p.goto(process.argv[2]);
  await p.waitForTimeout(1000);
  let bad = 0;
  const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
  await p.click('#mdbook-formatting-toggle');
  const rowOf = label => p.evaluateHandle(l => [...document.querySelectorAll('#mdbook-formatting-popup .mf-row')].find(r => r.querySelector('.mf-label').textContent.toLowerCase() === l), label);
  const mainWidth = () => p.$eval('.content main', m => m.getBoundingClientRect().width / parseFloat(getComputedStyle(m).fontSize));
  const setSlider = async (label, v) => { const r = await rowOf(label); await r.evaluate((r, v) => { const i = r.querySelector('input'); i.value = v; i.dispatchEvent(new Event('input', {bubbles: true})); i.dispatchEvent(new Event('change', {bubbles: true})); }, v); await p.waitForTimeout(200); };
  const pick = async (label, text) => { const r = await rowOf(label); await r.evaluate((r, t) => [...r.querySelectorAll('button')].find(x => x.textContent.trim() === t).click(), text); await p.waitForTimeout(200); };
  const reset = async () => { await p.evaluate(() => [...document.querySelectorAll('#mdbook-formatting-popup button')].find(x => /reset/i.test(x.textContent)).click()); await p.waitForTimeout(200); };
  await reset();
  // page width: 45em .. 100em of the text size
  for (const [slider, em] of [[0.9, 45], [1.2, 60], [1.6, 80], [2.0, 100]]) {
    await setSlider('page width', slider);
    const w = await mainWidth();
    check(Math.abs(w - em) < 1, `page width ${em}em: the text column is ${w.toFixed(1)}em wide`);
  }
  await setSlider('page width', 0.9);
  const narrow = await p.$eval('.content main', m => m.getBoundingClientRect().width);
  await p.reload(); await p.waitForTimeout(800);
  check(Math.abs((await p.$eval('.content main', m => m.getBoundingClientRect().width)) - narrow) < 1, 'the width is remembered after a reload');
  await p.click('#mdbook-formatting-toggle');
  await reset();
  // paragraph styles
  const para = () => p.$$eval('.content main p', ps => ps.filter(x => x.textContent.trim().length > 20).slice(0, 3).map(x => { const c = getComputedStyle(x); return {indent: parseFloat(c.textIndent), mb: parseFloat(c.marginBottom), fs: parseFloat(c.fontSize)}; }));
  for (const [name, text, indented, spaced] of [['Double Spaced', 'Double Spaced', false, true], ['Indented', 'Indented', true, false], ['Both', 'Both', true, true]]) {
    await pick('paragraph style', text);
    const ps = await para();
    check(ps.length >= 2, name + ': enough paragraphs to look at (' + ps.length + ')');
    if (ps.length < 2) continue;
    check((ps[0].indent === 0) && (ps[1].indent > 0) === indented, `${name}: first paragraph flush, later ones ${indented ? 'indented ' + (ps[1].indent / ps[1].fs).toFixed(1) + 'em' : 'not indented'}`);
    check((ps[0].mb > 0) === spaced, `${name}: ${spaced ? 'a gap between paragraphs (' + ps[0].mb.toFixed(0) + 'px)' : 'no gap'}`);
  }
  await p.reload(); await p.waitForTimeout(800);
  check((await p.evaluate(() => document.documentElement.dataset.vibeParagraphs)) === 'both', 'the paragraph style is remembered after a reload');
  await b.close();
  process.exit(bad ? 1 : 0);
})();
