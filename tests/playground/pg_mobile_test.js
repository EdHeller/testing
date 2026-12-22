// The page on a phone (Playwright's Pixel 7 and iPhone 15 emulation: small screen, touch, a phone's user agent).
// Nothing is wider than the screen; the ☰ button opens every menu in one list that fits the screen and scrolls, and About opens from it;
// the file drawer opens and a tap outside closes it; long lines wrap; the status bar shows what is happening in full;
// Run runs the default sample; Build for Linux makes a program and Download works.
//   node pg_mobile_test.js [site folder]
const {start, check, summary} = require('./pg2_lib.js');
const {devices} = require('playwright');
(async () => {
  for (const name of ['Pixel 7', 'iPhone 15']) {
    const {viewport, userAgent, deviceScaleFactor, isMobile, hasTouch} = devices[name];
    const t = await start(process.argv[2], {viewport, userAgent, deviceScaleFactor, isMobile, hasTouch}); const p = t.page;
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 120000});
    const tag = `[${name}]`;
    check(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${tag} nothing makes the page wider than the screen`);
    check(await p.isVisible('#menuPhone'), `${tag} the ☰ menu button shows`);
    check(!(await p.locator('#menubar > button', {hasText: 'File'}).isVisible()), `${tag} the desktop menu bar is hidden`);
    await p.tap('#menuPhone');
    const menu = await p.evaluate(() => { const m = document.getElementById('ctxMenu'); const r = m.getBoundingClientRect();
      return {open: !m.hidden, headings: [...m.querySelectorAll('.mi-heading')].map(h => h.textContent), fits: r.top >= 0 && r.bottom <= innerHeight && r.right <= innerWidth,
              scrolls: m.scrollHeight > m.clientHeight ? getComputedStyle(m).overflowY : 'fits', keys: [...m.querySelectorAll('.key')].some(k => k.offsetParent)}; });
    check(menu.open && menu.headings.join() === 'File,View,Run,Settings,Help', `${tag} ☰ lists every menu: ${menu.headings.join(', ')}`);
    check(menu.fits && (menu.scrolls === 'fits' || menu.scrolls === 'auto'), `${tag} the menu fits the screen and scrolls (${menu.scrolls})`);
    check(!menu.keys, `${tag} no keyboard shortcut hints on a phone`);
    await p.locator('#ctxMenu .mi', {hasText: 'About'}).tap();
    check(await p.waitForSelector('#dialog:not([hidden])', {timeout: 5000}).then(async () => /About/.test(await p.textContent('#dialogTitle')), () => false), `${tag} About opens from the ☰ menu`);
    await p.tap('#dialogClose');
    check(await p.isHidden('#dialog'), `${tag} its close button closes it`);
    await p.tap('#abExplorer');
    check(await p.isVisible('#filesPanel') && await p.isVisible('#sideBackdrop'), `${tag} the file icon opens the drawer`);
    await p.touchscreen.tap(viewport.width - 10, viewport.height / 2);   // right of the drawer
    check(!(await p.isVisible('#sideBackdrop')), `${tag} a tap outside closes it`);
    // The default sample has 14 lines, some longer than a phone is wide: wrapped, the editor shows more screen lines than that.
    check(await p.evaluate(() => document.querySelectorAll('#editor .view-line').length > 14), `${tag} long lines wrap`);
    await p.tap('#run');
    await p.waitForFunction(() => /Done|failed|error/i.test(document.getElementById('status').textContent), null, {timeout: 300000});
    const out = await p.evaluate(() => document.getElementById('output').innerText);
    check(/clang has 5 letters/.test(out), `${tag} Run runs the default sample`);
    check(await p.evaluate(() => { const s = document.getElementById('status'); return s.scrollWidth <= s.clientWidth + 1 && s.textContent.trim().length > 1; }), `${tag} the status text shows in full`);
    for (const id of ['sbPos', 'sbIndent', 'sbLang']) check(!(await p.isVisible('#' + id)), `${tag} #${id} is hidden on a phone`);
    // Build, as a finger would: open the drawer, pick Linux, tap Build; the built files are listed below the editor with a download link each.
    await p.tap('#abExplorer');
    await p.selectOption('#target', 'linux-x86_64');
    await p.locator('#build').scrollIntoViewIfNeeded(); await p.tap('#build');
    await p.waitForFunction(() => document.getElementById('build').disabled, null, {timeout: 20000}).catch(() => {});
    await p.waitForFunction(() => !document.getElementById('build').disabled, null, {timeout: 400000});
    if (await p.isVisible('#sideBackdrop')) await p.touchscreen.tap(viewport.width - 10, viewport.height / 2);
    const link = p.locator('#filesBody a.download').last();
    await link.scrollIntoViewIfNeeded().catch(() => {});
    const [dl] = await Promise.all([p.waitForEvent('download', {timeout: 60000}).catch(() => null), link.tap().catch(e => console.log(String(e).split('\n')[0]))]);
    check(dl && /program/.test(dl.suggestedFilename()), `${tag} Build for Linux, then tapping the file downloads it: ${dl && dl.suggestedFilename()} (${(await p.textContent('#buildStatus')).slice(0, 80)})`);
    check(t.errs.length === 0, `${tag} no page errors ${t.errs.slice(0, 3).join(' | ')}`);
    await t.close();
  }
  process.exit(summary() ? 1 : 0);
})();
