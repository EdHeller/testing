#!/bin/bash
# Makes a CD image of test programs for a PowerPC Mac (or Infinite Mac's emulated one): a hybrid ISO 9660 / HFS disc,
# which Mac OS X 10.3 and later mount, with a run.sh that runs every program and saves what they print.
#
# Usage: build/ppc-darwin/make_test_iso.sh <out.iso> <program>...
#   On the Mac: open Terminal and type   sh /Volumes/PPCTESTS/run.sh
#   It copies the programs to /tmp (a CD is read-only, and its HFS side has no Unix permissions), runs each, and
#   writes ppc-test-output.txt on the Desktop.
# Needs genisoimage (Ubuntu: apt install genisoimage).
set -euo pipefail
OUT=$(realpath -m "$1"); shift
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir "$T/disc"
names=()
for p; do cp "$p" "$T/disc/"; names+=("$(basename "$p")"); done
{
  cat <<'EOF'
#!/bin/sh
# Runs each test program from this disc and saves the output on the Desktop.
D=$(dirname "$0")
W=/tmp/ppc-tests
rm -rf "$W"; mkdir -p "$W"
OUTFILE="$HOME/Desktop/ppc-test-output.txt"
(
  echo "== $(uname -a)"
  sw_vers 2>/dev/null
EOF
  for n in "${names[@]}"; do
    printf '  cp "$D/%s" "$W/%s"; chmod +x "$W/%s"\n' "$n" "$n" "$n"
    printf '  echo; echo "== %s"; (cd "$W" && ./%s one two); echo "exit $?"\n' "$n" "$n"
  done
  cat <<'EOF'
) 2>&1 | tee "$OUTFILE"
echo
echo "(saved to $OUTFILE)"
EOF
} > "$T/disc/run.sh"
chmod +x "$T/disc/run.sh" "$T/disc"/*
genisoimage -quiet -V PPCTESTS -hfs -hfs-volid PPCTESTS -R -J -o "$OUT" "$T/disc"
ls -l "$OUT"
