"""Build audio21-fix25.apfs on top of audio21-fix24.apfs.

Bundles verified A/B/C/E userland fixes:
1. B — Transparent Calendar / Messages / Dock icons (`libdada-icon-flat.dylib` in SpringBoard):
   - Sets FORCE_SOFTWARE_RENDERER=1 in SpringBoard (RedwoodMetal ignores it; zero 120 Hz loss).
   - Ports nx789j SBIconImageView flat-icon hooks (allowsImageLayer/shouldDisplayImageLayer -> NO,
     prefersFlatImageLayers/shouldForceBitmapImages -> YES).
   - Composites opaque rounded-rect backdrop behind transparent Calendar / Messages bitmaps and
     logs sampled alpha (a0..a4) to /dev/console.
2. C — Widget SIGTRAP coverage & cloudd storm relief:
   - Fixes `news.tag` -> `NewsTag` and adds RecordWidgetExtension, VoiceMemosSettingsWidgetExtension,
     and core missing *Widget* / *Extension* exec names to libdada-widget-lsfix.dylib in inject.conf.
   - Sets ThrottleInterval=300 on /LaunchDaemons/com.apple.cloudd.plist (eliminates rapid 3x loop).
3. E — K90 quick high-ROI wins:
   - Adds /private/var/preferences/com.apple.libEDR.plist (MinEDRScalingFactorLimit = 1.0)
     to prevent 1.2x software EDR brightness jump when opening apps.
   - Removes non-iOS *.darwinos.plist / systemstatusd-nonui shadows if present under /LaunchDaemons/
     (keeps logd.plist!).
"""
from hashlib import sha256
from pathlib import Path
import plistlib
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix24.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix25.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
WAVEC = WORKSPACE / 'out/waveC'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

EXTRA_LSFIX_WIDGETS = [
    'NewsTag',
    'RecordWidgetExtension',
    'VoiceMemosSettingsWidgetExtension',
    'MagnifierWidgetExtension',
    'RemindersWidgetExtension',
    'WorldClockWidget',
    'BatteriesWidgetExtension',
    'BatteriesAvocadoWidgetExtension',
    'PodcastsWidget',
    'ShortcutsWidgetExtension',
    'TVWidgetExtension',
    'TVRemoteWidgetExtension',
    'FindMyWidgetItems',
    'FitnessWidget',
    'GCWidgets',
    'JournalWidgetsSecure',
    'BooksWidgetExtension',
    'MirroredWidgetExtension',
    'BarcodeScannerWidgetExtension',
    'BridgeWidgetExtension',
    'TranslationWidgetsExtension',
    'TypeToSiriWidgetExtension',
    'HealthCycleTrackingWidgetExtension',
    'HealthMentalHealthWidgetExtension',
    'HealthPlansWidgetExtension',
    'AccessibilityControlsExtension',
    'ControlCenterControlsExtension',
    'InCallActivitiesExtension',
    'PersonalHotspotControlExtension',
    'ToggleAirplaneModeExtension',
    'ToggleCellularDataModeExtension',
    'AdaptiveMusicControl',
]

