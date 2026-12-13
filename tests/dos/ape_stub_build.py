#!/usr/bin/env python3
"""Builds a test file that DOS runs by itself, with the header layout that the playground gives an APE file (see apestub.js and docs/DOS_IN_APE.md):
header (MZ=a, newline, NUL, #: line 2 is a comment; line 3 opens a string that the shell text closes) + shell text + the real-mode stub
build/dos/apestub.asm at 0x1000 + a DOS program + the CDOSNAT1 trailer (offset, size) that the stub finds at the end of the file.

    nasm -f bin build/dos/apestub.asm -o apestub.bin
    python3 tests/dos/ape_stub_build.py apestub.bin hello.exe out/PROGRAM.COM [--fields]

DOS runs the stub, which copies the DOS program (hello.exe: a DJGPP exe with CWSDSTUB.EXE in front) to a temporary file, runs it and deletes it.
Shells run the text after the closing quote (here: a printf).
"""
import struct, sys
args = [a for a in sys.argv if not a.startswith("--")]
stub = bytearray(open(args[1], 'rb').read())
prog = open(args[2], 'rb').read()
assert 0x27 not in stub, "a quote byte in the stub would close the shell string"
hdr = bytearray(0x28)
hdr[0:8] = b"MZ=a\n\0#\0"          # e_cblp = 0x613d, e_cp = 10 (module = 9*512 + 0x613d - 0x1000 = 25405 bytes), e_crlc = 35
struct.pack_into('<HHHHHHHHH', hdr, 8, 0x100, 0x0b00, 0x0b00, 0x0800, 0x1000, 0, 2, 0, 0x2000)   # cparhdr, min, max, ss:sp (module+0x8000+0x1000), csum, ip, cs, lfarlc
hdr[0x1a:0x1c] = b"\0\n"           # e_ovno; the newline ends the comment
hdr[0x1c:0x20] = b"MZ='"
tail = b"'\nprintf 'shell side ran, args: %s\\n' \"$*\"\nexit 0\n"
body = bytearray(hdr) + tail
assert len(body) <= 0x1000 and b"\n" not in hdr[5:0x1b]
body += b"\0" * (0x1000 - len(body)) + stub
body += b"\0" * (0x3000 - len(body))          # the zero relocation table (35 entries) at 0x2000
off = len(body)
trailer = b'CDOSNAT1' + struct.pack('<QQ', off, len(prog)) + bytes(16) + b'CDOSNAT1'
if '--fields' in sys.argv:   # the linker fills in the program's place (offsets 4 and 8 of the stub): no trailer, other data (a zip archive) may follow
    body[0x1004:0x100c] = struct.pack('<II', off, len(prog))
    trailer = b'PK\x05\x06' + bytes(18)
open(args[3], 'wb').write(bytes(body) + prog + trailer)
print("wrote", args[3], "stub", len(stub), "bytes, program at", off, "size", len(prog))
