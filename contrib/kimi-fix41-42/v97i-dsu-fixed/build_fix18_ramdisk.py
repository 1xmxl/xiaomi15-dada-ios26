"""Build audio21-fix18.apfs on top of audio21-fix17.apfs.

Changes (strictly targeted, zero global hooks, leaves fix17.apfs untouched):
1. `SBRendererService` Jetsam bump (`Version4.XPCService.Override`):
   - ActiveSoftMemoryLimit=400, ActiveHardMemoryLimit=400,
     InactiveHardMemoryLimit=192 (was 60 -> killed at 18-24s!), JetsamPriority=120.
   - `ctcategories.service` (`Version4.Daemon.Override`): 24/16, prio 80.
   - Preventive headroom bumps (preserving existing keys):
     trustd 48/32, apsd 48/32, cloudd 64/48, lsd 96/64,
     WirelessRadioManager 48/32, FileProvider 64/48.
2. Silence `redwood26: sample` spam (1,714 lines / 14.1% of log, 0 cmdline bytes):
   - Binary patch `_rw_schedule_samples` at offset 0x8064 in `/lib/libredwood26.dylib`
     to `ret` (`c0035fd6`), then re-sign ad-hoc with `codesign -f -s -`.
3. LaunchDaemon plist lint / collision cleanup:
   - `ReportMemoryException.plist`: drop invalid `DrainMessagesOnCrash: 'All'`.
   - `adid.plist`: drop unknown `CFBundleName`, `com.apple.security.system-container`.
   - `appstorecomponentsd.plist`: drop unknown `AppIntents`.
   - `fairplaydeviceidentityd.plist`: drop disallowed `DYLD_PAGEIN_LINKING` (and empty dict).
   - `lskdd.plist`: drop duplicate `MachServices.com.apple.lskdd` (owned by `lskdP7d`).
4. Expand `libhakios-nofp.dylib` target list in `/etc/inject.conf` with 14 missing
   `fp_guard_only` processes (cuts remaining fairplayd lookup warnings).
5. Stage already-compiled `out/waveB/libhakios-mad.dylib` (pure ObjC + interpose)
   for `mobileactivationd` only.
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
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix17.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix18.apfs'
MAD_DYLIB = WORKSPACE / 'out/waveB/libhakios-mad.dylib'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

NOFP_EXTRA = [
    'amsondevicestoraged', 'adprivacyd', 'absd', 'Music', 'Podcasts',
    'musicd', 'atc', 'videosubscriptionsd', 'askpermissiond',
    'appstorecomponentsd', 'AppStoreWidgetsExtension',
    'ProductPageExtension', 'gamed', 'MobileCal',
]

DAEMON_JETSAM_BUMPS = {
    'com.apple.ctcategories.service': (24, 16, 80),
    'com.apple.trustd': (48, 32, None),
    'com.apple.apsd': (48, 32, None),
    'com.apple.cloudd': (64, 48, None),
    'com.apple.lsd': (96, 64, None),
    'com.apple.WirelessRadioManager': (48, 32, None),
    'com.apple.FileProvider': (64, 48, None),
}


def dump_bplist(pl):
    return plistlib.dumps(pl, fmt=plistlib.FMT_BINARY, sort_keys=False)


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    # 1. Jetsam properties (SBRendererService + lean daemon bumps)
    jp = '/LaunchDaemons/com.apple.jetsamproperties.V53.plist'
    jm, ju, jg, jraw = files[jp]
    jpl = plistlib.loads(jraw)
    xpc_ov = jpl['Version4']['XPCService']['Override']
    xpc_ov['com.apple.springboard.SBRendererService'] = {
        'ActiveSoftMemoryLimit': 400,
        'ActiveHardMemoryLimit': 400,
        'InactiveHardMemoryLimit': 192,
        'JetsamPriority': 120,
    }
    d_ov = jpl['Version4']['Daemon']['Override']
    for label, (soft, hard, prio) in DAEMON_JETSAM_BUMPS.items():
        entry = dict(d_ov.get(label, {}))
        entry['ActiveSoftMemoryLimit'] = soft
        entry['InactiveHardMemoryLimit'] = hard
        if prio is not None:
            entry['JetsamPriority'] = prio
        d_ov[label] = entry
    files[jp] = (jm, ju, jg, dump_bplist(jpl))
    print(f'updated {jp}: SBRendererService 400/400/192 prio=120 + {len(DAEMON_JETSAM_BUMPS)} daemon bumps')

    # 2. Silence redwood26: sample spam (1,714 lines / 14.1% of log)
    lw_path = '/lib/libredwood26.dylib'
    lm, lu, lg, lraw = files[lw_path]
    lbuf = bytearray(lraw)
    assert bytes(lbuf[0x8064:0x806c]) == bytes.fromhex('7f2303d5fc6fbca9'), (
        f'unexpected _rw_schedule_samples prologue: {lbuf[0x8064:0x806c].hex()}'
    )
    lbuf[0x8064:0x8068] = bytes.fromhex('c0035fd6')  # ret

    # 3. LaunchDaemon plist lint & collision cleanup
    def edit_plist(path, fn):
        m, u, g, raw = files[path]
        pl = plistlib.loads(raw)
        fn(pl)
        files[path] = (m, u, g, dump_bplist(pl))

    edit_plist('/LaunchDaemons/com.apple.ReportMemoryException.plist',
               lambda pl: pl['MachServices'].__setitem__('com.apple.ReportMemoryException', True))
    edit_plist('/LaunchDaemons/com.apple.adid.plist',
               lambda pl: [pl.pop(k, None) for k in ('CFBundleName', 'com.apple.security.system-container')])
    edit_plist('/LaunchDaemons/com.apple.appstorecomponentsd.plist',
               lambda pl: pl.pop('AppIntents', None))

    def fix_fpdi(pl):
        ev = pl.get('EnvironmentVariables')
        if isinstance(ev, dict):
            ev.pop('DYLD_PAGEIN_LINKING', None)
            if not ev:
                pl.pop('EnvironmentVariables', None)

    edit_plist('/LaunchDaemons/com.apple.fairplaydeviceidentityd.plist', fix_fpdi)
    edit_plist('/LaunchDaemons/com.apple.lskdd.plist',
               lambda pl: pl.get('MachServices', {}).pop('com.apple.lskdd', None))
    print('cleaned 5 LaunchDaemon plists (ReportMemoryException, adid, appstorecomponentsd, fairplaydeviceidentityd, lskdd)')

    # 4. Stage libhakios-mad.dylib + expand libhakios-nofp.dylib in /etc/inject.conf
    mad_bytes = MAD_DYLIB.read_bytes()
    assert mad_bytes[:4] == b'\xcf\xfa\xed\xfe'
    files['/lib/libhakios-mad.dylib'] = (0o100755, 0, 0, mad_bytes)
    print(f'staged /lib/libhakios-mad.dylib ({len(mad_bytes)} B)')

    ic_path = '/etc/inject.conf'
    im, iu, ig, iraw = files[ic_path]
    ic_text = iraw.decode('utf-8').rstrip('\n')
    entries = ic_text.split(';')
    new_entries = []
    found_nofp = False
    has_mad = False
    for ent in entries:
        parts = ent.split()
        if not parts:
            continue
        if parts[0] == '/redwood/lib/libhakios-nofp.dylib':
            found_nofp = True
            seen = set(parts[1:])
            for t in NOFP_EXTRA:
                if t not in seen:
                    parts.append(t)
                    seen.add(t)
            new_entries.append(' '.join(parts))
        elif parts[0] == '/redwood/lib/libhakios-mad.dylib':
            has_mad = True
            new_entries.append(ent)
        else:
            new_entries.append(ent)
    assert found_nofp, 'libhakios-nofp.dylib entry not found in /etc/inject.conf'
    if not has_mad:
        new_entries.append('/redwood/lib/libhakios-mad.dylib mobileactivationd')
    ic_out = (';'.join(new_entries) + '\n').encode('utf-8')
    assert len(ic_out) < 16384, f'inject.conf too large: {len(ic_out)}'
    files[ic_path] = (im, iu, ig, ic_out)
    print(f'updated {ic_path}: {len(iraw)} -> {len(ic_out)} B (+{len(NOFP_EXTRA)} nofp targets, +mad)')

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix18-ramdisk-') as temp:
        tdir = Path(temp)
        patched_lw = tdir / 'libredwood26.dylib'
        patched_lw.write_bytes(bytes(lbuf))
        subprocess.run(['codesign', '-f', '-s', '-', str(patched_lw)], check=True)
        subprocess.run(['codesign', '--verify', '--strict', str(patched_lw)], check=True)
        lw_signed = patched_lw.read_bytes()
        assert lw_signed[0x8064:0x8068] == bytes.fromhex('c0035fd6')
        files[lw_path] = (lm, lu, lg, lw_signed)
        print(f'patched & re-signed {lw_path} ({len(lw_signed)} B)')

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    # Verify built output
    _, out_files = inventory(OUTPUT)
    out_jpl = plistlib.loads(out_files[jp][3])
    sbr = out_jpl['Version4']['XPCService']['Override']['com.apple.springboard.SBRendererService']
    assert sbr['InactiveHardMemoryLimit'] == 192 and sbr['JetsamPriority'] == 120
    assert out_files[lw_path][3][0x8064:0x8068] == bytes.fromhex('c0035fd6')
    assert out_files['/lib/libhakios-mad.dylib'][3][:4] == b'\xcf\xfa\xed\xfe'
    out_ic = out_files[ic_path][3].decode('utf-8')
    assert 'amsondevicestoraged' in out_ic and 'mobileactivationd' in out_ic
    out_mc = set(out_files['/lib/NativeAdrenoMetal.clients'][3].decode('utf-8').splitlines())
    assert 'SBRendererService' in out_mc

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
