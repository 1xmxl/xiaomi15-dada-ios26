"""Build audio21-fix16.apfs on top of audio21-fix15.apfs.

Merges `dada-ios26-rotation-compass-20261226/prebuilt-ramdisk/` (verified
Xiaomi 15 SM8750 auto-rotation + level + 9-axis native compass userland):
- `/bin/dada-sensors-service` (0755)
- `/bin/orientd` (0755)
- `/LaunchDaemons/com.redwood.sensors.plist` (0644)
- `/lib/AppleSPULib.plugin/{AppleSPULib,Info.plist}`
- `/lib/IOHIDLib.plugin/{IOHIDLib,Info.plist}`
- `/sensors/odm/etc/sensors/config/*` (83 Xiaomi 15 ODM sensor configs)
- `/sensors/vendor/etc/sensors/*` (2 vendor registry configs)
- Updates `/LaunchDaemons/com.apple.jetsamproperties.V53.plist`:
  `Version4.Daemon.Override["com.redwood.sensors"]` =
  `{ActiveHardMemoryLimit: 64, InactiveHardMemoryLimit: 64, JetsamPriority: 100}`

Keeps ALL audio21-fix15 wins intact (CPU iconservicesagent, CPU widget renderers,
MusicWidgets nofp + lsfix, libredwood26_chrono v3, libdada-clock-still,
libhakios-p3, RedwoodAudio, Wi-Fi, 5G).
"""
from hashlib import sha256
from pathlib import Path
import plistlib
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix15.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix16.apfs'
PREBUILT = Path(
    '${HOME}/.gemini/antigravity/brain/93f8da31-5906-4f7b-bf46-dd9a6ca0fce0'
    '/scratch/rotation-compass-pkg/dada-ios26-rotation-compass-20261226/prebuilt-ramdisk'
)

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    keep_keys = [
        '/lib/RedwoodAudio.driver/RedwoodAudio',
        '/lib/libdada-statusbar-clock.dylib',
        '/lib/libdada-widget-lsfix.dylib',
        '/lib/libredwood26_chrono.dylib',
        '/lib/libdada-clock-still.dylib',
        '/lib/libhakios-p3.dylib',
        '/lib/libhakios-nofp.dylib',
        '/lib/NativeAdrenoMetal.clients',
    ]
    keep_hashes = {k: sha256(files[k][3]).hexdigest() for k in keep_keys}

    # 1. Stage all files from prebuilt-ramdisk/
    added = 0
    for src in sorted(PREBUILT.rglob('*')):
        if not src.is_file():
            continue
        rel = '/' + src.relative_to(PREBUILT).as_posix()
        data = src.read_bytes()
        is_exec = (
            rel.startswith('/bin/')
            or rel.endswith('/AppleSPULib')
            or rel.endswith('/IOHIDLib')
        )
        mode = 0o100755 if is_exec else 0o100644
        if is_exec:
            assert data[:4] == b'\xcf\xfa\xed\xfe', f'not arm64e Mach-O: {src}'
        parent = Path(rel).parent
        while str(parent) != '/':
            pkey = parent.as_posix()
            if pkey not in files:
                files[pkey] = (0o040755, 0, 0, None)
            parent = parent.parent
        files[rel] = (mode, 0, 0, data)
        added += 1
    print(f'staged {added} files from rotation-compass prebuilt-ramdisk/')

    # 2. Update JetsamProperties for com.redwood.sensors
    jp = '/LaunchDaemons/com.apple.jetsamproperties.V53.plist'
    jm, ju, jg, jraw = files[jp]
    jpl = plistlib.loads(jraw)
    v4 = jpl.setdefault('Version4', {})
    daemon = v4.setdefault('Daemon', {})
    override = daemon.setdefault('Override', {})
    override['com.redwood.sensors'] = {
        'ActiveHardMemoryLimit': 64,
        'InactiveHardMemoryLimit': 64,
        'JetsamPriority': 100,
    }
    files[jp] = (jm, ju, jg, plistlib.dumps(jpl, fmt=plistlib.FMT_BINARY, sort_keys=False))
    print('updated com.apple.jetsamproperties.V53.plist: com.redwood.sensors (64/64, prio 100)')

    for k, h in keep_hashes.items():
        assert sha256(files[k][3]).hexdigest() == h, f'unexpected change in {k}'

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix16-ramdisk-') as temp:
        apfs_work = Path(temp) / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    # Verify built output
    _, out_files = inventory(OUTPUT)
    for req in (
        '/bin/dada-sensors-service',
        '/bin/orientd',
        '/LaunchDaemons/com.redwood.sensors.plist',
        '/lib/AppleSPULib.plugin/AppleSPULib',
        '/lib/IOHIDLib.plugin/IOHIDLib',
    ):
        assert req in out_files, f'missing {req}'
    sns_count = sum(1 for k in out_files if k.startswith('/sensors/'))
    assert sns_count >= 80, f'expected >=80 sensor configs, got {sns_count}'
    out_jpl = plistlib.loads(out_files[jp][3])
    assert out_jpl['Version4']['Daemon']['Override']['com.redwood.sensors']['ActiveHardMemoryLimit'] == 64

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, {sns_count} sensor configs, sha256={out_sha})')


if __name__ == '__main__':
    main()
