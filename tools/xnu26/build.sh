#!/usr/bin/env bash
# Linux cross-build driver using the recovered 26.5 configuration.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
support="$repo/base-dada/base/xnu-deps"
work=$(pwd -P)
export XNUDEPS="$support"
export DADA_XNU_CLANG=${DADA_XNU_CLANG:-clang-21}
export LD64=$(command -v "${LD64:-ld64}")
export XNU_SDK_PATH="$work/sdk" XNU_SDK_VERSION=26.5
export XNU_PLATFORM_PATH=${XNU_PLATFORM_PATH:-"$work/platform"}
export RC_DARWIN_KERNEL_VERSION=25.5.0 XNU_ARCH=arm64e
[[ "$repo$work" != *" "* ]] || { echo "XNU requires paths without spaces" >&2; exit 1; }
[[ -x "$LD64" ]] || { echo 'Set LD64 to a cctools ld64 executable' >&2; exit 1; }
command -v "$DADA_XNU_CLANG" >/dev/null
test -f xnu-src/osfmk/arm64/genassym.c
test -d sdk/usr/include
test -x "${IIG:?Set IIG to the patched iig executable}"
test -d "$XNU_PLATFORM_PATH"
mkdir -p bin
for tool in xcrun sw_vers install plutil codesign; do
    install -m 755 "$support/host/bin/$tool" "bin/$tool"
done
install -m 755 "$here/xnu-clang" bin/xnu-clang
install -m 755 "$here/xnu-clang" bin/xnu-clang++
install -m 644 "$repo/current/xnu-ptrauth-compat.h" bin/xnu-ptrauth-compat.h
export PATH="$work/bin:$PATH"
if [[ ${1:-} == libraries ]]; then
    exec bash "$here/libraries.sh"
fi
cd "$work/xnu-src"
exec make -j"${JOBS:-2}" SDKROOT=iphoneos ARCH_CONFIGS=ARM64 MACHINE_CONFIGS=BCM2837 KERNEL_CONFIGS=DEVELOPMENT ARCH_STRING_FOR_CURRENT_MACHINE_CONFIG=arm64e BUILD_WERROR=0 BUILD_LTO=0 DO_CTFMERGE=0 BUILD_DSYM=0 HOST_CC="clang -include $support/hostinc/hostcompat.h -I$support/hostinc -Wno-unused-command-line-argument -Wno-error=implicit-function-declaration -lbsd" HOST_FLEX=flex HOST_BISON=bison HOST_GM4=m4 CC="$work/bin/xnu-clang" CXX="$work/bin/xnu-clang++" IIG="$IIG" LOGCOLORS=n "$@"
