"""Build audio21-fix23.apfs on top of audio21-fix22.apfs.

Targeted widget & extension fixes (informed by fix29 live log analysis):
1. Rebuilds /lib/libdada-widget-lsfix.dylib from out/waveC/dada_widget_lsfix.m:
   - Caches the first real non-nil LSBundleRecord returned by LaunchServices so
     subsequent transient nil calls (observed in WeatherWidget[264]) never crash.
   - Extends cold-boot retry window from 3 s (30x100ms) -> 15 s (150x100ms) to cover
     dada-register-apps completion.
   - Logs clean err.domain + err.code instead of garbled localizedDescription.
   - Keeps ARC-safe initWithURL:error: dispatch and zero fake records.
2. Adds CalendarWidgetExtension alongside CalendarWidget in libhakios-console.dylib's
   /etc/inject.conf entry so console diagnostics match the real extension process name.
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix22.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix23.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
WAVEC = WORKSPACE / 'out/waveC'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    ic_path = '/etc/inject.conf'
    im, iu, ig, iraw = files[ic_path]
    ic_text = iraw.decode('utf-8')
    old_tok = '/redwood/lib/libhakios-console.dylib chronod WeatherWidget CalendarWidget WidgetRenderer_Default'
    new_tok = '/redwood/lib/libhakios-console.dylib chronod WeatherWidget CalendarWidget CalendarWidgetExtension WidgetRenderer_Default'
    assert ic_text.count(old_tok) == 1, 'unexpected libhakios-console.dylib entry in inject.conf'
    ic_text = ic_text.replace(old_tok, new_tok, 1)
    files[ic_path] = (im, iu, ig, ic_text.encode('utf-8'))
    print('updated /etc/inject.conf: added CalendarWidgetExtension to libhakios-console.dylib')

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix23-ramdisk-') as temp:
        tdir = Path(temp)
        lsfix_out = tdir / 'libdada-widget-lsfix.dylib'
        subprocess.run([
            'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-Wall', '-fobjc-arc',
            '-dynamiclib', '-install_name', '/redwood/lib/libdada-widget-lsfix.dylib',
            '-o', str(lsfix_out), str(WAVEC / 'dada_widget_lsfix.m'),
            '-framework', 'Foundation', '-lobjc', '-lSystem',
        ], check=True)
        subprocess.run(['codesign', '-f', '-s', '-', str(lsfix_out)], check=True)
        subprocess.run(['codesign', '--verify', '--strict', str(lsfix_out)], check=True)
        lsfix_bytes = lsfix_out.read_bytes()
        assert lsfix_bytes[:4] == b'\xcf\xfa\xed\xfe'
        lm, lu, lg, _ = files['/lib/libdada-widget-lsfix.dylib']
        files['/lib/libdada-widget-lsfix.dylib'] = (lm, lu, lg, lsfix_bytes)
        (WAVEC / 'libdada-widget-lsfix.dylib').write_bytes(lsfix_bytes)
        print(f'rebuilt /lib/libdada-widget-lsfix.dylib ({len(lsfix_bytes)} B, cache+15s+ARC-safe)')

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    assert new_tok in out_files[ic_path][3].decode('utf-8')
    assert b'returning cached real LSBundleRecord' in out_files['/lib/libdada-widget-lsfix.dylib'][3]
    assert b'retrying up to 15s' in out_files['/lib/libdada-widget-lsfix.dylib'][3]
    assert '/lib/libhakios-mad.dylib' not in out_files

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
