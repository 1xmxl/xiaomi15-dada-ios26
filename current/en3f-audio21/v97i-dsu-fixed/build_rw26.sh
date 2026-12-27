#!/bin/bash
# Rebuild libredwood26.dylib (inject26.c) with the WSL toolchain, for arm64e iOS.
# usage: build_rw26.sh out.dylib
set -e
ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd)
SRC="$ROOT/userland"
SDK="$ROOT/toolchain/iPhoneOS16.5.sdk"
LD="$ROOT/toolchain/theos-ios-test-210562a/linux/iphone/bin/ld"
OUT=${1:?Specify the output path}
WORK=$(mktemp -d /tmp/rw26.XXXXXXXX)
trap 'rm -rf -- "$WORK"' EXIT
tr -d '\r' < "$ROOT/../../base-dada/userland/userland/src/IOMobileFramebuffer.tbd" > "$WORK/IOMobileFramebuffer.tbd"
clang-21 -target arm64e-apple-ios16.5 -isysroot "$SDK" -O1 -fblocks -fno-omit-frame-pointer \
    -I"$ROOT/../../base-dada/userland/userland/src" -c "$SRC/inject26.c" -o "$WORK/inject26.o"
"$LD" -arch arm64e -platform_version ios 16.5 26.5 -dylib \
    -install_name /redwood/lib/libredwood26.dylib -syslibroot "$SDK" \
    -framework CoreFoundation -framework IOKit -framework IOSurface -lobjc -lSystem \
    "$WORK/inject26.o" "$WORK/IOMobileFramebuffer.tbd" -no_adhoc_codesign -o "$OUT"
ls -la "$OUT"
