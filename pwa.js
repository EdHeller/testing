// PWA glue: registers the service worker, offers "Install" (Chromium/Edge/Android) or the iOS
// "Add to Home Screen" hint, and a button that keeps the compiler and the default sysroots for offline use.
// Include with <script src="pwa.js" data-banner></script>; without data-banner it only registers the worker.
// Everything uses relative URLs, so it works from a sub-path (mdBook, GitHub Pages project sites).
(() => {
  'use strict';
  const OFFLINE_FILES = ['clang.xz', 'lld.xz', 'sysroot.tar.xz', 'sysroot-wasi-eh.tar.xz', 'sysroot-linux-x86_64.tar.xz', 'memfs', 'xz-decompress.min.js'];
  const standalone = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} },
  };
  const script = document.currentScript;
  const wantBanner = !!(script && script.hasAttribute('data-banner'));
  let deferred = null, regPromise = null;

  if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1')) {
    regPromise = navigator.serviceWorker.register('./service_worker.js').catch(e => { console.log('service worker registration failed: ' + e); return null; });
  }

  // Ask the worker to cache the page's own files plus the core toolchain.
  async function keepOffline(onProgress) {
    const reg = await navigator.serviceWorker.ready;
    const urls = new Set(OFFLINE_FILES);
    for (const e of performance.getEntriesByType('resource')) if (e.name.startsWith(location.origin)) urls.add(e.name);
    const target = reg.active;
    return new Promise((resolve, reject) => {
      const ch = new MessageChannel();
      ch.port1.onmessage = ev => { if (ev.data.type === 'progress') onProgress && onProgress(ev.data); else resolve(ev.data); };
      target.postMessage({type: 'cache-urls', urls: [...urls]}, [ch.port2]);
      setTimeout(() => reject(new Error('timeout')), 30 * 60 * 1000);
    });
  }
  window.pwaKeepOffline = keepOffline;

  window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); deferred = e; render(); });
  window.addEventListener('appinstalled', () => { deferred = null; store.set('pwa-installed', '1'); hide(); });

  let box = null;
  function hide() { if (box) { box.remove(); box = null; } }
  function render() {
    if (!wantBanner || standalone() || store.get('pwa-hint-dismissed') || !('serviceWorker' in navigator)) return;
    const ios = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    if (!deferred && !ios) return;   // nothing to offer on this browser
    if (!box) {
      box = document.createElement('div');
      box.id = 'pwaHint';
      box.setAttribute('role', 'region');
      box.setAttribute('aria-label', 'Install this app');
      box.style.cssText = 'position:fixed;left:8px;right:8px;bottom:30px;z-index:60;max-width:520px;margin:0 auto;display:flex;flex-wrap:wrap;align-items:center;gap:8px;' +
        'padding:10px 12px;background:#252526;color:#ccc;border:1px solid #454545;border-radius:6px;box-shadow:0 4px 18px #0008;font:13px/1.4 system-ui,sans-serif';
      document.body.appendChild(box);
    }
    box.textContent = '';
    const msg = document.createElement('span');
    msg.style.flex = '1 1 200px';
    msg.textContent = deferred ? 'Install wasm-clang as an app: it starts without the browser bar and works offline.'
                               : 'Install: tap Share, then "Add to Home Screen".';
    box.appendChild(msg);
    const btn = (label, fn, primary) => {
      const b = document.createElement('button');
      b.textContent = label; b.type = 'button';
      b.style.cssText = 'min-height:32px;padding:0 12px;border:0;border-radius:3px;cursor:pointer;color:#fff;background:' + (primary ? '#0e639c' : '#3c3c3c');
      b.addEventListener('click', fn); box.appendChild(b); return b;
    };
    if (deferred) btn('Install', async () => { const d = deferred; deferred = null; d.prompt(); await d.userChoice; hide(); }, true);
    const off = btn('Keep offline (about 40 MB)', async () => {
      off.disabled = true; off.textContent = 'Saving...';
      try {
        const r = await keepOffline(p => { off.textContent = 'Saving ' + p.done + '/' + p.total; });
        off.textContent = r.failed ? 'Saved, ' + r.failed + ' failed' : 'Saved for offline use';
      } catch (e) { off.textContent = 'Could not save'; off.disabled = false; }
    });
    btn('Not now', () => { store.set('pwa-hint-dismissed', '1'); hide(); });
  }
  if (wantBanner) {
    if (regPromise) regPromise.then(() => { if (/iphone|ipad|ipod/i.test(navigator.userAgent)) setTimeout(render, 3000); });
    document.addEventListener('DOMContentLoaded', () => { if (deferred) render(); });
  }
})();
