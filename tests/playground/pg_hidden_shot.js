// Screenshots of the first code block with hidden lines, before and after clicking the eye button.
// usage: node pg_hidden_shot.js http://localhost:8000/features.html /tmp/eye   (writes /tmp/eye_a.png and /tmp/eye_b.png)
const {chromium} = require('playwright');
(async () => {
    const b = await chromium.launch();
    const p = await b.newPage({viewport: {width: 1000, height: 700}, deviceScaleFactor: 2});
    await p.goto(process.argv[2]);
    await p.waitForSelector('.wc-block');
    const blk = (await p.$$('.wc-block'))[0];
    await blk.hover();
    await blk.screenshot({path: process.argv[3] + '_a.png'});
    await blk.$eval('.wc-eye', e => e.click());
    await blk.hover();
    await blk.screenshot({path: process.argv[3] + '_b.png'});
    await b.close();
})();
