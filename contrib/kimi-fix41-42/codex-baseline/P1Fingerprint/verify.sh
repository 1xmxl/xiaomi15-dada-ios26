#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 -B dt.py
tmp=$(mktemp -d)
trap 'unlink "$tmp/check" 2>/dev/null || true; unlink "$tmp/probe.o" 2>/dev/null || true; rmdir "$tmp"' EXIT
set -- -std=c11 -Wall -Wextra -Werror -I../../v97i-dsu-fixed
clang "$@" -O2 probe.c test.c -o "$tmp/check"
"$tmp/check"
clang "$@" -target arm64-apple-ios16.0 -isysroot ../../dada-ios26-23G90/tools/iPhoneOS16.5.sdk -ffreestanding -c probe.c -o "$tmp/probe.o"
file "$tmp/probe.o"
echo '12 mock cases passed'
