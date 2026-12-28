"""Build clean audio21-fix8.apfs on top of proven-working audio21-fix6.apfs.

Reverts the 4 regressing additions from fix7:
- DROPPED libhakios-wifid.dylib (caused 35+ JETSAM_REASON_MEMORY_PERPROCESSLIMIT kills on wifid!)
- DROPPED libhakios-applecompat.dylib + enable_auth_compat (hooked 30+ daemons, cloudd still SIGTRAP'd!)
- DROPPED libhakios-assistantd.dylib (triggered/interacted with Siri Setup!)
- DROPPED libhakios-snapformat.dylib (caused 3x ClockPosterExtension SIGTRAP!)

Keeps ONLY the 8 tiny, single-target, zero-crash pandora-ios dylibs:
1. libhakios-appstore-corner.dylib  (AppStore)
2. libhakios-mapswidget.dylib       (GeneralMapsWidget, default ON unless maps_widget=0)
3. libhakios-spotlight.dylib        (spotlightknowledged*)
4. libhakios-storage.dylib          (spaceattributiond)
5. libhakios-dialer.dylib           (MobilePhone)
6. libhakios-weather.dylib          (Weather)
7. libhakios-photossave.dylib       (assetsd)
8. libhakios-heicpng.dylib          (PosterBoard PhotosPosterProvider)
"""
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
WAVEA = WORKSPACE / 'out/waveA'
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix6.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix8.apfs'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

INJECT_LINES = [
    ('/lib/libhakios-appstore-corner.dylib', 'AppStore'),
    ('/lib/libhakios-mapswidget.dylib', 'GeneralMapsWidget'),
    ('/lib/libhakios-spotlight.dylib', 'spotlightknowledged spotlightknowledged.updater spotlightknowledged.graph'),
    ('/lib/libhakios-storage.dylib', 'spaceattributiond'),
    ('/lib/libhakios-dialer.dylib', 'MobilePhone'),
    ('/lib/libhakios-weather.dylib', 'Weather'),
    ('/lib/libhakios-photossave.dylib', 'assetsd'),
    ('/lib/libhakios-heicpng.dylib', 'PosterBoard PhotosPosterProvider'),
]


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    keep_keys = [
        '/lib/RedwoodAudio.driver/RedwoodAudio',
        '/lib/libdada-statusbar-clock.dylib',
        '/bin/fix-trollstore',
        '/lib/libredwood26_chrono.dylib',
        '/lib/libdada-widget-spotlight.dylib',
    ]
    keep_hashes = {k: sha256(files[k][3]).hexdigest() for k in keep_keys}

    for rel, _ in INJECT_LINES:
        raw = (WAVEA / Path(rel).name).read_bytes()
        assert raw[:4] == b'\xcf\xfa\xed\xfe'
        files[rel] = (0o100755, 0, 0, raw)
        print(f'staged {rel} ({len(raw)} B)')

    im, iu, ig, iraw = files['/etc/inject.conf']
    existing = iraw.decode('utf-8').strip().rstrip(';')
    additions = ';'.join(f'/redwood{rel} {procs}' for rel, procs in INJECT_LINES)
    new_inject = f'{existing};{additions}\n'.encode('utf-8')
    assert len(new_inject) < 16384
    files['/etc/inject.conf'] = (im, iu, ig, new_inject)
    print(f'updated /etc/inject.conf ({len(iraw)} -> {len(new_inject)} / 16384 B)')

    for k, h in keep_hashes.items():
        assert sha256(files[k][3]).hexdigest() == h

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix8-ramdisk-') as temp:
        build_ramdisk(OUTPUT, Path(temp), volume_name, files, compress=True)

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
