"""Build audio21-fix17.apfs on top of audio21-fix16.apfs.

Changes:
1. Restores `SBRendererService` to `/lib/NativeAdrenoMetal.clients` (fix16 proved
   removing it causes `SIGABRT` in 171 ms!). Keeps `WeatherWidget`,
   `CalendarWidgetExtension`, `WorldClockWidget`, `WidgetRenderer_Default`,
   `WidgetRenderer_Activities`, `chronod`, and `iconservicesagent` OUT (CPU mode).
2. Upgrades `/lib/libdada-clock-still.dylib` to v2 (deferred `_dyld_register_func_for_add_image`
   + main+3s retry + method logging so it actually catches `SBHClockApplicationIconImageView`).
3. Upgrades `/lib/libredwood26_chrono.dylib` to v4 (adds the 3 remaining fix23 0x3e9
   watchdog killers: `GAXAppWidget`, `PeopleWidget-iOS`, `news.widget`).
4. Keeps ALL audio21-fix16 wins intact (9-axis compass + auto-rotation + level,
   93 sensor configs, Jetsam 64/64, MusicWidgets nofp/lsfix, news.tag lsfix,
   libhakios-p3, RedwoodAudio, Wi-Fi, 5G).
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix16.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix17.apfs'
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

    # 1. Restore SBRendererService in /lib/NativeAdrenoMetal.clients
    mc_path = '/lib/NativeAdrenoMetal.clients'
    mm, mu, mg, mraw = files[mc_path]
    lines = [ln.strip() for ln in mraw.decode('utf-8').splitlines() if ln.strip()]
    if 'SBRendererService' not in lines:
        lines.append('SBRendererService')
    files[mc_path] = (mm, mu, mg, ('\n'.join(lines) + '\n').encode('utf-8'))
    print(f'updated {mc_path}: restored SBRendererService ({len(lines)} clients)')

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix17-ramdisk-') as temp:
        tdir = Path(temp)
        # 2. Rebuild libdada-clock-still.dylib v2
        clock_bytes = compile_dylib(
            WAVEC / 'dada_clock_still.m',
            tdir / 'libdada-clock-still.dylib',
            '/redwood/lib/libdada-clock-still.dylib',
            ('-framework', 'Foundation', '-lobjc', '-lSystem'),
        )
        assert clock_bytes[:4] == b'\xcf\xfa\xed\xfe' and b'on_image_added' not in b''
        assert b'SBClockApplicationIconImageView' in clock_bytes
        cm, cu, cg, _ = files['/lib/libdada-clock-still.dylib']
        files['/lib/libdada-clock-still.dylib'] = (cm, cu, cg, clock_bytes)
        (WAVEC / 'libdada-clock-still.dylib').write_bytes(clock_bytes)
        print(f'upgraded /lib/libdada-clock-still.dylib to v2 ({len(clock_bytes)} B)')

        # 3. Rebuild libredwood26_chrono.dylib v4
        chrono_bytes = compile_dylib(
            CHRONO_SRC,
            tdir / 'libredwood26_chrono.dylib',
            '/redwood/lib/libredwood26_chrono.dylib',
            ('-framework', 'CoreFoundation', '-framework', 'ImageIO', '-framework', 'VideoToolbox', '-lobjc', '-lSystem'),
        )
        for marker in (
            b'com.apple.GAXApp.GAXAppWidget',
            b'com.apple.PeopleViewService.PeopleWidget-iOS',
            b'com.apple.news.widget',
        ):
            assert marker in chrono_bytes, f'chrono v4 missing {marker!r}'
        chm, chu, chg, _ = files['/lib/libredwood26_chrono.dylib']
        files['/lib/libredwood26_chrono.dylib'] = (chm, chu, chg, chrono_bytes)
        print(f'upgraded /lib/libredwood26_chrono.dylib to v4 ({len(chrono_bytes)} B)')

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    # Verify built output
    _, out_files = inventory(OUTPUT)
    out_mc = set(out_files[mc_path][3].decode('utf-8').splitlines())
    assert 'SBRendererService' in out_mc
    for stay_out in (
        'iconservicesagent', 'chronod', 'WidgetRenderer_Default',
        'WidgetRenderer_Activities', 'WeatherWidget', 'CalendarWidgetExtension',
        'WorldClockWidget',
    ):
        assert stay_out not in out_mc, f'{stay_out} must stay out of Metal clients'
    assert b'com.apple.news.widget' in out_files['/lib/libredwood26_chrono.dylib'][3]

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
