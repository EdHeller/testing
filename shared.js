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

function sleep(ms) {
  return new Promise((resolve, _) => setTimeout(resolve, ms));
}

// Text in guest memory is UTF-8 (file names, arguments, environment variables, canvas text). A string is cut at the first NUL
// byte or after |len| bytes. Bytes that are not valid UTF-8 come out as U+FFFD.
const utf8Decoder = new TextDecoder('utf-8');
const utf8Encoder = new TextEncoder();
// Blocks the thread for |ms| milliseconds (a program without JSPI that sleeps has nothing else to do).
let sleepBuffer = null;
function blockSleep(ms) {
  if (sleepBuffer === null) {
    try { sleepBuffer = new Int32Array(new SharedArrayBuffer(4)); } catch (e) { sleepBuffer = false; }
  }
  const end = performance.now() + ms;
  for (;;) {
    const left = end - performance.now();
    if (left <= 0) return;
    if (sleepBuffer) { try { Atomics.wait(sleepBuffer, 0, 0, left); continue; } catch (e) { sleepBuffer = false; } }
    // (no SharedArrayBuffer, or the main thread of a page, which may not block: spin)
  }
}

function readStr(u8, o, len = -1) {
  const end = len === -1 ? u8.length : Math.min(o + len, u8.length);
  const bytes = u8.subarray(o, end);
  const nul = bytes.indexOf(0);
  return utf8Decoder.decode(nul === -1 ? bytes : bytes.subarray(0, nul));
}

function debounceLazy(f, ms) {
  let waiting = 0;
  let running = false;

  const wait = async () => {
    ++waiting;
    await sleep(ms);
    return --waiting === 0;
  };

  const wrapped = async (...args) => {
    if (await wait()) {
      while (running) await wait();
      running = true;
      try {
        await f(...args);
      } finally {
        running = false;
      }
    }
  };
  return wrapped;
}

