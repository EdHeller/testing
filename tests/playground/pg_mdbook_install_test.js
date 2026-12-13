// Installs the mdbook-update.zip overlay into an existing book (made with a given mdbook binary), rebuilds it (also after deleting book/), and checks
// in a browser that the old blocks still work and the new features do. usage: node pg_mdbook_install_test.js <book dir> <mdbook binary> <overlay zip>
const {start, check, summary} = require('./pg2_lib.js');
const cp = require('child_process'), fs = require('fs'), path = require('path'), crypto = require('crypto');
(async () => {
  const [book, mdbook, zip] = process.argv.slice(2);
  const sh = (cmd, args, cwd) => cp.spawnSync(cmd, args, {cwd, encoding: 'utf8'});
  const hash = f => crypto.createHash('sha1').update(fs.readFileSync(f)).digest('hex');
  // (with only the html renderer mdBook writes into book/, with several into book/<name>/)
  const htmlDir = () => fs.existsSync(path.join(book, 'book', 'html', 'index.html')) ? path.join(book, 'book', 'html') : path.join(book, 'book');
  const first = async (page, url, idx, wait) => {
    await page.goto(url);
    await page.waitForSelector('.wc-block');
    const b = (await page.$$('.wc-block'))[idx];
    await b.hover();
    await b.$$eval('.wc-bar button', bs => bs.find(x => x.textContent.includes('Run')).click());
    await page.waitForFunction(([i, src]) => { const blk = document.querySelectorAll('.wc-block')[i]; const o = blk.querySelector('.wc-out'); return o && !o.hidden && new RegExp(src).test(o.textContent) && blk.querySelector('.wc-stop').hidden; }, [idx, wait], {timeout: 240000});
    return (await page.$$('.wc-block'))[idx].$eval('.wc-out', x => x.textContent);
  };
  // 1. the book as it is: built with the old files
  let r = sh(mdbook, ['build'], book);
  check(r.status === 0, 'the existing book builds before the update');
  let t = await start(htmlDir());
  let out = await first(t.page, t.url + '/chapter_1.html', 0, 'old block');
  check(/old block/.test(out), 'before: the old block runs: ' + JSON.stringify(out));
  await t.close();
  // 2. install the overlay: unzip over the book folder, add the renderer and the sample chapter
  const tmp = fs.mkdtempSync('/tmp/overlay-');
  r = sh('unzip', ['-q', zip, '-d', tmp]);
  check(r.status === 0, 'the zip unpacks');
  const ov = path.join(tmp, 'mdbook-update');
  sh('cp', ['-r', path.join(ov, 'src') + '/.', path.join(book, 'src')]);
  fs.copyFileSync(path.join(ov, 'examples', 'features.md'), path.join(book, 'src', 'features.md'));
  fs.appendFileSync(path.join(book, 'src', 'SUMMARY.md'), '- [Features](./features.md)\n');
  // (as the README of the zip says: paste book.toml.add; this book has no [output.html] table yet, so its line stays)
  fs.appendFileSync(path.join(book, 'book.toml'), '\n' + fs.readFileSync(path.join(ov, 'book.toml.add'), 'utf8'));
  // 3. rebuild, delete the output, rebuild again: the files must be there each time
  for (const round of ['rebuild', 'rebuild after deleting book/']) {
    if (round !== 'rebuild') fs.rmSync(path.join(book, 'book'), {recursive: true});
    r = sh(mdbook, ['build'], book);
    const log = r.stdout + r.stderr;
    check(r.status === 0 && /\d+ passed, 0 failed/.test(log), `${round}: mdbook build succeeds and the c-test renderer ran: ${(log.match(/\d+ passed.*/) || [log.slice(-300)])[0]}`);
    for (const f of ['shared.js', 'memfs', 'wasm-clang-embed.js', 'wasm-clang-embed-worker.js', 'mdbook-c-test.js'])
      check(hash(path.join(htmlDir(), 'wasm-clang', f)) === hash(path.join(ov, 'src', 'wasm-clang', f)), `${round}: ${f} in the output is the updated one`);
  }
  // 4. the browser
  t = await start(htmlDir());
  out = await first(t.page, t.url + '/chapter_1.html', 0, 'old block');
  check(out === 'old block\n', 'after: the old block still runs, without the extra blank line: ' + JSON.stringify(out));
  out = await first(t.page, t.url + '/features.html', 1, 'notes\\.txt: \\d lines');
  check(out.includes('3 args: one|two words') && out.includes('hello Ada, Grace! héllo') && out.includes('notes.txt: 2 lines'), 'after: args, stdin, env and files work: ' + JSON.stringify(out));
  check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
  const code = summary();
  await t.close();
  fs.rmSync(tmp, {recursive: true});
  process.exit(code ? 1 : 0);
})();
