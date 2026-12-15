#!/usr/bin/env bash
set -euo pipefail

work=/mnt/ios26-build
host=/mnt/ios26-host
system="$work/dsu-sysroot"
destination="$host/artifacts/dsu-candidate"
app="$system/System/Cryptexes/App"
exclave="$system/private/preboot/Cryptexes/ExclaveOS"
test -f "$system/sbin/launchd.ios"
test -d "$work/mounts/aux-app/root/System"
test -d "$work/mounts/aux-ex/root/System/ExclaveKit"
mkdir -p "$destination" "$exclave"
if [[ -L "$app" ]]; then unlink "$app"; fi
mkdir -p "$app"
cp -a --no-preserve=ownership "$work/mounts/aux-app/root/." "$app/"
cp -a --no-preserve=ownership "$work/mounts/aux-ex/root/." "$exclave/"
test -f "$app/usr/libexec/browserkitd"
test -f "$exclave/System/ExclaveKit/System/Library/Frameworks/SILManagerComponent.framework/secureindicatorassets/cursor.bin"

builder="$work/sources/hakios-linux/userland/tools/apfs/mkapfs.py"
python3 "$builder" -z -o "$destination/system.apfs.building" \
    "System=$system,manifest=$work/ios26pro/system.manifest"
mv "$destination/system.apfs.building" "$destination/system.apfs"

