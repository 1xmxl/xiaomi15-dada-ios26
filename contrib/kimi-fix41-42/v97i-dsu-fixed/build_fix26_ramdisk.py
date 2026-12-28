"""Build audio21-fix26.apfs on top of audio21-fix25.apfs.

Targets the severe Page 1 / Today View (负一屏) 120->60 FPS drop + 55-85 ms hitch:
1. Rebuilds /lib/libdada-ca-filter.dylib to A/B enable METAL2VULKAN_DYN_FEEDBACK_LOOP=1
   in backboardd ONLY (0 cmdline bytes) to lift the fb_static=573,105 sysmem veto
   (363.4 GB / 30s DRAM traffic, 387,198 / 390,413 barriered draws during Today View blur stacks!).
   Also logs positive confirmation to /dev/console in backboardd, SpringBoard, and PosterBoard.
2. Rebuilds /lib/libdada-icon-flat.dylib with opaque-UIImage pointer caching so Calendar &
   Messages stop allocating 192x192 CGBitmapContexts on the main thread during Page 1 returns.
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix25.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix26.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
WAVEC = WORKSPACE / 'out/waveC'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix26-ramdisk-') as temp:
        tdir = Path(temp)

        ca_out = tdir / 'libdada-ca-filter.dylib'
        subprocess.run([
            'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-Wall',
            '-dynamiclib', '-install_name', '/redwood/lib/libdada-ca-filter.dylib',
            '-o', str(ca_out), str(WAVEC / 'dada_ca_filter.c'), '-lSystem',
        ], check=True)
        subprocess.run(['codesign', '-f', '-s', '-', str(ca_out)], check=True)
        subprocess.run(['codesign', '--verify', '--strict', str(ca_out)], check=True)
        ca_bytes = ca_out.read_bytes()
        assert ca_bytes[:4] == b'\xcf\xfa\xed\xfe'
        files['/lib/libdada-ca-filter.dylib'] = (0o100755, 0, 0, ca_bytes)
        (WAVEC / 'libdada-ca-filter.dylib').write_bytes(ca_bytes)
        print(f'rebuilt /lib/libdada-ca-filter.dylib ({len(ca_bytes)} B, dyn-fb=1 in backboardd)')

        icon_out = tdir / 'libdada-icon-flat.dylib'
        subprocess.run([
            'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-Wall', '-fobjc-arc',
            '-dynamiclib', '-install_name', '/redwood/lib/libdada-icon-flat.dylib',
            '-o', str(icon_out), str(WAVEC / 'dada_icon_flat.m'),
            '-framework', 'Foundation', '-framework', 'UIKit', '-framework', 'CoreGraphics',
            '-lobjc', '-lSystem',
        ], check=True)
        subprocess.run(['codesign', '-f', '-s', '-', str(icon_out)], check=True)
        subprocess.run(['codesign', '--verify', '--strict', str(icon_out)], check=True)
        ibytes = icon_out.read_bytes()
        assert ibytes[:4] == b'\xcf\xfa\xed\xfe'
        files['/lib/libdada-icon-flat.dylib'] = (0o100755, 0, 0, ibytes)
        (WAVEC / 'libdada-icon-flat.dylib').write_bytes(ibytes)
        print(f'rebuilt /lib/libdada-icon-flat.dylib ({len(ibytes)} B, opaque cache)')

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    assert b'METAL2VULKAN_DYN_FEEDBACK_LOOP' in out_files['/lib/libdada-ca-filter.dylib'][3]
    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
