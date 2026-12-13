// Downloads in the native window. A web view saves nothing when the page clicks <a download href="blob:…"> (the playground's Save and
// Download buttons do), so this script, added to every page before its own scripts run, catches those clicks, reads the bytes and posts
// "name\nbase64" to the app (window.ipc.postMessage), which asks where to save them.
(() => {
  if (window.__wasmClangDownloads) return;
  window.__wasmClangDownloads = true;
  const post = m => window.ipc.postMessage(m);
  const toBase64 = bytes => {
    let s = '';
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(s);
  };
  // The blobs behind blob: addresses, kept as the page makes them: WebKitGTK will not fetch a blob: address in a page of a custom protocol.
  const blobs = new Map();
  const createObjectURL = URL.createObjectURL, revokeObjectURL = URL.revokeObjectURL;
  URL.createObjectURL = function (obj) {
    const url = createObjectURL.call(URL, obj);
    if (obj instanceof Blob) blobs.set(url, obj);
    return url;
  };
  // (kept a little longer than the page wants: it often revokes right after click(), before the bytes are read)
  URL.revokeObjectURL = function (url) { setTimeout(() => { blobs.delete(url); revokeObjectURL.call(URL, url); }, 60000); };
  const read = async href => {
    const blob = blobs.get(href);
    if (blob) return blob.arrayBuffer();
    return (await fetch(href)).arrayBuffer();
  };
  const save = async a => {
    try {
      const bytes = new Uint8Array(await read(a.href));
      const name = a.download || decodeURIComponent((a.pathname || '').split('/').pop()) || 'download';
      post(name + '\n' + toBase64(bytes));
    } catch (e) { post('\u0002download failed: ' + e); }
  };
  const isDownload = a => a instanceof HTMLAnchorElement && a.hasAttribute('download') && /^(blob|data):/.test(a.href);
  // a.click() from script: also for a link that is not in the document (that click sends no event to the document)
  const click = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () { if (isDownload(this)) save(this); else click.call(this); };
  // a click by the user on a download link in the page
  document.addEventListener('click', e => {
    const a = e.target && e.target.closest ? e.target.closest('a') : null;
    if (a && isDownload(a)) { e.preventDefault(); save(a); }
  }, true);
  // F12 opens the developer tools
  window.addEventListener('keydown', e => { if (e.key === 'F12') { e.preventDefault(); post('\u0001devtools'); } }, true);
})();
