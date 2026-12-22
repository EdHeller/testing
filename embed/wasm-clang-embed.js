/*
 * wasm-clang-embed.js: editable, runnable C and C++ code blocks for web pages and mdBook
 * books, like the Rust playground buttons in mdBook, but the code is compiled and run
 * entirely in the visitor's browser (clang and lld as WebAssembly). No server needed.
 *
 *   <script src="wasm-clang/wasm-clang-embed.js"></script>
 *
 * Blocks it handles: <pre><code class="language-c">, language-cpp / language-c++ / language-cc, or
 * any element with data-wasm-clang="c" or "c++". Options (as classes or data attributes):
 *   editable           start in edit mode (otherwise there is an Edit button)
 *   noplayground, ignore, no_run   leave the block alone
 *   data-exceptions    C++: allow throw/catch
 *   data-wasm3="off"   don't use WebAssembly 3.0 features (tail calls, SIMD, ...)
 *   data-stdin         text for the program's standard input
 *   data-timeout       stop the program after this many seconds (default: no limit)
 * Lines that start with "//~ " are hidden in the page but are part of the program (like mdBook's "# " lines for Rust).
 * Lines that start with "//@ " are settings for the run, hidden and not part of the program:
 *   //@ args: one "two words" three      the program's arguments
 *   //@ stdin: first line\nsecond line    its standard input (\n is a new line)
 *   //@ env: NAME=value                  an environment variable (repeat the line for more)
 *   //@ file: name.txt: the text\n        a file in its working directory (the program is started in a folder of its own)
 *   //@ expect: text                      what it must print (checked by the book test, mdbook-c-test.js; \n is a new line)
 *   //@ exit: 3                          the exit code it must end with (default 0)
 * Fences and classes as in mdBook: ignore, no_run (no Run button, but the book test builds it), should_panic (the book test wants a
 * non-zero exit code or a trap), compile_fail (it wants an error from the compiler), editable.
 *
 * The files next to this script (clang.xz, which holds clang and lld, the worker, ...) are loaded on the
 * first Run. Set data-base on the script tag to load them from somewhere else.
 */
