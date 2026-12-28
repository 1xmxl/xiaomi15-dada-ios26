"""Build audio21-fix14.apfs on top of audio21-fix13.apfs.

Adds:
1. `/lib/libdada-clock-still.dylib` -> injected into `SpringBoard` ONLY:
   - Ported from pandora-ios/components/homescreen/sb_homescreen.m (clock_still=1).
   - Hooks `-[SBHClockApplicationIconImageView sweepsSecondHand]` -> NO so the
     Clock icon ticks at 1 Hz instead of continuously triggering 120 Hz redraws.
   - Opt-out: `DADA_CLOCK_STILL=0`.
2. Upgraded `/lib/libredwood26_chrono.dylib` (v3):
   - Adds the 3 newly-observed fix19 deterministic ChronodWidgetExtensionWatchdog
     (domain:20 code:0x3e9) killers:
       * `com.apple.musicrecognition.MusicRecognitionControls` (359 ms)
       * `com.apple.findmy.FindMyWidgetPeople` (381 ms)
       * `com.apple.Home.HomeEnergyWidgets` (3951 ms)
3. Keeps ALL audio21-fix13 wins intact (solid Dock/Calendar/Clock icons via CPU
   iconservicesagent, TrollStore Info.plist fix, libdada-widget-lsfix, libhakios-p3,
   libhakios-nofp, RedwoodAudio, statusbar-clock, Wi-Fi, 5G).
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix13.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix14.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
WAVEC = WORKSPACE / 'out/waveC'
CHRONO_SRC = WORKSPACE / 'patches-overnight/09-widgets/inject_chrono26_dada_v2.c'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def compile_dylib(src: Path, out: Path, install_name: str, extra_args=()):
    cmd = [
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-O2', '-Wall', '-fobjc-arc',
        '-dynamiclib', '-install_name', install_name,
        '-o', str(out), str(src),
        *extra_args,
    ]
    subprocess.run(cmd, check=True)
    subprocess.run(['codesign', '-f', '-s', '-', str(out)], check=True)
    subprocess.run(['codesign', '--verify', '--strict', str(out)], check=True)
    return out.read_bytes()


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    keep_keys = [
        '/lib/RedwoodAudio.driver/RedwoodAudio',
        '/lib/libdada-statusbar-clock.dylib',
        '/lib/libdada-widget-lsfix.dylib',
        '/lib/libhakios-p3.dylib',
        '/lib/libhakios-nofp.dylib',
        '/lib/NativeAdrenoMetal.clients',
    ]
    keep_hashes = {k: sha256(files[k][3]).hexdigest() for k in keep_keys}

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix14-ramdisk-') as temp:
        tdir = Path(temp)
        # 1. Build libdada-clock-still.dylib
        clock_bytes = compile_dylib(
            WAVEC / 'dada_clock_still.m',
            tdir / 'libdada-clock-still.dylib',
            '/redwood/lib/libdada-clock-still.dylib',
            ('-framework', 'Foundation', '-lobjc', '-lSystem'),
        )
        assert clock_bytes[:4] == b'\xcf\xfa\xed\xfe'
        files['/lib/libdada-clock-still.dylib'] = (0o100755, 0, 0, clock_bytes)
        (WAVEC / 'libdada-clock-still.dylib').write_bytes(clock_bytes)
        print(f'staged /lib/libdada-clock-still.dylib ({len(clock_bytes)} B, sha256={sha256(clock_bytes).hexdigest()[:12]})')

        # 2. Rebuild libredwood26_chrono.dylib (v3)
        chrono_bytes = compile_dylib(
            CHRONO_SRC,
            tdir / 'libredwood26_chrono.dylib',
            '/redwood/lib/libredwood26_chrono.dylib',
            ('-framework', 'CoreFoundation', '-framework', 'ImageIO', '-framework', 'VideoToolbox', '-lobjc', '-lSystem'),
        )
        assert chrono_bytes[:4] == b'\xcf\xfa\xed\xfe'
        for marker in (
            b'com.apple.musicrecognition.MusicRecognitionControls',
            b'com.apple.findmy.FindMyWidgetPeople',
            b'com.apple.Home.HomeEnergyWidgets',
        ):
            assert marker in chrono_bytes, f'chrono v3 missing {marker!r}'
        cm, cu, cg, _ = files['/lib/libredwood26_chrono.dylib']
        files['/lib/libredwood26_chrono.dylib'] = (cm, cu, cg, chrono_bytes)
        print(f'upgraded /lib/libredwood26_chrono.dylib to v3 ({len(chrono_bytes)} B, sha256={sha256(chrono_bytes).hexdigest()[:12]})')

        # 3. Append libdada-clock-still.dylib -> SpringBoard to /etc/inject.conf
        im, iu, ig, iraw = files['/etc/inject.conf']
        existing = iraw.decode('utf-8').strip().rstrip(';')
        new_entry = '/redwood/lib/libdada-clock-still.dylib SpringBoard'
        if new_entry not in existing:
            new_inject = f'{existing};{new_entry}\n'.encode('utf-8')
        else:
            new_inject = existing.encode('utf-8') + b'\n'
        assert len(new_inject) < 16384
        files['/etc/inject.conf'] = (im, iu, ig, new_inject)
        print(f'updated /etc/inject.conf ({len(iraw)} -> {len(new_inject)} / 16384 B)')

        for k, h in keep_hashes.items():
            assert sha256(files[k][3]).hexdigest() == h, f'unexpected change in {k}'

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    # Verify output
    _, out_files = inventory(OUTPUT)
    assert b'iconservicesagent' not in out_files['/lib/NativeAdrenoMetal.clients'][3]
    assert b'libdada-clock-still.dylib SpringBoard' in out_files['/etc/inject.conf'][3]
    assert b'com.apple.Home.HomeEnergyWidgets' in out_files['/lib/libredwood26_chrono.dylib'][3]

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
