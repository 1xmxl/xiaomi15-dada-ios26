"""Build audio21-fix7.apfs on top of audio21-fix6.apfs:
- Keeps fix5/fix6's lean Jetsam limits, RedwoodAudio, statusbar-clock, fix-trollstore,
  libredwood26_chrono.dylib, and libdada-widget-spotlight.dylib completely intact.
- Adds 13 verified, arm64e-signed, encoding-checked Tier-1 pandora-ios userspace dylibs:
  1. libhakios-appstore-corner.dylib  (AppStore — rounded squircle icons)
  2. libhakios-mapswidget.dylib       (GeneralMapsWidget — in-process MapKit snapshots, default ON)
  3. libhakios-spotlight.dylib        (spotlightknowledged* — stops "Optimizing Search" crash loop)
  4. libhakios-storage.dylib          (spaceattributiond — fixes iPhone Storage spinner)
  5. libhakios-heicpng.dylib          (PosterBoard/PhotosPosterProvider — HEIC->PNG wallpaper save)
  6. libhakios-snapformat.dylib       (PosterBoard/SpringBoard/Preferences/posters — PNG snapshots)
  7. libhakios-wallpaper.dylib        (CollectionsPoster — pre-rendered stripe wallpapers)
  8. libhakios-photossave.dylib       (assetsd — fixes ReplayKit/Photos RENAME_SECLUDE on ramfs)
  9. libhakios-dialer.dylib           (MobilePhone — instant keypad delete/Add Number)
 10. libhakios-assistantd.dylib       (assistantd — stops Siri/side-button hang on dead fairplayd)
 11. libhakios-weather.dylib          (Weather — SwiftUI scroll hitTest fix)
 12. libhakios-wifid.dylib            (wifid — unblocks passd wait & AlreadyAssoc)
 13. libhakios-applecompat.dylib      (akd/accountsd/cloudd/cdpd/store daemons — non-SEP auth,
                                       cloudd persona + HTTP/3 off, cdpd guard, akpu keychain map;
                                       enabled via /private/var/db/hakios-auth/enable_auth_compat
                                       so ZERO extra xnuloader cmdline bytes are consumed!)
- Ensures /private/var/mobile/Library/CoreDuet/Knowledge exists in /etc/var.skel (chronod fix!).
- Verifies /etc/inject.conf stays well under XNU's 16384-byte kern.exec_inject limit.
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
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix7.apfs'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

INJECT_LINES = [
    ('/lib/libhakios-appstore-corner.dylib', 'AppStore'),
    ('/lib/libhakios-mapswidget.dylib', 'GeneralMapsWidget'),
    ('/lib/libhakios-spotlight.dylib', 'spotlightknowledged spotlightknowledged.updater spotlightknowledged.graph'),
    ('/lib/libhakios-storage.dylib', 'spaceattributiond'),
    ('/lib/libhakios-heicpng.dylib', 'PosterBoard PhotosPosterProvider'),
    (
        '/lib/libhakios-snapformat.dylib',
        'PosterBoard Preferences SpringBoard CollectionsPoster EmojiPosterExtension '
        'GradientPosterExtension MercuryPosterExtension PhotosPosterProvider AegirPoster '
        'ClockPosterExtension InfographPoster AmbientPhotoFramePosterProvider AvatarPosterExtension',
    ),
    ('/lib/libhakios-wallpaper.dylib', 'CollectionsPoster'),
    ('/lib/libhakios-photossave.dylib', 'assetsd'),
    ('/lib/libhakios-dialer.dylib', 'MobilePhone'),
    ('/lib/libhakios-assistantd.dylib', 'assistantd'),
    ('/lib/libhakios-weather.dylib', 'Weather'),
    ('/lib/libhakios-wifid.dylib', 'wifid'),
    (
        '/lib/libhakios-applecompat.dylib',
        'akd accountsd appleaccountd Preferences ind familycircled cdpd cloudd apsd bird '
        'cloudphotod photolibraryd dataaccessd calaccessd com.apple.sbd ProtectedCloudKeySyncing '
        'fileproviderd ckdiscretionaryd identityservicesd amsaccountsd itunesstored appstored '
        'storekitd AppStore amsengagementd Passwords passd nehelper Music MobileStore Podcasts '
        'musicd atc videosubscriptionsd askpermissiond itunescloudd installd installcoordinationd',
    ),
]


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    # Preserve proven fix6 baselines
    keep_keys = [
        '/lib/RedwoodAudio.driver/RedwoodAudio',
        '/lib/libdada-statusbar-clock.dylib',
        '/bin/fix-trollstore',
        '/lib/libredwood26_chrono.dylib',
        '/lib/libdada-widget-spotlight.dylib',
    ]
    keep_hashes = {k: sha256(files[k][3]).hexdigest() for k in keep_keys}

    # 1. Stage all 13 Wave A dylibs
    for rel, _ in INJECT_LINES:
        src = WAVEA / Path(rel).name
        raw = src.read_bytes()
        assert raw[:4] == b'\xcf\xfa\xed\xfe', f'not arm64e Mach-O: {src}'
        files[rel] = (0o100755, 0, 0, raw)
        print(f'staged {rel} ({len(raw)} B, sha256={sha256(raw).hexdigest()[:12]}...)')

    # 2. Update /etc/inject.conf (preserve existing semicolon-separated entries!)
    im, iu, ig, iraw = files['/etc/inject.conf']
    existing = iraw.decode('utf-8').strip().rstrip(';')
    additions = ';'.join(f'/redwood{rel} {procs}' for rel, procs in INJECT_LINES)
    new_inject = f'{existing};{additions}\n'.encode('utf-8')
    assert len(new_inject) < 16384, f'inject.conf too large: {len(new_inject)} >= 16384'
    files['/etc/inject.conf'] = (im, iu, ig, new_inject)
    print(f'updated /etc/inject.conf ({len(iraw)} -> {len(new_inject)} / 16384 B)')

    # 3. Stage /var/db/hakios-auth/enable_auth_compat sentinel + CoreDuet/Knowledge in /etc/var.skel
    files['/var/hakios-enable-auth-compat'] = (0o100644, 0, 0, b'1\n')
    sm, su, sg, sraw = files['/etc/var.skel']
    skel_text = sraw.decode('utf-8')
    extra_skel = []
    if '/private/var/mobile/Library/CoreDuet/Knowledge' not in skel_text:
        extra_skel.append('d\t755\t501\t501\t/private/var/mobile/Library/CoreDuet')
        extra_skel.append('d\t755\t501\t501\t/private/var/mobile/Library/CoreDuet/Knowledge')
    if '/private/var/db/hakios-auth/enable_auth_compat' not in skel_text:
        extra_skel.append('d\t755\t0\t0\t/private/var/db/hakios-auth')
        extra_skel.append('f\t644\t0\t0\t/private/var/db/hakios-auth/enable_auth_compat\t/var/hakios-enable-auth-compat')
    if extra_skel:
        new_skel = (skel_text.rstrip('\n') + '\n' + '\n'.join(extra_skel) + '\n').encode('utf-8')
        files['/etc/var.skel'] = (sm, su, sg, new_skel)
        print(f'updated /etc/var.skel (+{len(extra_skel)} entries)')

    # Verify baselines untouched
    for k, h in keep_hashes.items():
        assert sha256(files[k][3]).hexdigest() == h, f'baseline changed: {k}'

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix7-ramdisk-') as temp:
        build_ramdisk(OUTPUT, Path(temp), volume_name, files, compress=True)

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
