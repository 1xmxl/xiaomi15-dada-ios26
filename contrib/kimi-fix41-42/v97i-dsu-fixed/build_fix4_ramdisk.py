"""Build audio21-fix4.apfs by cleanly merging overnight ramdisk fixes onto audio21-fix2.apfs:
- Preserves audio21's exact RedwoodAudio, libdada-statusbar-clock.dylib, and working fix-trollstore wrapper.
- 06-appstore-services: Jetsam overrides for all live-killed daemons + 5 LaunchDaemon plist fixes.
- 09-widgets: libredwood26_chrono.dylib (adds PassbookLockedWidgets + DockKit), libdada-widget-spotlight.dylib
  (HW 120Hz SpringBoard), lsd 128/96/128, chronod 198/64/198, liveactivitiesd max(48/32, 32/24)=48/32.
- 10-power-thermal: WirelessRadioManager kept at max(48/32, 32/32)=48/32, bluetoothd ThrottleInterval=30,
  cloudd ThrottleInterval=300.
- 05-face-id: AuthenticationServicesAgent EnablePressuredExit typo fix + keybagd/usermanagerd OnDemand cleanup + audit.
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
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix4.apfs'

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PATCHES / '06-appstore-services'))
sys.path.insert(0, str(PATCHES / '09-widgets'))
sys.path.insert(0, str(PATCHES / '10-power-thermal'))
sys.path.insert(0, str(PATCHES / '05-face-id'))

from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
import patch_appstore_services as p_appstore  # noqa: E402
import patch_faceid_compat as p_faceid  # noqa: E402
import patch_power_thermal as p_power  # noqa: E402
import patch_widgets as p_widgets  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    orig_audio_sha = sha256(files['/lib/RedwoodAudio.driver/RedwoodAudio'][3]).hexdigest()
    orig_clock_sha = sha256(files['/lib/libdada-statusbar-clock.dylib'][3]).hexdigest()
    orig_fixts_sha = sha256(files['/bin/fix-trollstore'][3]).hexdigest()

    # 1. 06-appstore-services (Jetsam floors + 5 plist fixes; keeps cloudd enabled)
    appstore_changes = p_appstore.apply_patches(files, disable_cloudd=False, dedupe_lskdd=True)
    print(f'06-appstore-services: {len(appstore_changes)} changes')

    # 2. 09-widgets (pre-built, codesign-verified arm64e dylibs + lsd/chronod/iconservicesagent)
    chrono_bytes = (PATCHES / '09-widgets/build/libredwood26_chrono.dylib').read_bytes()
    ws_bytes = (PATCHES / '09-widgets/build/libdada-widget-spotlight.dylib').read_bytes()
    widget_report = p_widgets.patch_ramdisk_files(files, chrono_bytes, ws_bytes)
    print(f'09-widgets: {len(widget_report)} entries')

    # 3. Ensure MAX Jetsam floors between 06-appstore-services and 09-widgets (lsd 128/96/128, liveactivitiesd 48/32, WirelessRadioManager 48/32, chronod 198/64/198)
    jmode, juid, jgid, jraw = files['/LaunchDaemons/com.apple.jetsamproperties.V53.plist']
    jplist = plistlib.loads(jraw)
    dov = jplist['Version4']['Daemon']['Override']
    for label, soft, hard in (
        ('com.apple.lsd', 128, 96),
        ('com.apple.chronod', 198, 64),
        ('com.apple.WirelessRadioManager', 48, 32),
        ('com.apple.liveactivitiesd', 48, 32),
    ):
        entry = dov.setdefault(label, {})
        entry['ActiveSoftMemoryLimit'] = max(int(entry.get('ActiveSoftMemoryLimit', 0)), soft)
        entry['InactiveHardMemoryLimit'] = max(int(entry.get('InactiveHardMemoryLimit', 0)), hard)
    files['/LaunchDaemons/com.apple.jetsamproperties.V53.plist'] = (
        jmode, juid, jgid, plistlib.dumps(jplist, fmt=plistlib.FMT_BINARY, sort_keys=False)
    )
    # Also enforce liveactivitiesd inline >= 48/32
    lamode, lauid, lagid, laraw = files['/LaunchDaemons/com.apple.liveactivitiesd.plist']
    la = plistlib.loads(laraw)
    la['JetsamMemoryLimit'] = max(int(la.get('JetsamMemoryLimit', 0)), 48)
    la['ActiveSoftMemoryLimit'] = max(int(la.get('ActiveSoftMemoryLimit', 0)), 48)
    la['InactiveHardMemoryLimit'] = max(int(la.get('InactiveHardMemoryLimit', 0)), 32)
    files['/LaunchDaemons/com.apple.liveactivitiesd.plist'] = (
        lamode, lauid, lagid, plistlib.dumps(la, fmt=plistlib.FMT_BINARY, sort_keys=False)
    )

    # 4. 10-power-thermal (keep WRM at 48/32, throttle bluetoothd=30s, cloudd=300s)
    power_changes = p_power.patch_apfs_files(
        files, wrm_limit_mb=48, disable_bt=False, bt_throttle_s=30,
        cloudd_mitigation='throttle', cloudd_throttle_s=300,
    )
    print(f'10-power-thermal: {len(power_changes)} entries')

    # 5. 05-face-id (audit + typo/OnDemand fixes)
    faceid_changes, faceid_warnings, faceid_audit = p_faceid.audit_and_patch(files, clean_lint=True)
    print(f'05-face-id: {len(faceid_changes)} changes, warnings={faceid_warnings}')

    # Verify preserved baselines
    assert sha256(files['/lib/RedwoodAudio.driver/RedwoodAudio'][3]).hexdigest() == orig_audio_sha
    assert sha256(files['/lib/libdada-statusbar-clock.dylib'][3]).hexdigest() == orig_clock_sha
    assert sha256(files['/bin/fix-trollstore'][3]).hexdigest() == orig_fixts_sha

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix4-ramdisk-') as temp:
        build_ramdisk(OUTPUT, Path(temp), volume_name, files, compress=True)

    manifest = {
        'source_apfs': str(SOURCE),
        'output_apfs': str(OUTPUT),
        'output_sha256': sha256(OUTPUT.read_bytes()).hexdigest(),
        'output_size': OUTPUT.stat().st_size,
        'preserved': {
            'RedwoodAudio': orig_audio_sha,
            'statusbar_clock': orig_clock_sha,
            'fix_trollstore': orig_fixts_sha,
        },
        'jetsam_merged': {k: dov[k] for k in ('com.apple.lsd', 'com.apple.chronod', 'com.apple.WirelessRadioManager', 'com.apple.liveactivitiesd')},
    }
    OUTPUT.with_suffix('.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={manifest["output_sha256"]})')


if __name__ == '__main__':
    main()
