// The Formatting popup against the numbers of Fimfiction's own menu (its #format-options markup and ChapterFormatController, from the saved page and
// scripts.js): same sliders (min / max / step / default), same choices for paragraphs and justification, same effect on the page. Neither its colours
// nor its fonts are used.
// usage: node pg_fimfiction_parity_test.js http://localhost:8000/paragraphs.html
const {chromium} = require('playwright');
(async () => {
    const b = await chromium.launch();
    const p = await b.newPage({viewport: {width: 1800, height: 1000}});
    await p.goto(process.argv[2]);
    await p.waitForTimeout(800);
    let bad = 0;
    const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
    await p.click('#mdbook-formatting-toggle');
    const info = await p.evaluate(() => [...document.querySelectorAll('#mdbook-formatting-popup .mf-row')].map(r => {
        const i = r.querySelector('input'), s = r.querySelector('select');
        return {label: r.querySelector('.mf-label').textContent, min: i && i.min, max: i && i.max, step: i && i.step, value: i && i.value, shown: r.querySelector('output') && r.querySelector('output').textContent,
            options: s ? [...s.querySelectorAll('optgroup')].map(g => g.label + ': ' + [...g.querySelectorAll('option')].map(o => o.textContent).join(',')) : [...r.querySelectorAll('.mf-seg button')].map(x => x.textContent)};
    }));
    const row = l => info.find(r => r.label === l);
    // 1. the same options in the same order
    check(info.map(r => r.label).join('|') === 'Font|Font size|Line spacing|Page width|Paragraph style|Justification', 'options in Fimfiction\'s order: ' + info.map(r => r.label).join(' | '));
    // 2. sliders: Fimfiction text_size 0.9-2 step 0.1 (1), line_spacing 1-2 step 0.1 (1.8), line_width 0.9-2 step 0.1 (1.2)
    for (const [l, min, max, step, def] of [['Font size', '0.9', '2', '0.1', '1'], ['Line spacing', '1', '2', '0.1', '1.8'], ['Page width', '0.9', '2', '0.1', '1.2']]) {
        const r = row(l);
        check(r.min === min && r.max === max && r.step === step && parseFloat(r.value) === parseFloat(def) && r.shown === def, `${l}: min ${r.min}, max ${r.max}, step ${r.step}, starts at ${r.value} (shown "${r.shown}")  [Fimfiction: ${min}-${max}, ${step}, ${def}]`);
    }
    // 3. choices
    check(row('Paragraph style').options.join() === 'Double Spaced,Indented,Both', 'paragraph style: ' + row('Paragraph style').options);
    check(row('Justification').options.join() === 'Non-justified,Justified,Justified+Hyphenated', 'justification: ' + row('Justification').options);
    const fonts = row('Font').options;
    check(fonts[0] === 'Browser Defaults: Serif,Sans Serif,Monospace', 'fonts start with Browser Defaults: ' + fonts[0]);
    check(await p.evaluate(() => document.querySelector('#mdbook-formatting-popup select').value) === 'Open Sans', 'the font starts as Open Sans');
    // 4. effects, computed from the page: sizes as Fimfiction applies them
    const set = (l, v) => p.evaluate(([l, v]) => { const r = [...document.querySelectorAll('#mdbook-formatting-popup .mf-row')].find(r => r.querySelector('.mf-label').textContent === l); const i = r.querySelector('input'); i.value = v; i.dispatchEvent(new Event('input', {bubbles: true})); }, [l, v]);
    const pick = (l, t) => p.evaluate(([l, t]) => { const r = [...document.querySelectorAll('#mdbook-formatting-popup .mf-row')].find(r => r.querySelector('.mf-label').textContent === l); [...r.querySelectorAll('button')].find(x => x.textContent.trim() === t).click(); }, [l, t]);
    const main = () => p.$eval('.content main', m => { const c = getComputedStyle(m); return {fs: parseFloat(c.fontSize), lh: parseFloat(c.lineHeight), mw: parseFloat(c.maxWidth), ta: c.textAlign, hy: c.hyphens}; });
    for (const [size, spacing, width] of [[0.9, 1, 0.9], [1, 1.8, 1.2], [2, 2, 2], [1.5, 1.4, 1.6]]) {
        await set('Font size', size); await set('Line spacing', spacing); await set('Page width', width);
        const m = await main();
        // Fimfiction: font-size = size rem; line-height = spacing em; max-width of the story container = 50 x size x width em (of 16px)
        check(Math.abs(m.fs - 16 * size) < 0.2 && Math.abs(m.lh - m.fs * spacing) < 0.3 && Math.abs(m.mw - 50 * size * width * 16) < 1.5, `size ${size}, spacing ${spacing}, width ${width}: font ${m.fs}px, line height ${m.lh.toFixed(1)}px, max width ${m.mw.toFixed(0)}px (expected ${(50 * size * width * 16).toFixed(0)})`);
    }
    await pick('Justification', 'Non-justified'); let m = await main(); check(m.ta !== 'justify' && m.hy === 'manual', `Non-justified: text-align ${m.ta}, hyphens ${m.hy}`);
    await pick('Justification', 'Justified'); m = await main(); check(m.ta === 'justify' && m.hy === 'manual', `Justified: text-align ${m.ta}, hyphens ${m.hy}`);
    await pick('Justification', 'Justified+Hyphenated'); m = await main(); check(m.ta === 'justify' && m.hy === 'auto', `Justified+Hyphenated: text-align ${m.ta}, hyphens ${m.hy}`);
    await b.close();
    process.exit(bad ? 1 : 0);
})();
