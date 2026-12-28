#!/usr/bin/env python3
"""Standalone surgical patcher fixing com.apple.InputUI Jetsam kills.

Root cause (proven from /sbin/launchd 23G90 disassembly — see INPUTUI_JETSAM_ROOTCAUSE.md):
  com.apple.InputUI.plist is relocated from /System/Library/LaunchAngels/ into
  /redwood/LaunchDaemons/ without __Angel=true, so launchd classifies it as category 0
  ("Daemon") instead of category 1 ("Angel"). Because Version4.Daemon.Override lacks
  'com.apple.InputUI', launchd falls back to Version4.Daemon.Override.Global:
    - InactiveHardMemoryLimit = 6 MB (FATAL) -> killed in 27-51 ms
    - ActiveSoftMemoryLimit   = 6 MB
    - JetsamPriority          = 40 (beats inline JetsamPriority=140!)
    - ThreadLimit             = 32

Fix (single file changed: /LaunchDaemons/com.apple.jetsamproperties.V53.plist):
  Monotonically populate Version4.Daemon.Override['com.apple.InputUI'] (matching the
  existing PosterBoard / AccessibilityUIServer precedent) while keeping Angel.Override
  consistent. Never overwrites --base.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import plistlib
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
DEFAULT_BASE = (
    WORKSPACE
    / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
    / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix27h.apfs'
)
JETSAM_PATH = '/LaunchDaemons/com.apple.jetsamproperties.V53.plist'

INPUTUI_LABEL = 'com.apple.InputUI'
INPUTUI_DAEMON_FLOORS: dict[str, int | bool] = {
    'ActiveSoftMemoryLimit': 220,
    'ActiveHardMemoryLimit': 256,
    'InactiveSoftMemoryLimit': 220,
    'InactiveHardMemoryLimit': 220,
    'JetsamPriority': 140,
    'EnablePressuredExit': False,
    'ThreadLimit': 512,
}
INPUTUI_ANGEL_FLOORS: dict[str, int] = {
    'ActiveSoftMemoryLimit': 220,
    'ActiveHardMemoryLimit': 256,
    'InactiveSoftMemoryLimit': 220,
    'InactiveHardMemoryLimit': 220,
    'JetsamPriority': 140,
}


def _bump_monotonic(entry: dict, floors: dict[str, int | bool]) -> dict:
    for key, target in floors.items():
        if isinstance(target, bool):
            entry.setdefault(key, target)
        else:
            prev = entry.get(key)
            if prev is None:
                entry[key] = target
            elif isinstance(prev, int) and prev >= 0:
                entry[key] = max(prev, target)
            # Preserve negative (-1 = unlimited) values untouched.
    return entry


def patch_jetsam_bytes(
    jraw: bytes,
    files: dict[str, tuple[int, int, int, bytes]] | None = None,
    *,
    mirror_all_angels: bool = False,
) -> tuple[bytes, list[str]]:
    jpl = plistlib.loads(jraw)
    v4 = jpl['Version4']
    angel_ov = v4.setdefault('Angel', {}).setdefault('Override', {})
    daemon_ov = v4.setdefault('Daemon', {}).setdefault('Override', {})
    changes: list[str] = []

    # 1. Primary fix: Version4.Daemon.Override['com.apple.InputUI']
    old_d = deepcopy(daemon_ov.get(INPUTUI_LABEL))
    new_d = _bump_monotonic(deepcopy(daemon_ov.get(INPUTUI_LABEL, {})), INPUTUI_DAEMON_FLOORS)
    if new_d != old_d:
        daemon_ov[INPUTUI_LABEL] = new_d
        changes.append(f'Daemon.Override[{INPUTUI_LABEL}]: {old_d} -> {new_d}')

    # 2. Keep Angel.Override['com.apple.InputUI'] monotonically at or above the same floors.
    old_a = deepcopy(angel_ov.get(INPUTUI_LABEL))
    new_a = _bump_monotonic(deepcopy(angel_ov.get(INPUTUI_LABEL, {})), INPUTUI_ANGEL_FLOORS)
    if new_a != old_a:
        angel_ov[INPUTUI_LABEL] = new_a
        changes.append(f'Angel.Override[{INPUTUI_LABEL}]: {old_a} -> {new_a}')

    # 3. Optional: mirror other relocated LaunchAngels present in /LaunchDaemons/
    if mirror_all_angels and files is not None:
        angel_global = angel_ov.get('Global', {})
        for label in sorted(angel_ov):
            if label in ('Global', INPUTUI_LABEL):
                continue
            if f'/LaunchDaemons/{label}.plist' not in files:
                continue
            if label in daemon_ov:
                continue
            src = deepcopy(angel_ov[label])
            if 'InactiveHardMemoryLimit' not in src and 'InactiveSoftMemoryLimit' in src:
                src['InactiveHardMemoryLimit'] = src['InactiveSoftMemoryLimit']
            if 'EnablePressuredExit' not in src and 'EnablePressuredExit' in angel_global:
                src['EnablePressuredExit'] = angel_global['EnablePressuredExit']
            if 'ThreadLimit' not in src and 'ThreadLimit' in angel_global:
                src['ThreadLimit'] = angel_global['ThreadLimit']
            daemon_ov[label] = src
            changes.append(f'Daemon.Override[{label}]: None -> {src}')

    out_bytes = plistlib.dumps(jpl, fmt=plistlib.FMT_BINARY)
    return out_bytes, changes


def _self_test() -> None:
    fake_j = {
        'Version4': {
            'Angel': {
                'Default': {'Global': {}},
                'Override': {
                    'Global': {'ActiveSoftMemoryLimit': 6, 'InactiveSoftMemoryLimit': 6, 'EnablePressuredExit': False, 'ThreadLimit': 512},
                    INPUTUI_LABEL: {'ActiveSoftMemoryLimit': 220, 'InactiveSoftMemoryLimit': 220},
                    'com.apple.ScreenContinuityShell': {'ActiveSoftMemoryLimit': 36, 'InactiveSoftMemoryLimit': 18},
                },
            },
            'Daemon': {
                'Default': {'Global': {}},
                'Override': {
                    'Global': {'ActiveSoftMemoryLimit': 6, 'InactiveHardMemoryLimit': 6, 'JetsamPriority': 40, 'ThreadLimit': 32},
                },
            },
        }
    }
    raw = plistlib.dumps(fake_j, fmt=plistlib.FMT_BINARY)
    files = {
        JETSAM_PATH: (0o100644, 0, 0, raw),
        '/LaunchDaemons/com.apple.ScreenContinuityShell.plist': (0o100644, 0, 0, b''),
    }
    out_raw, changes = patch_jetsam_bytes(raw, files, mirror_all_angels=False)
    out = plistlib.loads(out_raw)['Version4']
    d_inp = out['Daemon']['Override'][INPUTUI_LABEL]
    assert d_inp == INPUTUI_DAEMON_FLOORS, f'unexpected Daemon entry: {d_inp}'
    assert out['Angel']['Override'][INPUTUI_LABEL] == INPUTUI_ANGEL_FLOORS
    assert 'com.apple.ScreenContinuityShell' not in out['Daemon']['Override']
    assert len(changes) == 2

    # Idempotence check
    out_raw2, changes2 = patch_jetsam_bytes(out_raw, files, mirror_all_angels=False)
    assert out_raw2 == out_raw and changes2 == [], f'not idempotent: {changes2}'

    # Optional mirror_all_angels check
    out_raw3, changes3 = patch_jetsam_bytes(out_raw, files, mirror_all_angels=True)
    out3 = plistlib.loads(out_raw3)['Version4']
    assert out3['Daemon']['Override']['com.apple.ScreenContinuityShell']['InactiveHardMemoryLimit'] == 18
    assert len(changes3) == 1

    # Unlimited (-1) preservation check
    fake_unl = deepcopy(fake_j)
    fake_unl['Version4']['Daemon']['Override'][INPUTUI_LABEL] = {'InactiveHardMemoryLimit': -1}
    out_unl = plistlib.loads(patch_jetsam_bytes(plistlib.dumps(fake_unl, fmt=plistlib.FMT_BINARY))[0])
    assert out_unl['Version4']['Daemon']['Override'][INPUTUI_LABEL]['InactiveHardMemoryLimit'] == -1
    print('SELF-TEST PASSED')


def main() -> int:
    ap = argparse.ArgumentParser(description='Fix com.apple.InputUI Daemon.Override Jetsam limits.')
    ap.add_argument('--base', type=Path, default=DEFAULT_BASE, help='Source APFS image (never modified).')
    ap.add_argument('--out', type=Path, default=None, help='Output APFS image path (required unless --dry-run/--self-test).')
    ap.add_argument('--dry-run', action='store_true', help='Inspect and verify patch against --base without writing an image.')
    ap.add_argument('--mirror-all-angels', action='store_true', help='Also mirror other relocated LaunchAngels in /LaunchDaemons/ into Daemon.Override.')
    ap.add_argument('--self-test', action='store_true', help='Run unit tests and exit.')
    args = ap.parse_args()

    if args.self_test:
        _self_test()
        return 0

    base = args.base.resolve()
    if not base.is_file():
        raise FileNotFoundError(f'Missing base APFS image: {base}')
    if not args.dry_run:
        if args.out is None:
            ap.error('--out is required unless --dry-run or --self-test is specified')
        out = args.out.resolve()
        if out == base:
            raise ValueError('Refusing to overwrite --base image in place')
    else:
        out = None

    sys.path.insert(0, str(HERE))
    from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

    apfs.open_image = RawApfsFile
    volume_name, base_files = inventory(base)
    if JETSAM_PATH not in base_files:
        raise FileNotFoundError(f'Missing {JETSAM_PATH} in {base}')

    jm, ju, jg, jraw = base_files[JETSAM_PATH]
    new_jraw, changes = patch_jetsam_bytes(jraw, base_files, mirror_all_angels=args.mirror_all_angels)

    print(f'base: {base.name} ({base.stat().st_size} B, {len(base_files)} entries)')
    print(f'jetsam plist size: {len(jraw)} B -> {len(new_jraw)} B')
    if not changes:
        print('NO CHANGES NEEDED (already patched)')
    else:
        for line in changes:
            print(f'  {line}')

    # Sanity-verify parsed readback in memory
    check_pl = plistlib.loads(new_jraw)['Version4']
    assert check_pl['Daemon']['Override'][INPUTUI_LABEL]['InactiveHardMemoryLimit'] >= 220
    assert check_pl['Daemon']['Override'][INPUTUI_LABEL]['ActiveSoftMemoryLimit'] >= 220
    assert check_pl['Daemon']['Override'][INPUTUI_LABEL]['ActiveHardMemoryLimit'] >= 256
    assert check_pl['Daemon']['Override'][INPUTUI_LABEL]['JetsamPriority'] >= 140
    assert check_pl['Daemon']['Override']['Global']['InactiveHardMemoryLimit'] == 6  # untouched

    # Verify idempotence on the real base plist
    re_jraw, re_changes = patch_jetsam_bytes(new_jraw, base_files, mirror_all_angels=args.mirror_all_angels)
    assert re_jraw == new_jraw and re_changes == [], f'Real plist patch not idempotent: {re_changes}'

    if args.dry_run:
        print('DRY-RUN PASSED (no image written)')
        return 0

    assert out is not None
    files = dict(base_files)
    files[JETSAM_PATH] = (jm, ju, jg, new_jraw)
    if out.exists():
        out.unlink()

    with TemporaryDirectory(dir=out.parent, prefix='inputui-jetsam-') as temp:
        stage = Path(temp)
        apfs_work = stage / 'apfs-work'
        apfs_work.mkdir()
        candidate = stage / out.name
        build_ramdisk(candidate, apfs_work, volume_name, files, compress=True)

        rb_vol, rb_files = inventory(candidate)
        assert rb_vol == volume_name, 'Volume name mismatch'
        assert rb_files == files, 'APFS readback mismatch'
        changed = sorted(k for k in set(base_files) | set(rb_files) if base_files.get(k) != rb_files.get(k))
        assert changed == [JETSAM_PATH], f'Unexpected changed files: {changed}'
        os.link(candidate, out)

    out_sha = sha256(out.read_bytes()).hexdigest()
    print(f'WROTE {out} ({out.stat().st_size} B, sha256={out_sha})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
