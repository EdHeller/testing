// Line numbers of the code blocks, with the hidden lines.
// usage: node pg_line_numbers_test.js <url of features.html> on|off
//   on:  the book has [output.html.playground] line-numbers = true  (mdBook then sets window.playground_line_numbers)
//   off: it does not: no numbers on the page
const {chromium} = require('playwright');
(async () => {
    const [url, mode] = process.argv.slice(2);
    const b = await chromium.launch();
    const p = await b.newPage({viewport: {width: 1300, height: 1000}});
    await p.goto(url);
    await p.waitForSelector('.wc-block');
    let bad = 0;
    const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
    // the numbers as drawn: the ::before of each visible line
    const numbers = blk => blk.$$eval('code .wc-line', ls => ls.filter(l => l.offsetParent !== null && getComputedStyle(l.closest('.boring') || l).display !== 'none')
        .map(l => getComputedStyle(l, '::before').content.replace(/^"|"$/g, '')));
    const first = (await p.$$('.wc-block'))[0];
    const eye = async () => { await first.hover(); await first.$eval('.wc-eye', e => e.click()); await p.waitForTimeout(150); };
    const button = async t => { await first.hover(); await first.$$eval('.wc-bar button', (bs, t) => bs.find(x => x.textContent.includes(t)).click(), t); await p.waitForTimeout(150); };

    if (mode === 'off') {
        check(await p.evaluate(() => window.playground_line_numbers !== true), 'the book does not ask for line numbers');
        const n = await first.$$eval('code .wc-line', ls => ls.map(l => getComputedStyle(l, '::before').content));
        check(n.every(c => c === 'none' || c === 'normal' || c === '""'), 'no numbers are drawn: ' + JSON.stringify(n));
        await b.close();
        process.exit(bad ? 1 : 0);
    }
    check(await p.evaluate(() => window.playground_line_numbers === true), 'mdBook set playground_line_numbers from book.toml');
    // block 1: program lines 1-6, only line 4 (puts) is visible
    let n = await numbers(first);
    check(n.join() === '1', 'hidden lines hidden: the one line on the page is number ' + n.join());
    await eye();
    n = await numbers(first);
    check(n.join() === '1,2,3,4,5,6', 'hidden lines shown: all lines are numbered as the compiler does: ' + n.join());
    // a block with //@ settings: they have no number
    const withSettings = (await p.$$('.wc-block'))[1];
    await withSettings.hover();
    await withSettings.$eval('.wc-eye', e => e.click());
    n = await numbers(withSettings);
    const text = await withSettings.$eval('code', c => [...c.querySelectorAll('.wc-line')].map(l => l.textContent));
    const settingsNumbered = text.map((t, i) => /^\/\/@/.test(t) && n[i] !== '');
    check(text.some(t => /^\/\/@/.test(t)) && !settingsNumbered.some(Boolean), `the //@ lines of a block are not numbered (${text.filter(t => /^\/\/@/.test(t)).length} of them)`);
    const prog = n.filter(x => x !== '').map(Number);
    check(prog.every((x, i) => x === i + 1), 'and the other lines count 1, 2, 3 ... without them: ' + prog.join());
    await withSettings.$eval('.wc-eye', e => e.click());
    await eye(); // block 1 hidden again
    // the editor
    await button('Edit');
    const en = () => first.$$eval('.wc-edit-back .wc-line', ls => ls.map(l => getComputedStyle(l, '::before').content.replace(/^"|"$/g, '')));
    check((await en()).join() === '1', 'editor, lines hidden: numbered 1: ' + (await en()).join());
    await eye();
    check((await en()).join() === '1,2,3,4,5,6', 'editor, lines shown: ' + (await en()).join());
    const pads = await first.$eval('.wc-editor', e => [getComputedStyle(e.querySelector('textarea')).paddingLeft, getComputedStyle(e.querySelector('.wc-edit-back')).paddingLeft, getComputedStyle(e.querySelector('textarea')).paddingTop === getComputedStyle(e.querySelector('.wc-edit-back')).paddingTop]);
    check(pads[0] === pads[1] && parseFloat(pads[0]) > 30 && pads[2], `the text box and its colour layer leave the same room for the numbers (${pads[0]})`);
    // numbers stay next to their lines: left of the text
    const place = await first.$eval('.wc-editor', e => { const code = e.querySelector('.wc-edit-back code'); return code.getBoundingClientRect().left - e.getBoundingClientRect().left; });
    check(place > 30, `the code starts ${place.toFixed(0)}px from the left edge of the editor, room for the numbers`);
    await first.$eval('textarea', t => { t.value = t.value + '\n// more\n// and more'; t.dispatchEvent(new Event('input')); });
    check((await en()).length === 8 && (await en()).at(-1) === '8', 'a new line gets the next number: ' + (await en()).join());
    await button('Reset');
    await eye();
    await first.$eval('textarea', t => t.blur());
    // compiler messages in the numbers of the page
    const add = async (src) => {
        await p.evaluate(src => {
            const pre = document.createElement('pre');
            const code = document.createElement('code');
            code.className = 'language-c';
            code.textContent = src;
            pre.append(code);
            document.querySelector('main').append(pre);
            window.WasmClangEmbed.init();
        }, src);
        return (await p.$$('.wc-block')).pop();
    };
    const run = async blk => {
        await blk.hover();
        await blk.$$eval('.wc-bar button', bs => bs.find(x => x.textContent.includes('Run')).click());
        await p.waitForFunction(el => { const o = el.querySelector('.wc-out'); return o && !o.hidden && !/Compiling|Loading/.test(o.textContent) && o.textContent.trim() && el.querySelector('.wc-stop').hidden; }, blk, {timeout: 240000});
        return blk.$eval('.wc-out', o => o.textContent);
    };
    const src = '//~ #include <stdio.h>\n//~\n//~ int main(void) {\n    puts("fine");\n    int x = undefined_name;\n//~     return 0;\n//~ }';
    const blk = await add(src);
    let msg = await run(blk);
    check(/main\.c:2:13: error/.test(msg) && /^\s*2 \| +int x = undefined_name;/m.test(msg), 'error in a visible line, lines hidden: the message says line 2, as on the page: ' + msg.split('\n')[0]);
    check(!/Error: process exited/.test(msg), 'no stray "Error: process exited" line');
    await blk.hover();
    await blk.$eval('.wc-eye', e => e.click());
    msg = await run(blk);
    check(/main\.c:5:13: error/.test(msg) && /^\s*5 \| +int x = undefined_name;/m.test(msg), 'the same, lines shown: line 5, as numbered on the page then: ' + msg.split('\n')[0]);
    const blk2 = await add('//~ #include <stdio.h>\n//~ int main(void) { int hidden_error = nope;\n    puts("fine");\n//~     return 0;\n//~ }');
    msg = await run(blk2);
    check(/main\.c:\(hidden line 2\):\d+: error/.test(msg) && /^\s*~ \|/m.test(msg), 'error in a hidden line, lines hidden: says so: ' + msg.split('\n')[0]);
    await b.close();
    process.exit(bad ? 1 : 0);
})();
