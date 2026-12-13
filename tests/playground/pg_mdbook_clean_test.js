// A clean install: a brand new book (mdbook init), the wasm-clang-embed-c / -cpp package put in as its README says, a chapter with blocks,
// mdbook build (with the book test as a renderer), and the blocks run in a browser.
// usage: node pg_mdbook_clean_test.js <package .tar.xz> <mdbook binary> <c|cpp>
const {start, check, summary} = require('./pg2_lib.js');
const cp = require('child_process'), fs = require('fs'), path = require('path'), os = require('os');
(async () => {
  const [pkg, mdbook, flavor] = process.argv.slice(2);
  const sh = (cmd, args, cwd) => cp.spawnSync(cmd, args, {cwd, encoding: 'utf8'});
  const work = fs.mkdtempSync(path.join(os.tmpdir(), 'clean-'));
  const book = path.join(work, 'book1');
  const ver = sh(mdbook, ['--version']).stdout.trim();
  let r = sh('tar', ['xJf', pkg, '-C', work]);
  check(r.status === 0, `${ver}, package ${path.basename(pkg)} unpacks`);
  const top = path.join(work, `wasm-clang-embed-${flavor}`);
  r = cp.spawnSync(mdbook, ['init', book, '--force', '--title', 'Clean'], {encoding: 'utf8', input: '\n'});
  check(r.status === 0 && fs.existsSync(path.join(book, 'src', 'SUMMARY.md')), 'mdbook init makes a book');
  // the steps of embed/README.md: copy wasm-clang/ into src/, theme/head.hbs, fenced blocks, (optional) the renderer
  sh('cp', ['-r', path.join(top, 'wasm-clang'), path.join(book, 'src', 'wasm-clang')]);
  fs.mkdirSync(path.join(book, 'theme'), {recursive: true});
  fs.copyFileSync(path.join(top, 'mdbook', 'theme', 'head.hbs'), path.join(book, 'theme', 'head.hbs'));
  const cpp = flavor === 'cpp' ? '\n```cpp,exceptions\n#include <iostream>\nint main() { try { throw 7; } catch (int e) { std::cout << "caught " << e << "\\n"; } }\n//@ expect: caught 7\n```\n' : '';
  fs.writeFileSync(path.join(book, 'src', 'chapter_1.md'), '# Chapter 1\n\n```c\n#include <stdio.h>\nint main(int c, char** v) { printf("hello %s ü 日本語\\n", c > 1 ? v[1] : "?"); return 0; }\n//@ args: world\n//@ expect: hello world ü 日本語\n```\n' + cpp);
  fs.appendFileSync(path.join(book, 'book.toml'), '\n[output.html]\n\n[output.c-test]\ncommand = "node --experimental-wasm-exnref ../../src/wasm-clang/mdbook-c-test.js"\n');
  r = sh(mdbook, ['build'], book);
  const log = r.stdout + r.stderr;
  check(r.status === 0 && /\d+ passed, 0 failed/.test(log), 'mdbook build succeeds, the book test ran: ' + ((log.match(/\d+ passed.*/) || [log.slice(-300)])[0]));
  const html = path.join(book, 'book', 'html');
  check(fs.existsSync(path.join(html, 'wasm-clang', 'clang.xz')) && fs.existsSync(path.join(html, 'chapter_1.html')), 'the output has the chapter and the wasm-clang files');
  const t = await start(html);
  const p = t.page;
  await p.goto(t.url + '/chapter_1.html');
  await p.waitForSelector('.wc-block');
  const n = (await p.$$('.wc-block')).length;
  check(n === (flavor === 'cpp' ? 2 : 1), 'the blocks get buttons: ' + n);
  const run = async idx => {
    const b = (await p.$$('.wc-block'))[idx];
    await b.hover();
    await b.$$eval('.wc-bar button', bs => bs.find(x => x.textContent.includes('Run')).click());
    await p.waitForFunction(i => { const blk = document.querySelectorAll('.wc-block')[i]; const o = blk.querySelector('.wc-out'); return o && !o.hidden && !/Compiling|Loading/.test(o.textContent) && o.textContent.trim() !== '' && blk.querySelector('.wc-stop').hidden; }, idx, {timeout: 240000});
    return b.$eval('.wc-out', x => x.textContent);
  };
  let out = await run(0);
  check(out === 'hello world ü 日本語\n', 'the C block runs with its argument: ' + JSON.stringify(out));
  if (flavor === 'cpp') { out = await run(1); check(out === 'caught 7\n', 'the C++ block with exceptions runs: ' + JSON.stringify(out)); }
  check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
  const code = summary();
  await t.close();
  fs.rmSync(work, {recursive: true});
  process.exit(code ? 1 : 0);
})();
