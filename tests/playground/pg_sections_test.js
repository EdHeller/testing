// The Run and Build options are in sections that fold (and remember it); the Explorer and the sections still fit short windows; on a phone the side
// bar is a drawer, nothing runs off the screen sideways, and the controls are big enough to touch.
// usage: node pg_sections_test.js <site folder>
const {start, check, summary} = require('./pg2_lib.js');
(async () => {
    const t = await start(process.argv[2], {foldedSections: true});
    const p = t.page;
    await p.setViewportSize({width: 1200, height: 700});
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 120000});
    const open = () => p.evaluate(() => Object.fromEntries([...document.querySelectorAll('details.rsec')].map(d => [d.id, d.open])));
    let s = await open();
    check(s.secBuild === true && s.secCheck === false && s.secHelp === false && s.secFormat === false, 'Build and run is open, the others are folded: ' + JSON.stringify(s));
    check(await p.evaluate(() => !document.getElementById('analyze').checkVisibility() && !document.getElementById('tidy').checkVisibility()), 'the checks are hidden while their section is folded');
    await p.click('#secCheck > summary');
    check(await p.evaluate(() => document.getElementById('analyze').checkVisibility() && document.getElementById('tidy').checkVisibility()), 'opening Check the code shows Analyze and Tidy');
    check(await p.evaluate(() => ['target', 'build', 'wasm3', 'exceptions', 'debugging', 'hardening', 'warnings', 'liveCheck', 'liveStrict', 'lint', 'analyze', 'tidy', 'tidyChecks', 'analyzerSet', 'codeHelp', 'paramHints', 'refLens', 'clangHelp', 'typeHints', 'fmtStyle', 'formatBtn', 'formatOnSave', 'sample'].every(id => document.getElementById(id) && document.getElementById(id).closest('details.rsec'))), 'every control is in a section');
    // remembered
    await p.reload();
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    s = await open();
    check(s.secCheck === true, 'an opened section is still open after a reload');
    // the palette's "focus Run and Build" opens its section
    await p.evaluate(() => { document.getElementById('secBuild').open = false; focusRunView(); });
    check((await open()).secBuild === true, 'focusing the Run view opens its section');
    // a short window still works
    await p.setViewportSize({width: 1200, height: 420});
    check(await p.evaluate(() => { const a = document.querySelector('#viewExplorer .panel-title').getBoundingClientRect(), b = document.querySelector('#viewRun .panel-title').getBoundingClientRect(); return a.bottom <= b.top + 0.5; }), 'short window: the titles do not overlap');

    // a phone
    const phone = await p.context().newPage();
    const errs = []; phone.on('pageerror', e => errs.push(e.message));
    await phone.setViewportSize({width: 390, height: 780});
    await phone.goto(t.url + '/index.html');
    await phone.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await phone.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 120000});
    const ph = () => phone.evaluate(() => {
        const box = id => document.getElementById(id).getBoundingClientRect();
        return {panelHidden: document.getElementById('filesPanel').classList.contains('hidden'), panel: box('filesPanel'), editor: box('editorWrap'),
                backdrop: !document.getElementById('sideBackdrop').hidden, scrollW: document.documentElement.scrollWidth, innerW: innerWidth};
    });
    let r = await ph();
    check(r.panelHidden && !r.backdrop, 'phone: the side bar starts closed');
    check(r.editor.width > 300, `phone: the editor uses the width (${Math.round(r.editor.width)}px)`);
    check(r.scrollW <= r.innerW, 'phone: no sideways scrolling');
    await phone.click('#abExplorer');
    r = await ph();
    check(!r.panelHidden && r.backdrop && r.panel.right <= r.innerW, `phone: the file icon opens the drawer over the editor (right edge ${Math.round(r.panel.right)}px of ${r.innerW})`);
    await phone.screenshot({path: '/tmp/phone_drawer.png'});
    const small = await phone.evaluate(() => [...document.querySelectorAll('#viewRun summary, #viewRun button:not([hidden]), #viewRun select')].filter(e => e.offsetParent).map(e => ({id: e.id || e.textContent.trim().slice(0, 14), h: Math.round(e.getBoundingClientRect().height)})).filter(x => x.h < 36));
    check(small.length === 0, 'phone: buttons, selects and section headings are at least 36px high ' + JSON.stringify(small));
    await phone.click('#sideBackdrop', {position: {x: 340, y: 300}, force: true});
    check((await ph()).panelHidden, 'phone: a tap outside closes the drawer');
    await phone.click('#abExplorer');
    await phone.click('#fileList li');
    check((await ph()).panelHidden, 'phone: picking a file closes the drawer');
    await phone.screenshot({path: '/tmp/phone_editor.png'});
    check(errs.length === 0, 'phone: no page errors ' + errs.join(' | '));
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