(function () {
  'use strict';
  const HIDDEN = '//~ ';
  const SETTING = '//@ ';

  // Splits a block's text into the program and its settings. |display| is what the page shows (without hidden lines and settings).
  const unescape = t => t.replace(/\\(n|t|\\)/g, (_, c) => c === 'n' ? '\n' : c === 't' ? '\t' : '\\');
  function splitArgs(text) {
    const out = []; let cur = null, q = null;
    for (const c of text) {
      if (q) { if (c === q) q = null; else cur += c; }
      else if (c === '"' || c === "'") { q = c; cur = cur ?? ''; }
      else if (/\s/.test(c)) { if (cur !== null) { out.push(cur); cur = null; } }
      else cur = (cur ?? '') + c;
    }
    if (cur !== null) out.push(cur);
    return out;
  }
  function parseSource(text) {
    const r = {program: [], display: [], args: [], stdin: null, env: {}, files: {}, expect: null, exit: 0};
    for (const line of text.split('\n')) {
      if (line.startsWith(SETTING) || line === '//@') {
        const m = /^(\w+):\s?(.*)$/.exec(line.slice(SETTING.length));
        if (!m) continue;
        const [, key, value] = m;
        if (key === 'args') r.args.push(...splitArgs(value));
        else if (key === 'stdin') r.stdin = (r.stdin === null ? '' : r.stdin + '\n') + unescape(value);
        else if (key === 'env') { const e = value.indexOf('='); if (e > 0) r.env[value.slice(0, e)] = value.slice(e + 1); }
        else if (key === 'file') { const c = value.indexOf(': '); if (c > 0) r.files[value.slice(0, c)] = unescape(value.slice(c + 2)); }
        else if (key === 'expect') r.expect = (r.expect === null ? '' : r.expect + '\n') + unescape(value);
        else if (key === 'exit') r.exit = parseInt(value, 10) || 0;
      } else if (line.startsWith(HIDDEN) || line === '//~') {
        r.program.push(line.slice(HIDDEN.length));
      } else {
        r.program.push(line);
        r.display.push(line);
      }
    }
    r.program = r.program.join('\n');
    r.display = r.display.join('\n');
    return r;
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = {parseSource, splitArgs};
  if (typeof document === 'undefined') return;

  const script = document.currentScript;
  const base = (script && script.dataset.base) ||
      (script && script.src ? new URL('./', script.src).href : new URL('wasm-clang/', location.href).href);

  const css = `
.wc-block { position: relative; margin: 1em 0; }
.wc-block pre { margin: 0; }
.wc-bar { position: absolute; top: 4px; right: 6px; display: flex; gap: 4px; z-index: 2; opacity: 0.35; transition: opacity .15s; }
.wc-block:hover .wc-bar, .wc-block:focus-within .wc-bar { opacity: 1; }
.wc-bar button { font: 12px/1 system-ui, sans-serif; padding: 4px 8px; border: 1px solid var(--quote-border, #8886); border-radius: 4px;
  background: var(--bg, #fff); color: var(--fg, #222); cursor: pointer; }
.wc-bar button:hover { background: var(--quote-bg, #eee); }
.wc-bar .wc-run { background: #2b7bd8; border-color: #2b7bd8; color: #fff; font-weight: 600; }
.wc-bar .wc-run:hover { background: #1f66b8; }
.wc-bar .wc-stop { background: #c33; border-color: #c33; color: #fff; }
.wc-bar button[hidden] { display: none; }
.wc-edit { display: block; width: 100%; box-sizing: border-box; min-height: 5em; margin: 0; padding: 0.75em 1em; resize: vertical;
  font: inherit; font-family: var(--mono-font, SFMono-Regular, Menlo, Consolas, monospace); font-size: 0.875em; line-height: 1.5; tab-size: 2;
  background: var(--code-bg, var(--quote-bg, #f6f6f6)); color: inherit; border: 1px solid var(--quote-border, #8886); border-radius: 4px; }
.wc-out { margin: 4px 0 0; padding: 0.6em 1em; border-left: 3px solid #2b7bd8; white-space: pre-wrap; word-break: break-word;
  font-family: var(--mono-font, SFMono-Regular, Menlo, Consolas, monospace); font-size: 0.85em; background: var(--quote-bg, #f6f6f6); color: inherit; max-height: 24em; overflow: auto; }
.wc-out.wc-error { border-left-color: #c33; }
.wc-out .wc-diag { color: #c33; display: block; margin-bottom: .4em; }
.wc-out .wc-note { opacity: 0.6; display: block; font-size: 0.9em; }
`;
  const style = document.createElement('style');
  style.textContent = css;
  document.head.append(style);

  // ---- The worker (started on the first Run) ---------------------------------------------
  let worker = null;
  let nextId = 1;
  let busy = null;      // the running request
  const queue = [];

  function startWorker() {
    worker = new Worker(base + 'wasm-clang-embed-worker.js');
    worker.onmessage = event => {
      const d = event.data;
      if (!busy || d.requestId !== busy.requestId) return;
      if (d.id === 'output') busy.onOutput(d.text);
      else if (d.id === 'result') { const done = busy; busy = null; done.resolve(d); next(); }
    };
    worker.onerror = event => {
      if (busy) { const done = busy; busy = null; done.resolve({ok: false, stage: 'worker', diagnostics: 'The compiler failed to load: ' + (event.message || 'is wasm-clang/ next to the page?')}); }
      worker = null;
      next();
    };
  }
  function next() {
    if (busy || !queue.length) return;
    busy = queue.shift();
    if (!worker) startWorker();
    worker.postMessage(busy.msg);
  }
  function request(msg, onOutput) {
    return new Promise(resolve => {
      const requestId = nextId++;
      queue.push({requestId, msg: {...msg, requestId}, onOutput, resolve});
      next();
    });
  }
  function stopCurrent(reason) {
    if (!busy) return;
    const done = busy;
    busy = null;
    if (worker) { worker.terminate(); worker = null; }
    done.resolve({ok: true, stopped: reason, diagnostics: '', exitCode: 0});
    next();
  }

  // ---- WebAssembly 3.0 features -------------------------------------------------------------
  let features = [];
  const loadFeatures = () => new Promise(resolve => {
    if (window.WasmFeatures) return resolve();
    const el = document.createElement('script');
    el.src = base + 'wasmfeatures.js';
    el.onload = el.onerror = resolve;
    document.head.append(el);
  }).then(() => { if (window.WasmFeatures) features = WasmFeatures.codegen(); });
  const featuresReady = loadFeatures();

  // ---- One code block ----------------------------------------------------------------------------
  const LANGS = {c: 'c', cpp: 'c++', 'c++': 'c++', cc: 'c++', cxx: 'c++'};
  function langOf(el) {
    if (el.dataset.wasmClang) return LANGS[el.dataset.wasmClang.toLowerCase()] || 'c';
    for (const cls of el.classList) {
      const m = /^language-(.+)$/.exec(cls);
      if (m && LANGS[m[1].toLowerCase()]) return LANGS[m[1].toLowerCase()];
    }
    return null;
  }

  function enhance(code) {
    if (code.dataset.wcDone) return;
    const lang = langOf(code);
    if (!lang || ['noplayground', 'ignore', 'no_run'].some(c => code.classList.contains(c))) return;
    code.dataset.wcDone = '1';

    const pre = code.closest('pre') || code;
    const full = code.textContent.replace(/\n$/, '');
    const original = full;
    let source = full;
    let editor = null;
    const hasHidden = full.split('\n').some(l => l.startsWith(HIDDEN) || l.startsWith(SETTING) || l === '//~');
    let showingAll = false;

    const wrap = document.createElement('div');
    wrap.className = 'wc-block';
    pre.replaceWith(wrap);
    wrap.append(pre);

    const bar = document.createElement('div');
    bar.className = 'wc-bar';
    const button = (text, title, cls) => {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = text; b.title = title; if (cls) b.className = cls;
      bar.append(b);
      return b;
    };
    const runBtn = button('▶ Run', 'Compile and run (Ctrl+Enter)', 'wc-run');
    const stopBtn = button('■ Stop', 'Stop the program', 'wc-stop');
    const editBtn = button('✎ Edit', 'Edit the code');
    const resetBtn = button('↺ Reset', 'Go back to the original code');
    const copyBtn = button('⧉ Copy', 'Copy the code (with the hidden lines)');
    const eyeBtn = button('👁 Hidden', 'Show or hide the hidden lines (//~ ) and the run settings (//@ )');
    stopBtn.hidden = true; resetBtn.hidden = true; eyeBtn.hidden = !hasHidden;
    copyBtn.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(parseSource(source).program); copyBtn.textContent = '✓ Copied'; } catch (e) { copyBtn.textContent = 'Copy failed'; }
      setTimeout(() => { copyBtn.textContent = '⧉ Copy'; }, 1200);
    });
    eyeBtn.addEventListener('click', () => { showingAll = !showingAll; showVisible(); });
    wrap.prepend(bar);

    const out = document.createElement('pre');
    out.className = 'wc-out';
    out.hidden = true;
    wrap.append(out);

    function showVisible() {
      if (!hasHidden) return;
      code.textContent = showingAll ? source : parseSource(source).display;
      if (window.hljs && window.hljs.highlightElement) { code.removeAttribute('data-highlighted'); window.hljs.highlightElement(code); }
    }
    showVisible();

    function startEditing() {
      if (editor) return;
      editor = document.createElement('textarea');
      editor.className = 'wc-edit';
      editor.spellcheck = false;
      editor.value = source;
      editor.rows = Math.min(30, Math.max(5, source.split('\n').length + 1));
      editor.addEventListener('keydown', e => {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); }
        else if (e.key === 'Tab' && !e.shiftKey) {
          e.preventDefault();
          const s = editor.selectionStart, t = editor.selectionEnd;
          editor.setRangeText('  ', s, t, 'end');
        }
      });
      editor.addEventListener('input', () => { source = editor.value; });
      pre.hidden = true;
      pre.after(editor);
      editBtn.hidden = true;
      resetBtn.hidden = false;
      editor.focus();
    }
    editBtn.addEventListener('click', startEditing);
    resetBtn.addEventListener('click', () => {
      source = original;
      if (editor) { editor.value = source; }
      showVisible();
      out.hidden = true;
    });
    if (code.classList.contains('editable')) startEditing();

    stopBtn.addEventListener('click', () => stopCurrent('stopped'));

    let running = false;
    async function run() {
      if (running) return;
      running = true;
      runBtn.disabled = true; stopBtn.hidden = false;
      out.hidden = false; out.className = 'wc-out'; out.textContent = '';
      const note = document.createElement('span');
      note.className = 'wc-note';
      note.textContent = worker ? 'Compiling…' : 'Loading the compiler (first run only)…';
      out.append(note);
      await featuresReady;
      const useWasm3 = (code.dataset.wasm3 || script?.dataset.wasm3) !== 'off';
      let timer = null;
      const seconds = +(code.dataset.timeout || script?.dataset.timeout || 0);
      const textNode = document.createTextNode('');
      let started = false;
      const parsed = parseSource(source);
      const argsAttr = code.dataset.args ? splitArgs(code.dataset.args) : [];
      const result = request({
        source: parsed.program,
        lang,
        exceptions: code.hasAttribute('data-exceptions') || code.classList.contains('exceptions'),
        wasm3: useWasm3 ? features : [],
        stdin: parsed.stdin !== null ? parsed.stdin : (code.dataset.stdin || ''),
        args: [...argsAttr, ...parsed.args],
        env: parsed.env,
        files: parsed.files,
      }, text => {
        if (!started) { started = true; out.textContent = ''; out.append(textNode); }
        textNode.data += text;
        out.scrollTop = out.scrollHeight;
      });
      if (seconds > 0) timer = setTimeout(() => stopCurrent(`stopped after ${seconds} seconds`), seconds * 1000);
      const result_ = await result;
      clearTimeout(timer);
      running = false; runBtn.disabled = false; stopBtn.hidden = true;
      if (!started) out.textContent = '';
      if (!result_.ok) {
        out.classList.add('wc-error');
        out.textContent = result_.diagnostics || 'The build failed.';
        return;
      }
      if (result_.diagnostics) {   // warnings
        const d = document.createElement('span');
        d.className = 'wc-diag';
        d.textContent = result_.diagnostics;
        out.prepend(d);
      }
      const tail = document.createElement('span');
      tail.className = 'wc-note';
      if (result_.stopped) tail.textContent = `(${result_.stopped})`;
      else if (result_.runError) { out.classList.add('wc-error'); tail.textContent = `(the program failed: ${result_.runError.split('\n')[0]})`; }
      else if (result_.exitCode) { out.classList.add('wc-error'); tail.textContent = `(exit code ${result_.exitCode})`; }
      else if (!started) tail.textContent = '(the program printed nothing)';
      if (tail.textContent) out.append(tail);
    }
    runBtn.addEventListener('click', run);
  }

  function init(root) {
    const scope = root || document;
    scope.querySelectorAll('code[class*="language-"], [data-wasm-clang]').forEach(enhance);
  }
  window.WasmClangEmbed = {init, base};
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => init());
  else init();
})();