SHADOW_PLISTS = (
    'sysdiagnose.darwinos.plist',
    'corerepaird.darwinos.plist',
    'sysmond.darwinos.plist',
    'systemstatusd-nonui.plist',
)


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    # 1. Update /etc/inject.conf:
    #    - fix news.tag -> NewsTag + expand lsfix widget list
    #    - append libdada-icon-flat.dylib SpringBoard
    ic_path = '/etc/inject.conf'
    im, iu, ig, iraw = files[ic_path]
    entries = [e for e in iraw.decode('utf-8').rstrip('\n').split(';') if e.strip()]
    new_entries = []
    lsfix_updated = False
    for e in entries:
        if e.startswith('/redwood/lib/libdada-widget-lsfix.dylib '):
            toks = [t for t in e.split(' ') if t and t != 'news.tag']
            for w in EXTRA_LSFIX_WIDGETS:
                if w not in toks:
                    toks.append(w)
            new_entries.append(' '.join(toks))
            lsfix_updated = True
            print(f'lsfix inject targets: {len(toks) - 1} processes')
        else:
            new_entries.append(e)
    assert lsfix_updated, 'libdada-widget-lsfix.dylib entry missing'
    new_entries.append('/redwood/lib/libdada-icon-flat.dylib SpringBoard')
    ic_out = (';'.join(new_entries) + '\n').encode('utf-8')
    files[ic_path] = (im, iu, ig, ic_out)
    print(f'updated {ic_path} ({len(iraw)} -> {len(ic_out)} B)')

    # 2. Throttle cloudd crash-loop to 300s (keeps IPC intact, eliminates rapid 3x loop).
    cloudd_path = '/LaunchDaemons/com.apple.cloudd.plist'
    if cloudd_path in files:
        cm, cu, cg, craw = files[cloudd_path]
        cpl = plistlib.loads(craw)
        cpl['ThrottleInterval'] = 300
        files[cloudd_path] = (cm, cu, cg, plistlib.dumps(cpl, fmt=plistlib.FMT_BINARY))
        print(f'updated {cloudd_path}: ThrottleInterval=300')
    else:
        print(f'note: {cloudd_path} not present in overlay')

    # 3. Drop non-iOS *.darwinos.plist / systemstatusd-nonui shadows if present.
    removed_shadows = []
    for k in list(files.keys()):
        if k.startswith('/LaunchDaemons/') and any(k.endswith(s) for s in SHADOW_PLISTS):
            del files[k]
            removed_shadows.append(k)
    print(f'removed darwinos shadow plists: {removed_shadows or "none present"}')

    # 4. Disable software EDR 1.2x headroom brightness jump on app open.
    edr_path = '/var/preferences/com.apple.libEDR.plist'
    edr_bytes = plistlib.dumps({'MinEDRScalingFactorLimit': 1.0}, fmt=plistlib.FMT_BINARY)
    files[edr_path] = (0o100644, 0, 0, edr_bytes)
    print(f'added {edr_path} (MinEDRScalingFactorLimit=1.0)')

    # 5. Compile & sign libdada-icon-flat.dylib (arm64e, ARC-safe).
    with TemporaryDirectory(dir=OUT_DIR, prefix='fix25-ramdisk-') as temp:
        tdir = Path(temp)
        out_dylib = tdir / 'libdada-icon-flat.dylib'
        subprocess.run([
            'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-Wall', '-fobjc-arc',
            '-dynamiclib', '-install_name', '/redwood/lib/libdada-icon-flat.dylib',
            '-o', str(out_dylib), str(WAVEC / 'dada_icon_flat.m'),
            '-framework', 'Foundation', '-framework', 'UIKit', '-framework', 'CoreGraphics',
            '-lobjc', '-lSystem',
        ], check=True)
        subprocess.run(['codesign', '-f', '-s', '-', str(out_dylib)], check=True)
        subprocess.run(['codesign', '--verify', '--strict', str(out_dylib)], check=True)
        dbytes = out_dylib.read_bytes()
        assert dbytes[:4] == b'\xcf\xfa\xed\xfe'
        files['/lib/libdada-icon-flat.dylib'] = (0o100755, 0, 0, dbytes)
        (WAVEC / 'libdada-icon-flat.dylib').write_bytes(dbytes)
        print(f'built /lib/libdada-icon-flat.dylib ({len(dbytes)} B)')

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    assert '/lib/libdada-icon-flat.dylib' in out_files
    assert b'libdada-icon-flat.dylib SpringBoard' in out_files[ic_path][3]
    assert b'RecordWidgetExtension' in out_files[ic_path][3]
    assert b'NewsTag' in out_files[ic_path][3]
    assert b'news.tag' not in out_files[ic_path][3]
    assert edr_path in out_files
    assert '/lib/libhakios-mad.dylib' not in out_files

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
