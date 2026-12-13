/*
 * Copyright 2020 WebAssembly Community Group participants
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

// Warn on close. It's easy to accidentally hit Ctrl+W.
window.addEventListener('beforeunload', event => {
  event.preventDefault();
  event.returnValue = '';
});

// Golden Layout 2 is only published as ES modules, so it's loaded dynamically.
// Pages call `goldenLayoutReady.then(...)` before creating a layout.
const GOLDEN_LAYOUT_URL =
    './vendor/lib/golden-layout/golden-layout.js';
let GoldenLayout, LayoutConfig;
const goldenLayoutReady = import(GOLDEN_LAYOUT_URL).then(module => {
  ({GoldenLayout, LayoutConfig} = module);
});

// Merge |values| into a container's saved component state.
const extendState = (container, values) =>
    container.setState({...(container.state || {}), ...values});

let editor;
const run = debounceLazy(editor => api.compileLinkRun(editor.getValue()), 100);
const setKeyboard = name => editor.setKeyboardHandler(`ace/keyboard/${name}`);

// Toolbar stuff
$('#open').on('click', event => $('#openInput').click());
$('#openInput').on('change', async event => {
  const file = event.target.files[0];
  event.target.value = null; // Clear so same file can be loaded multiple times.

  function readFile(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = event => reject(event.error);
      reader.onloadend = event => resolve(event.target.result);
      reader.readAsText(file);
    });
  }

  editor.setValue(await readFile(file));
  editor.clearSelection();
});
$('#keyboard').on('input', event => setKeyboard(event.target.value));
$('#showTiming').on('click', event => { api.setShowTiming(event.target.checked); });

function EditorComponent(container, state) {
  state = state || {};
  editor = ace.edit(container.element);
  editor.session.setMode('ace/mode/c_cpp');
  editor.setKeyboardHandler('ace/keyboard/vim');
  editor.setValue(state.value || '');
  editor.clearSelection();

  const setFontSize = fontSize => {
    extendState(container, {fontSize});
    editor.setFontSize(`${fontSize}px`);
  };

  setFontSize(state.fontSize || 18);

  editor.on('change', debounceLazy(event => {
    if (editor) extendState(container, {value: editor.getValue()});
  }, 500));

  container.on('fontSizeChanged', setFontSize);
  container.on('resize', debounceLazy(() => editor.resize(), 20));
  container.on('destroy', () => {
    if (editor) {
      editor.destroy();
      editor = null;
    }
  });
}

let term;
let fitAddon;
function TerminalComponent(container, state) {
  state = state || {};
  const fit = () => { if (fitAddon && container.width > 0) fitAddon.fit(); };
  const setFontSize = fontSize => {
    extendState(container, {fontSize});
    term.options.fontSize = Number(fontSize);
    fit();
  };
  const fontSize = state.fontSize || 18;
  term = new Terminal({convertEol: true, disableStdin: true, fontSize});
  fitAddon = new FitAddon.FitAddon();
  term.loadAddon(fitAddon);
  term.open(container.element);
  fit();
  container.on('fontSizeChanged', setFontSize);
  container.on('resize', debounceLazy(fit, 20));
  container.on('show', fit);
  container.on('destroy', () => {
    if (term) {
      term.dispose();
      term = null;
      fitAddon = null;
    }
  });
}

let canvas;
function CanvasComponent(container, state) {
  const canvasEl = document.createElement('canvas');
  canvasEl.className = 'canvas';
  container.element.appendChild(canvasEl);
  // TODO: Figure out how to proxy canvas calls. I started to work on this, but
  // it's trickier than I thought to handle things like rAF. I also don't think
  // it's possible to handle ctx2d.measureText.
  if (canvasEl.transferControlToOffscreen) {
    api.postCanvas(canvasEl.transferControlToOffscreen());
  } else {
    const w = 800;
    const h = 600;
    canvasEl.width = w;
    canvasEl.height = h;
    const ctx2d = canvasEl.getContext('2d');
    const msg = 'offscreenCanvas is not supported :(';
    ctx2d.font = 'bold 35px sans';
    ctx2d.fillStyle = 'black';
    const x = (w - ctx2d.measureText(msg).width) / 2;
    const y = (h + 20) / 2;
    ctx2d.fillText(msg, x, y);
  }
}

// Thin wrapper over GoldenLayout: persists the layout in localStorage, and adds
// a font size selector to each stack's header.
class Layout {
  constructor(options) {
    this.configKey = options.configKey;
    this.config = null;
    try {
      const saved = localStorage.getItem(this.configKey);
      if (saved) this.config = LayoutConfig.fromResolved(JSON.parse(saved));
    } catch (e) {
      console.log('Ignoring invalid saved layout:', e);
    }
    this.config = this.config || options.defaultLayoutConfig;
    this.initialisedCallbacks = [];

    this.gl = new GoldenLayout(document.getElementById('layout'));

    this.gl.on('stateChanged', debounceLazy(() => {
      if (!this.gl.isInitialised) return;
      const state = JSON.stringify(this.gl.saveLayout());
      localStorage.setItem(this.configKey, state);
    }, 500));

    this.gl.on('itemCreated', event => {
      if (event.target.isStack) this.addFontSizeSelector(event.target);
    });

    this.registerComponent('editor', EditorComponent);
    this.registerComponent('terminal', TerminalComponent);
  }

  addFontSizeSelector(stack) {
    const fontSizeEl = document.createElement('div');

    const labelEl = document.createElement('label');
    labelEl.textContent = 'FontSize: ';
    fontSizeEl.appendChild(labelEl);

    const selectEl = document.createElement('select');
    fontSizeEl.className = 'font-size';
    fontSizeEl.appendChild(selectEl);

    const sizes = [6, 7, 8, 9, 10, 11, 12, 14, 18, 24, 30, 36, 48, 60, 72, 96];
    for (let size of sizes) {
      const optionEl = document.createElement('option');
      optionEl.value = size;
      optionEl.textContent = size;
      selectEl.appendChild(optionEl);
    }

    fontSizeEl.addEventListener('change', event => {
      const componentItem = stack.getActiveComponentItem();
      if (componentItem) {
        componentItem.container.emit('fontSizeChanged', event.target.value);
      }
    });

    stack.header.controlsContainerElement.prepend(fontSizeEl);

    const update = componentItem => {
      const state = componentItem && componentItem.container.state;
      if (state && state.fontSize) {
        fontSizeEl.style.display = '';
        selectEl.value = state.fontSize;
      } else {
        fontSizeEl.style.display = 'none';
      }
    };
    const refresh = () => update(stack.getActiveComponentItem());
    stack.on('activeContentItemChanged', update);
    // Components are added to the stack after it's created, and the selected
    // font size lives in component state, so refresh when either changes.
    this.gl.on('initialised', refresh);
    this.gl.on('stateChanged', refresh);
    refresh();
  }

  // Golden Layout 2 emits 'initialised' *before* it creates the components,
  // whereas v1 emitted it afterwards (which is what pages rely on). So
  // 'initialised' callbacks are run by init(), once components exist.
  on(name, callback) {
    if (name === 'initialised') {
      this.initialisedCallbacks.push(callback);
    } else {
      this.gl.on(name, callback);
    }
  }

  registerComponent(name, factory) {
    this.gl.registerComponentFactoryFunction(name, (container, state) => {
      factory(container, state);
      return undefined;
    });
  }

  init() {
    this.gl.loadLayout(this.config);
    for (const callback of this.initialisedCallbacks) callback();
  }

  destroy() { this.gl.destroy(); }
}

class WorkerAPI {
  constructor() {
    this.nextResponseId = 0;
    this.responseCBs = new Map();
    this.worker = new Worker('worker.js');
    const channel = new MessageChannel();
    this.port = channel.port1;
    this.port.onmessage = this.onmessage.bind(this);

    const remotePort = channel.port2;
    this.worker.postMessage({id: 'constructor', data: remotePort},
                            [remotePort]);
  }

  setShowTiming(value) {
    this.port.postMessage({id: 'setShowTiming', data: value});
  }

  terminate() {
    this.worker.terminate();
  }

  async runAsync(id, options) {
    const responseId = this.nextResponseId++;
    const responsePromise = new Promise((resolve, reject) => {
      this.responseCBs.set(responseId, {resolve, reject});
    });
    this.port.postMessage({id, responseId, data : options});
    return await responsePromise;
  }

  async compileToAssembly(options) {
    return this.runAsync('compileToAssembly', options);
  }

  async compileTo6502(options) {
    return this.runAsync('compileTo6502', options);
  }

  compileLinkRun(contents) {
    this.port.postMessage({id: 'compileLinkRun', data: contents});
  }

  postCanvas(offscreenCanvas) {
    this.port.postMessage({id : 'postCanvas', data : offscreenCanvas},
                          [ offscreenCanvas ]);
  }

  onmessage(event) {
    switch (event.data.id) {
      case 'write':
        term.write(event.data.data);
        break;

      case 'runAsync': {
        const responseId = event.data.responseId;
        const promise = this.responseCBs.get(responseId);
        if (promise) {
          this.responseCBs.delete(responseId);
          promise.resolve(event.data.data);
        }
        break;
      }
    }
  }
}

const api = new WorkerAPI();


// ServiceWorker stuff
if (navigator.serviceWorker) {
  navigator.serviceWorker.register('./service_worker.js')
  .then(reg => {
    console.log('Registration succeeded. Scope is ' + reg.scope);
  }).catch(error => {
    console.log('Registration failed with ' + error);
  });
}
