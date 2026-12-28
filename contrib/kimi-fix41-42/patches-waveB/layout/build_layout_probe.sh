#!/bin/bash
# Build read-only libdada-layout-probe.dylib for arm64e iOS.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WS="$(cd "$SCRIPT_DIR/../.." && pwd)"
SDK="${DADA_IOS_SDK:-$WS/dada-ios26-23G90/tools/iPhoneOS16.5.sdk}"
CC="${CC:-/usr/bin/clang}"
LD="${LD:-/usr/bin/ld}"
OUT_DIR="$SCRIPT_DIR/out"
mkdir -p "$OUT_DIR"

OBJ="$OUT_DIR/dada_layout_probe.o"
DYLIB="$OUT_DIR/libdada-layout-probe.dylib"

"$CC" -target arm64e-apple-ios16.5 -isysroot "$SDK" \
    -fobjc-arc -fblocks -O1 -Wall -Wextra -fno-omit-frame-pointer \
    -c "$SCRIPT_DIR/dada_layout_probe.m" -o "$OBJ"

"$LD" -arch arm64e -platform_version ios 16.5 26.5 -dylib \
    -install_name /redwood/lib/libdada-layout-probe.dylib \
    -syslibroot "$SDK" \
    -framework CoreFoundation -framework Foundation -framework UIKit \
    -framework CoreGraphics -lMobileGestalt -lobjc -lSystem \
    "$OBJ" -no_adhoc_codesign -o "$DYLIB"

rm -f "$OBJ"
ls -la "$DYLIB"
