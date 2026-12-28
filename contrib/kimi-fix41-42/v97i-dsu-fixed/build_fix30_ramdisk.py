#!/usr/bin/env python3
"""Build audio21-fix30.apfs directly on top of audio21-fix27h.apfs.

Preserves verbatim:
  - Native iOS 26 Clock v6 (10:09:30, Light/Dark/Clear/Tinted)
  - page27h (Calendar-by-day + Clock dial cache, CGImage/layer.contents fast-skip, why=)
  - Codex's Widget /etc/rc.jobs fix (dada-register-apps removed)
  - InputUI Jetsam (256/220/140) + cloudd double-false (from fix27h)

Integrates:
  1. patch_clockjump_daemons.py: safe daemon/widget plists (deviceaccessd, nehelper,
     ctcategories.service, timed, chronod, lsd) + rebuilt libdada-widget-lsfix.dylib
     (1.5 s fallback + CA_DISABLE_FILTER_MERGING=1).
  2. patch_camera_m2_userland_v2.py: libdada-camera-media.dylib (rear wide OVX9100),
     3 verified RWCTAB03 mode tables, fixed ;-delimited inject.conf dedup (3950 B).
  3. patch_safari_webkit.py: libdada-safari-diag.dylib (diagnostic probe for
     LSApplicationExtensionRecord + FSIOC_GET_GRAFT_INFO + HasExtendedColorDisplay),
     inject.conf 3950 -> 4006 / 4095 B (89 B free).
"""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
BASE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix27h.apfs'
OUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
LSFIX_SRC = WORKSPACE / 'out/waveC/dada_widget_lsfix.m'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
import patch_camera_m2_userland_v2 as p_cam2  # noqa: E402
import dada_camera_m2_fix35 as cam_m2  # noqa: E402
import patch_clockjump_daemons as p_cj  # noqa: E402
import patch_safari_webkit as p_sf  # noqa: E402


def compile_lsfix(stage: Path) -> bytes:
    src = stage / 'dada_widget_lsfix_v2.m'
    out = stage / 'libdada-widget-lsfix.dylib'
    src.write_text(p_cj.patch_lsfix_source(LSFIX_SRC.read_text(encoding='utf-8')), encoding='utf-8')
    subprocess.run([
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-O2', '-Wall', '-fobjc-arc',
        '-dynamiclib', '-install_name', '/redwood/lib/libdada-widget-lsfix.dylib',
        '-o', str(out), str(src),
        '-framework', 'Foundation', '-lobjc', '-lSystem',
    ], check=True)
    subprocess.run(['codesign', '-f', '-s', '-', str(out)], check=True)
    subprocess.run(['codesign', '--verify', '--strict', str(out)], check=True)
    subprocess.run(['lipo', str(out), '-verify_arch', 'arm64e'], check=True)
    data = out.read_bytes()
    assert b'retrying up to 1.5s before url-fallback' in data
    assert b'CA_DISABLE_FILTER_MERGING' in data
    return data


def main():
    if OUT.exists():
        OUT.unlink()
    assert BASE.is_file(), f'Missing base {BASE}'
    apfs.open_image = RawApfsFile
    label, files = inventory(BASE)
    p_cam2.verify_base_invariants(files, str(BASE))

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix30-') as temp:
        stage = Path(temp)

        # 1. Daemons & widgets plists + lsfix 1.5s / CA_DISABLE_FILTER_MERGING=1
        notes = p_cj.apply_ramdisk_patches(files)
        lsfix_bytes = compile_lsfix(stage)
        files['/lib/libdada-widget-lsfix.dylib'] = (0o100755, 0, 0, lsfix_bytes)
        print(f'daemons/widgets: {len(notes)} plist updates, lsfix={len(lsfix_bytes)} B')

        # 2. Camera M2 userland v2 (;-aware inject.conf dedup + 3 tables + media dylib)
        cam_profiles = p_cam2.verify_and_collect_profiles()
        for _k, (tab_path, raw_tab, _dg) in cam_profiles.items():
            key = tab_path if tab_path.startswith('/') else f'/fw/{tab_path}'
            files[key] = (0o100644, 0, 0, raw_tab)
        media_src = cam_m2.stage_userland_sources(stage, enable_front=False)
        media_out = stage / 'libdada-camera-media.dylib'
        media_bytes = p_cam2.build_media_dylib_macos(media_src, media_out, enable_front=False)
        files['/lib/libdada-camera-media.dylib'] = (0o100755, 0, 0, media_bytes)
        ic_mode, ic_uid, ic_gid, ic_raw = files['/etc/inject.conf']
        ic_cam, removed, added = p_cam2.patch_inject_conf(ic_raw)
        print(f'camera M2 inject.conf: {len(ic_raw)} -> {len(ic_cam)} B (removed={removed}, added={added})')

        # 3. Safari WebKit diagnostic probe (+56 B -> 4006 / 4095 B)
        sf_bytes = p_sf.compile_diag_dylib(stage, fix_extended_color=False)
        files[p_sf.DYLIB_PATH] = (0o100755, 0, 0, sf_bytes)
        ic_final = p_sf.patch_inject_conf(ic_cam)
        print(f'safari diag inject.conf: {len(ic_cam)} -> {len(ic_final)} / 4095 B (free={4095 - len(ic_final)} B)')
        files['/etc/inject.conf'] = (ic_mode, ic_uid, ic_gid, ic_final)

        # Re-check invariants (Clock v6 + Codex Widget rc.jobs + page27h)
        p_cam2.verify_base_invariants(files, 'audio21-fix30 candidate')
        assert b'page27h' in files['/lib/libdada-icon-flat.dylib'][3]

        apfs_work = stage / 'apfs-work'
        apfs_work.mkdir()
        candidate = stage / OUT.name
        build_ramdisk(candidate, apfs_work, label, files, compress=True)
        assert inventory(candidate) == (label, files), 'APFS readback mismatch!'
        os.link(candidate, OUT)

    out_sha = sha256(OUT.read_bytes()).hexdigest()
    print(f'WROTE {OUT} ({OUT.stat().st_size} B, {len(files)} entries, sha256={out_sha})')


if __name__ == '__main__':
    main()
