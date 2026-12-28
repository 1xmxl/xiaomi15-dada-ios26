"""Build audio21-fix9.apfs on top of proven-working audio21-fix8.apfs.

Keeps ALL fix8 baselines intact (Wi-Fi wifid_kills=0, 5G NR5G_SA, SB_EXIT=0, RedwoodAudio,
statusbar-clock, fix-trollstore, libredwood26_chrono, libdada-widget-spotlight, and the 8 clean
single-target dylibs). Adds Wave B:
1. App Store real backend (isolated — NO global applecompat, zero CommCenter risk!):
   - libhakios-store.dylib (278K) -> appstored amsaccountsd AppStore accountsd jetpackassetd itunesstored storekitd
   - /var/hakios-store.conf -> /private/var/hakios-store.conf (HAKIOS_STOREFRONT=143465-19,29, HAKIOS_NO_FAIRPLAYD=1, ...)
2. Widget true error diagnostics:
   - libhakios-console.dylib -> chronod WeatherWidget CalendarWidget WidgetRenderer_Default
   - /var/com.apple.system.logging.plist -> /private/var/preferences/Logging/com.apple.system.logging.plist (Enable-Private-Data: true)
3. Siri hang guard (user confirmed Siri screen was self-triggered!):
   - libhakios-assistantd.dylib -> assistantd
4. GPS silo deadlock fix & tools:
   - liblocationd-silo.dylib -> locationd
   - /bin/hakios-locsim
5. Layout & onboarding diagnostic probe (read-only):
   - libdada-layout-probe.dylib -> MobileNotes SpringBoard
6. Ready-staged sensors/thermal binaries:
   - /bin/thermald
   - libhakios-motion.dylib -> Compass Maps Measure
"""
from hashlib import sha256
import plistlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
WAVEA = WORKSPACE / 'out/waveA'
WAVEB = WORKSPACE / 'out/waveB'
WB = WORKSPACE / 'patches-waveB'
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix8.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix9.apfs'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

NEW_INJECT = [
    (
        '/lib/libhakios-store.dylib',
        WAVEA / 'libhakios-store.dylib',
        'appstored amsaccountsd AppStore accountsd jetpackassetd itunesstored storekitd',
    ),
    (
        '/lib/libhakios-console.dylib',
        WAVEB / 'libhakios-console.dylib',
        'chronod WeatherWidget CalendarWidget WidgetRenderer_Default',
    ),
    ('/lib/libhakios-assistantd.dylib', WAVEB / 'libhakios-assistantd.dylib', 'assistantd'),
    ('/lib/liblocationd-silo.dylib', WAVEB / 'liblocationd-silo.dylib', 'locationd'),
    (
        '/lib/libdada-layout-probe.dylib',
        WB / 'layout/out/libdada-layout-probe.dylib',
        'MobileNotes SpringBoard',
    ),
    (
        '/lib/libhakios-motion.dylib',
        WAVEB / 'libhakios-motion.dylib',
        'Compass Maps Measure',
    ),
    (
        '/lib/libhakios-p3.dylib',
        WAVEA / 'libhakios-p3.dylib',
        'iconservicesagent SpringBoard',
    ),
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
    ]
    keep_hashes = {k: sha256(files[k][3]).hexdigest() for k in keep_keys}

    # 0. Upgrade iconservicesagent / WidgetRenderer helper to v2 (FORCE_SOFTWARE_RENDERER=1 on iconservicesagent!)
    ws_v2 = (WORKSPACE / 'patches-overnight/09-widgets/build/libdada-widget-spotlight.dylib').read_bytes()
    wm, wu, wg, _ = files['/lib/libdada-widget-spotlight.dylib']
    files['/lib/libdada-widget-spotlight.dylib'] = (wm, wu, wg, ws_v2)
    print(f'upgraded /lib/libdada-widget-spotlight.dylib to v2 ({len(ws_v2)} B, sha256={sha256(ws_v2).hexdigest()[:12]}...)')

    ip = '/LaunchDaemons/com.apple.iconservices.iconservicesagent.plist'
    im0, iu0, ig0, ir0 = files[ip]
    ipl = plistlib.loads(ir0)
    env = ipl.setdefault('EnvironmentVariables', {})
    env['FORCE_SOFTWARE_RENDERER'] = '1'
    files[ip] = (im0, iu0, ig0, plistlib.dumps(ipl, fmt=plistlib.FMT_BINARY, sort_keys=False))
    print('set FORCE_SOFTWARE_RENDERER=1 on com.apple.iconservices.iconservicesagent.plist')

    # 1. Stage new dylibs
    for rel, src, _ in NEW_INJECT:
        raw = src.read_bytes()
        assert raw[:4] == b'\xcf\xfa\xed\xfe', f'not arm64e Mach-O: {src}'
        files[rel] = (0o100755, 0, 0, raw)
        print(f'staged {rel} ({len(raw)} B)')

    # 2. Stage helper CLI binaries
    for rel, src in (
        ('/bin/hakios-locsim', WAVEB / 'hakios-locsim'),
        ('/bin/thermald', WAVEB / 'thermald'),
    ):
        raw = src.read_bytes()
        assert raw[:4] == b'\xcf\xfa\xed\xfe'
        files[rel] = (0o100755, 0, 0, raw)
        print(f'staged {rel} ({len(raw)} B)')

    # 3. Update /etc/inject.conf
    im, iu, ig, iraw = files['/etc/inject.conf']
    existing = iraw.decode('utf-8').strip().rstrip(';')
    additions = ';'.join(f'/redwood{rel} {procs}' for rel, _, procs in NEW_INJECT)
    new_inject = f'{existing};{additions}\n'.encode('utf-8')
    assert len(new_inject) < 16384, f'inject.conf overflow: {len(new_inject)}'
    files['/etc/inject.conf'] = (im, iu, ig, new_inject)
    print(f'updated /etc/inject.conf ({len(iraw)} -> {len(new_inject)} / 16384 B)')

    # 4. Stage hakios-store.conf + PRIVATE_LOG logging plist via /etc/var.skel
    files['/var/hakios-store.conf'] = (0o100644, 0, 0, (WB / 'store-gps-widgets/hakios-store.conf').read_bytes())
    files['/var/com.apple.system.logging.plist'] = (
        0o100644, 0, 0, (WB / 'store-gps-widgets/com.apple.system.logging.plist').read_bytes()
    )
    sm, su, sg, sraw = files['/etc/var.skel']
    skel_text = sraw.decode('utf-8')
    extra_skel = []
    if '/private/var/hakios-store.conf' not in skel_text:
        extra_skel.append('f\t644\t0\t0\t/private/var/hakios-store.conf\t/var/hakios-store.conf')
    if '/private/var/preferences/Logging/com.apple.system.logging.plist' not in skel_text:
        extra_skel.append('d\t755\t0\t0\t/private/var/preferences/Logging')
        extra_skel.append(
            'f\t644\t0\t0\t/private/var/preferences/Logging/com.apple.system.logging.plist\t'
            '/var/com.apple.system.logging.plist'
        )
    if extra_skel:
        files['/etc/var.skel'] = (sm, su, sg, (skel_text.rstrip('\n') + '\n' + '\n'.join(extra_skel) + '\n').encode('utf-8'))
        print(f'updated /etc/var.skel (+{len(extra_skel)} entries)')

    for k, h in keep_hashes.items():
        assert sha256(files[k][3]).hexdigest() == h

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix9-ramdisk-') as temp:
        build_ramdisk(OUTPUT, Path(temp), volume_name, files, compress=True)

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
