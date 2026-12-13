// Worker for vibe.js: compiles one C or C++ source with clang, links it
// with lld and runs the WebAssembly program, streaming what it prints.
//
// Messages in:  {requestId, source, lang: 'c' | 'c++', std, opt: '0'..'3' | 's' | 'z', exceptions, wasm3: [features], stdin, args: [..], env: {NAME: value}}
// Messages out: {id: 'output', requestId, text}                       (while the program runs)
//               {id: 'result', requestId, ok, diagnostics, exitCode, runError, features, stage}

self.importScripts('shared.js', 'loader.js', 'wasmfeatures.js');

const ANSI = /\x1b\[[0-9;]*m/g;
let log = '';

// What the compiler and linker print is kept for the diagnostics; the program's own output does not come through here.
const api = new API({
    ...apiFetchOptions,
    hostWrite(s) {
        log += s.replace(ANSI, '');
    },
});

let ehLoaded = false;
async function loadEh() {
    if (ehLoaded) return;
    await api.untar(api.memfs, 'sysroot-wasi-eh.tar');
    ehLoaded = true;
}

// Compiler messages without the progress lines the tools print.
const diagnostics = text =>
        text.split('\n').filter(line => !line.startsWith('>') && !/^\s*done\./.test(line) && !/^Error: process exited with code \d+\.?$/.test(line.trim()) && line.trim() !== '').join('\n');

async function build(msg) {
    const cxx = msg.lang !== 'c';
    const exceptions = cxx && msg.exceptions ? 'exnref' : undefined;
    await api.ready;
    if (exceptions) await loadEh();
    const input = cxx ? 'main.cc' : 'main.c';
    await api.compile({input, contents: new TextEncoder().encode(msg.source), obj: 'main.o',
                                          lang: cxx ? 'c++' : 'c', std: msg.std, opt: /^[0-3sz]$/.test(msg.opt) ? msg.opt : undefined, exceptions, wasm3: msg.wasm3 || []});
    await api.link('main.o', 'program.wasm', {exceptions, cxx});
    return api.memfs.getFileContents('program.wasm').slice();
}

// ---- The program's WASI ---------------------------------------------------------------------------------------
// The compiler needs a file system of its own (headers, object files), but the program it builds does not: it runs on this small WASI, which has
// standard input, output and error, the arguments and environment, the clocks, random numbers and exit, and no files or directories (it
// is told there are no preopened directories). Anything else a program asks of WASI is answered "not supported".

const ESUCCESS = 0, EBADF = 8, EINVAL = 28, ENOENT = 44, ENOSYS = 52, ESPIPE = 70;

class ProgramExit extends Error {
    constructor(code) {
        super(`exit ${code}`);
        this.code = code;
    }
}

let sleep_buffer = null;

function sleep(ms) {
    if (sleep_buffer === null) {
        try {
            sleep_buffer = new Int32Array(new SharedArrayBuffer(4));
        } catch (e) {
            sleep_buffer = false;
        }
    }
    const end = performance.now() + ms;
    for (;;) {
        const left = end - performance.now();
        if (left <= 0) {
            return;
        }
        if (sleep_buffer) {
            Atomics.wait(sleep_buffer, 0, 0, left);
        }
        // (without SharedArrayBuffer the thread spins until the time is up)
    }
}

// Runs the program; returns its exit code. |write| gets what it prints, as text.
function run_program(module, args, env, stdin, write) {
    const encoder = new TextEncoder();
    const decoders = { 1: new TextDecoder(), 2: new TextDecoder() };
    const argv = ['program.wasm', ...args].map(a => encoder.encode(a + '\0'));
    const environ = Object.entries(env).map(([name, value]) => encoder.encode(`${name}=${value}\0`));
    const input = encoder.encode(stdin);
    let input_position = 0;
    let memory = null;
    const view = () => new DataView(memory.buffer);
    const bytes = () => new Uint8Array(memory.buffer);

    function write_strings(strings, pointers, buffer) {
        const v = view();
        const b = bytes();
        for (const s of strings) {
            v.setUint32(pointers, buffer, true);
            pointers += 4;
            b.set(s, buffer);
            buffer += s.length;
        }
        return ESUCCESS;
    }

    function sizes(strings, count_pointer, size_pointer) {
        view().setUint32(count_pointer, strings.length, true);
        view().setUint32(size_pointer, strings.reduce((n, s) => n + s.length, 0), true);
        return ESUCCESS;
    }

    const wasi = {
        args_sizes_get: (count, size) => sizes(argv, count, size),
        args_get: (pointers, buffer) => write_strings(argv, pointers, buffer),
        environ_sizes_get: (count, size) => sizes(environ, count, size),
        environ_get: (pointers, buffer) => write_strings(environ, pointers, buffer),
        clock_res_get(id, pointer) {
            view().setBigUint64(pointer, 1000n, true);
            return ESUCCESS;
        },
        clock_time_get(id, precision, pointer) {
            const ns = id === 0 ? Date.now() * 1e6 : performance.now() * 1e6;
            view().setBigUint64(pointer, BigInt(Math.floor(ns)), true);
            return ESUCCESS;
        },
        fd_write(fd, iovs, count, written_pointer) {
            if (fd !== 1 && fd !== 2) {
                return EBADF;
            }
            const v = view();
            let total = 0;
            for (let i = 0; i < count; i++) {
                const start = v.getUint32(iovs + i * 8, true);
                const length = v.getUint32(iovs + i * 8 + 4, true);
                const text = decoders[fd].decode(bytes().subarray(start, start + length), { stream: true });
                if (text) {
                    write(text);
                }
                total += length;
            }
            v.setUint32(written_pointer, total, true);
            return ESUCCESS;
        },
        fd_read(fd, iovs, count, read_pointer) {
            if (fd !== 0) {
                return EBADF;
            }
            const v = view();
            let total = 0;
            for (let i = 0; i < count && input_position < input.length; i++) {
                const start = v.getUint32(iovs + i * 8, true);
                const length = v.getUint32(iovs + i * 8 + 4, true);
                const chunk = input.subarray(input_position, input_position + length);
                bytes().set(chunk, start);
                input_position += chunk.length;
                total += chunk.length;
            }
            v.setUint32(read_pointer, total, true);
            return ESUCCESS;
        },
        fd_close: fd => (fd <= 2 ? ESUCCESS : EBADF),
        fd_fdstat_get(fd, pointer) {
            if (fd > 2) {
                return EBADF;
            }
            const v = view();
            bytes().fill(0, pointer, pointer + 24);
            v.setUint8(pointer, 2); // a character device: a terminal, for isatty
            v.setBigUint64(pointer + 8, fd === 0 ? 2n : 64n, true); // the right to read (standard input) or to write
            return ESUCCESS;
        },
        fd_filestat_get(fd, pointer) {
            if (fd > 2) {
                return EBADF;
            }
            bytes().fill(0, pointer, pointer + 64);
            view().setUint8(pointer + 16, 2);
            return ESUCCESS;
        },
        fd_seek: fd => (fd <= 2 ? ESPIPE : EBADF),
        fd_tell: fd => (fd <= 2 ? ESPIPE : EBADF),
        fd_prestat_get: () => EBADF, // no preopened directories
        fd_prestat_dir_name: () => EBADF,
        path_open: () => ENOENT,
        poll_oneoff(subscriptions, events, count, events_pointer) {
            // Clocks: wait for the shortest. Standard input and output are always ready.
            const v = view();
            let wait = Infinity;
            for (let i = 0; i < count; i++) {
                const at = subscriptions + i * 48;
                if (v.getUint8(at + 8) === 0) {
                    const timeout = Number(v.getBigUint64(at + 24, true)) / 1e6;
                    const absolute = (v.getUint16(at + 40, true) & 1) !== 0;
                    wait = Math.min(wait, absolute ? timeout - (v.getUint32(at + 16, true) === 0 ? Date.now() : performance.now()) : timeout);
                } else {
                    wait = 0;
                }
            }
            if (wait > 0 && wait !== Infinity) {
                sleep(wait);
            }
            for (let i = 0; i < count; i++) {
                const at = subscriptions + i * 48;
                const out = events + i * 32;
                bytes().fill(0, out, out + 32);
                v.setBigUint64(out, v.getBigUint64(at, true), true); // userdata
                v.setUint8(out + 10, v.getUint8(at + 8)); // the kind of event
            }
            v.setUint32(events_pointer, count, true);
            return ESUCCESS;
        },
        proc_exit(code) {
            throw new ProgramExit(code);
        },
        random_get(pointer, length) {
            for (let done = 0; done < length; done += 65536) {
                crypto.getRandomValues(bytes().subarray(pointer + done, pointer + Math.min(length, done + 65536)));
            }
            return ESUCCESS;
        },
        sched_yield: () => ESUCCESS,
    };

    // Whatever else the program imports gets the answer "not supported", so that it still links.
    const imports = {};
    for (const { module: name, name: item, kind } of WebAssembly.Module.imports(module)) {
        imports[name] = imports[name] || {};
        if (kind === 'function') {
            imports[name][item] = name === 'wasi_snapshot_preview1' && wasi[item] ? wasi[item] : () => ENOSYS;
        }
    }
    const instance = new WebAssembly.Instance(module, imports);
    memory = instance.exports.memory;
    let code = 0;
    try {
        instance.exports._start();
    } catch (e) {
        if (!(e instanceof ProgramExit)) {
            throw e;
        }
        code = e.code;
    }
    for (const fd of [1, 2]) {
        const rest = decoders[fd].decode();
        if (rest) {
            write(rest);
        }
    }
    return code;
}

self.onmessage = async event => {
    const msg = event.data;
    log = '';
    let bytes;
    try {
        bytes = await build(msg);
    } catch (e) {
        self.postMessage({id: 'result', requestId: msg.requestId, ok: false, stage: 'compile',
                                            diagnostics: diagnostics(log) || e.message});
        return;
    }
    const diag = diagnostics(log);
    let exitCode = 0, runError = null;
    try {
        exitCode = run_program(await WebAssembly.compile(bytes), msg.args || [], msg.env || {}, msg.stdin || '', text => {
            self.postMessage({id: 'output', requestId: msg.requestId, text});
        });
    } catch (e) {
        runError = e.message;
    }
    self.postMessage({id: 'result', requestId: msg.requestId, ok: true, diagnostics: diag, exitCode, runError,
                                        features: WasmFeatures.used(bytes)});
};
