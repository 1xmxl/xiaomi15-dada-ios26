#!/bin/bash
# Rebuild RedwoodAudio HAL plug-in from audio_plugin.c as arm64e.
# usage: build_audio_plugin.sh out.bundle
set -e
ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd)
SRC="$ROOT/userland"
SDK="$ROOT/toolchain/iPhoneOS16.5.sdk"
LD="$ROOT/toolchain/theos-ios-test-210562a/linux/iphone/bin/ld"
OUT=${1:?Specify the output path}
WORK=$(mktemp -d /tmp/raudio.XXXXXXXX)
trap 'rm -rf -- "$WORK"' EXIT
SPEEX_ARCHIVE=${DADA_SPEEX_ARCHIVE:-$ROOT/toolchain/speexdsp-1.2.1.tar.gz}
# Official Xiph SpeexDSP release. Build only the echo canceller and its FFT.
if [[ ! -f "$SPEEX_ARCHIVE" ]]; then
    SPEEX_ARCHIVE="$WORK/speexdsp-1.2.1.tar.gz"
    curl -fsSL --max-time 90 https://downloads.xiph.org/releases/speex/speexdsp-1.2.1.tar.gz -o "$SPEEX_ARCHIVE"
fi
printf '%s  %s\n' 8c777343e4a6399569c72abc38a95b24db56882c83dbdb6c6424a5f4aeb54d3d "$SPEEX_ARCHIVE" | sha256sum -c -
tar -xzf "$SPEEX_ARCHIVE" -C "$WORK"
SPEEX="$WORK/speexdsp-1.2.1"
sed -e 's/@INCLUDE_STDINT@/#include <stdint.h>/' -e 's/@SIZE16@/int16_t/' -e 's/@USIZE16@/uint16_t/' \
    -e 's/@SIZE32@/int32_t/' -e 's/@USIZE32@/uint32_t/' "$SPEEX/include/speex/speexdsp_config_types.h.in" \
    > "$SPEEX/include/speex/speexdsp_config_types.h"
DSP_FLAGS=(-I"$SPEEX/include" -DFLOATING_POINT -DUSE_KISS_FFT -DEXPORT= -fvisibility=hidden)
for component in mdf fftwrap kiss_fft kiss_fftr; do
    clang-21 -target arm64e-apple-ios16.5 -isysroot "$SDK" -O2 "${DSP_FLAGS[@]}" \
        -c "$SPEEX/libspeexdsp/$component.c" -o "$WORK/$component.o"
done
clang-21 -target arm64e-apple-ios16.5 -isysroot "$SDK" -O1 -fno-omit-frame-pointer \
    -I"$SPEEX/include" -c "$SRC/audio_plugin.c" -o "$WORK/audio_plugin.o"
"$LD" -arch arm64e -platform_version ios 16.5 26.5 -bundle \
    -syslibroot "$SDK" -framework CoreFoundation -lSystem \
    "$WORK"/*.o -no_adhoc_codesign -o "$WORK/RedwoodAudio"
cp "$WORK/RedwoodAudio" "$OUT"
ls -la "$OUT"
