"""Build audio21-fix27.apfs on top of audio21-fix26.apfs.

Fixes the recurring Page 1 hitch (Calendar & Clock live icons regenerating on every return):
- Rebuilds /lib/libdada-icon-flat.dylib with:
  1. `-[IconCacheService _skipCacheForIcon:]` -> NO (stops Calendar/Clock bypassing cache).
  2. `-[SBHCalendarApplicationIcon calendarIconImageProviderHasChanged:]` -> noop.
  3. `-[SBHClockApplicationIconImageView sweepsSecondHand]` -> NO & `clearCachedImages` -> noop.
  4. Stops allocating 192x192 CGBitmapContext once Calendar & Messages pass 2 opaque checks.
- Keeps ALL verified audio21-fix26 wins intact (METAL2VULKAN_DYN_FEEDBACK_LOOP=1 in backboardd
  -> GMEM 55.3%, fb_static -99.8%, zero corner artifacts, FORCE_SOFTWARE_RENDERER=1 + 9/9 flat
  icon hooks, 42-target lsfix, cloudd ThrottleInterval=300, libEDR=1.0, shadow plists removed).
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix26.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix27.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
WAVEC = WORKSPACE / 'out/waveC'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix27-ramdisk-') as temp:
        tdir = Path(temp)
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
        print(f'rebuilt /lib/libdada-icon-flat.dylib ({len(ibytes)} B, Page1 static+cache hooks)')

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    assert b'_skipCacheForIcon:' in out_files['/lib/libdada-icon-flat.dylib'][3]
    assert b'METAL2VULKAN_DYN_FEEDBACK_LOOP' in out_files['/lib/libdada-ca-filter.dylib'][3]
    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
