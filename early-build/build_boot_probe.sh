#!/usr/bin/env bash
set -euo pipefail

work=/mnt/ios26-build
host=/mnt/ios26-host
src="$work/sources/hakios-linux/userland/userland"
tree="$work/userland-build/userland"
mountpoint -q "$work"
test -f "$work/ios26pro/system.manifest"
test -f "$work/ios26pro/BuildManifest.plist"
python3 - "$work/ios26pro" <<'PY'
from pathlib import Path
import stat
import sys

base = Path(sys.argv[1])
rows = []
for line in (base / 'system.manifest').read_text().splitlines():
    mode, owner, group, path, *target = line.split('\t')
    if path != 'private/var' and not path.startswith('private/var/'):
        continue
    mode = int(mode, 8)
    if stat.S_ISDIR(mode):
        rows.append(f'd\t{stat.S_IMODE(mode):o}\t{owner}\t{group}\t/{path}')
    elif stat.S_ISLNK(mode):
        rows.append(f'l\t{target[0]}\t/{path}')
assert rows and rows[0].endswith('/private/var')
(base / 'var.skel').write_text('\n'.join(rows) + '\n')
PY

# The published source omits the older plugin's generated AIR headers.
# This experiment prepares the DSU root and early startup without that plugin.
python3 - "$src/build.sh" "$tree/build.sh" "$work/toolchain/darwin/bin/sigtool-codesign" <<'PY'
from pathlib import Path
import sys

source = Path(sys.argv[1]).read_text()
lines = source.splitlines(keepends=True)
for target, length in (('obj/libredwoodmetal.dylib src/redwoodmetal.m', 3),
                       ('obj/RedwoodMetal src/redwoodmetal.m', 2)):
    match, = (index for index, line in enumerate(lines) if target in line)
    for index in range(match - length + 1, match + 1):
        lines[index] = '# omitted from boot-only probe: ' + lines[index]
source = ''.join(lines).replace('/usr/bin/codesign', sys.argv[3])
source = source.replace('/bin/cp -RX', '/bin/cp -R --no-preserve=xattr')
source = source.replace('/bin/cp -cR', '/bin/cp -al')
for kind in ('OS', 'App'):
    mount = f'sysroot/System/Cryptexes/{kind}'
    source = source.replace(f' then cp -al $IOS/cryptex{"-app" if kind == "App" else ""} {mount}; fi',
                            f' then [ ! -L {mount} ] || unlink {mount}; '
                            f'cp -al $IOS/cryptex{"-app" if kind == "App" else ""} {mount}; fi')
source = source.replace(' -o system.apfs System=',
                        ' -o /mnt/ios26-host/artifacts/diagnostic/system.apfs System=')
Path(sys.argv[2]).write_text(source)
PY

export PATH="$work/toolchain/bin:$PATH"
ln -sfn "$work/toolchain/darwin/bin/arm64-apple-darwin20.0.0-codesign_allocate" \
    "$work/toolchain/bin/codesign_allocate"
export CODESIGN_ALLOCATE="$work/toolchain/bin/codesign_allocate"
export IOS="$work/ios26pro" CACHE="$work/ios26pro/cache-v53ap"
export IOS_SDK="$work/toolchain/sdk/iPhoneOS26.5.sdk"
export ARCH=arm64e REST=1 OSLOG= RC=rc.launchd
export SYSROOT_DIR="$work/dsu-sysroot"
if [[ ! -d "$SYSROOT_DIR" ]]; then
    cp -al "$IOS/rootfs" "$SYSROOT_DIR"
    touch "$SYSROOT_DIR/.clone-complete"
fi
mkdir -p "$host/artifacts/diagnostic"
cd "$tree"
bash ./build.sh
cp -p root.apfs "$host/artifacts/diagnostic/root.apfs"
cd "$host/artifacts/diagnostic"
sha256sum root.apfs system.apfs > SHA256SUMS.txt
