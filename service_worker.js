// Copied from:
// https://developers.google.com/web/fundamentals/primers/service-workers/
// https://developers.google.com/web/fundamentals/primers/service-workers/lifecycle
// https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API/Using_Service_Workers

// Two caches: the app shell (small files, refreshed on every online visit) and the large assets
// (.xz/.tar.xz toolchain and sysroots, wasm, Monaco; cache-first, kept across shell versions).
// Bump SHELL_VERSION when the precache list changes; bump ASSET_VERSION only to drop all downloaded toolchains.
const SHELL_VERSION = 'v11';
const ASSET_VERSION = 'v6';   // v6: sysroot-cosmo-x86_64.tar.xz (kcpuids AVX2 fix) replaced under the same name; v5: sysroot-dos-i386.tar.xz (stdlib.h: alloca) replaced under the same name; v4: LLVM 23.1.7, wasi-sdk 35, SDL 3.5
const SHELL_CACHE = 'wasm-clang-shell-' + SHELL_VERSION;
const ASSET_CACHE = 'wasm-clang-assets-' + ASSET_VERSION;
const expectedCaches = [SHELL_CACHE, ASSET_CACHE];

const SHELL_URLS = [
  './vendor/lib/ace/ace.js',
  './vendor/lib/ace/keybinding-emacs.js',
  './vendor/lib/ace/keybinding-sublime.js',
  './vendor/lib/ace/keybinding-vim.js',
  './vendor/lib/ace/mode-assembly_x86.js',
  './vendor/lib/ace/mode-c_cpp.js',
  './vendor/lib/golden-layout/golden-layout.js',
  './vendor/lib/golden-layout/css/goldenlayout-base.css',
  './vendor/lib/golden-layout/css/themes/goldenlayout-light-theme.css',
  './vendor/lib/jquery.min.js',
  './vendor/lib/xterm/addon-fit.js',
  './vendor/lib/xterm/xterm.css',
  './vendor/lib/xterm/xterm.js',
  './',
  './6502.html',
  './6502.js',
  './asm.html',
  './asm.js',
  './index.html',
  './classic.html',
  './main.css',
  './memfs',
  './shared.js',
  './shared_web.js',
  './web.js',
  './worker.js',
  './loader.js',
  './xz-decompress.min.js',
  './demo.html',
  './demo.css',
  './demo.js',
  './demo_worker.js',
  './targets.html',
  './targets.js',
  './targets_data.js',
  './playground.html',
  './playground.js',
  './samples/c-torture.json.gz',
  './samples/c-selftest.json.gz',
  './samples/c-selftest-windows.json.gz',
  './playground.css',
  './targets_worker.js',
  './apestub.js',
  './manifest.webmanifest',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/icon-maskable-512.png',
  './icons/apple-touch-icon.png',
  './pwa.js',
  './make.js',
  './cppservice.js',
  './ghidra.js',
  './wasmfeatures.js',
  './wasmdebug.js',
  './cofffix.js',
  './macho_unixthread.js',
  './vendor/monaco/vs/loader.js',
  './vendor/monaco/vs/editor/editor.main.css',
  './vendor/monaco/vs/editor/editor.main.js',
];

// A file that is cache-first: big, content never changes under the same name (or is versioned by hash).
function isAsset(url) {
  return /\.(xz|wasm|tar|zip|ttf|woff2?)$/.test(url.pathname) || url.pathname.includes('/vendor/monaco/') ||
         url.pathname.includes('/vendor/lib/') || url.pathname.endsWith('/memfs');
}

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(SHELL_CACHE);
    // One missing file must not fail the whole install, so add them one by one.
    await Promise.all(SHELL_URLS.map(u => cache.add(u).catch(e => console.log('precache skipped', u, String(e)))));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', event => {
  // delete any caches that aren't in expectedCaches (this also removes the old 'v7' cache)
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (!expectedCaches.includes(key)) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});

// The page can ask for files to be kept for offline use: {type: 'cache-urls', urls: [...]}.
self.addEventListener('message', event => {
  const d = event.data || {};
  if (d.type !== 'cache-urls') return;
  const port = event.ports && event.ports[0];
  event.waitUntil((async () => {
    let done = 0, failed = 0;
    const cache = await caches.open(ASSET_CACHE);
    for (const u of d.urls || []) {
      try {
        const url = new URL(u, self.location.href);
        if (url.origin !== self.location.origin) continue;
        if (!(await cache.match(url))) {
          const r = await fetch(url, {cache: 'reload'});
          if (!r.ok) throw new Error(String(r.status));
          await cache.put(url, r);
        }
        done++;
      } catch (e) { failed++; }
      if (port) port.postMessage({type: 'progress', done, failed, total: d.urls.length});
    }
    if (port) port.postMessage({type: 'done', done, failed, total: d.urls.length});
  })());
});

async function networkFirst(request) {
  try {
    const response = await fetch(request);
    if (response && response.status === 200 && response.type === 'basic') {
      const copy = response.clone();
      caches.open(SHELL_CACHE).then(cache => cache.put(request, copy));
    }
    return response;
  } catch (err) {
    const hit = await caches.match(request, {ignoreSearch: true});
    if (hit) return hit;
    if (request.mode === 'navigate') {
      const page = await caches.match('./index.html');
      if (page) return page;
    }
    // Not cached and no network: answer like a failed HTTP request (not a rejected fetch), so callers that
    // probe for optional files, such as loader.js asking for X.xz before X, take their fallback path.
    return new Response('offline', {status: 504, statusText: 'Offline'});
  }
}

async function cacheFirst(request) {
  const hit = await caches.match(request);
  if (hit) return hit;
  let response;
  try { response = await fetch(request); } catch (err) { return new Response('offline', {status: 504, statusText: 'Offline'}); }
  if (response && response.status === 200 && response.type === 'basic') {
    const copy = response.clone();
    caches.open(ASSET_CACHE).then(cache => cache.put(request, copy));
  }
  return response;
}

self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (url.pathname.startsWith('/_native/')) return;   // the native app's own requests (files, running tools): never cached
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (request.headers.has('range')) return;            // partial responses cannot be cached
  event.respondWith(isAsset(url) ? cacheFirst(request) : networkFirst(request));
});
