// A block of the mdBook drop-in picks its optimization level with a class (O0 ... Oz) or data-opt. A plain C `inline` function (no static) is only
// inlined when the optimizer runs: it links at the default -O2 and fails to link at -O0, so that tells which level was used.
// usage: node pg_opt_test.js http://localhost:8000/features.html
const {chromium} = require('playwright');
(async () => {
    const b = await chromium.launch();
    const p = await b.newPage({viewport: {width: 1300, height: 900}});
    await p.goto(process.argv[2]);
    await p.waitForSelector('.wc-block');
    let bad = 0;
    const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
    const PLAIN = '#include <stdio.h>\ninline int square(int x) { return x * x; }\nint main(void) { volatile int v = 6; printf("%d\\n", square(v)); }';
    const run = async (src, attrs) => {
        await p.evaluate(([src, attrs]) => {
            const pre = document.createElement('pre');
            const code = document.createElement('code');
            code.className = 'language-c' + (attrs.cls ? ' ' + attrs.cls : '');
            if (attrs.opt) code.dataset.opt = attrs.opt;
            code.textContent = src;
            pre.append(code);
            document.querySelector('main').append(pre);
            window.WasmClangEmbed.init();
        }, [src, attrs]);
        const blk = (await p.$$('.wc-block')).pop();
        await blk.hover();
        await blk.$$eval('.wc-bar button', bs => bs.find(x => x.textContent.includes('Run')).click());
        await p.waitForFunction(el => { const o = el.querySelector('.wc-out'); return o && !o.hidden && !/Compiling|Loading/.test(o.textContent) && o.textContent.trim() && el.querySelector('.wc-stop').hidden; }, blk, {timeout: 240000});
        return blk.$eval('.wc-out', o => o.textContent);
    };
    let out = await run(PLAIN, {});
    check(out === '36\n', 'default (O2): the plain inline function is inlined and the program runs: ' + JSON.stringify(out));
    out = await run(PLAIN, {cls: 'O0'});
    check(/undefined symbol/.test(out) || /error/.test(out), 'class O0: no inlining, so the link fails: ' + JSON.stringify(out.split('\n')[0]));
    out = await run(PLAIN, {opt: '0'});
    check(/undefined symbol/.test(out) || /error/.test(out), 'data-opt="0": the same');
    out = await run(PLAIN, {cls: 'O3'});
    check(out === '36\n', 'class O3: runs: ' + JSON.stringify(out));
    out = await run(PLAIN, {cls: 'Os'});
    check(out === '36\n', 'class Os: runs: ' + JSON.stringify(out));
    out = await run(PLAIN.replace('inline int square(int x) { return x * x; }', 'inline int square(int x) { return x * x; }\nextern int square(int x);'), {cls: 'O0'});
    check(out === '36\n', 'at O0 the extern declaration next to the inline definition makes it link: ' + JSON.stringify(out));
    out = await run(PLAIN.replace('inline int', 'static inline int'), {cls: 'O0'});
    check(out === '36\n', 'static inline works at O0: ' + JSON.stringify(out));
    await b.close();
    process.exit(bad ? 1 : 0);
})();
