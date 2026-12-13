#!/bin/sh
# Quick checks with qemu-user (no kernel): usage run_user.sh <bindir>
B=$1
run() { printf '%s: ' "$1"; shift; "$@" 2>&1 | head -2 | tr '\n' ' '; echo "rc=$?"; }
run linux-x86_64 "$B/linux-x86_64/program"
run linux-aarch64 qemu-aarch64-static -cpu max "$B/linux-aarch64/program"
run linux-arm qemu-arm-static -cpu max "$B/linux-arm/program"
run linux-riscv64 qemu-riscv64-static -cpu max "$B/linux-riscv64/program"
run cosmo-fat-x86_64 sh "$B/cosmo-fat/program.com"
