"""Build audio21-fix10.apfs on top of audio21-fix9.apfs.

Fixes:
1. App Store / fairplayd stalls (141x missing!):
   - Injects libhakios-nofp.dylib (__DATA,__interpose on bootstrap_look_up + bootstrap_look_up3,
     ZERO Substrate needed!) into AppStore, appstored, amsaccountsd, amsengagementd, itunesstored,
     storekitd, jetpackassetd, promotedcontentd, managedappdistributiond, Freeform, Preferences,
     MobileSafari, itunescloudd.
2. App proportions & OnBoardingKit spacing (MG ArtworkDeviceSubType & main-screen-class were nil!):
   - Injects libdada-mg-layout.dylib (__DATA,__interpose on MGCopyAnswer -> 2622, keeps 1200x2670
     native status bar size!) into SpringBoard, MobileNotes, MobilePhone, TrollStore, AppStore,
     Preferences, MobileSafari, MobileSMS, MobileCal, Weather, Maps, iconservicesagent.
3. Jetsam bumps for managedappdistributiond (32/24 MiB) and linkd (32/24 MiB).
4. Keeps ALL fix9 wins (iconservicesagent v2 + FORCE_SOFTWARE_RENDERER=1 + libhakios-p3,
   libhakios-store, libhakios-console, liblocationd-silo, libhakios-assistantd, layout-probe).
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
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix9.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix10.apfs'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

NEW_INJECT = [
    (
        '/lib/libhakios-nofp.dylib',
        WAVEC / 'libhakios-nofp.dylib',
        'AppStore appstored amsaccountsd amsengagementd itunesstored storekitd jetpackassetd '
        'promotedcontentd managedappdistributiond Freeform Preferences MobileSafari itunescloudd',
    ),
    (
        '/lib/libdada-mg-layout.dylib',
        WAVEC / 'libdada-mg-layout.dylib',
        'SpringBoard MobileNotes MobilePhone TrollStore AppStore Preferences MobileSafari '
        'MobileSMS MobileCal Weather Maps iconservicesagent',
    ),
]


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    for rel, src, _ in NEW_INJECT:
        raw = src.read_bytes()
        assert raw[:4] == b'\xcf\xfa\xed\xfe'
        files[rel] = (0o100755, 0, 0, raw)
        print(f'staged {rel} ({len(raw)} B)')

    # Jetsam bumps for managedappdistributiond & linkd
    jpath = '/LaunchDaemons/com.apple.jetsamproperties.V53.plist'
    jm, ju, jg, jr = files[jpath]
    jp = plistlib.loads(jr)
    dov = jp['Version4']['Daemon']['Override']
    for label, (soft, hard) in {
        'com.apple.managedappdistributiond': (32, 24),
        'com.apple.linkd': (32, 24),
    }.items():
        e = dov.setdefault(label, {})
        e['ActiveSoftMemoryLimit'] = max(int(e.get('ActiveSoftMemoryLimit', 0)), soft)
        e['InactiveHardMemoryLimit'] = max(int(e.get('InactiveHardMemoryLimit', 0)), hard)
    files[jpath] = (jm, ju, jg, plistlib.dumps(jp, fmt=plistlib.FMT_BINARY, sort_keys=False))
    print('bumped managedappdistributiond and linkd Jetsam limits to 32/24 MiB')

    # Update /etc/inject.conf
    im, iu, ig, iraw = files['/etc/inject.conf']
    existing = iraw.decode('utf-8').strip().rstrip(';')
    additions = ';'.join(f'/redwood{rel} {procs}' for rel, _, procs in NEW_INJECT)
    new_inject = f'{existing};{additions}\n'.encode('utf-8')
    assert len(new_inject) < 16384
    files['/etc/inject.conf'] = (im, iu, ig, new_inject)
    print(f'updated /etc/inject.conf ({len(iraw)} -> {len(new_inject)} / 16384 B)')

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix10-ramdisk-') as temp:
        build_ramdisk(OUTPUT, Path(temp), volume_name, files, compress=True)

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
