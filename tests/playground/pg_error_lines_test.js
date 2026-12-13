// What line number does a compiler error show for a block with hidden lines?
// usage: node pg_error_lines_test.js http://localhost:8000/features.html
const {chromium} = require('playwright');
(async () => {
    const b = await chromium.launch();
    const p = await b.newPage({viewport: {width: 1300, height: 900}});
    await p.goto(process.argv[2]);
    await p.waitForSelector('.wc-block');
    await p.evaluate(() => {
        const pre = document.createElement('pre');
        const code = document.createElement('code');
        code.className = 'language-c';
        code.textContent = '//~ #include <stdio.h>\n//~\n//~ int main(void) {\n    puts("fine");\n    int x = undefined_name;\n//~     return 0;\n//~ }';
        pre.append(code);
        document.querySelector('main').append(pre);
        window.WasmClangEmbed.init();
    });
    const blk = (await p.$$('.wc-block')).pop();
    await blk.hover();
    await blk.$$eval('.wc-bar button', bs => bs.find(x => x.textContent.includes('Run')).click());
    await p.waitForFunction(() => { const k = [...document.querySelectorAll('.wc-block')].pop(); const o = k.querySelector('.wc-out'); return o && !o.hidden && !/Compiling|Loading/.test(o.textContent) && o.textContent.trim(); }, null, {timeout: 240000});
    console.log('page shows:\n' + await blk.$eval('code', c => c.innerText));
    console.log('\nerror says:\n' + await blk.$eval('.wc-out', o => o.textContent));
    await b.close();
})();
