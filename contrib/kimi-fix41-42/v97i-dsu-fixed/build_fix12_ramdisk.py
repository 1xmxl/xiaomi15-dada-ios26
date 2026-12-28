"""Build audio21-fix12.apfs on top of audio21-fix11.apfs.

Fixes:
1. WeatherWidget & ClockPosterExtension SIGTRAP (EXRunningExtension.swift:89:
   "Invalid bundle record for current process"):
   - Stages /lib/libdada-widget-lsfix.dylib (swizzles +[LSBundleRecord
     bundleRecordForCurrentProcess] to retry up to 3 s while lsd finishes cold
     DADA_APPS registration, with real LSApplicationExtensionRecord initWithURL:error:
     fallback).
   - Injects into WeatherWidget, CalendarWidgetExtension, GeneralMapsWidget,
     ClockPosterExtension, StocksWidget, ScreenTimeWidgetExtension, TipsWidget,
     WidgetRenderer_Default, WidgetRenderer_Activities.
2. TrollStore 393x852 compatibility canvas (`trollstore上下边`):
   - Rebuilds /bin/fix-trollstore to inspect the active
     /private/var/containers/Bundle/Application/<UUID>/TrollStore.app/Info.plist
     and LC_BUILD_VERSION.sdk, and sync Info.plist (backing up Info.plist.bak once)
     from /redwood/Applications/TrollStore.app/Info.plist BEFORE calling
     `trollstorehelper register-system` whenever UILaunchStoryboardName or
     UIRequiresFullScreen is missing.
   - Upgrades /lib/libdada-trollstore-edge.dylib to also log bundlePath, plist keys,
     UIScreen.bounds, and nativeBounds.
3. Keeps ALL audio21-fix11 wins intact (18/18 solid icons, libhakios-nofp.dylib,
   libdada-mg-layout.dylib, Jetsam bumps, RedwoodAudio, statusbar-clock, Wi-Fi, 5G).
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
WAVEC = WORKSPACE / 'out/waveC'
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix11.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix12.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def build_fix_trollstore(out_path: Path):
    cmd = [
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-O2', '-Wall',
        '-o', str(out_path), str(HERE / 'dada_fix_trollstore.c'),
    ]
    subprocess.run(cmd, check=True)
    subprocess.run(['codesign', '-f', '-s', '-', str(out_path)], check=True)
    subprocess.run(['codesign', '--verify', '--strict', str(out_path)], check=True)
    return out_path.read_bytes()


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix12-ramdisk-') as temp:
        tdir = Path(temp)
        # 1. Upgraded /bin/fix-trollstore (syncs active /private/var/.../TrollStore.app/Info.plist)
        fix_ts_bytes = build_fix_trollstore(tdir / 'fix-trollstore')
        files['/bin/fix-trollstore'] = (0o100755, 0, 0, fix_ts_bytes)
        print(f'updated /bin/fix-trollstore ({len(fix_ts_bytes)} B, sha256={sha256(fix_ts_bytes).hexdigest()[:12]})')

        # 2. Upgraded /lib/libdada-trollstore-edge.dylib
        edge_raw = (WAVEC / 'libdada-trollstore-edge.dylib').read_bytes()
        assert edge_raw[:4] == b'\xcf\xfa\xed\xfe'
        files['/lib/libdada-trollstore-edge.dylib'] = (0o100755, 0, 0, edge_raw)
        print(f'updated /lib/libdada-trollstore-edge.dylib ({len(edge_raw)} B)')

        # 3. New /lib/libdada-widget-lsfix.dylib
        lsfix_raw = (WAVEC / 'libdada-widget-lsfix.dylib').read_bytes()
        assert lsfix_raw[:4] == b'\xcf\xfa\xed\xfe'
        files['/lib/libdada-widget-lsfix.dylib'] = (0o100755, 0, 0, lsfix_raw)
        print(f'staged /lib/libdada-widget-lsfix.dylib ({len(lsfix_raw)} B)')

        # 4. Append to /etc/inject.conf
        im, iu, ig, iraw = files['/etc/inject.conf']
        existing = iraw.decode('utf-8').strip().rstrip(';')
        targets = (
            'WeatherWidget CalendarWidgetExtension GeneralMapsWidget '
            'ClockPosterExtension StocksWidget ScreenTimeWidgetExtension '
            'TipsWidget WidgetRenderer_Default WidgetRenderer_Activities'
        )
        new_inject = f'{existing};/redwood/lib/libdada-widget-lsfix.dylib {targets}\n'.encode('utf-8')
        assert len(new_inject) < 16384
        files['/etc/inject.conf'] = (im, iu, ig, new_inject)
        print(f'updated /etc/inject.conf ({len(iraw)} -> {len(new_inject)} / 16384 B)')

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
