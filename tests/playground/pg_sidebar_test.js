// A short window: the Explorer and Run and Build titles do not overlap, the file list keeps some height, and every Run control can be reached.
// usage: node pg_sidebar_test.js <site folder>
const {start, check, summary} = require('./pg2_lib.js');
(async () => {
    const t = await start(process.argv[2]);
    const p = t.page;
    for (const h of [420, 560, 800]) {
        await p.setViewportSize({width: 1200, height: h});
        await p.goto(t.url + '/index.html');
        await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
        const r = await p.evaluate(() => {
            const box = s => { const e = document.querySelector(s); const b = e.getBoundingClientRect(); return {top: b.top, bottom: b.bottom, h: b.height}; };
            const ex = box('#viewExplorer .panel-title'), run = box('#viewRun .panel-title'), list = box('#fileList'), panel = box('#filesPanel');
            const runview = document.querySelector('#viewRun .runview');
            const last = document.querySelector('#viewRun .runview').lastElementChild;
            runview.scrollTop = runview.scrollHeight;
            const lb = last.getBoundingClientRect(), rv = runview.getBoundingClientRect();
            return {ex, run, list, panel, titlesOverlap: ex.bottom > run.top + 0.5, listH: list.h, lastReachable: lb.bottom <= rv.bottom + 1, runBottom: run.bottom <= panel.bottom};
        });
        console.log('   height', h, JSON.stringify({listH: r.listH, overlap: r.titlesOverlap, reach: r.lastReachable}));
        check(!r.titlesOverlap, `window ${h}px: the two titles do not overlap`);
        check(r.listH >= 50, `window ${h}px: the file list keeps ${Math.round(r.listH)}px`);
        check(r.lastReachable && r.runBottom, `window ${h}px: the last Run and Build control can be scrolled to`);
        if (h === 560) await p.screenshot({path: '/tmp/sidebar560.png', clip: {x: 0, y: 0, width: 300, height: 560}});
    }
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
