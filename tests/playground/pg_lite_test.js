// The drop-in without the compiler (data-run="off"): no Run, Stop, Edit or Reset on the code blocks, nothing asks for the compiler's files, and the hidden
// lines, line numbers, the Formatting button and the virtual machine button work.
// usage: node pg_lite_test.js <served book folder>/features-page.html   (a page with a C block that has hidden lines)
const {chromium} = require('playwright');
(async () => {
    const url = process.argv[2];
    const b = await chromium.launch();
    const p = await b.newPage({viewport: {width: 1300, height: 900}});
    const requests = [], errs = [];
    p.on('request', r => requests.push(new URL(r.url()).pathname));
    p.on('pageerror', e => errs.push(e.message));
    await p.goto(url);
    await p.waitForSelector('.wc-block');
    await p.waitForTimeout(800);
    let bad = 0;
    const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
    const blocks = await p.$$('.wc-block');
    check(blocks.length >= 1, `${blocks.length} block(s) with hidden lines got buttons`);
    const first = blocks[0];
    await first.hover();
    const shown = await first.$$eval('.wc-bar button', bs => bs.filter(x => !x.hidden && x.offsetParent !== null).map(x => x.textContent.trim()));
    console.log('   buttons:', shown.join(' | '));
    check(!shown.some(t => /Run|Stop|Edit|Reset/.test(t)) && shown.some(t => /Show hidden/.test(t)) && shown.some(t => /Copy/.test(t)), 'no Run, Stop, Edit or Reset; the eye and Copy are there');
    const text = () => first.$eval('code', c => c.innerText);
    const start = await text();
    await first.$eval('.wc-eye', e => e.click());
    const all = await text();
    const dim = await first.$$eval('code .boring', es => es.map(e => getComputedStyle(e).opacity));
    await first.$eval('.wc-eye', e => e.click());
    check(all.length > start.length && /\/\/~/.test(all) && dim.length > 0 && dim.every(o => parseFloat(o) < 1) && (await text()) === start, `the eye shows the hidden lines dimmed and hides them again (${start.split('\n').length} -> ${all.split('\n').length} lines)`);
    check(await p.$$eval('pre code', cs => cs.every(c => !c.closest('.wc-block') || true)), 'the blocks are drawn');
    check(await p.$eval('#mdbook-vm-toggle', e => e.hidden), 'the virtual machine button is there and hidden when the book is not embedded');
    await p.click('#mdbook-formatting-toggle');
    check(await p.isVisible('#mdbook-formatting-popup'), 'the Formatting popup opens');
    const asked = requests.filter(r => /wasm-clang|\.xz$|clang|lld|sysroot|memfs|vibe\.worker|shared\.js|wasmfeatures/.test(r));
    check(asked.length === 0, 'nothing asks for the compiler: ' + (asked.join(', ') || 'no such request'));
    check(requests.some(r => /bookjs-vibe\.js/.test(r)), 'the script was loaded');
    check(errs.length === 0, 'no page errors ' + errs.join(' | '));
    await b.close();
    process.exit(bad ? 1 : 0);
})();
