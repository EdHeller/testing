// The eye button of a code block: it shows the hidden lines (//~ ) and settings (//@ ) dimmed, as mdBook shows the hidden lines of a Rust block,
// and hides them again; its label says what the next click does, with mdBook's own eye icons. It also works while the block is being edited:
// the editor shows the program without the hidden lines or with them (dimmed), edits are kept when the lines are hidden again, and the hidden
// lines stay in the right places so the program still builds and runs.
// usage: node pg_hidden_toggle_test.js http://localhost:8000/features.html
const {chromium} = require('playwright');
(async () => {
    const b = await chromium.launch();
    const p = await b.newPage({viewport: {width: 1300, height: 900}});
    await p.goto(process.argv[2]);
    await p.waitForSelector('.wc-block');
    let bad = 0;
    const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
    const blocks = await p.$$('.wc-block');
    let tested = 0;
    for (const blk of blocks) {
        const has_eye = await blk.$eval('.wc-eye', e => !e.hidden).catch(() => false);
        if (!has_eye) {
            continue;
        }
        tested++;
        const shown_text = () => blk.$eval('code', c => c.innerText);
        const label = () => blk.$eval('.wc-eye', e => e.textContent.trim() + ' | ' + e.title + ' | pressed=' + e.getAttribute('aria-pressed') + ' | icon=' + (e.querySelector('svg') ? e.querySelector('svg').getAttribute('viewBox') : 'none'));
        const click = async () => {
            await blk.hover();
            await blk.$eval('.wc-eye', e => e.click());
            await p.waitForTimeout(150);
        };
        const start = await shown_text();
        const l0 = await label();
        await click();
        const shown = await shown_text();
        const l1 = await label();
        const dim = await blk.$$eval('code .boring', els => els.map(e => getComputedStyle(e).opacity));
        await click();
        const hidden = await shown_text();
        const l2 = await label();
        await click();
        const shown_again = await shown_text();
        check(shown.length > start.length && /\/\/[~@]/.test(shown), `block ${tested}: the first click shows the hidden lines (${start.split('\n').length} -> ${shown.split('\n').length} lines)`);
        check(dim.length > 0 && dim.every(o => parseFloat(o) < 1), `block ${tested}: the hidden lines are dimmed when shown (${dim.length} lines, opacity ${[...new Set(dim)].join()})`);
        check(hidden === start, `block ${tested}: the second click hides them again (${hidden.split('\n').length} lines)`);
        check(shown_again === shown, `block ${tested}: the third click shows them again`);
        check(/icon=0 0 576 512$/.test(l0) && /icon=0 0 640 512$/.test(l1) && /icon=0 0 576 512$/.test(l2) && !/\p{Extended_Pictographic}/u.test(l0 + l1), `block ${tested}: mdBook's eye / crossed-out eye icons, no emoji`);
        check(l0 !== l1 && l0 === l2 && /Show/.test(l0) && /Hide/.test(l1), `block ${tested}: the button says what the next click does: "${l0.split(' | ')[0]}" -> "${l1.split(' | ')[0]}" -> "${l2.split(' | ')[0]}"`);
        await click(); // back to hidden for the next block
    }
    check(tested > 0, `${tested} block(s) with hidden lines tested`);

    // Editing. Block 1 of features.md: the page shows only puts("only this line shows"); the program has #include and main around it.
    const first = (await p.$$('.wc-block'))[0];
    const button = async text => { await first.hover(); await first.$$eval('.wc-bar button', (bs, t) => bs.find(x => x.textContent.includes(t)).click(), text); await p.waitForTimeout(150); };
    const out = async () => {
        await button('Run');
        await p.waitForFunction(() => { const o = document.querySelector('.wc-block .wc-out'); return o && !o.hidden && !/Compiling|Loading/.test(o.textContent) && o.textContent.trim() && document.querySelector('.wc-block .wc-stop').hidden; }, null, {timeout: 240000});
        return first.$eval('.wc-out', o => o.textContent);
    };
    const ta = () => first.$eval('textarea', t => t.value);
    const set_ta = v => first.$eval('textarea', (t, v) => { t.value = v; t.dispatchEvent(new Event('input')); }, v);
    const eye = async () => { await first.hover(); await first.$eval('.wc-eye', e => e.click()); await p.waitForTimeout(150); };
    await button('Edit');
    const e1 = await ta();
    check(!/\/\/~/.test(e1) && /puts/.test(e1) && e1.split('\n').length === 1, 'editing while the lines are hidden: the editor has only the visible line: ' + JSON.stringify(e1));
    check(await first.$eval('.wc-eye', e => !e.disabled), 'the eye button works while editing');
    await set_ta('    puts("edited ü 日本");');
    await eye();
    const e2 = await ta();
    check(/\/\/~ #include/.test(e2) && /edited/.test(e2) && /\/\/~ \}/.test(e2) && e2.indexOf('//~ #include') < e2.indexOf('edited') && e2.indexOf('edited') < e2.indexOf('return 0'), 'show the lines after editing: the edit is kept and the hidden lines are around it, in order');
    const backdrop = await first.$eval('.wc-edit-back', e => ({boring: e.querySelectorAll('.boring').length, op: [...e.querySelectorAll('.boring')].map(x => getComputedStyle(x).opacity)[0], text: e.innerText.replace(/\n+$/, '')}));
    check(backdrop.boring >= 4 && parseFloat(backdrop.op) < 1, `in the editor the hidden lines are dimmed (${backdrop.boring} lines, opacity ${backdrop.op})`);
    check(backdrop.text === e2, 'the colour layer under the editor has exactly the editor\'s text');
    const hl = await first.$eval('.wc-edit-back', e => e.querySelectorAll('[class^="hljs-"]').length);
    check(hl > 0, `the code in the editor is highlighted (${hl} highlighted pieces)`);
    // the two layers line up: same height of text
    const geo = await first.$eval('.wc-editor', el => ({ta: el.querySelector('textarea').scrollHeight, back: el.querySelector('.wc-edit-back code').getBoundingClientRect().height, line: parseFloat(getComputedStyle(el.querySelector('textarea')).lineHeight)}));
    check(Math.abs(geo.back - (geo.ta - 2 * 0.75 * 14.4)) < geo.line * 1.5, `the colour layer and the text box have the same height (${geo.back.toFixed(0)}px of text, box scroll height ${geo.ta}px)`);
    // type in the middle while everything is shown, then hide
    await set_ta(e2.replace('edited', 'again edited'));
    await eye();
    const e3 = await ta();
    check(!/\/\/~/.test(e3) && /again edited/.test(e3), 'hide the lines after editing: the editor goes back to the visible lines, with the edit kept: ' + JSON.stringify(e3));
    // an edit made while the lines are hidden: more lines, a changed line; run it
    await set_ta('    puts("one");\n    puts("two é");');
    const printed = await out();
    check(printed === 'one\ntwo é\n', 'the program with the hidden lines still builds and runs after the edit: ' + JSON.stringify(printed));
    await eye();
    const e4 = await ta();
    check(e4.indexOf('//~ #include') < e4.indexOf('puts("one")') && e4.indexOf('puts("two') < e4.indexOf('return 0'), 'and showing them again, the hidden lines are still around the new lines');
    // Reset
    await button('Reset');
    const e5 = await ta();
    check(/\/\/~ #include/.test(e5) && /only this line shows/.test(e5), 'Reset brings back the original, with the hidden lines as shown');
    await eye();
    check(!/\/\/~/.test(await ta()) && /only this line shows/.test(await ta()), 'and hides them again');
    await b.close();
    process.exit(bad ? 1 : 0);
})();
