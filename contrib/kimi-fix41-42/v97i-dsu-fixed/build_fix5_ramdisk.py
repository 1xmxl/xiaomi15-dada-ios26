"""Build lean audio21-fix5.apfs on top of audio21-fix2.apfs.

Why fix5 instead of fix4:
- audio21-fix4.apfs raised 11 daemons to 48-198 MiB, pinned lsd (EnablePressuredExit=False),
  and set AccessibilityUIServer/SBRendererService InactiveHard=192 MiB. Under multitasking that
  triggered JETSAM_REASON_MEMORY_HIGHWATER, a 22x InputUI loop, and 3x SpringBoard exit(1).
- fix5 keeps audio21-fix2.apfs's exact working RedwoodAudio, statusbar-clock, fix-trollstore,
  and widget/spotlight dylibs (proven 0 SpringBoard exits!), and applies ONLY the surgical,
  low-RAM fixes that eliminate the live CPU/Jetsam storms seen in boot-fix4e-apps.log:
    1. WirelessRadioManager: 32/24 MiB (fixes 10s PERPROCESSLIMIT restart loop).
    2. cloudd: ThrottleInterval=300 (stops SIGTRAP CPU storm; keeps cloudd enabled).
    3. bluetoothd: ThrottleInterval=30.
    4. lsd: 48/32 MiB (keep EnablePressuredExit=True so idle memory is reclaimable).
    5. chronod: 96/64 MiB (prevents low-memory widget kills without pinning 198 MiB).
    6. gamepolicyd: 32/24 MiB, localizationswitcherd: 32/24 MiB.
    7. liveactivitiesd: 32/24 MiB inside JetsamProperties (no deprecated top-level key).
    8. 05-face-id plist typo cleanup (AuthenticationServicesAgent EnablePressuredExit).
"""
from hashlib import sha256
import json
from pathlib import Path
import plistlib
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
PATCHES = WORKSPACE / 'patches-overnight'
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix2.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix5.apfs'

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PATCHES / '05-face-id'))

from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
import patch_faceid_compat as p_faceid  # noqa: E402


def dump_bplist(obj):
    return plistlib.dumps(obj, fmt=plistlib.FMT_BINARY, sort_keys=False)


def set_throttle(files, path, seconds):
    mode, uid, gid, raw = files[path]
    p = plistlib.loads(raw)
    p['ThrottleInterval'] = int(seconds)
    files[path] = (mode, uid, gid, dump_bplist(p))


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    orig_audio = sha256(files['/lib/RedwoodAudio.driver/RedwoodAudio'][3]).hexdigest()
    orig_clock = sha256(files['/lib/libdada-statusbar-clock.dylib'][3]).hexdigest()
    orig_fixts = sha256(files['/bin/fix-trollstore'][3]).hexdigest()
    orig_ws = sha256(files['/lib/libdada-widget-spotlight.dylib'][3]).hexdigest()

    # 1. Surgical Jetsam overrides (lean limits, reclaimable)
    jpath = '/LaunchDaemons/com.apple.jetsamproperties.V53.plist'
    jmode, juid, jgid, jraw = files[jpath]
    jplist = plistlib.loads(jraw)
    dov = jplist['Version4']['Daemon']['Override']
    lean_limits = {
        'com.apple.WirelessRadioManager': (32, 24),
        'com.apple.lsd': (48, 32),
        'com.apple.chronod': (96, 64),
        'com.apple.gamepolicyd': (32, 24),
        'com.apple.localizationswitcherd': (32, 24),
        'com.apple.liveactivitiesd': (32, 24),
        'com.apple.donotdisturbd': (24, 16),
    }
    for label, (soft, hard) in lean_limits.items():
        e = dov.setdefault(label, {})
        e['ActiveSoftMemoryLimit'] = max(int(e.get('ActiveSoftMemoryLimit', 0)), soft)
        e['InactiveHardMemoryLimit'] = max(int(e.get('InactiveHardMemoryLimit', 0)), hard)
    files[jpath] = (jmode, juid, jgid, dump_bplist(jplist))

    # 2. Inline liveactivitiesd fix (fix ThrottleInterval str->int, remove deprecated top-level key)
    lapath = '/LaunchDaemons/com.apple.liveactivitiesd.plist'
    lam, lau, lag, lar = files[lapath]
    la = plistlib.loads(lar)
    la['ThrottleInterval'] = 3
    la.pop('JetsamMemoryLimit', None)
    la.pop('ActiveSoftMemoryLimit', None)
    la.pop('InactiveHardMemoryLimit', None)
    la['JetsamProperties'] = {
        'ActiveSoftMemoryLimit': 32,
        'InactiveHardMemoryLimit': 24,
    }
    files[lapath] = (lam, lau, lag, dump_bplist(la))

    # 3. Throttle crash-looping daemons to stop CPU storms
    set_throttle(files, '/LaunchDaemons/com.apple.cloudd.plist', 300)
    set_throttle(files, '/LaunchDaemons/com.apple.bluetoothd.plist', 30)

    # 4. 05-face-id plist typo cleanup only
    faceid_changes, faceid_warnings, _ = p_faceid.audit_and_patch(files, clean_lint=True)
    print(f'05-face-id: {len(faceid_changes)} changes, warnings={faceid_warnings}')

    # Preserve proven fix2 baselines
    assert sha256(files['/lib/RedwoodAudio.driver/RedwoodAudio'][3]).hexdigest() == orig_audio
    assert sha256(files['/lib/libdada-statusbar-clock.dylib'][3]).hexdigest() == orig_clock
    assert sha256(files['/bin/fix-trollstore'][3]).hexdigest() == orig_fixts
    assert sha256(files['/lib/libdada-widget-spotlight.dylib'][3]).hexdigest() == orig_ws

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix5-ramdisk-') as temp:
        build_ramdisk(OUTPUT, Path(temp), volume_name, files, compress=True)

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    manifest = {
        'source_apfs': str(SOURCE),
        'output_apfs': str(OUTPUT),
        'output_sha256': out_sha,
        'output_size': OUTPUT.stat().st_size,
        'lean_jetsam': {k: dov[k] for k in lean_limits},
        'preserved': {
            'RedwoodAudio': orig_audio,
            'statusbar_clock': orig_clock,
            'fix_trollstore': orig_fixts,
            'widget_spotlight': orig_ws,
        },
    }
    OUTPUT.with_suffix('.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
