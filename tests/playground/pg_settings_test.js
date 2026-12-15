// Help > About shows the site's version; Settings > Fonts changes the editor's font and each part of the page's size on its own and
// remembers them; the old Help pages are gone.
// usage: node pg_settings_test.js <site folder>
const fs = require('fs');
const path = require('path');
const {start, check, summary} = require('./pg2_lib.js');
(async () => {
    const t = await start(process.argv[2]);
    const p = t.page;
    const errs = []; p.on('pageerror', e => errs.push(e.message));
    await p.setViewportSize({width: 1200, height: 760});
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    const menu = async name => { await p.click(`#menubar button:text-is("${name}")`); return p.evaluate(() => [...document.querySelectorAll('#ctxMenu .mi .label, #ctxMenu .mi > span:first-child')].map(e => e.textContent)); };
    const pick = label => p.click(`#ctxMenu .mi:has-text("${label}")`);

    const help = await menu('Help');
    check(help.includes('About') && !help.some(l => /Original Editor|6502|Assembly|Self-test/.test(l)), 'the Help menu has About and none of the old pages: ' + help.join(', '));
    await pick('About');
    const version = /SITE_VERSION = '([^']+)'/.exec(fs.readFileSync(path.join(process.argv[2], 'version.js'), 'utf8'))[1];
    const about = await p.textContent('#dialogBody');
    check(!await p.isHidden('#dialog') && about.includes(version), `About shows the version ${version}: ${about.slice(0, 60)}`);
    await p.keyboard.press('Escape');
    check(await p.isHidden('#dialog'), 'Escape closes the dialog');
    for (const page of ['classic.html', 'targets.html', '6502.html', 'vasm6502_oldstyle']) {
        const r = await p.request.get(t.url + '/' + page);
        check(r.status() === 404, `${page} is gone (${r.status()})`);
    }

    const size = sel => p.evaluate(s => parseFloat(getComputedStyle(document.querySelector(s)).fontSize), sel);
    const editorSize = () => p.evaluate(() => monacoEditor.getOption(monacoApi.editor.EditorOption.fontSize));
    const before = {output: await size('#output'), files: await size('#fileList li'), status: await size('#statusbar .sb'), editor: await editorSize()};
    await menu('Settings');
    await pick('Fonts');
    check(await p.locator('#dialogBody .fontrow').count() >= 6, 'Font Sizes lists the parts of the page');
    await p.fill('#font-editor', '20');
    await p.fill('#font-output', '17');
    check(await editorSize() === 20, 'the editor is 20px');
    check(await size('#output') === 17 && await size('#fileList li') === before.files && await size('#statusbar .sb') === before.status,
          `the output is 17px and the explorer and status bar keep their sizes (${before.files}, ${before.status})`);
    await p.fill('#font-files', '16');
    check(await size('#fileList li') === 16 && await size('#output') === 17, 'the explorer is 16px, the output still 17px');
    await p.click('#dialogBody button:text-is("Done")');
    await p.reload();
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    check(await editorSize() === 20 && await size('#output') === 17 && await size('#fileList li') === 16, 'the sizes are kept after a reload');
    const box = await p.locator('#editor').boundingBox();
    await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await p.keyboard.down('Control'); await p.mouse.wheel(0, -100); await p.keyboard.up('Control');
    check(await editorSize() === 21 && await p.evaluate(() => JSON.parse(localStorage.getItem('playground-fonts')).editor) === 21, 'Ctrl + wheel in the editor changes and keeps the setting');
    await menu('Settings');
    await pick('Fonts');
    check(await p.inputValue('#font-editor') === '21', 'the dialog shows the zoomed size');
    await p.click('#dialogBody button:text-is("Reset All")');
    check(await editorSize() === before.editor && await size('#output') === before.output && await size('#fileList li') === before.files, 'Reset All brings back the page sizes');

    // the editor font
    const editorFamily = () => p.evaluate(() => monacoEditor.getOption(monacoApi.editor.EditorOption.fontFamily));
    const lineFont = () => p.evaluate(() => getComputedStyle(document.querySelector('#editor .view-line')).fontFamily);
    const fonts = await p.evaluate(() => [...document.getElementById('font-family').options].map(o => o.textContent));
    check(fonts[0].startsWith('Default') && fonts.at(-1).startsWith('Other') && !fonts.includes('SF Mono') && !fonts.includes('Consolas'),
          'the font list has the default, the fonts found and Other, not fonts this computer lacks: ' + fonts.join(', '));
    const pickFont = fonts.find(f => f === 'JetBrains Mono') || fonts.find(f => f === 'DejaVu Sans Mono');
    if (!pickFont) check(false, 'no known coding font installed here to try (JetBrains Mono or DejaVu Sans Mono)');
    else {
        await p.selectOption('#font-family', {label: pickFont});
        check((await editorFamily()).includes(pickFont) && (await lineFont()).includes(pickFont), `choosing ${pickFont} sets the editor font: ${await lineFont()}`);
        await p.check('#font-ligatures');
        check(await p.evaluate(() => monacoEditor.getOption(monacoApi.editor.EditorOption.fontLigatures)) !== '"liga" off, "calt" off', 'ligatures turn on');
    }
    await p.selectOption('#font-family', 'custom');
    check(!await p.isHidden('#font-family-custom'), 'Other shows a box for a font-family list');
    await p.fill('#font-family-custom', "'Courier New', 'DejaVu Sans Mono', monospace");
    check((await editorFamily()).includes('Courier New'), 'a typed font-family list is used: ' + await editorFamily());
    await p.click('#dialogBody button:text-is("Done")');
    await p.reload();
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    check((await editorFamily()).includes('Courier New'), 'the editor font is kept after a reload');
    await menu('Settings');
    await pick('Fonts');
    check(await p.inputValue('#font-family') === 'custom' && (await p.inputValue('#font-family-custom')).includes('Courier New'), 'the dialog shows the typed list again');
    await p.click('#dialogBody button:text-is("Reset All")');
    check((await editorFamily()).startsWith('Consolas') && await p.evaluate(() => localStorage.getItem('playground-editor-font')) === null, 'Reset All brings back the default font');
    check(errs.length === 0, 'no page errors ' + errs.join(' | '));
    await t.close();
    summary();
})().catch(e => { console.error(e); process.exit(1); });
