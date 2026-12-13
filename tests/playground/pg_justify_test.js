// Justification (Non-justified / Justified / Justified+Hyphenated) together with page widths, through the Formatting popup.
// Looks at the real lines of the paragraphs: justified lines end at the right edge of the column, non-justified ones are ragged.
// usage: node pg_justify_test.js http://localhost:8000/paragraphs.html
const {chromium} = require('playwright');
(async () => {
    const b = await chromium.launch();
    let bad = 0;
    const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
    for (const viewport of [{width: 1800, height: 1000}, {width: 700, height: 1000}]) {
        const p = await b.newPage({viewport});
        await p.goto(process.argv[2]);
        await p.waitForTimeout(800);
        const button = (label, text) => p.evaluate(([l, t]) => {
            const row = [...document.querySelectorAll('#mdbook-formatting-popup .mf-row')].find(r => r.querySelector('.mf-label').textContent.toLowerCase() === l);
            [...row.querySelectorAll('button')].find(x => x.textContent.trim() === t).click();
        }, [label, text]);
        const slider = (label, v) => p.evaluate(([l, v]) => {
            const row = [...document.querySelectorAll('#mdbook-formatting-popup .mf-row')].find(r => r.querySelector('.mf-label').textContent.toLowerCase() === l);
            const i = row.querySelector('input');
            i.value = v;
            i.dispatchEvent(new Event('input', {bubbles: true}));
        }, [label, v]);
        await p.click('#mdbook-formatting-toggle');
        await p.evaluate(() => [...document.querySelectorAll('#mdbook-formatting-popup button')].find(x => /reset/i.test(x.textContent)).click());
        // For the first long paragraph: its column width and, for each line but the last, how far the line's text ends from the column's right edge.
        const lines = () => p.evaluate(() => {
            const para = [...document.querySelectorAll('.content main p')].find(x => x.textContent.length > 250);
            const box = para.getBoundingClientRect();
            const range = document.createRange();
            range.selectNodeContents(para);
            const rows = new Map();
            for (const r of range.getClientRects()) {
                if (r.width < 1) continue;
                const k = Math.round(r.top / 4);
                const old = rows.get(k) || {left: 1e9, right: -1e9};
                rows.set(k, {left: Math.min(old.left, r.left), right: Math.max(old.right, r.right)});
            }
            const rs = [...rows.values()].sort((a, b) => a.left - b.left || a.right - b.right);
            const gaps = [...rows.entries()].sort((a, b) => a[0] - b[0]).map(e => box.right - e[1].right);
            const cs = getComputedStyle(para);
            return {width: box.width, count: gaps.length, gaps: gaps.slice(0, -1), align: cs.textAlign, hyphens: cs.hyphens, lang: document.documentElement.lang, em: parseFloat(cs.fontSize)};
        });
        for (const [slid, em] of [[0.9, 45], [1.2, 60], [1.6, 80], [2.0, 100]]) {
            await slider('page width', slid);
            for (const mode of ['Non-justified', 'Justified', 'Justified+Hyphenated']) {
                await button('justification', mode);
                await p.waitForTimeout(150);
                const r = await lines();
                const tag = `${viewport.width}px window, ${em}em, ${mode}`;
                if (r.count < 2) { check(false, tag + ': paragraph has only ' + r.count + ' line(s)'); continue; }
                if (mode === 'Non-justified') {
                    check(r.align !== 'justify' && r.gaps.some(g => g > 3), `${tag}: ragged right (text-align ${r.align}, line ends ${r.gaps.map(g => Math.round(g)).join(',')} px short of the edge)`);
                } else {
                    check(r.align === 'justify' && r.gaps.every(g => Math.abs(g) < 2), `${tag}: every line but the last reaches the edge (text-align ${r.align}, ${r.count} lines, gaps ${r.gaps.map(g => g.toFixed(1)).join(',')})`);
                    if (mode === 'Justified+Hyphenated') check(r.hyphens === 'auto' && !!r.lang, `${tag}: hyphens: ${r.hyphens} (page language "${r.lang}")`);
                    else check(r.hyphens !== 'auto', `${tag}: no automatic hyphens (${r.hyphens})`);
                }
            }
        }
        // the choice survives a reload together with the width
        await p.reload();
        await p.waitForTimeout(600);
        const after = await lines();
        check(after.align === 'justify' && Math.abs(after.width - 100 * after.em) < 2 || after.width < 100 * after.em, `${viewport.width}px window: after a reload the choice is still applied (${after.align}, ${Math.round(after.width)}px wide)`);
        await p.close();
    }
    await b.close();
    process.exit(bad ? 1 : 0);
})();