const API = (function() {

function jspiSupported() {
  return typeof WebAssembly.Suspending === 'function' && typeof WebAssembly.promising === 'function';
}

class ProcExit extends Error {
  constructor(code) {
    super(`process exited with code ${code}.`);
    this.code = code;
  }
};

class NotImplemented extends Error {
  constructor(modname, fieldname) {
    super(`${modname}.${fieldname} not implemented.`);
  }
}

class AbortError extends Error {
  constructor(msg = 'abort') { super(msg); }
}

class AssertError extends Error {
  constructor(msg) { super(msg); }
}

function assert(cond) {
  if (!cond) {
    throw new AssertError('assertion failed.');
  }
}

function getInstance(module, imports) {
  return WebAssembly.instantiate(module, imports);
}

function getImportObject(obj, names) {
  const result = {};
  for (let name of names) {
    result[name] = obj[name].bind(obj);
  }
  return result;
}

function msToSec(start, end) {
  return ((end - start) / 1000).toFixed(2);
}

const ESUCCESS = 0;
const ENOSYS = 52;
const EBADF = 8;
const EINVAL = 28;

class Memory {
  constructor(memory) {
    this.memory = memory;
    this.buffer = this.memory.buffer;
    this.u8 = new Uint8Array(this.buffer);
    this.u32 = new Uint32Array(this.buffer);
  }

  check() {
    if (this.buffer.byteLength === 0) {
      this.buffer = this.memory.buffer;
      this.u8 = new Uint8Array(this.buffer);
      this.u32 = new Uint32Array(this.buffer);
    }
  }

  read8(o) { return this.u8[o]; }
  read32(o) { return this.u32[o >> 2]; }
  write8(o, v) { this.u8[o] = v; }
  write32(o, v) { this.u32[o >> 2] = v; }
  write64(o, vlo, vhi = 0) { this.write32(o, vlo); this.write32(o + 4, vhi); }

  readStr(o, len) {
    return readStr(this.u8, o, len);
  }

  // Null-terminated string.
  writeStr(o, str) {
    const n = this.write(o, str);
    this.write8(o + n, 0);
    return n + 1;
  }

  write(o, buf) {
    if (buf instanceof ArrayBuffer) {
      return this.write(o, new Uint8Array(buf));
    } else if (typeof buf === 'string') {
      return this.write(o, utf8Encoder.encode(buf));   // UTF-8, so the byte count is not the string's length
    } else {
      const dst = new Uint8Array(this.buffer, o, buf.length);
      dst.set(buf);
      return buf.length;
    }
  }
};

class MemFS {
  constructor(options) {
    const compileStreaming = options.compileStreaming;
    this.hostWrite = options.hostWrite;
    // Optional: receives the raw bytes of everything the program writes to stdout (fd 1) and stderr (fd 2), instead of hostWrite getting text.
    this.hostWriteBytes = options.hostWriteBytes;
    this.stdinBytes = new TextEncoder().encode(options.stdinStr || "");
    this.stdinStrPos = 0;
    // Program output is UTF-8; a character can be split between two writes, so
    // each of stdout and stderr keeps its own streaming decoder.
    this.outDecoders = [null, new TextDecoder(), new TextDecoder()];
    this.memfsFilename = options.memfsFilename;

    this.hostMem_ = null;  // Set later when wired up to application.

    // Imports for memfs module.
    const env = getImportObject(
        this, [ 'abort', 'host_write', 'host_read', 'memfs_log', 'copy_in', 'copy_out', 'host_now_ms' ]);

    this.ready = compileStreaming(this.memfsFilename)
                     .then(module => WebAssembly.instantiate(module, {env}))
                     .then(instance => {
                       this.instance = instance;
                       this.exports = instance.exports;
                       this.mem = new Memory(this.exports.memory);
                       this.exports.init();
                       this.exports.AddDirectoryNode(this.setPath('tmp/'));   // programs expect a /tmp (std::filesystem::temp_directory_path, tmpfile ...)
                     })
  }

  set hostMem(mem) {
    this.hostMem_ = mem;
  }

  setStdinStr(str) {
    this.stdinBytes = new TextEncoder().encode(str);  // UTF-8, so emoji and accents arrive intact
    this.stdinStrPos = 0;
  }

  // Paths are strings; the file system stores them as UTF-8, so every length passed to it is a byte count.
  setPath(path) {
    const bytes = utf8Encoder.encode(path);
    this.mem.check();
    this.mem.write(this.exports.GetPathBuf(), bytes);
    return bytes.length;
  }

  // Makes the folders above |path| if they are missing (so a tar without folder entries, or a file added by its full path, works).
  ensureParents(path) {
    const slash = path.lastIndexOf('/', path.endsWith('/') ? path.length - 2 : path.length);
    if (slash <= 0) return;
    const parent = path.slice(0, slash);
    this.ensureParents(parent);
    this.exports.AddDirectoryNode(this.setPath(parent));
  }

  addDirectory(path) {
    this.ensureParents(path);
    this.exports.AddDirectoryNode(this.setPath(path));
  }

  addFile(path, contents) {
    this.ensureParents(path);
    const length =
        contents instanceof ArrayBuffer ? contents.byteLength : contents.length;
    const inode = this.exports.AddFileNode(this.setPath(path), length);
    const addr = this.exports.GetFileNodeAddress(inode);
    this.mem.check();
    this.mem.write(addr, contents);
  }

  // Returns whether there was a file to remove.
  removeFile(path) {
    return this.exports.RemoveFile(this.setPath(path)) === 0;
  }

  getFileContents(path) {
    const inode = this.exports.FindNode(this.setPath(path));
    const addr = this.exports.GetFileNodeAddress(inode);
    const size = this.exports.GetFileNodeSize(inode);
    return new Uint8Array(this.mem.buffer, addr, size);
  }

  abort() { throw new AbortError(); }

  host_write(fd, iovs, iovs_len, nwritten_out) {
    this.hostMem_.check();
    assert(fd <= 2);
    let size = 0;
    let str = '';
    for (let i = 0; i < iovs_len; ++i) {
      const buf = this.hostMem_.read32(iovs);
      iovs += 4;
      const len = this.hostMem_.read32(iovs);
      iovs += 4;
      if (this.hostWriteBytes) this.hostWriteBytes(fd, this.hostMem_.u8.slice(buf, buf + len));
      else str += (this.outDecoders[fd] || this.outDecoders[1]).decode(this.hostMem_.u8.subarray(buf, buf + len), {stream: true});
      size += len;
    }
    this.hostMem_.write32(nwritten_out, size);
    if (!this.hostWriteBytes) this.hostWrite(str);
    return ESUCCESS;
  }

  host_read(fd, iovs, iovs_len, nread) {
    this.hostMem_.check();
    assert(fd === 0);
    let size = 0;
    for (let i = 0; i < iovs_len; ++i) {
      const buf = this.hostMem_.read32(iovs);
      iovs += 4;
      const len = this.hostMem_.read32(iovs);
      iovs += 4;
      const lenToWrite = Math.min(len, (this.stdinBytes.length - this.stdinStrPos));
      if(lenToWrite === 0){
        break;
      }
      this.hostMem_.u8.set(this.stdinBytes.subarray(this.stdinStrPos, this.stdinStrPos + lenToWrite), buf);
      size += lenToWrite;
      this.stdinStrPos += lenToWrite;
      if(lenToWrite !== len){
        break;
      }
    }
    // For logging
    // this.hostWrite("Read "+ size + "bytes, pos: "+ this.stdinStrPos + "\n");
    this.hostMem_.write32(nread, size);
    return ESUCCESS;
  }

  host_now_ms() { return Date.now(); }

  memfs_log(buf, len) {
    this.mem.check();
    console.log(this.mem.readStr(buf, len));
  }

  copy_out(clang_dst, memfs_src, size) {
    this.hostMem_.check();
    const dst = new Uint8Array(this.hostMem_.buffer, clang_dst, size);
    this.mem.check();
    const src = new Uint8Array(this.mem.buffer, memfs_src, size);
    // console.log(`copy_out(${clang_dst.toString(16)}, ${memfs_src.toString(16)}, ${size})`);
    dst.set(src);
  }

  copy_in(memfs_dst, clang_src, size) {
    this.mem.check();
    const dst = new Uint8Array(this.mem.buffer, memfs_dst, size);
    this.hostMem_.check();
    const src = new Uint8Array(this.hostMem_.buffer, clang_src, size);
    // console.log(`copy_in(${memfs_dst.toString(16)}, ${clang_src.toString(16)}, ${size})`);
    dst.set(src);
  }
}

const RAF_PROC_EXIT_CODE = 0xC0C0A;

// What a WebAssembly trap usually means, for the person whose program stopped with a bare "unreachable executed".
function trapHint(exn) {
  const m = String((exn && exn.message) || '');
  if (/unreachable/i.test(m)) {
    return 'Hint: the program trapped on purpose-built code: abort(), a failed assert(), std::terminate, or a check in the C++ library (an out-of-range std::vector[] or at(), front() of an empty container, ...). Any message about which one is printed above. With "libc++ checks" on (Run options) the library says what it found.';
  }
  if (/memory access out of bounds/i.test(m)) {
    return 'Hint: the program read or wrote outside its memory: a null or dangling pointer, an array index past the end, a buffer overrun. The analyzer (Analyze) and libc++ checks can often point at the line.';
  }
  if (/divide by zero|divide result unrepresentable|integer overflow/i.test(m)) return 'Hint: an integer division by zero (or INT_MIN / -1).';
  if (/call stack|stack overflow/i.test(m)) return 'Hint: the call stack ran out: usually a recursion that does not end, or a very large array on the stack.';
  if (/indirect call|table index is out of bounds|null function/i.test(m)) return 'Hint: a call through a function pointer that is null or has the wrong type.';
  return '';
}

class App {
  constructor(module, memfs, name, ...args) {
    this.argv = [name, ...args];
    this.environ = {USER : 'alice', SDL_VIDEODRIVER : 'canvas', TMPDIR : '/tmp'};   // (SDL's own choice is the canvas anyway; programs started with --batch would otherwise ask for a driver we do not have)
    this.memfs = memfs;
    this.allowRequestAnimationFrame = true;
    this.eventQueue = [];   // mouse and keyboard events from the page, see canvas_pollEvent
    this.stopped = false;
    this.lastYield = 0;
    this.handles = new Map();
    this.nextHandle = 0;

    const env = getImportObject(this, [
      'canvas_arc',
      'canvas_arcTo',
      'canvas_beginPath',
      'canvas_bezierCurveTo',
      'canvas_clearRect',
      'canvas_clip',
      'canvas_closePath',
      'canvas_createImageData',
      'canvas_destroyHandle',
      'canvas_ellipse',
      'canvas_fill',
      'canvas_fillRect',
      'canvas_fillText',
      'canvas_imageDataSetData',
      'canvas_lineTo',
      'canvas_measureText',
      'canvas_moveTo',
      'canvas_pollEvent',
      'canvas_putImageData',
      'canvas_quadraticCurveTo',
      'canvas_rect',
      'canvas_requestAnimationFrame',
      'canvas_restore',
      'canvas_rotate',
      'canvas_save',
      'canvas_scale',
      'canvas_setFillStyle',
      'canvas_setFont',
      'canvas_setGlobalAlpha',
      'canvas_setHeight',
      'canvas_setLineCap',
      'canvas_setLineDashOffset',
      'canvas_setLineJoin',
      'canvas_setLineWidth',
      'canvas_setMiterLimit',
      'canvas_setShadowBlur',
      'canvas_setShadowColor',
      'canvas_setShadowOffsetX',
      'canvas_setShadowOffsetY',
      'canvas_setStrokeStyle',
      'canvas_setTextAlign',
      'canvas_setTextBaseline',
      'canvas_setTransform',
      'canvas_setWidth',
      'canvas_stroke',
      'canvas_strokeRect',
      'canvas_strokeText',
      'canvas_transform',
      'canvas_translate',
    ]);

    const wasi_snapshot_preview1 = getImportObject(this, [
      'proc_exit', 'environ_sizes_get', 'environ_get', 'args_sizes_get',
      'args_get', 'random_get', 'clock_time_get', 'clock_res_get',
      'poll_oneoff', 'sched_yield'
    ]);

    // Fill in some WASI implementations from memfs.
    Object.assign(wasi_snapshot_preview1, this.memfs.exports);

    // Any other WASI function the module imports (and nobody implements) fails
    // with ENOSYS instead of making instantiation fail.
    for (const imp of WebAssembly.Module.imports(module)) {
      if (imp.module === 'wasi_snapshot_preview1' && imp.kind === 'function' &&
          !(imp.name in wasi_snapshot_preview1)) {
        wasi_snapshot_preview1[imp.name] = () => ENOSYS;
      }
    }

    // JavaScript Promise Integration: a program that waits (SDL_Delay, SDL_WaitEvent, any sleep) is suspended
    // here, so the page can deliver input and show the canvas while it waits. Without JSPI such programs
    // can only use the per-frame callbacks (SDL_AppIterate) and a sleep returns at once.
    // A program built for pause and breakpoints (see wasmdebug.js) imports vibe.check and vibe.pause; pause waits, so it needs JSPI too. The page's
    // worker sets API.debugHooks = {check(site) -> 0|1, async pause(site)} before it runs one.
    const debugHooks = API.debugHooks;
    const wantsHooks = !!debugHooks && WebAssembly.Module.imports(module).some(i => i.module === 'vibe');
    this.jspi = jspiSupported() && (wantsHooks || WebAssembly.Module.imports(module).some(i => i.name === 'canvas_pollEvent'));
    const vibe = wantsHooks && this.jspi ? {check: debugHooks.check, pause: new WebAssembly.Suspending(debugHooks.pause)} :
        (WebAssembly.Module.imports(module).some(i => i.module === 'vibe') ? {check: () => 0, pause: () => {}} : undefined);
    if (this.jspi) {
      wasi_snapshot_preview1.poll_oneoff = new WebAssembly.Suspending(this.poll_oneoffAsync.bind(this));
      wasi_snapshot_preview1.sched_yield = new WebAssembly.Suspending(this.sched_yieldAsync.bind(this));
    }

    // A program that waits for input is interactive: its output should appear as it is printed. libc buffers fully unless
    // standard output looks like a terminal (a character device that cannot seek), so say it is one.
    if (this.jspi) {
      const fdstatGet = wasi_snapshot_preview1.fd_fdstat_get;
      wasi_snapshot_preview1.fd_fdstat_get = (fd, buf) => {
        const r = fdstatGet(fd, buf);
        if (r === ESUCCESS && fd <= 2) {
          this.mem.check();
          this.mem.write8(buf, 2);   // __WASI_FILETYPE_CHARACTER_DEVICE
          this.mem.write32(buf + 8, this.mem.read32(buf + 8) & ~((1 << 2) | (1 << 5)));   // no FD_SEEK, no FD_TELL
        }
        return r;
      };
    }

    this.ready = getInstance(module, vibe ? {wasi_snapshot_preview1, env, vibe} : {wasi_snapshot_preview1, env}).then(instance => {
      this.instance = instance;
      this.exports = this.instance.exports;
      this.mem = new Memory(this.exports.memory);
      this.memfs.hostMem = this.mem;
    });
    if (typeof onAppCreated === 'function') onAppCreated(this);
  }

  async run() {
    await this.ready;
    try {
      await (this.jspi ? WebAssembly.promising(this.exports._start)() : this.exports._start());
    } catch (exn) {
      let writeStack = true;
      if (exn instanceof ProcExit) {
        if (exn.code === RAF_PROC_EXIT_CODE) {
          console.log('Allowing rAF after exit.');
          return true;
        }
        // Don't allow rAF unless you return the right code.
        console.log(`Disallowing rAF since exit code is ${exn.code}.`);
        this.allowRequestAnimationFrame = false;
        if (exn.code == 0) {
          return false;
        }
        writeStack = false;
      }

      // Write error message.
      let msg = `\x1b[91mError: ${exn.message}`;
      const hint = trapHint(exn);
      if (hint) msg += `\n\x1b[93m${hint}\x1b[91m`;
      if (writeStack) {
        msg = msg + `\n${exn.stack}`;
      }
      msg += '\x1b[0m\n';
      this.memfs.hostWrite(msg);

      // Propagate error.
      throw exn;
    }
  }

  proc_exit(code) {
    throw new ProcExit(code);
  }

  environ_sizes_get(environ_count_out, environ_buf_size_out) {
    this.mem.check();
    let size = 0;
    const names = Object.getOwnPropertyNames(this.environ);
    for (const name of names) {
      const value = this.environ[name];
      // +2 to account for = and \0 in "name=value\0".
      size += utf8Encoder.encode(name).length + utf8Encoder.encode(String(value)).length + 2;
    }
    // (32-bit slots: a 64-bit write of the count could clobber the size next to it, or the other way round)
    this.mem.write32(environ_count_out, names.length);
    this.mem.write32(environ_buf_size_out, size);
    return ESUCCESS;
  }

  environ_get(environ_ptrs, environ_buf) {
    this.mem.check();
    const names = Object.getOwnPropertyNames(this.environ);
    for (const name of names) {
      this.mem.write32(environ_ptrs, environ_buf);
      environ_ptrs += 4;
      environ_buf +=
          this.mem.writeStr(environ_buf, `${name}=${this.environ[name]}`);
    }
    return ESUCCESS;   // (no terminating NULL pointer: the array has exactly environ_count entries, the buffer comes right after it)
  }

  args_sizes_get(argc_out, argv_buf_size_out) {
    this.mem.check();
    let size = 0;
    for (let arg of this.argv) {
      size += utf8Encoder.encode(arg).length + 1;  // "arg\0" (UTF-8 bytes).
    }
    this.mem.write32(argc_out, this.argv.length);
    this.mem.write32(argv_buf_size_out, size);
    return ESUCCESS;
  }

  args_get(argv_ptrs, argv_buf) {
    this.mem.check();
    for (let arg of this.argv) {
      this.mem.write32(argv_ptrs, argv_buf);
      argv_ptrs += 4;
      argv_buf += this.mem.writeStr(argv_buf, arg);
    }
    return ESUCCESS;   // (no terminating NULL pointer, see environ_get)
  }

  random_get(buf, buf_len) {
    this.mem.check();
    const data = new Uint8Array(this.mem.buffer, buf, buf_len);
    for (let i = 0; i < buf_len; ++i) {
      data[i] = (Math.random() * 256) | 0;
    }
    return ESUCCESS;
  }

  // Clock ids: 0 = realtime, 1 = monotonic, 2/3 = per-process/thread CPU time.
  // Writes a 64-bit nanosecond count to |time_out|.
  clock_time_get(clock_id, precision, time_out) {
    this.mem.check();
    let ms;
    switch (clock_id) {
      case 0: ms = Date.now(); break;
      case 1:
      case 2:
      case 3: ms = performance.now(); break;
      default: return EINVAL;
    }
    const ns = BigInt(Math.floor(ms * 1e6));
    this.mem.write64(time_out, Number(ns & 0xffffffffn), Number(ns >> 32n));
    return ESUCCESS;
  }

  clock_res_get(clock_id, resolution_out) {
    this.mem.check();
    this.mem.write64(resolution_out, 1000);  // 1us.
    return ESUCCESS;
  }

  // poll_oneoff without JSPI: nothing else can run while the program waits (it has the thread), so a wait for a clock really blocks.
  poll_oneoff(in_ptr, out_ptr, nsubscriptions, nevents_out) {
    const prepared = this.pollPrepare(in_ptr, nsubscriptions);
    if (typeof prepared !== 'number' && prepared.wait > 0) blockSleep(prepared.wait);
    return this.pollFinish(out_ptr, nevents_out, prepared);
  }

  sched_yield() { return ESUCCESS; }

  // Reads the subscriptions. Returns an error number, or {wait (ms), subs}.
  pollPrepare(in_ptr, nsubscriptions) {
    this.mem.check();
    if (nsubscriptions === 0) return EINVAL;
    const subs = [];
    const now = clock => clock === 0 ? Date.now() * 1e6 : performance.now() * 1e6;
    let wait = Infinity, anyFd = false;
    for (let i = 0; i < nsubscriptions; ++i) {
      const p = in_ptr + i * 48;
      const type = this.mem.read8(p + 8);
      let deadline = 0, error = 0;
      if (type === 0) {   // clock
        const clock = this.mem.read32(p + 16);
        const timeout = this.mem.read32(p + 24) + this.mem.read32(p + 28) * 2 ** 32;
        const abs = this.mem.u8[p + 40] & 1;
        if (clock > 3) error = EINVAL;
        else {
          deadline = (abs ? timeout - now(clock) : timeout) / 1e6;
          wait = Math.min(wait, Math.max(0, deadline));
        }
      } else if (type === 1 || type === 2) {   // fd_read, fd_write: files and the standard streams are always ready
        anyFd = true;
        if (!this.memfs.exports.FdIsValid(this.mem.read32(p + 16))) error = EBADF;
      } else {
        error = EINVAL;
      }
      subs.push({p, type, deadline, error});
    }
    if (anyFd || wait === Infinity) wait = 0;
    return {wait, subs};
  }

  // Writes the events for the subscriptions that are ready after waiting |prepared.wait| ms.
  pollFinish(out_ptr, nevents_out, prepared) {
    if (typeof prepared === 'number') return prepared;
    const {wait, subs} = prepared;
    this.mem.check();
    let n = 0;
    for (const sub of subs) {
      if (sub.type === 0 && !sub.error && sub.deadline > wait) continue;
      const out = out_ptr + n * 32;
      this.mem.u8.fill(0, out, out + 32);
      this.mem.write32(out, this.mem.read32(sub.p));        // userdata
      this.mem.write32(out + 4, this.mem.read32(sub.p + 4));
      this.mem.u8[out + 8] = sub.error & 255; this.mem.u8[out + 9] = sub.error >> 8;
      this.mem.write8(out + 10, sub.type);
      ++n;
    }
    this.mem.write32(nevents_out, n);
    return ESUCCESS;
  }

  // The suspending versions (see the constructor): wait for the earliest clock subscription, letting the
  // worker handle messages (input, Stop) and draw the canvas meanwhile.
  async poll_oneoffAsync(in_ptr, out_ptr, nsubscriptions, nevents_out) {
    const prepared = this.pollPrepare(in_ptr, nsubscriptions);
    if (typeof prepared === 'number') return prepared;
    const wait = prepared.wait;
    const t = performance.now();
    if (wait > 0 || t - this.lastYield > 8) {
      await new Promise(resolve => setTimeout(resolve, wait));
      this.lastYield = performance.now();
    }
    if (this.stopped) throw new ProcExit(0);
    return this.pollFinish(out_ptr, nevents_out, prepared);
  }

  async sched_yieldAsync() {
    if (performance.now() - this.lastYield > 8) {
      await new Promise(resolve => setTimeout(resolve, 0));
      this.lastYield = performance.now();
    }
    if (this.stopped) throw new ProcExit(0);
    return ESUCCESS;
  }

  // Input events from the page (see the SDL driver); 8 int32s, see SDL_wasmclangvideo.c.
  canvas_pollEvent(ptr) {
    const e = this.eventQueue.shift();
    if (!e) return 0;
    this.mem.check();
    const words = new Int32Array(this.mem.buffer, ptr, 8);
    words.fill(0);
    words[0] = e.type; words[1] = e.a | 0; words[2] = e.b | 0; words[3] = e.c | 0;
    if (e.text) {
      const bytes = new TextEncoder().encode(e.text).subarray(0, 15);
      this.mem.u8.set(bytes, ptr + 16);
    }
    return 1;
  }

  canvas_destroyHandle(handle) {
    this.handles.delete(handle);
  }

  // Canvas API
  canvas_setWidth(width) {
    if (typeof onCanvasUse === 'function') onCanvasUse();
    if (canvas) canvas.width = width;
  }
  canvas_setHeight(height) { if (canvas) canvas.height = height; }
  canvas_requestAnimationFrame() {
    if (typeof onCanvasUse === 'function') onCanvasUse();
    if (this.allowRequestAnimationFrame) {
      requestAnimationFrame(ms => {
        if (this.allowRequestAnimationFrame) {
          if (this.jspi) {   // a frame may sleep (SDL_Delay); errors from it are the program's, reported like the rest
            if (!this.promisingLoop) this.promisingLoop = WebAssembly.promising(this.exports.canvas_loop);
            this.promisingLoop(ms).catch(exn => { if (!(exn instanceof ProcExit)) console.error(exn); });
          } else {
            this.exports.canvas_loop(ms);
          }
        }
      });
    }
  }

  // ImageData stuff
  canvas_createImageData(w, h) {
    if (ctx2d) {
      const imageData = ctx2d.createImageData(w, h);
      const handle = this.nextHandle++;
      this.handles.set(handle, imageData);
      return handle;
    }
    return -1;
  }
  canvas_putImageData(handle, x, y) {
    if (ctx2d) {
      const imageData = this.handles.get(handle);
      if (imageData) {
        ctx2d.putImageData(imageData, x, y);
      }
    }
  }
  canvas_imageDataSetData(handle, buffer, offset, size) {
    const imageData = this.handles.get(handle);
    if (imageData) {
      this.mem.check();
      const src = new Uint8Array(this.mem.buffer, buffer, size);
      imageData.data.set(src, offset);
    }
  }

  // Other Canvas methods.
  canvas_arc(...args) { if (ctx2d) ctx2d.arc(...args); }
  canvas_arcTo(...args) { if (ctx2d) ctx2d.arcTo(...args); }
  canvas_beginPath(...args) { if (ctx2d) ctx2d.beginPath(...args); }
  canvas_bezierCurveTo(...args) { if (ctx2d) ctx2d.bezierCurveTo(...args); }
  canvas_clearRect(...args) { if (ctx2d) ctx2d.clearRect(...args); }
  canvas_clip(value) { if (ctx2d) ctx2d.clip(['nonzero', 'evenodd'][value]); }
  canvas_closePath(...args) { if (ctx2d) ctx2d.closePath(...args); }
  canvas_ellipse(...args) { if (ctx2d) ctx2d.ellipse(...args); }
  canvas_fill(value) { if (ctx2d) ctx2d.fill(['nonzero', 'evenodd'][value]); }
  canvas_fillRect(...args) { if (ctx2d) ctx2d.fillRect(...args); }
  canvas_fillText(text, text_len, x, y) {  // TODO: maxwidth
    this.mem.check();
    if (ctx2d) ctx2d.fillText(this.mem.readStr(text, text_len), x, y);
  }
  canvas_lineTo(...args) { if (ctx2d) ctx2d.lineTo(...args); }
  canvas_measureText(text, text_len) {
    this.mem.check();
    if (ctx2d) return ctx2d.measureText(this.mem.readStr(text, text_len)).width;
    return 0;
  }
  canvas_moveTo(...args) { if (ctx2d) ctx2d.moveTo(...args); }
  canvas_quadraticCurveTo(...args) { if (ctx2d) ctx2d.quadraticCurveTo(...args); }
  canvas_rect(...args) { if (ctx2d) ctx2d.rect(...args); }
  canvas_restore(...args) { if (ctx2d) ctx2d.restore(...args); }
  canvas_rotate(...args) { if (ctx2d) ctx2d.rotate(...args); }
  canvas_save(...args) { if (ctx2d) ctx2d.save(...args); }
  canvas_scale(...args) { if (ctx2d) ctx2d.scale(...args); }
  canvas_setTransform(...args) { if (ctx2d) ctx2d.setTransform(...args); }
  canvas_stroke(...args) { if (ctx2d) ctx2d.stroke(...args); }
  canvas_strokeRect(...args) { if (ctx2d) ctx2d.strokeRect(...args); }
  canvas_strokeText(text, text_len, x, y) {  // TODO: maxwidth
    this.mem.check();
    if (ctx2d) ctx2d.strokeText(this.mem.readStr(text, text_len), x, y);
  }
  canvas_transform(...args) { if (ctx2d) ctx2d.transform(...args); }
  canvas_translate(...args) { if (ctx2d) ctx2d.translate(...args); }

  // Canvas properties.
  canvas_setFillStyle(buf, len) {
    this.mem.check();
    if (ctx2d) ctx2d.fillStyle = this.mem.readStr(buf, len);
  }
  canvas_setFont(buf, len) {
    this.mem.check();
    if (ctx2d) ctx2d.font = this.mem.readStr(buf, len);
  }
  canvas_setGlobalAlpha(value) { if (ctx2d) ctx2d.globalAlpha = value; }
  canvas_setLineCap(value) {
    if (ctx2d) ctx2d.lineCap = ['butt', 'round', 'square'][value];
  }
  canvas_setLineDashOffset(value) { if (ctx2d) ctx2d.lineDashOffset = value; }
  canvas_setLineJoin(value) {
    if (ctx2d) ctx2d.lineJoin = ['bevel', 'round', 'miter'][value];
  }
  canvas_setLineWidth(value) { if (ctx2d) ctx2d.lineWidth = value; }
  canvas_setMiterLimit(value) { if (ctx2d) ctx2d.miterLimit = value; }
  canvas_setShadowBlur(value) { if (ctx2d) ctx2d.shadowBlur = value; }
  canvas_setShadowColor(buf, len) {
    this.mem.check();
    if (ctx2d) ctx2d.shadowColor = this.mem.readStr(buf, len);
  }
  canvas_setShadowOffsetX(value) { if (ctx2d) ctx2d.setShadowOffsetX = value; }
  canvas_setShadowOffsetY(value) { if (ctx2d) ctx2d.setShadowOffsetY = value; }
  canvas_setStrokeStyle(buf, len) {
    this.mem.check();
    if (ctx2d) ctx2d.strokeStyle = this.mem.readStr(buf, len);
  }
  canvas_setTextAlign(value) {
    if (ctx2d)
      ctx2d.textAlign = ['left', 'right', 'center', 'start', 'end'][value];
  }
  canvas_setTextBaseline(value) {
    if (ctx2d)
      ctx2d.textBaseline = [
        'top', 'hanging', 'middle', 'alphabetic', 'ideographic', 'bottom'
      ][value];
  }
}

class Tar {
  constructor(buffer) {
    this.u8 = new Uint8Array(buffer);
    this.offset = 0;
  }

  readStr(len) {
    const result = readStr(this.u8, this.offset, len);
    this.offset += len;
    return result;
  }

  readOctal(len) {
    return parseInt(this.readStr(len), 8);
  }

  alignUp() {
    this.offset = (this.offset + 511) & ~511;
  }

  readEntry() {
    if (this.offset + 512 > this.u8.length) {
      return null;
    }

    const entry = {
      filename : this.readStr(100),
      mode : this.readOctal(8),
      owner : this.readOctal(8),
      group : this.readOctal(8),
      size : this.readOctal(12),
      mtim : this.readOctal(12),
      checksum : this.readOctal(8),
      type : this.readStr(1),
      linkname : this.readStr(100),
    };

    const magic = this.readStr(8);   // "ustar  " (GNU) or "ustar\0" + "00" (POSIX)
    if (magic !== 'ustar  ' && !magic.startsWith('ustar')) {
      return null;
    }

    entry.ownerName = this.readStr(32);
    entry.groupName = this.readStr(32);
    entry.devMajor = this.readStr(8);
    entry.devMinor = this.readStr(8);
    entry.filenamePrefix = this.readStr(155);
    if (entry.type === '') entry.type = '0';   // (old tars: a NUL type is a regular file)
    if (magic === 'ustar' && entry.filenamePrefix && entry.type !== 'L') entry.filename = entry.filenamePrefix + '/' + entry.filename;   // POSIX long names
    this.alignUp();

    if (entry.type === 'x' || entry.type === 'g') {   // pax extended header: "<length> <key>=<value>\n" records (tar -H pax writes them for non-ASCII names)
      const end = this.offset + entry.size;
      const fields = {};
      let p = this.offset;
      while (p < end) {
        let sp = p;
        while (sp < end && this.u8[sp] !== 0x20) ++sp;
        const len = parseInt(utf8Decoder.decode(this.u8.subarray(p, sp)), 10);
        if (!(len > 0)) break;
        const rec = utf8Decoder.decode(this.u8.subarray(sp + 1, p + len - 1));   // without the final newline
        const eq = rec.indexOf('=');
        if (eq > 0) fields[rec.slice(0, eq)] = rec.slice(eq + 1);
        p += len;
      }
      this.offset = end;
      this.alignUp();
      const next = this.readEntry();
      if (next && entry.type === 'x') {
        if (fields.path !== undefined) next.filename = fields.path;
        if (fields.linkpath !== undefined) next.linkname = fields.linkpath;
      }
      return next;
    }
    if (entry.type === 'L') {        // GNU long file name for the next entry.
      const name = readStr(this.u8, this.offset, entry.size);
      this.offset += entry.size;
      this.alignUp();
      const next = this.readEntry();
      if (next) next.filename = name;
      return next;
    }
    if (entry.type === '0') {        // Regular file.
      entry.contents = this.u8.subarray(this.offset, this.offset + entry.size);
      this.offset += entry.size;
      this.alignUp();
    } else if (entry.type !== '5') { // Directory is handled by the caller; links and special files have nothing to unpack.
      this.offset += entry.size;
      this.alignUp();
    }
    return entry;
  }

  untar(memfs) {
    let entry;
    while (entry = this.readEntry()) {
      switch (entry.type) {
      case '0': // Regular file.
        memfs.addFile(entry.filename, entry.contents);
        break;
      case '5':
        memfs.addDirectory(entry.filename);
        break;
      }
    }
  }
}

// The file system of the native app (native/wasmtime-app/): the tools it runs see the same files, as a real folder. The same calls as MemFS, each one a
// synchronous request to the app (a worker may make those), so the code that adds, reads and removes files does not change.
class NativeFS {
  constructor(options) {
    this.hostWrite = options.hostWrite;
    this.hostWriteBytes = options.hostWriteBytes;
    this.memfsFilename = options.memfsFilename;
    this.stdinBytes = new Uint8Array(0);
    this.stdinStrPos = 0;
    this.native = true;
    this.ready = Promise.resolve();
  }
  request(method, route, query, body) {
    const x = new XMLHttpRequest();
    x.open(method, `/_native/${route}${query ? '?' + query : ''}`, false);
    x.responseType = 'arraybuffer';
    x.send(body);
    return x;
  }
  fileQuery(path) { return `path=${encodeURIComponent(path)}`; }
  setStdinStr(str) { this.stdinBytes = new TextEncoder().encode(str); this.stdinStrPos = 0; }
  ensureParents() {}
  addDirectory(path) { this.request('POST', 'mkdir', this.fileQuery(path)); }
  addFile(path, contents) {
    const body = typeof contents === 'string' ? new TextEncoder().encode(contents) : contents;
    const x = this.request('PUT', 'fs', this.fileQuery(path), body);
    if (x.status !== 200) throw new Error(`${path}: ${new TextDecoder().decode(x.response)}`);
  }
  removeFile(path) { return this.request('DELETE', 'fs', this.fileQuery(path)).status === 200; }
  getFileContents(path) {
    const x = this.request('GET', 'fs', this.fileQuery(path));
    if (x.status !== 200) throw new Error(`${path}: no such file`);
    return new Uint8Array(x.response);
  }
  abort() { throw new AbortError(); }
}

class API {
  constructor(options) {
    this.moduleCache = {};
    this.readBuffer = options.readBuffer;
    this.compileStreaming = options.compileStreaming;
    this.hostWrite = options.hostWrite;
    this.clangFilename = options.clang || 'clang';
    this.lldFilename = options.lld || 'lld';
    this.sysrootFilename = options.sysroot || 'sysroot.tar';
    this.showTiming = options.showTiming || false;

    // Layout of sysroot.tar (see build/make_sysroot.sh). The clang resource
    // version is the major version of the bundled clang.
    this.triple = 'wasm32-unknown-wasip1';
    this.libdir = 'lib/wasm32-wasip1';
    this.clangResourceDir = 'lib/clang/23';

    this.clangCommonArgs = [
      '-disable-free',
      '-isysroot', '/',
      '-internal-isystem', '/include/wasm32-wasip1/noeh/c++/v1',
      '-internal-isystem', `/${this.clangResourceDir}/include`,
      '-internal-isystem', '/include/wasm32-wasip1',
      '-internal-isystem', '/include',
      '-ferror-limit', '19',
      '-fmessage-length=0',
      '-fcolor-diagnostics',
    ];

    this.native = !!options.native;   // served by the native app: the tools run there (see NativeFS)
    this.memfs = new (this.native ? NativeFS : MemFS)({
      compileStreaming : this.compileStreaming,
      hostWrite : this.hostWrite,
      memfsFilename : options.memfs || 'memfs',
      hostWriteBytes : options.hostWriteBytes,
    });
    this.ready = this.memfs.ready.then(
        () => { return this.untar(this.memfs, this.sysrootFilename); });
  }

  hostLog(message) {
    const yellowArrow = '\x1b[1;93m>\x1b[0m ';
    this.hostWrite(`${yellowArrow}${message}`);
  }

  async hostLogAsync(message, promise) {
    const start = +new Date();
    this.hostLog(`${message}...`);
    const result = await promise;
    const end = +new Date();
    this.hostWrite(' done.');
    if (this.showTiming) {
      const green = '\x1b[92m';
      const normal = '\x1b[0m';
      this.hostWrite(` ${green}(${msToSec(start, end)}s)${normal}\n`);
    }
    this.hostWrite('\n');
    return result;
  }

  async getModule(name) {
    // lld and clang-tidy are inside clang.xz: one WebAssembly program holds all three (LLVM's multicall build, LLVM_TOOL_LLVM_DRIVER_BUILD), so
    // they share one copy of LLVM and clang; the program name (argv[0]: clang, ld.lld, ld64.lld, wasm-ld, lld-link, clang-tidy) picks the tool.
    // See build/build_llvm.sh.
    if (name === 'lld' || name === 'clang-tidy') name = 'clang';
    // (programs that are driven from JavaScript, the image editor and the decompiler, still run in the page)
    if (this.native && !/^(libresprite|ghidra_decompiler2)$/.test(name)) return {native: name};
    if (this.moduleCache[name]) return this.moduleCache[name];
    const module = await this.hostLogAsync(`Fetching and compiling ${name}`,
                                           this.compileStreaming(name));
    this.moduleCache[name] = module;
    return module;
  }

  async untar(memfs, filename) {
    await this.memfs.ready;
    if (this.native) {   // the app reads the file from the site itself
      const promise = (async () => {
        const x = new XMLHttpRequest();
        x.open('POST', `/_native/untar?name=${encodeURIComponent(filename)}`, false);
        x.send();
        if (x.status !== 200) throw new Error(`unpacking ${filename}: ${x.responseText}`);
      })();
      return this.hostLogAsync(`Unpacking ${filename}`, promise);
    }
    const promise = (async () => {
      const tar = new Tar(await this.readBuffer(filename));
      tar.untar(this.memfs);
    })();
    await this.hostLogAsync(`Untarring ${filename}`, promise);
  }

  // The clang -cc1 command line (without the program name) that compile() runs for C and C++.
  compileArgs(options) {
    const input = options.input;
    const obj = options.obj;
    const opt = options.opt || '2';
    const lang = options.lang || 'c++';
    const exceptions = options.exceptions;
    const includes = (options.includes || []).flatMap(dir => ['-I', dir]);
    let args = this.clangCommonArgs;
    if (exceptions) {
      args = args.map(arg => arg.replace('/noeh/', '/eh/'));
    }
    if (lang === 'c') {
      // The libc++ headers would shadow the C library headers.
      args = args.filter((arg, i) => !arg.includes('/c++/v1') &&
                                     !(arg === '-internal-isystem' &&
                                       args[i + 1].includes('/c++/v1')));
    }
    // setjmp/longjmp (options.sjlj) is built on the exception handling proposal too, also in C.
    const sjlj = !!options.sjlj;
    const ehArgs = (!exceptions && !sjlj) ? [] : [
      '-target-feature', '+exception-handling', '-exception-model=wasm',
      '-mllvm', '-wasm-enable-eh',
      ...(lang === 'c' ? [] : ['-fcxx-exceptions', '-fexceptions']),
      ...(exceptions === 'exnref' || sjlj ? ['-mllvm', '-wasm-use-legacy-eh=false'] : []),
      ...(sjlj ? ['-mllvm', '-wasm-enable-sjlj'] : []),
    ];
    // WebAssembly 3.0 features to use (see wasmfeatures.js), e.g. ['tail-call', 'simd128'].
    const featureArgs = (options.wasm3 || []).flatMap(f => ['-target-feature', `+${f}`]);
    // Extra warning flags (e.g. ['-Wall', '-Wextra']); with lint, only check the code (no object file).
    // -Wlifetime-safety: clang runs its lifetime analysis for C++ by itself; for C it also needs -fexperimental-lifetime-safety-c.
    const warnArgs = [...(options.warn || []), ...(lang === 'c' && (options.warn || []).some(w => /^-Wlifetime-safety/.test(w)) ? ['-fexperimental-lifetime-safety-c'] : [])];
    // options.analyze: the clang static analyzer instead of the syntax check; a string of -analyzer-checker names (core,unix,...)
    const action = options.analyze ? ['-analyze', `-analyzer-checker=${options.analyze}`, '-analyzer-output=text'] : options.lint ? ['-fsyntax-only'] : ['-emit-obj'];
    // extraArgs (clang -cc1 flags, already translated from what the person typed) come after the defaults so they win.
    const extra = options.extraArgs || [];
    // The language standard: modern by default (C23 and C++23 with the GNU extensions), unless the caller names one (options.std) or the
    // compiler options already hold a -std= of their own.
    const stdArgs = (options.std || extra.some(arg => /^-std=/.test(arg))) ? (options.std ? [`-std=${options.std}`] : []) : [`-std=${lang === 'c' ? 'gnu23' : 'gnu++23'}`];
    const noEh = options.noExceptions;   // -fno-exceptions: leave the exception flags out
    // libc++'s checks: 'debug' (the default here: an out-of-range vector[], front() of an empty container ... stops the program with a message),
    // 'extensive', 'fast' (the same checks without messages) or 'none'. Skipped for C, for a -D of the user's own, and when only linting.
    const hardeningMode = options.hardening === undefined ? 'debug' : options.hardening;
    const hardening = lang === 'c' || options.lint || hardeningMode === 'none' || extra.some(arg => /_LIBCPP_HARDENING_MODE/.test(arg)) ? []
      : [`-D_LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_${hardeningMode.toUpperCase()}`];
    // wasi-libc keeps mmap, signal, clock()/times() and getpid() behind opt-in macros (and libraries, see linkArgs): they are on here, so a
    // program that uses them builds without having to know.
    const emulation = options.noEmulation ? [] : ['-D_WASI_EMULATED_MMAN', '-D_WASI_EMULATED_SIGNAL', '-D_WASI_EMULATED_PROCESS_CLOCKS', '-D_WASI_EMULATED_GETPID'];
    return ['-cc1', '-triple', this.triple,
            ...action, ...stdArgs, ...featureArgs, ...emulation, ...hardening, ...(noEh ? ehArgs.filter(a => a !== '-fcxx-exceptions' && a !== '-fexceptions') : ehArgs), ...includes, ...args, ...warnArgs,
            `-O${options.lint ? '0' : opt}`, ...extra,
            ...(options.lint ? [] : ['-o', obj]), '-x', lang, input];
  }

  async compile(options) {
    const input = options.input;
    const contents = options.contents;
    const obj = options.obj;
    // 'c++' (default), 'c' or 'assembler' (wasm assembly, i.e. .s files).
    const lang = options.lang || 'c++';

    await this.ready;
    this.memfs.addFile(input, contents);
    const clang = await this.getModule(this.clangFilename);
    if (lang === 'assembler') {
      return await this.run(clang, 'clang', '-cc1as', '-triple', this.triple,
                            '-filetype', 'obj', '-o', obj, input);
    }
    return await this.run(clang, 'clang', ...this.compileArgs(options));
  }

  async compileToAssembly(options) {
    const input = options.input;
    const output = options.output;
    const contents = options.contents;
    const obj = options.obj;
    const triple = options.triple || 'x86_64';
    const opt = options.opt || '2';

    await this.ready;
    this.memfs.addFile(input, contents);
    const clang = await this.getModule(this.clangFilename);
    await this.run(clang, 'clang', '-cc1', '-S', ...this.clangCommonArgs,
                          `-triple=${triple}`, '-mllvm',
                          '--x86-asm-syntax=intel', `-O${opt}`,
                          '-o', output, '-x', 'c++', input);
    return this.memfs.getFileContents(output);
  }

  async compileTo6502(options) {
    const input = options.input;
    const output = options.output;
    const contents = options.contents;
    const flags = options.flags;

    await this.ready;
    this.memfs.addFile(input, contents);
    const vasm = await this.getModule('vasm6502_oldstyle');
    await this.run(vasm, 'vasm6502_oldstyle', ...flags, '-o', output, input);
    return this.memfs.getFileContents(output);
  }

  // |obj| is a filename, or an array of filenames to link together.
  // The wasm-ld command line (without the program name's module) that link() runs.
  linkArgs(obj, wasm, options = {}) {
    const objs = Array.isArray(obj) ? obj : [obj];
    const eh = !!options.exceptions;
    const stackSize = 1024 * 1024;
    const libdir = this.libdir;
    const crt1 = `${libdir}/crt1-command.o`;
    const builtins =
        `${this.clangResourceDir}/lib/${this.triple}/libclang_rt.builtins.a`;
    return [
        'wasm-ld', '-m', 'wasm32',
        '--export-dynamic',  // TODO required?
        // The canvas_* functions are provided by the host (see shared.js).
        `--allow-undefined-file=${libdir}/libcanvas.imports`,
        '-z', `stack-size=${stackSize}`, ...(eh ? [`-L${libdir}/eh`] : []),
        `-L${libdir}/noeh`, `-L${libdir}`, crt1, ...objs,
        ...(options.cxx === false ? [] : ['-lc++', '-lc++abi']),
        ...(options.sjlj ? ['-lsetjmp'] : []),
        ...(eh ? ['-lunwind'] : []),
        '-lwasi-emulated-mman', '-lwasi-emulated-signal', '-lwasi-emulated-process-clocks', '-lwasi-emulated-getpid', '-lc-printscan-long-double', '-lc', builtins, ...(options.extraArgs || []),
        '-o', wasm];
  }

  async link(obj, wasm, options = {}) {
    await this.ready;
    const lld = await this.getModule(this.lldFilename);
    return await this.run(lld, ...this.linkArgs(obj, wasm, options));
  }

  async run(module, ...args) {
    if (this.native) return module && module.native ? this.runNative(module.native, args) : this.runIsolated(module, [], ...args);
    return this.runIn(this.memfs, module, ...args);
  }

  // Runs a tool in the native app (Wasmtime): the files are the ones NativeFS wrote. Its output goes to hostWrite as it would from App.
  async runNative(name, args) {
    if (!this.quiet) this.hostLog(`${args.join(' ')}\n`);
    const start = +new Date();
    const x = new XMLHttpRequest();
    x.open('POST', '/_native/run', false);
    x.send(JSON.stringify({module: name, args, stdin: new TextDecoder().decode(this.memfs.stdinBytes)}));
    if (x.status !== 200) throw new Error(`${name}: ${x.responseText}`);
    const result = JSON.parse(x.responseText);
    if (result.output) this.hostWrite(result.output);
    if (result.exit !== 0) {
      const exn = new ProcExit(result.exit);
      this.hostWrite(`\x1b[91mError: ${exn.message}\x1b[0m\n`);
      throw exn;
    }
    if (!this.quiet) this.hostWrite('\n');
    if (this.showTiming) this.hostWrite(`\x1b[92m(${msToSec(start, +new Date())}s)\x1b[0m\n`);
    return null;
  }

  // Runs a program in a file system of its own: |files| ([{path, bytes}]) are at its root, which is also its working directory (so
  // fopen("data.txt") finds the project's data.txt), and there is a /tmp. The compiler's files (the sysroot, objects) are not in it.
  async runIsolated(module, files, ...args) {
    const memfs = new MemFS({compileStreaming: this.compileStreaming, hostWrite: this.hostWrite, hostWriteBytes: this.memfs.hostWriteBytes,
                             memfsFilename: this.memfs.memfsFilename});
    await memfs.ready;
    for (const f of files) memfs.addFile(f.path, f.bytes);
    memfs.stdinBytes = this.memfs.stdinBytes;
    memfs.stdinStrPos = 0;
    this.lastIsolated = memfs;   // (kept so the caller can read what the program wrote)
    return this.runIn(memfs, module, ...args);
  }

  async runIn(memfs, module, ...args) {
    if (!this.quiet) this.hostLog(`${args.join(' ')}\n`);   // (quiet: the caller shows the program's output alone)
    const start = +new Date();
    const app = new App(module, memfs, ...args);
    if (this.environ) app.environ = {...app.environ, ...this.environ};   // (extra environment variables for this run, set by the caller)
    const instantiate = +new Date();
    const stillRunning = await app.run();
    const end = +new Date();
    if (!this.quiet) this.hostWrite('\n');
    if (this.showTiming) {
      const green = '\x1b[92m';
      const normal = '\x1b[0m';
      let msg = `${green}(${msToSec(start, instantiate)}s`;
      msg += `/${msToSec(instantiate, end)}s)${normal}\n`;
      this.hostWrite(msg);
    }
    return stillRunning ? app : null;
  }

  async compileLinkRun(contents) {
    const input = `test.cc`;
    const obj = `test.o`;
    const wasm = `test.wasm`;
    await this.compile({input, contents, obj});
    await this.link(obj, wasm);

    const buffer = this.memfs.getFileContents(wasm);
    const testMod = await this.hostLogAsync(`Compiling ${wasm}`,
                                            WebAssembly.compile(buffer));
    return await this.run(testMod, wasm);
  }
}

// What is typed as compiler options, written the way a compiler driver takes them (-fPIC, -O3, -DNAME=1, -std=c++20, -Wall ...), as the
// clang -cc1 command line it needs. |mapPath| maps a file or folder named by an option (-I., -include x.h) to where it is in the file system.
API.cc1Flags = function(tokens, lang, mapPath = p => p) {
  const out = [];
  for (let i = 0; i < tokens.length; ++i) {
    const a = tokens[i], next = () => tokens[++i] ?? '';
    let m;
    if (a === '-fPIC' || a === '-fpic') out.push('-mrelocation-model', 'pic', '-pic-level', a === '-fPIC' ? '2' : '1');
    else if (a === '-fPIE' || a === '-fpie') out.push('-mrelocation-model', 'pic', '-pic-level', a === '-fPIE' ? '2' : '1', '-pic-is-pie');
    else if (/^-fno-(pic|PIC|pie|PIE)$/.test(a)) out.push('-mrelocation-model', 'static');
    else if (/^-g(gdb|[1-3]?)$/.test(a) && a !== '-g0') out.push('-debug-info-kind=constructor', '-dwarf-version=5');
    else if (a === '-g0') { /* no debug information, the default */ }
    else if (a === '-Ofast') out.push('-O3', '-ffast-math');
    else if (/^-O([0-3sz]?)$/.test(a)) out.push(a === '-O' ? '-O1' : a);
    else if ((m = /^-std=(.+)$/.exec(a))) { if (/^(gnu\+\+|c\+\+)/.test(m[1]) === (lang === 'c++')) out.push(a); }   // C++ standards only for C++ files and the reverse
    else if (a === '-I' || a === '-isystem' || a === '-iquote' || a === '-idirafter') out.push(a, mapPath(next()));
    else if (a === '-include') out.push(a, mapPath(next()));
    else if ((m = /^-I(.+)$/.exec(a))) out.push('-I', mapPath(m[1]));
    else if (a === '-D' || a === '-U') out.push(a + next());
    else if (/^-[DU]./.test(a)) out.push(a);
    else if ((m = /^-m(?:arch|cpu)=(.+)$/.exec(a))) out.push('-target-cpu', m[1]);
    else if ((m = /^-mtune=(.+)$/.exec(a))) out.push('-tune-cpu', m[1]);
    else if (a === '-mno-red-zone') out.push('-disable-red-zone');
    else if (a === '-fno-exceptions' || a === '-fno-cxx-exceptions') { /* see noEh: the exception flags are left out */ }
    else if (a === '-Xclang') out.push(next());
    else if (a === '-pthread' || a === '-c' || a === '-S' || a === '-E' || /^-(m32|m64)$/.test(a)) { /* not meaningful here */ }
    // driver options whose clang -cc1 spelling differs (cc1 refuses the driver's spelling: "unknown argument") or that are what cc1 does anyway
    else if (a === '-fno-strict-aliasing') out.push('-relaxed-aliasing');
    else if (a === '-funsigned-char') out.push('-fno-signed-char');
    else if (a === '-fstrict-aliasing' || a === '-fsigned-char' || a === '-fno-math-errno' || a === '-ftrapping-math' || a === '-fno-trapping-math') { /* the default of cc1 */ }
    else if ((m = /^-m(no-)?([a-z][a-z0-9.+_-]*)$/.exec(a)) && !/^(abi|float-abi|relocation-model|code-model|thread-model)/.test(m[2])) out.push('-target-feature', (m[1] ? '-' : '+') + m[2]);
    else out.push(a);   // -W..., -w, -f..., -pedantic and so on go straight through
  }
  return out;
};

API.App = App;
API.MemFS = MemFS;
API.ProcExit = ProcExit;
API.Tar = Tar;
return API;

})();
