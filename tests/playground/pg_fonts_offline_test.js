// Do the fonts of the Formatting button work without the internet? (1) every request that is not to the book's own server is blocked;
// (2) after the page is loaded the network is cut: a font that was picked before keeps working, one not yet picked says what happens;
// (3) the built book opened from disk (file://).
// usage: node pg_fonts_offline_test.js http://localhost:8000/chapter_1.html [path to the built book folder for the file:// check]
const {chromium} = require('playwright');
const path = require('path');
(async () => {
    const url = process.argv[2];
    const origin = new URL(url).origin;
    const b = await chromium.launch();
    let bad = 0;
    const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
    const FONTS = ['Literata', 'Lora', 'Merriweather', 'Source Serif 4', 'Roboto', 'Inter', 'Atkinson Hyperlegible', 'Lexend', 'Source Code Pro', 'Roboto Mono'];
    const pick = async (p, f) => {
        await p.selectOption('#mdbook-formatting-popup select', {label: f});
        await p.waitForTimeout(500);
        return p.evaluate(f => ({
            used: getComputedStyle(document.querySelector('.content main p')).fontFamily.includes(f),
            faces: [...document.fonts].filter(x => x.family.replace(/"/g, '') === f && x.status === 'loaded').length,
            failed: [...document.fonts].filter(x => x.family.replace(/"/g, '') === f && x.status === 'error').length,
        }), f);
    };

    // 1. only the book's own server is reachable
    {
        const ctx = await b.newContext({viewport: {width: 1300, height: 800}});
        const blocked = [];
        await ctx.route(u => !u.href.startsWith(origin) && !/^(data|blob):/.test(u.href), r => { blocked.push(r.request().url()); r.abort(); });
        const p = await ctx.newPage();
        await p.goto(url);
        await p.waitForTimeout(800);
        await p.click('#mdbook-formatting-toggle');
        let ok = 0;
        for (const f of FONTS) { const r = await pick(p, f); if (r.used && r.faces >= 2 && !r.failed) ok++; else console.log('   ', f, JSON.stringify(r)); }
        check(ok === FONTS.length, `1. other sites blocked: ${ok}/${FONTS.length} fonts load from the book (blocked requests: ${blocked.length ? blocked.join(', ') : 'none'})`);
        await ctx.close();
    }
    // 2. the network goes away after the page is loaded
    {
        const ctx = await b.newContext({viewport: {width: 1300, height: 800}});
        const p = await ctx.newPage();
        await p.goto(url);
        await p.waitForTimeout(800);
        await p.click('#mdbook-formatting-toggle');
        const before = await pick(p, 'Lora');
        check(before.used && before.faces >= 2, '2. Lora picked while online: loaded');
        await ctx.setOffline(true);
        const again = await pick(p, 'Literata');   // not picked before: needs the server
        const lora = await pick(p, 'Lora');         // picked before: already in the page
        check(lora.used && lora.faces >= 2, '2. offline: a font that was already loaded keeps working');
        console.log(`    offline: a font not picked before: applied ${again.used}, faces loaded ${again.faces}, failed ${again.failed}  (it has to come from the book's server)`);
        // the saved choice and the layout survive; the fallback font is used if the file cannot be had
        const fam = await p.evaluate(() => getComputedStyle(document.querySelector('.content main p')).fontFamily);
        check(/Lora/.test(fam), '2. offline: the page keeps the font family setting (' + fam + ')');
        await ctx.close();
    }
    // 3. from disk
    if (process.argv[3]) {
        const ctx = await b.newContext({viewport: {width: 1300, height: 800}});
        const p = await ctx.newPage();
        const errs = [];
        p.on('pageerror', e => errs.push(e.message));
        await p.goto('file://' + path.resolve(process.argv[3], 'chapter_1.html'));
        await p.waitForTimeout(1000);
        await p.click('#mdbook-formatting-toggle');
        let ok = 0;
        const bad_ = [];
        for (const f of FONTS) { const r = await pick(p, f); if (r.used && r.faces >= 2 && !r.failed) ok++; else bad_.push(f + ' ' + JSON.stringify(r)); }
        check(ok === FONTS.length, `3. file:// (no server): ${ok}/${FONTS.length} fonts load` + (bad_.length ? ' (' + bad_.join('; ') + ')' : ''));
        await ctx.close();
    }
    await b.close();
    process.exit(bad ? 1 : 0);
})();
