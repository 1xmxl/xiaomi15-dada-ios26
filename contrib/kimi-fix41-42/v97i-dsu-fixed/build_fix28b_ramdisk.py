"""Build audio21-fix28b.apfs on top of audio21-fix28.apfs.

Adds:
1. Completely static Apple-standard 10:09:30 Clock icon (rebuilds /lib/libdada-clock-still.dylib
   from out/waveC/dada_clock_still.m v3 using the real 23G90 selectors:
   areOngoingAnimationsAllowed->NO, hidesSecondsHand->YES, shouldShowHourMinuteHands->NO,
   areHandsHidden->YES, hourMinuteHandOpacity->0.0, plus cached 384x384 10:09:30 CGImage overlay).
2. Fixes com.apple.InputUI Jetsam loop (47 kills at 32-42 ms in fix33+fix27-after.log when
   tapping Safari URL bar): sets ActiveHardMemoryLimit=256, InactiveHardMemoryLimit=220,
   JetsamPriority=140 in Angel.Override['com.apple.InputUI'] to match com.apple.InputUI.plist.
3. Keeps ALL audio21-fix28 wins intact (fix27 Page 1 static/cache hooks, lsfix 1.5 s +
   CA_DISABLE_FILTER_MERGING=1, early timed, chronod/lsd Jetsam, deviceaccessd/nehelper/
   ctcategories Jetsam, cloudd EnableTransactions=False, GMEM 55.3%, flat icons).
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
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix28.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix28b.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
WAVEC = WORKSPACE / 'out/waveC'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix28b-ramdisk-') as temp:
        tdir = Path(temp)
        clk_out = tdir / 'libdada-clock-still.dylib'
        subprocess.run([
            'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-Wall', '-fobjc-arc',
            '-dynamiclib', '-install_name', '/redwood/lib/libdada-clock-still.dylib',
            '-o', str(clk_out), str(WAVEC / 'dada_clock_still.m'),
            '-framework', 'Foundation', '-framework', 'UIKit',
            '-framework', 'CoreGraphics', '-framework', 'QuartzCore',
            '-lobjc', '-lSystem',
        ], check=True)
        subprocess.run(['codesign', '-f', '-s', '-', str(clk_out)], check=True)
        subprocess.run(['codesign', '--verify', '--strict', str(clk_out)], check=True)
        cbytes = clk_out.read_bytes()
        assert cbytes[:4] == b'\xcf\xfa\xed\xfe'
        files['/lib/libdada-clock-still.dylib'] = (0o100755, 0, 0, cbytes)
        (WAVEC / 'libdada-clock-still.dylib').write_bytes(cbytes)
        print(f'rebuilt /lib/libdada-clock-still.dylib ({len(cbytes)} B, static 10:09:30)')

        jpath = '/LaunchDaemons/com.apple.jetsamproperties.V53.plist'
        jm, ju, jg, jraw = files[jpath]
        jpl = plistlib.loads(jraw)
        angel_ov = jpl['Version4'].setdefault('Angel', {}).setdefault('Override', {})
        inp = angel_ov.setdefault('com.apple.InputUI', {})
        old_inp = dict(inp)
        inp['ActiveSoftMemoryLimit'] = max(int(inp.get('ActiveSoftMemoryLimit', 0)), 220)
        inp['ActiveHardMemoryLimit'] = max(int(inp.get('ActiveHardMemoryLimit', 0)), 256)
        inp['InactiveSoftMemoryLimit'] = max(int(inp.get('InactiveSoftMemoryLimit', 0)), 220)
        inp['InactiveHardMemoryLimit'] = max(int(inp.get('InactiveHardMemoryLimit', 0)), 220)
        inp['JetsamPriority'] = max(int(inp.get('JetsamPriority', 0)), 140)
        print(f'jetsam [Angel] com.apple.InputUI: {old_inp} -> {inp}')
        files[jpath] = (jm, ju, jg, plistlib.dumps(jpl, fmt=plistlib.FMT_BINARY))

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    assert b'static 10:09:30' in out_files['/lib/libdada-clock-still.dylib'][3]
    assert b'hidesSecondsHand' in out_files['/lib/libdada-clock-still.dylib'][3]
    assert b'retrying up to 1.5s before url-fallback' in out_files['/lib/libdada-widget-lsfix.dylib'][3]
    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
