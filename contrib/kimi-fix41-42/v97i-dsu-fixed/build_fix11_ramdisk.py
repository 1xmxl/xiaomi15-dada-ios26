"""Build audio21-fix11.apfs on top of audio21-fix10.apfs.

Fixes:
1. TrollStore top/bottom edges (`trollstore上下边也修`):
   - Updates /Applications/TrollStore.app/Info.plist with UILaunchStoryboardName='LaunchScreen'
     and UIRequiresFullScreen=True (matches bundled Base.lproj/LaunchScreen.storyboardc).
   - Bumps /Applications/TrollStore.app/TrollStore LC_BUILD_VERSION.sdk 16.5 -> 26.0 (keeping
     minos 26.0, ad-hoc signature, identifier com.opa334.TrollStore, and all 19 entitlements
     identical) so UIKit treats TrollStore as a native iOS 26 edge-to-edge app.
   - Injects /redwood/lib/libdada-trollstore-edge.dylib into TrollStore ONLY (ensures full-screen
     UIWindow frame & systemBackgroundColor, and logs exact win/view/screen/safeArea metrics).
2. Cleans up /lib/libdada-mg-layout.dylib (drops invalid main-screen-class=2622 enum override,
   keeps ArtworkDeviceSubType=2622).
3. Keeps ALL audio21-fix10 wins intact (18/18 solid icons, libhakios-nofp.dylib, Jetsam bumps,
   RedwoodAudio, statusbar-clock, fix-trollstore, Wi-Fi, 5G).
"""
from hashlib import sha256
from pathlib import Path
import plistlib
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
WAVEC = WORKSPACE / 'out/waveC'
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix10.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix11.apfs'
TS_SDK26 = Path('${HOME}/.gemini/antigravity/brain/46275d26-2db8-4752-8ca5-646f6edbea0e/scratch/TrollStore.sdk26.bin')

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    # 1. Update TrollStore Info.plist
    tp = '/Applications/TrollStore.app/Info.plist'
    tm, tu, tg, tr = files[tp]
    tpl = plistlib.loads(tr)
    tpl['UILaunchStoryboardName'] = 'LaunchScreen'
    tpl['UIRequiresFullScreen'] = True
    files[tp] = (tm, tu, tg, plistlib.dumps(tpl, fmt=plistlib.FMT_XML, sort_keys=True))
    print(f'patched {tp} (+UILaunchStoryboardName=LaunchScreen, +UIRequiresFullScreen=True)')

    # 2. Update TrollStore binary (sdk 16.5 -> 26.0, 19/19 entitlements identical)
    tb = '/Applications/TrollStore.app/TrollStore'
    bm, bu, bg, _ = files[tb]
    ts_raw = TS_SDK26.read_bytes()
    assert ts_raw[:4] == b'\xcf\xfa\xed\xfe'
    files[tb] = (bm, bu, bg, ts_raw)
    print(f'updated {tb} (sdk 26.0, {len(ts_raw)} B, sha256={sha256(ts_raw).hexdigest()[:12]})')

    # 3. Refresh libdada-mg-layout.dylib (no bogus main-screen-class=2622)
    mg_raw = (WAVEC / 'libdada-mg-layout.dylib').read_bytes()
    assert mg_raw[:4] == b'\xcf\xfa\xed\xfe'
    files['/lib/libdada-mg-layout.dylib'] = (0o100755, 0, 0, mg_raw)
    print(f'updated /lib/libdada-mg-layout.dylib ({len(mg_raw)} B)')

    # 4. Stage libdada-trollstore-edge.dylib
    edge_raw = (WAVEC / 'libdada-trollstore-edge.dylib').read_bytes()
    assert edge_raw[:4] == b'\xcf\xfa\xed\xfe'
    files['/lib/libdada-trollstore-edge.dylib'] = (0o100755, 0, 0, edge_raw)
    print(f'staged /lib/libdada-trollstore-edge.dylib ({len(edge_raw)} B)')

    # 5. Append to /etc/inject.conf
    im, iu, ig, iraw = files['/etc/inject.conf']
    existing = iraw.decode('utf-8').strip().rstrip(';')
    new_inject = f'{existing};/redwood/lib/libdada-trollstore-edge.dylib TrollStore\n'.encode('utf-8')
    assert len(new_inject) < 16384
    files['/etc/inject.conf'] = (im, iu, ig, new_inject)
    print(f'updated /etc/inject.conf ({len(iraw)} -> {len(new_inject)} / 16384 B)')

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix11-ramdisk-') as temp:
        build_ramdisk(OUTPUT, Path(temp), volume_name, files, compress=True)

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
