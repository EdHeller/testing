// The Formatting button of the mdBook menu bar on a served book: popup, font list (Google Fonts that come with the book), every font loads
// from the book's own folder when picked, the credits link, the size slider.
// usage: node pg_formatting_test.js http://localhost:8000/chapter_1.html
const {chromium} = require('playwright');
(async () => {
    const b = await chromium.launch();
    const p = await b.newPage({viewport: {width: 1400, height: 900}});
    const errs = [];
    const external = [];
    p.on('pageerror', e => errs.push(e.message));
    p.on('response', r => { if (r.status() >= 400) errs.push(r.status() + ' ' + r.url()); });
    p.on('request', r => { if (!r.url().startsWith(new URL(process.argv[2]).origin) && !r.url().startsWith('data:')) external.push(r.url()); });
    await p.goto(process.argv[2]);
    await p.waitForTimeout(1500);
    let bad = 0;
    const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
    const btn = await p.$('#mdbook-formatting-toggle');
    check(!!btn, 'the button is in the menu bar');
    await btn.click();
    await p.waitForTimeout(500);
    const sel = await p.$('#mdbook-formatting-popup select');
    check(!!sel, 'the popup has the font dropdown');
    const groups = await sel.$$eval('optgroup', gs => gs.map(g => g.label + ': ' + [...g.querySelectorAll('option')].map(o => o.textContent).join(', ')));
    console.log(groups.join('\n'));
    const expected = ['Browser Defaults: Serif, Sans Serif, Monospace', 'Serif: Literata, Lora, Merriweather, Source Serif 4', 'Sans Serif: Open Sans, Roboto, Inter',
        'Easy reading: Atkinson Hyperlegible, Lexend', 'Monospace: Source Code Pro, Roboto Mono'];
    check(groups.join('|') === expected.join('|'), 'the font list is the Google Fonts list, in groups');
    check(!(await p.$('#mdbook-formatting-popup .mf-row:nth-child(3) select')), 'no colour option (colours are the book\'s themes)');
    for (const f of ['Literata', 'Lora', 'Merriweather', 'Source Serif 4', 'Roboto', 'Inter', 'Atkinson Hyperlegible', 'Lexend', 'Source Code Pro', 'Roboto Mono']) {
        await sel.selectOption({label: f});
        await p.waitForTimeout(600);
        const r = await p.evaluate(f => ({
            used: getComputedStyle(document.querySelector('.content main p')).fontFamily,
            loaded: [...document.fonts].filter(x => x.family.replace(/"/g, '') === f && x.status === 'loaded').map(x => x.weight + ' ' + x.style),
        }), f);
        check(r.used.includes(f) && r.loaded.length >= 2, `${f}: applied, ${r.loaded.length} faces loaded (${[...new Set(r.loaded)].join(', ')})`);
    }
    // Open Sans is mdBook's own font
    await sel.selectOption({label: 'Open Sans'});
    check(await p.evaluate(() => getComputedStyle(document.querySelector('.content main p')).fontFamily.includes('Open Sans')), 'Open Sans (the book\'s font) applies');
    // the credits
    const link = await p.$('#mdbook-formatting-popup .mf-credits');
    check(!!link, 'the popup has a credits link: ' + (link ? await link.textContent() : ''));
    if (link) {
        const url = new URL(await link.getAttribute('href'), p.url()).href;
        const text = await (await p.request.get(url)).text();
        const names = ['Literata', 'Lora', 'Merriweather', 'Source Serif 4', 'Roboto', 'Inter', 'Atkinson Hyperlegible', 'Lexend', 'Source Code Pro', 'Roboto Mono'];
        check(/Google Fonts/.test(text) && /SIL Open Font License/.test(text) && names.every(n => text.includes(n + '\n  Copyright')), 'the credits file names Google Fonts, the license, and gives the copyright notice of every font');
        const lic = await Promise.all(['literata', 'lora', 'merriweather', 'source-serif-4', 'roboto', 'inter', 'atkinson-hyperlegible', 'lexend', 'source-code-pro', 'roboto-mono'].map(async f => (await p.request.get(new URL('OFL-' + f + '.txt', url).href)).text()));
        check(lic.every(t => /^Copyright/.test(t) && /SIL OPEN FONT LICENSE Version 1\.1/.test(t)), 'each font has its own license file with its copyright line and the full OFL 1.1');
    }
    const size = await p.$('#mdbook-formatting-popup input[type=range]');
    const before = await p.evaluate(() => getComputedStyle(document.querySelector('.content main')).fontSize);
    await size.evaluate(e => { e.value = e.max; e.dispatchEvent(new Event('input', {bubbles: true})); });
    const after = await p.evaluate(() => getComputedStyle(document.querySelector('.content main')).fontSize);
    check(before === '16px' && after === '32px', `font size slider: ${before} -> ${after}`);
    check(external.length === 0, 'nothing is loaded from other sites ' + JSON.stringify(external));
    check(errs.length === 0, 'no errors ' + JSON.stringify(errs));
    await b.close();
    process.exit(bad ? 1 : 0);
})();
