"""Build audio21-fix24.apfs on top of audio21-fix23.apfs.

Addresses the 3 remaining Jetsam kills observed in boot-fix30-fix23-after.log:
- com.apple.ctcategories.service (killed at 68.6s with 24/16 MB cap) -> 64/48 MB (prio 80)
- com.apple.geod (killed at 66.3s) -> 96/64 MB
- com.apple.AccessibilityUIServer (killed at 110.3s) -> 96/64 MB

Preserves ALL verified audio21-fix23 wins (cache+15s+ARC-safe lsfix, CalendarWidgetExtension
console target, SBRendererService 400/400/192 prio=120, AegirPoster XR10->BGRA8,
libdada-ca-filter.dylib, redwood-metal-primer, _rw_schedule_samples ret, no libhakios-mad).
"""
from hashlib import sha256
from pathlib import Path
import plistlib
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix23.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix24.apfs'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

BUMPS = {
    'com.apple.ctcategories.service': (64, 48, 80),
    'com.apple.geod': (96, 64, None),
    'com.apple.AccessibilityUIServer': (96, 64, None),
}


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    jp = '/LaunchDaemons/com.apple.jetsamproperties.V53.plist'
    jm, ju, jg, jraw = files[jp]
    jpl = plistlib.loads(jraw)
    v4 = jpl['Version4']
    daemon_ov = v4['Daemon']['Override']
    xpc_ov = v4['XPCService']['Override']
    app_ov = v4.get('App', {}).get('Override', {})

    for name, (soft, hard, prio) in BUMPS.items():
        target = daemon_ov
        bucket = 'Daemon'
        if name in xpc_ov:
            target, bucket = xpc_ov, 'XPCService'
        elif name in app_ov:
            target, bucket = app_ov, 'App'
        entry = target.setdefault(name, {})
        old_s = entry.get('ActiveSoftMemoryLimit')
        old_h = entry.get('InactiveHardMemoryLimit')
        entry['ActiveSoftMemoryLimit'] = soft
        entry['ActiveHardMemoryLimit'] = soft
        entry['InactiveHardMemoryLimit'] = hard
        if prio is not None:
            entry['JetsamPriority'] = prio
        print(f'jetsam [{bucket}] {name}: {old_s}/{old_h} -> {soft}/{hard} MB' + (f' prio={prio}' if prio else ''))

    files[jp] = (jm, ju, jg, plistlib.dumps(jpl, fmt=plistlib.FMT_BINARY))

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix24-ramdisk-') as temp:
        apfs_work = Path(temp) / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    out_jpl = plistlib.loads(out_files[jp][3])
    ov_d = out_jpl['Version4']['Daemon']['Override']
    ov_x = out_jpl['Version4']['XPCService']['Override']
    assert ov_x['com.apple.springboard.SBRendererService']['ActiveSoftMemoryLimit'] == 400
    assert ov_d['com.apple.ctcategories.service']['ActiveSoftMemoryLimit'] == 64
    assert ov_d['com.apple.geod']['ActiveSoftMemoryLimit'] == 96
    assert (ov_d.get('com.apple.AccessibilityUIServer') or ov_x.get('com.apple.AccessibilityUIServer'))['ActiveSoftMemoryLimit'] == 96
    assert '/lib/libhakios-mad.dylib' not in out_files

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
