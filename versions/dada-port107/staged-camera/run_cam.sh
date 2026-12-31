#!/usr/bin/env bash
set -euo pipefail
cd /dev/shm/dada-v103v-cam
LD=/home/BUILD_USER/.cache/codex-dada-ios26-20261202/linker/bin/arm64-apple-darwin20.0.0-ld
SDK=/home/BUILD_USER/dada/local-dependencies/iPhoneOS16.5.sdk

echo "=== 1. Host ASan+UBSan (camera_preview_pool + camera_pool_policy) ==="
gcc -O2 -g -Wall -Wextra -Werror -Wno-unused-function -fsanitize=address,undefined -fno-sanitize-recover=undefined   -I. test_cam_v103_host.c -lpthread -o test_cam_asan
./test_cam_asan
gcc -O2 -Wall -Wextra -Werror -fsanitize=address,undefined test_rotate.c -o test_rotate
./test_rotate
gcc -O2 -Wall -Wextra -Werror -fsanitize=address,undefined test_dada.c -o test_dada
./test_dada

echo "=== 2. Host TSan (camera_preview_pool RT work-stealing race check) ==="
gcc -O2 -g -Wall -Wextra -Werror -Wno-unused-function -fsanitize=thread   -I. test_cam_v103_host.c -lpthread -o test_cam_tsan
./test_cam_tsan

echo "=== 3. Cross-compile arm64e libdada-camera-media-v103.dylib ==="
# Wave-37 (nx789j): compile hot-loop 30fps preview Bayer ISP (camera_isp.c) at -O3 for full ARM64 NEON vectorization
for src in inject_media.c camera_device.c camera_isp.c; do
  OPT="-O2"
  if [ "$src" = "camera_isp.c" ]; then
    OPT="-O3"
  fi
  clang-21 -target arm64e-apple-ios16.5 -isysroot "$SDK" $OPT -fblocks     -Wno-deprecated-declarations -Wno-format -I. -c "$src" -o "${src%.c}.o"
done

clang-21 --ld-path="$LD" -target arm64e-apple-ios16.5 -isysroot "$SDK" -O2 -dynamiclib   -install_name /redwood/lib/libdada-camera-media.dylib -Wl,-adhoc_codesign   -framework CoreFoundation -framework CoreMedia -framework CoreVideo -framework IOSurface   -lobjc -lSystem -Wl,-undefined,dynamic_lookup   inject_media.o camera_device.o camera_isp.o   -o libdada-camera-media-v103.dylib

# Link only the daemon-specific helper against CMCapture. The local stub
# supplies the framework install name for the older SDK and is never packaged.
echo 'int FigCapturePreloadShaders(void) { return 0; }' > cm_stub.c
clang-21 --ld-path="$LD" -target arm64e-apple-ios16.5 -isysroot "$SDK" -dynamiclib cm_stub.c   -install_name /System/Library/PrivateFrameworks/CMCapture.framework/CMCapture -o cm_stub.dylib
clang-21 --ld-path="$LD" -target arm64e-apple-ios16.5 -isysroot "$SDK" -dynamiclib -Os   -install_name /redwood/lib/libdada-camera-preload.dylib -Wl,-adhoc_codesign   camera_preload.c cm_stub.dylib -o libdada-camera-preload.dylib
echo "=== 4. Hash & inspect dylib ==="
OBJD=$(command -v llvm-objdump-21 || command -v llvm-objdump || true)
if [ -n "$OBJD" ]; then
  if "$OBJD" --macho --section-headers libdada-camera-media-v103.dylib | grep -q "__interpose"; then
    echo "ERROR: __interpose leaked into libdada-camera-media-v103.dylib!"
    exit 1
  fi
  "$OBJD" --macho --dylibs-used libdada-camera-media-v103.dylib
fi
sha256sum libdada-camera-media-v103.dylib
echo "CAM_DYLIB_V103_OK"
