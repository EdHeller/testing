#!/usr/bin/env python3
"""Tiny expect-style driver for QEMU serial consoles (no pexpect needed).
usage: expect_run.py <log> <steps.json> -- <qemu command ...>
steps.json: list of [regex_to_wait_for_or_null, text_to_send, timeout_seconds, delay_before_send]
A step with a null regex just waits `delay` seconds (blind typing, for boot loaders that talk to VGA only).
Exit status: 0 when every step matched, 1 on a timeout (the log has everything seen)."""
import sys, os, re, json, time, select, subprocess
log, steps = sys.argv[1], json.load(open(sys.argv[2]))
cmd = sys.argv[sys.argv.index('--') + 1:]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
buf = b''; f = open(log, 'wb'); ok = True
def pump(t):
    global buf
    r, _, _ = select.select([p.stdout], [], [], t)
    if r:
        d = os.read(p.stdout.fileno(), 65536)
        if not d: return False
        f.write(d); f.flush(); buf += d
    return True
for rx, send, tmo, delay in steps:
    end = time.time() + tmo
    if rx is None:
        t0 = time.time() + delay
        while time.time() < t0: pump(0.2)
    else:
        pat = re.compile(rx.encode())
        while True:
            m = pat.search(buf)
            if m: buf = buf[m.end():]; break
            if time.time() > end or p.poll() is not None and not pump(0.1):
                print('TIMEOUT waiting for', rx, file=sys.stderr); ok = False; break
            pump(0.2)
        if not ok: break
        t0 = time.time() + delay
        while time.time() < t0: pump(0.1)
    if send:
        p.stdin.write(send.encode()); p.stdin.flush()
t0 = time.time() + 3
while time.time() < t0: pump(0.2)
p.kill(); sys.exit(0 if ok else 1)
