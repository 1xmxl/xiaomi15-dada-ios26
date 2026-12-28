"""Build audio21-fix19.apfs on top of audio21-fix18.apfs.

Changes (strictly targeted, leaves fix18.apfs untouched):
1. Metal2Vulkan shader cache ownership hygiene (ported from pandora-ios HakiosMetalCA.m):
   - Pre-creates `501:501` (`mobile:mobile`) mode `0700` directories in `/etc/var.skel`:
     `/private/var/mobile/Library/Caches/RedwoodMetal`,
     `/private/var/mobile/Library/Caches/RedwoodMetal/m2v`,
     `/private/var/mobile/Library/Caches/com.redwood.m2v-shared`,
     `/private/var/db/m2v`
     so no root daemon can steal cache directory ownership and force full shader recompiles.
2. App Store config fixes in `/var/hakios-store.conf`:
   - `HAKIOS_FAKE_MEDIA_TOKEN=1` -> `0` (compat_policy.h: poisoned fake token -> amp-api 401).
   - `HAKIOS_REAL_GET=1` -> `0` (`libhakios-storeget.dylib` is not staged).
3. Fix `ClockPosterExtension` / widget `SIGSEGV` crash in `/lib/libdada-widget-lsfix.dylib`:
   - Replaces raw `objc_msgSend` cast on `initWithURL:error:` (which caused ARC double-free
     at `bl _objc_release_x24` -> `SIGSEGV` in `ClockPosterExtension[232,266]`!) with native
     ObjC ARC `init` family dispatch (`[(id)[extCls alloc] initWithURL:url error:&err]`).
4. Keeps ALL audio21-fix18 wins intact (SBRendererService 400/400/192 prio=120,
   _rw_schedule_samples ret (-14.1% log spam), 5 plist cleanups, libhakios-mad.dylib,
   +14 nofp targets, 9-axis compass + auto-rotation + level, icons solid, Wi-Fi, 5G).
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix18.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix19.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
WAVEC = WORKSPACE / 'out/waveC'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

M2V_SKEL_DIRS = [
    'd\t700\t501\t501\t/private/var/mobile/Library/Caches/RedwoodMetal',
    'd\t700\t501\t501\t/private/var/mobile/Library/Caches/RedwoodMetal/m2v',
    'd\t700\t501\t501\t/private/var/mobile/Library/Caches/com.redwood.m2v-shared',
    'd\t700\t501\t501\t/private/var/db/m2v',
]


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    # 1. Pre-create mobile-owned Metal2Vulkan cache dirs in /etc/var.skel
    vs_path = '/etc/var.skel'
    vm, vu, vg, vraw = files[vs_path]
    vs_lines = vraw.decode('utf-8').splitlines()
    existing_paths = {ln.split('\t')[-1] for ln in vs_lines if ln.strip()}
    added = 0
    for entry in M2V_SKEL_DIRS:
        target = entry.split('\t')[-1]
        if target not in existing_paths:
            vs_lines.append(entry)
            existing_paths.add(target)
            added += 1
    files[vs_path] = (vm, vu, vg, ('\n'.join(vs_lines) + '\n').encode('utf-8'))
    print(f'updated {vs_path}: +{added} mobile-owned m2v cache dir(s)')

    # 2. Fix poisoned/unbacked App Store flags in /var/hakios-store.conf
    sc_path = '/var/hakios-store.conf'
    sm, su, sg, sraw = files[sc_path]
    sc_text = sraw.decode('utf-8')
    assert 'HAKIOS_FAKE_MEDIA_TOKEN=1' in sc_text
    assert 'HAKIOS_REAL_GET=1' in sc_text
    sc_text = sc_text.replace('HAKIOS_FAKE_MEDIA_TOKEN=1', 'HAKIOS_FAKE_MEDIA_TOKEN=0', 1)
    sc_text = sc_text.replace('HAKIOS_REAL_GET=1', 'HAKIOS_REAL_GET=0', 1)
    files[sc_path] = (sm, su, sg, sc_text.encode('utf-8'))
    print(f'updated {sc_path}: FAKE_MEDIA_TOKEN=0, REAL_GET=0')

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix19-ramdisk-') as temp:
        tdir = Path(temp)
        # 3. Rebuild libdada-widget-lsfix.dylib with ARC-safe initWithURL:error:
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
        print(f'rebuilt /lib/libdada-widget-lsfix.dylib ({len(lsfix_bytes)} B, ARC-safe initWithURL:error:)')

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    # Verify built output
    _, out_files = inventory(OUTPUT)
    out_vs = out_files[vs_path][3].decode('utf-8')
    assert '/private/var/mobile/Library/Caches/RedwoodMetal/m2v' in out_vs
    assert '/private/var/db/m2v' in out_vs
    out_sc = out_files[sc_path][3].decode('utf-8')
    assert 'HAKIOS_FAKE_MEDIA_TOKEN=0' in out_sc and 'HAKIOS_REAL_GET=0' in out_sc

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
