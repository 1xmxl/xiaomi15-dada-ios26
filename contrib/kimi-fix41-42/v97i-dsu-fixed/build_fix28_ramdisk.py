"""Build audio21-fix28.apfs on top of audio21-fix27.apfs.

Keeps ALL audio21-fix27 wins intact (Page 1 static Clock/Calendar cache hooks,
METAL2VULKAN_DYN_FEEDBACK_LOOP=1 GMEM 55.3%, FORCE_SOFTWARE_RENDERER=1 + 9/9 flat
icon hooks, libEDR=1.0, shadow plists removed).

Integrates:
1. Item #4 widgets & early timed (patch_fix34_widgets_clock.py):
   - Rebuilds /lib/libdada-widget-lsfix.dylib with 15 s -> 1.5 s retry + CA_DISABLE_FILTER_MERGING=1
     for WidgetRenderer_* / *Widget* (0 extra bytes in /etc/inject.conf).
   - com.apple.timed.plist: RunAtLoad=True, KeepAlive={'SuccessfulExit': False}
   - com.apple.chronod.plist: KeepAlive={'Crashed': True}, RW_CHRONO_RETRY_COOLDOWN_SEC='30',
     Jetsam 198/64 MB prio=150
   - com.apple.lsd.plist: Jetsam 128/96 MB prio=140
2. Item #6 background daemons stability (patch_fix28_daemons.py):
   - com.apple.jetsamproperties.V53.plist: deviceaccessd 64/64/48 prio=80,
     nehelper 48/48/32, ctcategories.service 96/96/64 prio=80
   - com.apple.cloudd.plist: ThrottleInterval=300, EnableTransactions=False, EnablePressuredExit=True
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix27.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix28.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
WAVEC = WORKSPACE / 'out/waveC'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
import patch_fix28_daemons as p_d28  # noqa: E402
import patch_fix34_widgets_clock as p_wc34  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix28-ramdisk-') as temp:
        tdir = Path(temp)
        lsfix_src = p_wc34.patch_lsfix_source((WAVEC / 'dada_widget_lsfix.m').read_text(encoding='utf-8'))
        lsfix_m = tdir / 'dada_widget_lsfix.m'
        lsfix_m.write_text(lsfix_src, encoding='utf-8')
        lsfix_out = tdir / 'libdada-widget-lsfix.dylib'
        subprocess.run([
            'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-Wall', '-fobjc-arc',
            '-dynamiclib', '-install_name', '/redwood/lib/libdada-widget-lsfix.dylib',
            '-o', str(lsfix_out), str(lsfix_m),
            '-framework', 'Foundation', '-lobjc', '-lSystem',
        ], check=True)
        subprocess.run(['codesign', '-f', '-s', '-', str(lsfix_out)], check=True)
        subprocess.run(['codesign', '--verify', '--strict', str(lsfix_out)], check=True)
        lbytes = lsfix_out.read_bytes()
        assert lbytes[:4] == b'\xcf\xfa\xed\xfe'
        files['/lib/libdada-widget-lsfix.dylib'] = (0o100755, 0, 0, lbytes)
        print(f'rebuilt /lib/libdada-widget-lsfix.dylib ({len(lbytes)} B, 1.5s retry + CA_DISABLE_FILTER_MERGING)')

        wc_report = p_wc34.patch_ramdisk_files(files)
        print('widgets/clock plists:', wc_report['changed'])

        d_changes = p_d28.apply_fix28_daemon_patches(files)
        for ch in d_changes:
            print('daemons:', ch)

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    assert b'_skipCacheForIcon:' in out_files['/lib/libdada-icon-flat.dylib'][3]
    assert b'METAL2VULKAN_DYN_FEEDBACK_LOOP' in out_files['/lib/libdada-ca-filter.dylib'][3]
    assert b'retrying up to 1.5s before url-fallback' in out_files['/lib/libdada-widget-lsfix.dylib'][3]
    assert b'CA_DISABLE_FILTER_MERGING' in out_files['/lib/libdada-widget-lsfix.dylib'][3]
    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
