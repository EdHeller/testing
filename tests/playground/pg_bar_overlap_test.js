// The button bar of a runnable block must not sit on top of mdBook's own buttons in the corner of the block (its copy-to-clipboard button).
// usage: node pg_bar_overlap_test.js http://localhost:8000/features.html
const {chromium} = require('playwright');
(async () => {
    const b = await chromium.launch();
    let bad = 0;
    const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) bad++; };
    for (const width of [1300, 700, 400]) {
        const p = await b.newPage({viewport: {width, height: 800}});
        await p.goto(process.argv[2]);
        await p.waitForSelector('.wc-block');
        const blocks = await p.$$('.wc-block');
        let worst = 0;
        let count = 0;
        for (const blk of blocks) {
            await blk.hover();
            const r = await blk.evaluate(el => {
                const bar = el.querySelector('.wc-bar').getBoundingClientRect();
                const own = [...el.querySelectorAll('pre > .buttons, .buttons')].filter(x => !x.closest('.wc-bar'));
                const boxes = own.map(x => x.getBoundingClientRect()).filter(x => x.width > 0);
                const overlap = boxes.map(x => Math.max(0, Math.min(bar.right, x.right) - Math.max(bar.left, x.left)) * Math.max(0, Math.min(bar.bottom, x.bottom) - Math.max(bar.top, x.top)));
                const wrap = el.getBoundingClientRect();
                return {overlap: Math.max(0, ...overlap), boxes: boxes.length, barLeft: bar.left - wrap.left, barRight: wrap.right - bar.right, wrapWidth: wrap.width, barWidth: bar.width};
            });
            worst = Math.max(worst, r.overlap);
            count += r.boxes;
        }
        check(worst === 0, `${width}px window: the bar does not overlap mdBook's buttons (${count} of its buttons checked, worst overlap ${worst.toFixed(0)} px²)`);
        await p.close();
    }
    await b.close();
    process.exit(bad ? 1 : 0);
})();
