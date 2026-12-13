# QEMU matrix: running site-built programs on other systems

Programs come from the playground itself (`build_binaries.js` drives the page with Playwright and saves the
downloads). The test program is a C hello world printing `hello from the playground`.
Everything here is TCG (software) emulation: the container has no `/dev/kvm`. Images and logs live outside the repo
(default `/home/user/kit/qemu/<os>/`, one new directory per download).

| OS / image | CPU flags | Program | Result |
| --- | --- | --- | --- |
| Alpine 3.21 x86_64, kernel 6.12 virt, full system (`run_alpine.sh x86_64`) | `qemu-system-x86_64 -M q35 -cpu max` | `linux-x86_64` (static musl) | ran, `hello`, rc 0 |
| same | same | Cosmopolitan fat `program.com` via `sh` and directly | ran, rc 0 (both) |
| Alpine 3.21 aarch64, full system (`run_alpine.sh aarch64`) | `qemu-system-aarch64 -M virt -cpu cortex-a72` | `linux-aarch64` (static musl) | ran, rc 0 |
| same | same | Cosmopolitan fat `program.com` via `sh` and directly (ARM64 half) | ran, rc 0 (both) |
| same | `-cpu max` (`CPU=max`) | all three | ran, rc 0 |
| qemu-user (`run_user.sh`) | `-cpu max` | linux-aarch64, linux-arm, linux-riscv64 | ran, rc 0 |
| qemu-user + Cosmopolitan `ape-aarch64.elf` loader | default | fat `program.com` ARM64 half | ran, rc 0 |
| NetBSD 9.2 amd64 installer ISO, full system (`run_bsd_vga.py netbsd`) | `-cpu qemu64` | Cosmopolitan fat via `sh` and directly | ran, `hello`, rc 0 (needs `HOME=/tmp`: the installer's `/` is read-only) |
| NetBSD 10.1 **i386** installer ISO (the only 10.x ISO reachable is 32-bit) | `-cpu qemu64` | Cosmopolitan fat | not runnable by design: `this ape program lacks i386 support` (fat = x86-64 + ARM64) |
| OpenBSD 7.8 amd64 installer ISO, full system (`run_bsd_vga.py openbsd`) | `-cpu qemu64` | Cosmopolitan fat via `sh` and directly | **failed**: ksh stops with `syntax error: NUL byte unexpected` (APE header needs a shell that tolerates NUL bytes, or `assimilate`). The README already lists OpenBSD as unsupported. The program itself was not reached |
| FreeBSD amd64 / aarch64 | - | - | not run: `download.freebsd.org`, `ftp.freebsd.org` and other mirrors are blocked by the sandbox proxy (HTTP 403). The only FreeBSD image on archive.org is a 8.4 GB VirtualBox disk (over the 1.5 GB limit) and there is no aarch64 one |
| OpenBSD / NetBSD aarch64 | - | - | not run: no image reachable (the official mirrors are blocked; the only aarch64 NetBSD upload on archive.org is big-endian `aarch64eb`) |
| Windows 11 on ARM, Windows x86-64 | - | `windows-aarch64/program.exe`, `windows-x86_64/program.exe` | **not run**: no Windows image can be fetched here (Microsoft hosts are blocked and a legal automatic download does not exist). wine and box64 are not usable either (see below). Only static validation was done |

Static validation of the Windows programs (`node pe_check.js <exe> <machine>`): `windows-aarch64/program.exe` is
`IMAGE_FILE_MACHINE_ARM64`, console subsystem, imports `api-ms-win-crt-*` and `KERNEL32.dll`, and passes the
`pecheck.js` structure checks (entry point, import table inside the file, no duplicate DLLs). `windows-x86_64` the
same with `AMD64`. This shows the files are well formed, not that they run. (`pecheck.js` also has a rule for
Cosmopolitan's own kernel32 imports; `pe_check.js` skips that rule for the UCRT-linked mingw programs.)

wine 9.0 (x86-64, `apt install wine64`) was installed to try `windows-x86_64/program.exe`; it aborts during
prefix creation with `free(): invalid pointer` in this container, even with `mscoree,mshtml` disabled, so nothing was
learned from it. wine cannot run ARM64 PE on an x86-64 host, and box64 is not installed.

Where the images came from: Alpine from `dl-cdn.alpinelinux.org` (official CDN). OpenBSD 7.8 and NetBSD 9.2/10.1 are
**third-party uploads on archive.org** (the official mirrors are blocked), so their signatures were not verified; the
NetBSD 10.1 file matches the SHA-256 given in its archive.org description.

## Scripts

* `build_binaries.js <repo> <outdir> [target...]`: builds the hello program in the playground for each target.
* `fetch_alpine.sh [dir]`: Alpine netboot kernels and minirootfs; unpacks the aarch64 EFI-zboot kernel to a plain `Image`.
* `run_alpine.sh <x86_64|aarch64> <bindir> [workdir]`: builds an initramfs (minirootfs + programs), boots it, runs the tests, powers off. `CPU=max` overrides the aarch64 CPU.
* `run_user.sh <bindir>`: qemu-user checks.
* `run_bsd_vga.py <openbsd|netbsd> <iso> <bindir> <workdir> [cpu]`: boots the installer on the emulated VGA (OpenBSD's serial console shows no kernel output), types into the installer shell through the QEMU monitor, runs `RUN.SH` from a FAT disk and reads `OUT.TXT` back from it.
* `expect_run.py`: small serial expect driver (used while investigating the OpenBSD serial console; not needed by the others).
* `pe_check.js`: static PE checks.

Needs: `qemu-system-x86`, `qemu-system-arm`, `qemu-user-static`, `cpio`, `mtools`, Pillow (screenshots).
