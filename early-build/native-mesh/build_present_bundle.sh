#!/usr/bin/env bash
set -euo pipefail

work=$1
host=$2
root=$3
mesh="$host/build/native-mesh"
toolchain="$work/toolchain"
userland="$work/userland-build"
darwin="$toolchain/darwin/bin"
clang="$userland/xnu-deps/host/bin/xnu-clang"
tools=/home/BUILD_USER/dada/features-r3/userland/root-r43b-audio-desktop-recovery/jb/usr
if [[ "${4:-}" != launch-only ]]; then
    app="$root/Applications/MeshPresent.app"
    mkdir -p "$app"
    cp "$mesh/present-info.plist" "$app/Info.plist"
    cp "$root/share/mesh.metallib" "$app/mesh.metallib"
    cp "$mesh/MeshIcon60@2x.png" "$mesh/MeshIcon60@3x.png" "$app/"
    "$clang" -arch arm64e -Os -fobjc-arc -isysroot "$toolchain/sdk/iPhoneOS26.5.sdk" \
        -framework Foundation -framework UIKit -framework QuartzCore -framework Metal \
        -o "$app/MeshPresent" "$mesh/present.m"
    "${RCODESIGN_BIN:-rcodesign}" sign "$app"
    python3 "$mesh/verify_present_bundle.py" "$app"
fi

"$clang" -arch arm64e -Os -fobjc-arc -isysroot "$toolchain/sdk/iPhoneOS26.5.sdk" \
    -framework Foundation -o "$root/bin/mesh-launch" "$mesh/launch_present.m"
entitlements="$root/bin/mesh-launch.entitlements"
python3 - "$tools/bin/uicache" "$tools/bin/uiopen" "$entitlements" <<'PY'
import plistlib
import struct
import sys
from pathlib import Path

def embedded_entitlements(path):
    binary = path.read_bytes()
    if struct.unpack_from("<I", binary)[0] != 0xfeedfacf:
        raise ValueError("expected a thin Mach-O tool")
    ncmds = struct.unpack_from("<I", binary, 16)[0]
    pos = 32
    for _ in range(ncmds):
        command, size = struct.unpack_from("<II", binary, pos)
        if command == 0x1d:
            offset = struct.unpack_from("<I", binary, pos + 8)[0]
            magic, _, count = struct.unpack_from(">III", binary, offset)
            if magic != 0xfade0cc0:
                raise ValueError("unexpected code signature")
            for slot in range(count):
                kind, pointer = struct.unpack_from(">II", binary, offset + 12 + slot * 8)
                if kind == 5:
                    start = offset + pointer
                    magic, length = struct.unpack_from(">II", binary, start)
                    if magic != 0xfade7171:
                        raise ValueError("unexpected entitlements blob")
                    xml = binary[start + 8:start + length].rstrip(b"\0")
                    return plistlib.loads(xml)
            break
        pos += size
    raise ValueError("existing XML entitlements not found")

register, open_app = [embedded_entitlements(Path(name)) for name in sys.argv[1:3]]
combined = register | open_app
Path(sys.argv[3]).write_bytes(plistlib.dumps(combined))
PY
"$darwin/sigtool-codesign" -f -s - --entitlements "$entitlements" "$root/bin/mesh-launch"
rm -- "$entitlements"
