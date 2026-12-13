// The virtual machine button of the menu bar (the terminal icon): in the book that is embedded in a page with a toggleShow() function it sits between the
// table of contents button and the search button and calls that function; the book opened on its own does not show it.
// usage: node pg_vm_button_test.js <built book folder>   (it writes wrapper.html into the folder)
const fs = require('fs'), path = require('path');
const {start, check, summary} = require('./pg2_lib.js');
(async () => {
    const dir = process.argv[2];
    const pages = fs.readdirSync(dir).filter(f => /^chapter_1\.html$|^index\.html$/.test(f));
    const page = pages.includes('chapter_1.html') ? 'chapter_1.html' : 'index.html';
    fs.writeFileSync(path.join(dir, 'wrapper.html'), `<!DOCTYPE html><html><body><script>window.toggled = 0; function toggleShow() { window.toggled++; }</script><iframe id="book" src="${page}" style="width:1100px;height:600px"></iframe></body></html>`);
    const t = await start(dir);
    const p = t.page;
    // 1. embedded in a page with toggleShow()
    await p.goto(t.url + '/wrapper.html');
    const frame = p.frameLocator('#book');
    await frame.locator('#mdbook-menu-bar').waitFor();
    await p.waitForTimeout(800);
    const info = await p.frames()[1].evaluate(() => {
        const left = document.querySelector('#mdbook-menu-bar .left-buttons');
        const b = document.getElementById('mdbook-vm-toggle');
        return {
            order: [...left.children].map(e => e.id || e.className),
            count: document.querySelectorAll('#mdbook-vm-toggle').length,
            hidden: b && b.hidden, title: b && b.title, label: b && b.getAttribute('aria-label'), cls: b && b.className,
            viewBox: b && b.querySelector('svg').getAttribute('viewBox'), d: b && b.querySelector('path').getAttribute('d').slice(0, 24),
            box: b && (r => ({w: Math.round(r.width), h: Math.round(r.height)}))(b.getBoundingClientRect()),
            search: (r => ({w: Math.round(r.width), h: Math.round(r.height)}))(document.getElementById('mdbook-search-toggle').getBoundingClientRect()),
        };
    });
    console.log('   ' + JSON.stringify(info));
    const at = info.order.indexOf('mdbook-vm-toggle');
    check(info.count === 1 && info.hidden === false, 'embedded: the button is there once and visible');
    check(at === info.order.indexOf('mdbook-sidebar-toggle') + 1 && at === 1, 'it sits right after the table of contents button, before the search button and the others: ' + info.order.join(' | '));
    check(info.d === 'M41.4 86.6c-12.5-12.5-12' && info.viewBox === '0 0 640 512' && info.cls === 'icon-button', 'it is the terminal icon of Font Awesome, in mdBook\'s icon-button style');
    check(info.title === 'Show or hide the virtual machine' && info.label === 'Show or hide the virtual machine', 'with its title and label');
    check(info.box.w === info.search.w && info.box.h === info.search.h, `it has the size of the other buttons (${info.box.w}x${info.box.h})`);
    await frame.locator('#mdbook-vm-toggle').click();
    check(await p.evaluate(() => window.toggled) === 1, 'a click calls toggleShow() of the page around the book');
    // 2. on its own
    await p.goto(t.url + '/' + page);
    await p.waitForTimeout(800);
    const alone = await p.evaluate(() => { const b = document.getElementById('mdbook-vm-toggle'); return {count: document.querySelectorAll('#mdbook-vm-toggle').length, hidden: b.hidden, shown: b.offsetParent !== null}; });
    check(alone.count === 1 && alone.hidden && !alone.shown, 'on its own the button stays hidden');
    // 3. a theme that has the button itself keeps it (no second one)
    const copy = path.join(dir, 'with_button.html');
    let html = fs.readFileSync(path.join(dir, page), 'utf8');
    const themeHasIt = /id="mdbook-vm-toggle"/.test(html);
    if (!themeHasIt) {
        html = html.replace('<div class="left-buttons">', '<div class="left-buttons"><button id="mdbook-vm-toggle" class="icon-button" hidden>their own</button>');
        fs.writeFileSync(copy, html);
        await p.goto(t.url + '/with_button.html');
        await p.waitForTimeout(800);
        check(await p.evaluate(() => document.querySelectorAll('#mdbook-vm-toggle').length) === 1 && await p.evaluate(() => document.getElementById('mdbook-vm-toggle').textContent) === 'their own', 'a theme that already has the button keeps its own');
        fs.unlinkSync(copy);
    } else {
        check(true, 'this book\'s own theme has the button already: it is kept, and there is only one (above)');
    }
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    fs.unlinkSync(path.join(dir, 'wrapper.html'));
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
