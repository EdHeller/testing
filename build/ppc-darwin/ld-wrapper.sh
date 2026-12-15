#!/bin/bash
# powerpc-apple-darwin8-ld: the classic cctools ld (powerpc-apple-darwin8-ld.classic), taking the ld64 flags GCC's driver
# passes. GCC's configure takes any Darwin linker for ld64 when it is not run on a Mac: -demangle and -export_dynamic are
# dropped, and -platform_version macos X Y becomes -macosx_version_min X.
args=()
while [ $# -gt 0 ]; do
  case $1 in
    -demangle|-export_dynamic|-no_deduplicate) ;;
    -platform_version) args+=(-macosx_version_min "$3"); shift 3 ;;
    *) args+=("$1") ;;
  esac
  shift
done
exec "$(dirname "$0")/powerpc-apple-darwin8-ld.classic" "${args[@]}"
