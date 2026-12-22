#!/usr/bin/env python3
"""Checks a running wasm-clang-wasmtime (started with --server) through its /_native requests: files, untar, and clang and wasm-ld
compiling and linking a C function natively in Wasmtime. Standard library only (CI runs it on Windows, macOS and Linux).
usage: smoke_test.py [port]   (default 8765)"""
import json, sys, time, urllib.error, urllib.request

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
base = f'http://127.0.0.1:{port}'
failed = 0

def req(method, path, body=None, timeout=900):
    r = urllib.request.Request(base + path, data=body, method=method)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

def check(name, ok, detail=''):
    global failed
    print(('PASS ' if ok else 'FAIL ') + name + (f'  {detail}' if detail and not ok else ''))
    failed += not ok

def run(module, args):
    s, b = req('POST', '/_native/run', json.dumps({'module': module, 'args': args, 'stdin': ''}).encode())
    return json.loads(b) if s == 200 else {'exit': -1, 'output': b.decode(errors='replace')}

for _ in range(60):   # (it may still be starting)
    try:
        s, b = req('GET', '/_native/info', timeout=5)
        break
    except OSError:
        time.sleep(1)
info = json.loads(b)
check('info says native', info.get('native') is True, b)
print('  ', info)
check('the site is served', req('GET', '/index.html')[0] == 200)
check('mkdir', req('POST', '/_native/mkdir?path=%2Fwork%2Fsub')[0] == 200)
check('write a file', req('PUT', '/_native/fs?path=%2Fwork%2Fsub%2Fa%20b.txt', b'hello')[0] == 200)
check('read it back', req('GET', '/_native/fs?path=%2Fwork%2Fsub%2Fa%20b.txt') == (200, b'hello'))
check('remove it', req('DELETE', '/_native/fs?path=%2Fwork%2Fsub%2Fa%20b.txt')[0] == 200)
check('it is gone', req('GET', '/_native/fs?path=%2Fwork%2Fsub%2Fa%20b.txt')[0] == 404)
check('paths cannot leave the folder', req('GET', '/_native/fs?path=..%2F..%2Fetc%2Fhosts')[0] == 400)
check('untar a sysroot', req('POST', '/_native/untar?name=sysroot-cosmo-headers.tar')[0] == 200)

t = time.time()
r = run('clang', ['clang', '--version'])
check('clang --version', r['exit'] == 0 and 'clang version' in r['output'], r)
print(f'   (first clang run, with compiling or loading it: {time.time() - t:.1f}s)')
req('PUT', '/_native/fs?path=%2Fwork%2Ft.c', b'int twice(int x) { return x * 2; }\n')
r = run('clang', ['clang', '-cc1', '-triple', 'wasm32-wasi', '-emit-obj', '-O2', '-o', '/work/t.o', '/work/t.c'])
s, obj = req('GET', '/_native/fs?path=%2Fwork%2Ft.o')
check('clang -cc1 compiles C to a wasm object', r['exit'] == 0 and s == 200 and obj[:4] == b'\0asm', r)
# clang.xz holds lld too (one multicall program): the program name wasm-ld picks lld
r = run('clang', ['wasm-ld', '--no-entry', '--export=twice', '-o', '/work/t.wasm', '/work/t.o'])
s, wasm = req('GET', '/_native/fs?path=%2Fwork%2Ft.wasm')
check('wasm-ld links it', r['exit'] == 0 and s == 200 and wasm[:4] == b'\0asm' and b'twice' in wasm, r)
r = run('clang', ['clang', '-cc1', '-triple', 'wasm32-wasi', '-emit-obj', '-o', '/work/bad.o', '/work/missing.c'])
check('an error gives its exit status and message', r['exit'] != 0 and 'missing.c' in r['output'], r)
print('ALL PASSED' if not failed else f'{failed} FAILED')
sys.exit(1 if failed else 0)
