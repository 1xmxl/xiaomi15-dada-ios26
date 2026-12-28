#!/usr/bin/env python3
"""Standalone Camera M2 userland patcher (v2) for Xiaomi 15 (dada, SM8750).

Designed to layer cleanly on top of audio21-fix27g.apfs or audio21-fix27h.apfs
once the Camera M2 kernel (e.g. fix33b-cam.xnup) is verified.

Fixes vs legacy build_fix29_ramdisk.py:
  1. Properly splits /etc/inject.conf on BOTH ';' and '\\n' (matching init.c
     configure_inject(), which converts '\\n' -> ';' before kern.exec_inject).
     build_fix29_ramdisk.py only called splitlines(), missing the embedded
     ';'-delimited `/redwood/lib/libredwood-torch26.dylib cameracaptured` entry.
  2. Preserves Clock v6 (/lib/libdada-clock-still.dylib) and Codex's Widget fix
     (/etc/rc.jobs without dada-register-apps) with explicit pre/post assertions.
  3. Verifies vendor binaries & RWCTAB03 SHA-256 digests, compiles
     /lib/libdada-camera-media.dylib with macOS clang (arm64e) + codesign + lipo,
     checks Mach-O arm64e dylib header and key runtime markers.
  4. Performs full APFS inventory readback and verifies ONLY the 5 expected files
     changed (/etc/inject.conf, /lib/libdada-camera-media.dylib, and the 3 /fw/*.tab).

Safety:
  - Never modifies --base in place and refuses to overwrite an existing --out
    unless --force is explicitly provided.
  - Never touches cache/ or flashes/reboots any device.

Usage:
  python3 v97i-dsu-fixed/patch_camera_m2_userland_v2.py --dry-run
  python3 v97i-dsu-fixed/patch_camera_m2_userland_v2.py \\
      --base dada-wave76-baseband/out/statusbar-firmware-wave76/statusbar-telephony-firmware-wave76-net-hap-audio21-fix27h.apfs \\
      --dry-run
  python3 v97i-dsu-fixed/patch_camera_m2_userland_v2.py \\
      --out dada-wave76-baseband/out/statusbar-firmware-wave76/statusbar-telephony-firmware-wave76-net-hap-audio21-fix27g-cam2.apfs
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
DEFAULT_BASE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix27g.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'

INJECT_CONF = '/etc/inject.conf'
RC_JOBS = '/etc/rc.jobs'
CLOCK_DYLIB = '/lib/libdada-clock-still.dylib'
MEDIA_DYLIB = '/lib/libdada-camera-media.dylib'
MEDIA_INSTALL_NAME = f'/redwood{MEDIA_DYLIB}'
LEGACY_TORCH_LIB = '/redwood/lib/libredwood-torch26.dylib'
MEDIA_ENTRY = f'{MEDIA_INSTALL_NAME} mediaserverd cameracaptured'
INJECT_MAX_BYTES = 4095  # init.c reads into char conf[4096], leaving 1 byte for NUL

CLOCK_V6_MARKER = b'v6 native iOS26 clock 10:09:30'
DADA_REGISTER_APPS_LINE = b'/redwood/bin/dada-register-apps\n'

EXPECTED_PROFILE_SIZES = {
    'wide_ofilm': 20696,
    'wide_sunny': 20696,
    'front_ov32b40': 9656,
}

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
import dada_camera_m2_fix35 as cam_m2  # noqa: E402


def split_inject_entries(raw: bytes) -> list[str]:
    """Split /etc/inject.conf on both ';' and '\\n', mirroring init.c configure_inject()."""
    text = raw.decode('utf-8')
    return [part.strip() for part in text.replace('\n', ';').split(';') if part.strip()]


def patch_inject_conf(raw: bytes) -> tuple[bytes, list[str], list[str]]:
    """Remove legacy torch26 cameracaptured entry and ensure unique M2 camera entry."""
    entries = split_inject_entries(raw)
    dropped: list[str] = []
    kept: list[str] = []
    for entry in entries:
        tokens = entry.split()
        lib = tokens[0]
        targets = tokens[1:]
        if lib == LEGACY_TORCH_LIB:
            if 'cameracaptured' in targets:
                remaining = [t for t in targets if t != 'cameracaptured']
                if remaining:
                    kept.append(' '.join([lib, *remaining]))
                    dropped.append(f'{lib} cameracaptured')
                else:
                    dropped.append(entry)
                continue
        if lib == MEDIA_INSTALL_NAME:
            dropped.append(entry)
            continue
        kept.append(entry)

    kept.append(MEDIA_ENTRY)
    new_raw = (';'.join(kept) + '\n').encode('utf-8')

    # Self-checks against init.c / kern.exec_inject contract.
    if len(new_raw) > INJECT_MAX_BYTES:
        raise ValueError(f'inject.conf exceeds {INJECT_MAX_BYTES} B limit: {len(new_raw)} B')
    if b'\n' in new_raw[:-1] or b';;' in new_raw:
        raise ValueError('Malformed inject.conf output (embedded newline or empty entry)')
    final_entries = split_inject_entries(new_raw)
    if sum(1 for e in final_entries if e.split()[0] == MEDIA_INSTALL_NAME) != 1:
        raise ValueError('Expected exactly one libdada-camera-media.dylib entry in inject.conf')
    if any(e.split()[0] == LEGACY_TORCH_LIB and 'cameracaptured' in e.split()[1:] for e in final_entries):
        raise ValueError('Legacy libredwood-torch26.dylib cameracaptured entry was not removed')
    return new_raw, dropped, [MEDIA_ENTRY]


def verify_base_invariants(files: dict[str, tuple[int, int, int, bytes]], label: str) -> None:
    """Ensure base image has Clock v6 and Codex Widget rc.jobs fix intact."""
    for req in (INJECT_CONF, RC_JOBS, CLOCK_DYLIB):
        if req not in files:
            raise ValueError(f'{label}: missing required base entry {req}')

    rc = files[RC_JOBS][3]
    if DADA_REGISTER_APPS_LINE in rc:
        raise ValueError(f'{label}: /etc/rc.jobs still invokes dada-register-apps (expected Codex Widget fix)')

    clock_raw = files[CLOCK_DYLIB][3]
    if CLOCK_V6_MARKER not in clock_raw:
        raise ValueError(f'{label}: {CLOCK_DYLIB} is missing Clock v6 marker ({CLOCK_V6_MARKER!r})')

    inj_len = len(files[INJECT_CONF][3])
    if inj_len > INJECT_MAX_BYTES:
        raise ValueError(f'{label}: base inject.conf already exceeds {INJECT_MAX_BYTES} B ({inj_len} B)')


def build_media_dylib_macos(stage: Path, out_path: Path, enable_front: bool) -> bytes:
    """Compile, ad-hoc sign, and verify arm64e libdada-camera-media.dylib on macOS."""
    if not SDK.is_dir():
        raise FileNotFoundError(f'Missing iPhoneOS SDK directory: {SDK}')

    objs: list[str] = []
    for src_name in ('inject_media.c', 'camera_device.c', 'camera_isp.c'):
        obj = stage / f'{Path(src_name).stem}.o'
        subprocess.run([
            'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
            '-miphoneos-version-min=16.5', '-O2', '-fblocks',
            '-Wno-deprecated-declarations', '-Wno-format',
            '-I', str(stage), '-c', str(stage / src_name), '-o', str(obj),
        ], check=True)
        objs.append(str(obj))

    subprocess.run([
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-dynamiclib',
        '-install_name', MEDIA_INSTALL_NAME,
        '-o', str(out_path), *objs,
        '-framework', 'CoreFoundation', '-framework', 'CoreMedia',
        '-framework', 'CoreVideo', '-framework', 'IOSurface',
        '-lobjc', '-lSystem', '-Wl,-undefined,dynamic_lookup',
    ], check=True)
    subprocess.run(['codesign', '-f', '-s', '-', str(out_path)], check=True)
    subprocess.run(['codesign', '--verify', '--strict', str(out_path)], check=True)
    subprocess.run(['lipo', str(out_path), '-verify_arch', 'arm64e'], check=True)

    data = out_path.read_bytes()
    magic, cpu, subtype, kind = struct.unpack_from('<4I', data)
    if (magic, cpu, subtype & 0xffffff, kind) != (0xfeedfacf, 0x0100000c, 2, 6):
        raise ValueError(
            f'Expected arm64e MH_DYLIB, got magic={magic:#x} cpu={cpu:#x} subtype={subtype:#x} kind={kind}'
        )

    for marker in (
        b'/dev/dada-camera',
        b'/dev/redwood-torch',
        cam_m2.OFILM_WIDE_TAB.encode('ascii'),
        cam_m2.FRONT_TAB.encode('ascii'),
        b'ovx9100',
        b'ov32b40',
    ):
        if marker not in data:
            raise ValueError(f'Compiled {MEDIA_DYLIB} is missing expected marker {marker!r}')

    if enable_front:
        dev_txt = (stage / 'camera_device.c').read_text(encoding='utf-8')
        if 'if (cameras[i].sensor != 1)' in dev_txt:
            raise ValueError('enable_front=True requested, but rear-only filter remained in camera_device.c')

    return data


def verify_and_collect_profiles() -> dict[str, tuple[str, bytes, bytes]]:
    """Verify stock vendor bins and build the 3 RWCTAB03 mode tables."""
    profiles = cam_m2.build_profiles()
    mapping = {
        'wide_ofilm': f'/fw/{cam_m2.OFILM_WIDE_TAB}',
        'wide_sunny': f'/fw/{cam_m2.SUNNY_WIDE_TAB}',
        'front_ov32b40': f'/fw/{cam_m2.FRONT_TAB}',
    }
    out: dict[str, tuple[str, bytes, bytes]] = {}
    for key, apfs_path in mapping.items():
        raw, digest = profiles[key]
        expected_len = EXPECTED_PROFILE_SIZES[key]
        if len(raw) != expected_len:
            raise ValueError(f'Unexpected size for {key}: {len(raw)} != {expected_len}')
        if raw[:8] != b'RWCTAB03':
            raise ValueError(f'Bad magic for {key}: {raw[:8]!r}')
        out[key] = (apfs_path, raw, digest)
    return out


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description='Layer Camera M2 userland cleanly on top of audio21-fix27g.apfs / fix27h.apfs'
    )
    parser.add_argument(
        '--base', type=Path, default=DEFAULT_BASE,
        help=f'Input base APFS ramdisk (default: {DEFAULT_BASE.name})',
    )
    parser.add_argument(
        '--out', type=Path, default=None,
        help='Output APFS ramdisk path (required unless --dry-run is set)',
    )
    parser.add_argument(
        '--enable-front', action='store_true',
        help='Expose front OV32B40 (mode 5) in camera_device.c (keep off until rear wide streams)',
    )
    parser.add_argument(
        '--dry-run', action='store_true',
        help='Inspect base APFS, verify profiles/inject.conf diff, compile+sign dylib, without writing an APFS',
    )
    parser.add_argument(
        '--skip-compile', action='store_true',
        help='Only valid with --dry-run: skip clang/codesign/lipo compilation check',
    )
    parser.add_argument(
        '--force', action='store_true',
        help='Allow overwriting an existing --out file (never allows overwriting --base)',
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    base = args.base.resolve()
    if not base.is_file():
        raise FileNotFoundError(f'Base APFS not found: {base}')
    if args.skip_compile and not args.dry_run:
        raise ValueError('--skip-compile is only valid with --dry-run')

    out_path: Path | None = None
    if not args.dry_run:
        if args.out is None:
            raise ValueError('--out is required unless --dry-run is set')
        out_path = args.out.resolve()
        if out_path == base:
            raise ValueError('Refusing to overwrite --base in place')
        if out_path.exists() and not args.force:
            raise FileExistsError(f'Output already exists (pass --force to replace): {out_path}')

    apfs.open_image = RawApfsFile
    volume_name, base_files = inventory(base)
    verify_base_invariants(base_files, base.name)

    base_inj_raw = base_files[INJECT_CONF][3]
    new_inj_raw, dropped_entries, added_entries = patch_inject_conf(base_inj_raw)
    print(f'base       : {base} ({base.stat().st_size} B, {len(base_files)} entries, vol={volume_name!r})')
    print(f'invariants : Clock v6 OK, Codex Widget rc.jobs OK')
    print(f'inject.conf: {len(base_inj_raw)} B -> {len(new_inj_raw)} B (limit {INJECT_MAX_BYTES} B, '
          f'delta {len(new_inj_raw) - len(base_inj_raw):+d} B)')
    print(f'  dropped  : {dropped_entries}')
    print(f'  added    : {added_entries}')

    profiles = verify_and_collect_profiles()
    for key, (apfs_path, raw, digest) in profiles.items():
        print(f'profile    : {apfs_path} ({len(raw)} B, sha256={digest.hex()[:16]}...)')

    # Warn explicitly about torch-only fallback on non-M2 kernels (e.g. fix33).
    print('torch note : Path A (/dev/dada-camera present) preserves Control Center torch via /dev/redwood-torch;')
    print('             Path B (no /dev/dada-camera) still uses stale iOS 16.5 flashlight_code[] addresses in inject_media.c.')

    work_parent = out_path.parent if out_path is not None else None
    with TemporaryDirectory(dir=work_parent, prefix='cam-m2-u2-') as temp:
        tdir = Path(temp)
        media_bytes: bytes | None = None
        if not args.skip_compile:
            stage = cam_m2.stage_userland_sources(tdir / 'cam-work', enable_front=args.enable_front)
            media_bytes = build_media_dylib_macos(
                stage, tdir / 'libdada-camera-media.dylib', enable_front=args.enable_front
            )
            print(f'compiled   : {MEDIA_DYLIB} ({len(media_bytes)} B, arm64e, signed, '
                  f'enable_front={args.enable_front}, sha256={sha256(media_bytes).hexdigest()[:16]}...)')
        else:
            print('compiled   : SKIPPED (--skip-compile)')

        if args.dry_run:
            print('DRY-RUN OK : no APFS written')
            return 0

        assert out_path is not None and media_bytes is not None
        files = dict(base_files)
        im, iu, ig, _ = files[INJECT_CONF]
        files[INJECT_CONF] = (im, iu, ig, new_inj_raw)
        files[MEDIA_DYLIB] = (0o100755, 0, 0, media_bytes)
        for _, (apfs_path, raw, _) in profiles.items():
            files[apfs_path] = (0o100644, 0, 0, raw)

        apfs_work = tdir / 'apfs-work'
        apfs_work.mkdir()
        candidate = tdir / out_path.name
        build_ramdisk(candidate, apfs_work, volume_name, files, compress=True)

        # Full APFS inventory readback & exact diff verification.
        rb_vol, rb_files = inventory(candidate)
        assert rb_vol == volume_name, f'Volume name mismatch: {rb_vol!r} != {volume_name!r}'
        assert rb_files == files, 'APFS readback mismatch!'
        verify_base_invariants(rb_files, out_path.name)

        changed = sorted(k for k in set(base_files) | set(rb_files) if base_files.get(k) != rb_files.get(k))
        expected_changed = sorted([
            INJECT_CONF,
            MEDIA_DYLIB,
            *(apfs_path for apfs_path, _, _ in profiles.values()),
        ])
        assert changed == expected_changed, f'Unexpected changed entries: {changed} != {expected_changed}'
        assert rb_files[CLOCK_DYLIB] == base_files[CLOCK_DYLIB]
        assert rb_files[RC_JOBS] == base_files[RC_JOBS]
        assert len(rb_files[INJECT_CONF][3]) <= INJECT_MAX_BYTES

        if out_path.exists():
            out_path.unlink()
        os.link(candidate, out_path)

    out_sha = sha256(out_path.read_bytes()).hexdigest()
    print(f'VERIFIED   : changed={changed}')
    print(f'WROTE      : {out_path} ({out_path.stat().st_size} B, {len(rb_files)} entries, sha256={out_sha})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
