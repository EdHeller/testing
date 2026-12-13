// The layout of the playground: one icon in the activity bar (it shows and hides the whole side bar), Run and Stop at the top right in the row of
// the file tabs, the theme button at the top right of the title bar; everything that was in the activity bar is still reachable.
const {start, check, summary, here, path} = require('./pg2_lib.js');
(async () => {
    const t = await start(process.env.PG_SITE || path.join(here, '..', '..'));   // PG_SITE: a site folder (a git checkout lacks sysroot-wasi-eh.tar.xz, which C++ exceptions need)
    const p = t.page;
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 120000});
    const box = sel => p.$eval(sel, e => { const r = e.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height, r: r.right, b: r.bottom}; });
    const vw = p.viewportSize().width;
    // the activity bar
    const buttons = await p.$$eval('#activitybar button', bs => bs.map(b => b.id));
    check(buttons.join() === 'abExplorer', 'the activity bar has only the top icon: ' + buttons.join());
    const side = () => p.evaluate(() => ({files: !document.getElementById('filesPanel').classList.contains('hidden'), split: !document.getElementById('splitV').hidden, w: document.getElementById('filesPanel').getBoundingClientRect().width}));
    let s = await side();
    check(s.files && s.split && s.w > 100, 'the side bar starts open (' + Math.round(s.w) + 'px)');
    const sections = await p.evaluate(() => ({explorer: document.getElementById('viewExplorer').getBoundingClientRect().height > 0, run: document.getElementById('viewRun').getBoundingClientRect().height > 0}));
    check(sections.explorer && sections.run, 'the side bar holds the file explorer and the run and build options');
    await p.click('#abExplorer');
    s = await side();
    check(!s.files && !s.split && s.w === 0, 'the icon hides the file system and the other side parts');
    check(await p.$eval('#abExplorer', e => !e.classList.contains('active')), 'the icon shows that the side bar is hidden');
    const edit1 = await box('#editorWrap');
    check(edit1.x < 80, 'the editor takes the room (starts at ' + Math.round(edit1.x) + 'px)');
    await p.click('#abExplorer');
    s = await side();
    check(s.files && s.split, 'and the icon brings it back');
    // Run and Stop: top right, in the row of the tabs
    const tabrow = await box('#tabrow');
    const run = await box('#run');
    check(run.r > tabrow.r - 80 && run.y >= tabrow.y && run.b <= tabrow.b, `Run is at the top right of the editor, in the tab row (right edge ${Math.round(run.r)} of ${Math.round(tabrow.r)}, y ${Math.round(run.y)})`);
    check(run.x > vw / 2, 'and in the right half of the window');
    check(await p.$eval('#stop', e => e.hidden), 'Stop is hidden until a program runs');
    // theme button
    const theme = await box('#themeBtn');
    const title = await box('#titlebar');
    check(theme.r > vw - 60 && theme.y >= title.y && theme.b <= title.b, 'the theme button is at the top right of the title bar');
    const before = await p.evaluate(() => document.documentElement.dataset.theme);
    await p.click('#themeBtn');
    check(await p.evaluate(() => document.documentElement.dataset.theme) !== before, 'it still switches dark and light');
    await p.click('#themeBtn');
    // run a program: Stop shows while it runs
    await p.click('#run');
    await p.waitForFunction(() => !document.getElementById('run').disabled && /letters|failed/.test(document.getElementById('output').textContent + document.getElementById('diagnostics').textContent), null, {timeout: 240000});
    check(/wasm has 4 letters/.test(await p.$eval('#output', e => e.textContent)), 'Run works from its new place: ' + JSON.stringify((await p.$eval('#output', e => e.textContent)).slice(0, 60)));
    await p.keyboard.press('Escape');
    // what the activity bar used to offer
    await p.click('#sbProblems');
    check(await p.$eval('#tabProblems', e => e.classList.contains('active')), 'Problems: from the status bar');
    await p.keyboard.press('Control+Shift+P');
    check(await p.$eval('#palette', e => !e.hidden), 'Command palette: Ctrl+Shift+P');
    await p.keyboard.press('Escape');
    await p.click('#abExplorer');
    await p.click('#sbTarget');
    s = await side();
    check(s.files && await p.evaluate(() => document.activeElement.id) === 'target', 'Build options: the status bar target opens the side bar at "Build for"');
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    await p.screenshot({path: '/tmp/layout.png'});
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
