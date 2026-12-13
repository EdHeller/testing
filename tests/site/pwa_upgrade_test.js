// Upgrade check for the service worker: a browser that already holds the OLD worker and its caches (the worker committed at <old-rev>, default HEAD)
// gets the working-tree worker. The old assets cache and everything in it must be gone afterwards (that is what bumping ASSET_VERSION is for), the new one
// must exist, and the page must keep working. usage: node pwa_upgrade_test.js <repo> [old-rev]
const http = require('http'), fs = require('fs'), path = require('path');
const { execFileSync } = require('child_process');
const { chromium } = require('playwright');
const repo = path.resolve(process.argv[2] || '.');
const oldRev = process.argv[3] || 'HEAD';
const PREFIX = '/sub/app/';
const mime = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png', '.webmanifest': 'application/manifest+json', '.json': 'application/json', '.wasm': 'application/wasm' };
let fails = 0;
const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fails++; };
const oldWorker = execFileSync('git', ['-C', repo, 'show', oldRev + ':service_worker.js']).toString();
const newWorker = fs.readFileSync(path.join(repo, 'service_worker.js'), 'utf8');
const ver = (s, n) => (s.match(new RegExp(n + " = '([^']+)'")) || [])[1];
(async () => {
  let useNew = false;
  const srv = http.createServer((q, r) => {
    let u = decodeURIComponent(q.url.split('?')[0]);
    if (!u.startsWith(PREFIX)) { r.writeHead(404); return r.end(); }
    u = u.slice(PREFIX.length) || 'index.html';
    if (u === 'service_worker.js') { r.writeHead(200, { 'content-type': 'text/javascript', 'cache-control': 'no-store' }); return r.end(useNew ? newWorker : oldWorker); }
    const f = path.join(repo, u);
    if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) { r.writeHead(404); return r.end(); }
    r.writeHead(200, { 'content-type': mime[path.extname(f)] || 'application/octet-stream' });
    fs.createReadStream(f).pipe(r);
  });
  await new Promise(r => srv.listen(0, r));
  const base = 'http://localhost:' + srv.address().port + PREFIX;
  console.log(`old worker (${oldRev}): shell ${ver(oldWorker, 'SHELL_VERSION')}, assets ${ver(oldWorker, 'ASSET_VERSION')}; new worker: shell ${ver(newWorker, 'SHELL_VERSION')}, assets ${ver(newWorker, 'ASSET_VERSION')}`);
  check(ver(oldWorker, 'ASSET_VERSION') !== ver(newWorker, 'ASSET_VERSION'), 'ASSET_VERSION differs between old and new worker');
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1280, height: 800 } });
  const p = await ctx.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(e.message));
  await p.goto(base + 'index.html');
  await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, { timeout: 60000 });
  await p.evaluate(async () => { await navigator.serviceWorker.ready; });
  await p.reload();
  await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, { timeout: 60000 });
  // put a toolchain file into the old assets cache the way the page does (cache first, by fetching it)
  const probe = await p.evaluate(async () => {
    const r = await fetch('djld.xz');
    const n = (await r.arrayBuffer()).byteLength;
    return { ok: r.ok, n, keys: await caches.keys() };
  });
  const oldAssets = 'wasm-clang-assets-' + ver(oldWorker, 'ASSET_VERSION'), newAssets = 'wasm-clang-assets-' + ver(newWorker, 'ASSET_VERSION');
  check(probe.ok && probe.n > 100000, 'djld.xz fetched through the old worker (' + probe.n + ' bytes)');
  await new Promise(r => setTimeout(r, 500));
  const before = await p.evaluate(async (c) => ({ keys: await caches.keys(), djld: !!(await (await caches.open(c)).match('djld.xz')) }), oldAssets);
  check(before.keys.includes(oldAssets) && before.djld, 'old state: ' + before.keys.join(', ') + '; djld.xz cached in ' + oldAssets);
  // now the new worker is served; ask the browser to look for an update
  useNew = true;
  await p.evaluate(async () => { const reg = await navigator.serviceWorker.getRegistration(); await reg.update(); });
  // the new worker installs, calls skipWaiting, activates and then deletes the caches it does not know: wait until the old assets cache is gone
  // (the new assets cache may show up a moment earlier, while the worker is still activating)
  // (polled from node: waitForFunction does not wait for an async predicate)
  const t0 = Date.now();
  let settled = false;
  while (Date.now() - t0 < 30000 && !settled) {
    settled = await p.evaluate(async (c) => {
      const reg = await navigator.serviceWorker.getRegistration();
      return !(await caches.keys()).includes(c) && !!reg.active && reg.active.state === 'activated' && !reg.installing && !reg.waiting;
    }, oldAssets);
    if (!settled) await new Promise(r => setTimeout(r, 250));
  }
  check(settled, 'new worker activated and the old cache removed within ' + (Date.now() - t0) + ' ms');
  const after = await p.evaluate(async () => ({ keys: await caches.keys() }));
  check(after.keys.includes('wasm-clang-shell-' + ver(newWorker, 'SHELL_VERSION')), 'new shell cache present: ' + after.keys.join(', '));
  check(after.keys.includes(newAssets), 'new assets cache ' + newAssets + ' exists');
  check(!after.keys.includes(oldAssets), 'old assets cache ' + oldAssets + ' is deleted (cached toolchains dropped)');
  // the page works, and djld.xz now comes from the network again into the new cache
  await p.reload();
  await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, { timeout: 60000 });
  const again = await p.evaluate(async (c) => {
    const r = await fetch('djld.xz'); const n = (await r.arrayBuffer()).byteLength;
    await new Promise(x => setTimeout(x, 500));
    return { n, cached: !!(await (await caches.open(c)).match('djld.xz')), keys: await caches.keys() };
  }, newAssets);
  check(again.n === probe.n, 'djld.xz is served after the upgrade (' + again.n + ' bytes)');
  check(again.cached, 'and is cached again, in ' + newAssets);
  check(errs.length === 0, 'no page errors ' + errs.join('; '));
  await b.close(); srv.close();
  console.log(fails ? fails + ' FAILED' : 'ALL PASSED');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
