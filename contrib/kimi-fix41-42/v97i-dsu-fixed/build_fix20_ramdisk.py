"""Build audio21-fix20.apfs on top of audio21-fix19.apfs.

Changes (strictly targeted, leaves fix19.apfs untouched):
1. Adds standalone `/lib/libdada-anim-ease.dylib` (pure-ObjC port of pandora-ios
   `anim_ease.h`, backed by `kern.hakios.untouched` in fix26 kernel):
   - Caps `CADisplayLink` to 20 fps in Poster extensions and 30 fps in Weather
     3 s after the last touch, restoring full rate on the next frame after touch.
   - Driven from `-[CAMetalLayer nextDrawable]` (zero wakeups when idle).
   - Opt-out via boot-arg `anim_ease=0`.
2. Keeps ALL audio21-fix19 wins intact (ARC-safe libdada-widget-lsfix.dylib,
   mobile-owned m2v cache dirs, FAKE_MEDIA_TOKEN=0/REAL_GET=0, SBRendererService
   400/400/192 prio=120, _rw_schedule_samples ret, libhakios-mad.dylib, +14 nofp,
   5 plist cleanups, 9-axis compass + auto-rotation + level, icons solid, Wi-Fi, 5G).
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix19.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix20.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
WAVEC = WORKSPACE / 'out/waveC'

ANIM_TARGETS = (
    'CollectionsPoster EmojiPosterExtension GradientPosterExtension '
    'PhotosPosterProvider AegirPoster ClockPosterExtension Weather'
)

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix20-ramdisk-') as temp:
        tdir = Path(temp)
        anim_out = tdir / 'libdada-anim-ease.dylib'
        subprocess.run([
            'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-Wall', '-fobjc-arc',
            '-dynamiclib', '-install_name', '/redwood/lib/libdada-anim-ease.dylib',
            '-o', str(anim_out), str(WAVEC / 'dada_anim_ease.m'),
            '-framework', 'Foundation', '-lobjc', '-lSystem',
        ], check=True)
        subprocess.run(['codesign', '-f', '-s', '-', str(anim_out)], check=True)
        subprocess.run(['codesign', '--verify', '--strict', str(anim_out)], check=True)
        anim_bytes = anim_out.read_bytes()
        assert anim_bytes[:4] == b'\xcf\xfa\xed\xfe' and b'kern.hakios.untouched' in anim_bytes
        files['/lib/libdada-anim-ease.dylib'] = (0o100755, 0, 0, anim_bytes)
        (WAVEC / 'libdada-anim-ease.dylib').write_bytes(anim_bytes)
        print(f'compiled /lib/libdada-anim-ease.dylib ({len(anim_bytes)} B)')

        ic_path = '/etc/inject.conf'
        im, iu, ig, iraw = files[ic_path]
        ic_text = iraw.decode('utf-8').rstrip('\n')
        if '/redwood/lib/libdada-anim-ease.dylib' not in ic_text:
            ic_text = f'{ic_text};/redwood/lib/libdada-anim-ease.dylib {ANIM_TARGETS}'
        ic_out = (ic_text + '\n').encode('utf-8')
        assert len(ic_out) < 16384
        files[ic_path] = (im, iu, ig, ic_out)
        print(f'updated {ic_path}: {len(iraw)} -> {len(ic_out)} B (+libdada-anim-ease.dylib)')

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    assert '/lib/libdada-anim-ease.dylib' in out_files
    assert b'kern.hakios.untouched' in out_files['/lib/libdada-anim-ease.dylib'][3]
    assert 'libdada-anim-ease.dylib' in out_files['/etc/inject.conf'][3].decode('utf-8')

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
