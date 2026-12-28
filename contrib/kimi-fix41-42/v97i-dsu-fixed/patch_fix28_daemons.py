"""Standalone fix28 background daemon stability patch helper for dada (SM8750, iOS 26.6.2 23G90).

Informed by deduplicated fix32/fix33 boot log analysis:
- boot-fix32-fix24-95s.log
- boot-fix33-fix25-95s.log + boot-fix33-fix25-after.log
- boot-fix33-fix26-95s.log + boot-fix33-fix26-after.log

Scope (strictly non-auth / non-DRM / non-account; leaves all existing APFS/XNUP/build_fix*.py untouched):
1. Jetsam overrides in /LaunchDaemons/com.apple.jetsamproperties.V53.plist (matching fix24 convention):
   - com.apple.deviceaccessd: 64/64/48 MB, prio=80
     (missing from Override -> killed 6x in fix33-fix25 by JETSAM_REASON_MEMORY_PERPROCESSLIMIT)
   - com.apple.nehelper: 48/48/32 MB
     (missing from Override -> killed 1x at 156.6s in fix33-fix25-after)
   - com.apple.ctcategories.service: 96/96/64 MB, prio=80
     (bumped from fix24's 64/64/48 MB -> still killed 1x at 8.26s in fix33-fix26-95s)
2. /LaunchDaemons/com.apple.cloudd.plist non-auth cleanup (keeps all MachServices/IPC intact):
   - Ensures ThrottleInterval=300 and EnablePressuredExit=True.
   - Sets EnableTransactions=False to stop launchd from bypassing ThrottleInterval via
     `process exited in a dirty state` -> `launching: incomplete work` (which caused 2-3x
     SIGTRAP crashes every boot at unslid PC 0x188b3d9e4 even after fix25's ThrottleInterval=300).
   - Strips known non-iOS/unknown plist importer keys if present.
3. Explicitly does NOT touch:
   - Any auth/DRM/account/NFC/identity services (guarded by FORBIDDEN_SUBSTRINGS).
   - com.apple.wifip2pd (no plist in overlay; Qualcomm SM8750 lacks Apple AWDL hardware, so the
     35x `failed lookup` warnings across 3 boots are expected and not stubbed).
   - com.apple.InputUI (30x kills in fix33-fix25-after; already 220 MB in Angel.Override — needs
     separate kernel/Angel bucket investigation rather than blind pinning that risks HIGHWATER).
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path
import plistlib
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
DEFAULT_SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix27.apfs'

JETSAM_PLIST_PATH = '/LaunchDaemons/com.apple.jetsamproperties.V53.plist'
CLOUDD_PLIST_PATH = '/LaunchDaemons/com.apple.cloudd.plist'

# (ActiveSoft/ActiveHard MB, InactiveHard MB, JetsamPriority or None)
# Follows build_fix24_ramdisk.py's exact field convention.
FIX28_JETSAM_BUMPS: dict[str, tuple[int, int, int | None]] = {
    'com.apple.deviceaccessd': (64, 48, 80),
    'com.apple.nehelper': (48, 32, None),
    'com.apple.ctcategories.service': (96, 64, 80),
}

# Non-iOS / unknown launchd plist keys observed in fix32/fix33 logs.
UNKNOWN_PLIST_KEYS = (
    'AppIntents',
    'CFBundleName',
    'TransactionTimeLimitEnabled',
    'HighPriorityIO',
    'EnvironmentalVariables',
    'EfficiencyMode',
    'EnablePressureExit',
    'RunLoopType',
    'com.apple.alarm',
)

# Guardrail: refuse to touch auth/DRM/account/NFC/identity services.
FORBIDDEN_SUBSTRINGS = (
    'fairplay',
    'adid',
    'lskd',
    'absd',
    'mobileactivation',
    'amsaccount',
    'itunescloud',
    'passd',
    'seserviced',
    'nfcd',
    'authenticationservices',
    'accountsd',
    'akd',
    'trustd',
    'biometrickit',
    'coreauth',
    'keybag',
    'secd',
)


def _assert_allowed_target(name: str) -> None:
    low = name.lower()
    for tok in FORBIDDEN_SUBSTRINGS:
        if tok in low:
            raise ValueError(f'refusing to modify auth/DRM/account target: {name!r} (matched {tok!r})')


def _locate_override_bucket(v4: dict[str, Any], name: str) -> tuple[dict[str, Any], str]:
    for bucket in ('XPCService', 'App', 'Angel', 'Daemon'):
        ov = v4.get(bucket, {}).get('Override')
        if isinstance(ov, dict) and name in ov:
            return ov, bucket
    return v4.setdefault('Daemon', {}).setdefault('Override', {}), 'Daemon'


def patch_jetsam_plist(jraw: bytes, bumps: dict[str, tuple[int, int, int | None]] = FIX28_JETSAM_BUMPS) -> tuple[bytes, list[str]]:
    jpl = plistlib.loads(jraw)
    v4 = jpl['Version4']
    changes: list[str] = []

    for name, (soft, hard, prio) in bumps.items():
        _assert_allowed_target(name)
        target, bucket = _locate_override_bucket(v4, name)
        old_entry = deepcopy(target.get(name, {}))
        entry = target.setdefault(name, {})

        new_soft = max(int(entry.get('ActiveSoftMemoryLimit', 0)), soft)
        new_active_hard = max(int(entry.get('ActiveHardMemoryLimit', 0)), soft)
        new_inactive_hard = max(int(entry.get('InactiveHardMemoryLimit', 0)), hard)
        entry['ActiveSoftMemoryLimit'] = new_soft
        entry['ActiveHardMemoryLimit'] = new_active_hard
        entry['InactiveHardMemoryLimit'] = new_inactive_hard
        if prio is not None:
            entry['JetsamPriority'] = max(int(entry.get('JetsamPriority', 0)), prio)

        if entry != old_entry:
            old_s = old_entry.get('ActiveSoftMemoryLimit')
            old_ah = old_entry.get('ActiveHardMemoryLimit')
            old_ih = old_entry.get('InactiveHardMemoryLimit')
            old_p = old_entry.get('JetsamPriority')
            changes.append(
                f'jetsam [{bucket}] {name}: '
                f'{old_s}/{old_ah}/{old_ih} prio={old_p} -> '
                f'{new_soft}/{new_active_hard}/{new_inactive_hard} prio={entry.get("JetsamPriority")}'
            )

    return plistlib.dumps(jpl, fmt=plistlib.FMT_BINARY), changes


def patch_cloudd_plist(craw: bytes, throttle_interval: int = 300) -> tuple[bytes, list[str]]:
    _assert_allowed_target('com.apple.cloudd')
    cpl = plistlib.loads(craw)
    old = deepcopy(cpl)
    changes: list[str] = []

    if cpl.get('ThrottleInterval') != throttle_interval:
        changes.append(f'cloudd ThrottleInterval: {old.get("ThrottleInterval")} -> {throttle_interval}')
        cpl['ThrottleInterval'] = int(throttle_interval)

    if cpl.get('EnableTransactions') is not False:
        changes.append(f'cloudd EnableTransactions: {old.get("EnableTransactions")} -> False (stops dirty incomplete-work respawn)')
        cpl['EnableTransactions'] = False

    if cpl.get('EnablePressuredExit') is not True:
        changes.append(f'cloudd EnablePressuredExit: {old.get("EnablePressuredExit")} -> True')
        cpl['EnablePressuredExit'] = True

    removed = [k for k in UNKNOWN_PLIST_KEYS if k in cpl]
    for k in removed:
        del cpl[k]
    if removed:
        changes.append(f'cloudd removed unknown keys: {removed}')

    # Preserve MachServices/ProgramArguments/UserName verbatim.
    assert cpl.get('MachServices') == old.get('MachServices'), 'cloudd MachServices unexpectedly modified'
    assert cpl.get('ProgramArguments') == old.get('ProgramArguments'), 'cloudd ProgramArguments unexpectedly modified'
    return plistlib.dumps(cpl, fmt=plistlib.FMT_BINARY), changes


def apply_fix28_daemon_patches(files: dict[str, tuple[int, int, int, bytes]]) -> list[str]:
    """Apply fix28 background daemon patches to an in-memory ramdisk `files` dict.

    Returns a list of human-readable change descriptions. Does not write to disk.
    """
    changes: list[str] = []

    if JETSAM_PLIST_PATH not in files:
        raise FileNotFoundError(f'missing {JETSAM_PLIST_PATH} in ramdisk inventory')
    jm, ju, jg, jraw = files[JETSAM_PLIST_PATH]
    new_jraw, jchanges = patch_jetsam_plist(jraw)
    if jchanges:
        files[JETSAM_PLIST_PATH] = (jm, ju, jg, new_jraw)
        changes.extend(jchanges)

    if CLOUDD_PLIST_PATH in files:
        cm, cu, cg, craw = files[CLOUDD_PLIST_PATH]
        new_craw, cchanges = patch_cloudd_plist(craw)
        if cchanges:
            files[CLOUDD_PLIST_PATH] = (cm, cu, cg, new_craw)
            changes.extend(cchanges)
    else:
        changes.append(f'note: {CLOUDD_PLIST_PATH} not present in overlay; skipped')

    return changes


def run_self_test() -> None:
    """Synthetic in-memory verification of patching, monotonicity, idempotency, and guardrails."""
    fake_jetsam = {
        'Version4': {
            'Daemon': {
                'Override': {
                    'com.apple.ctcategories.service': {
                        'ActiveSoftMemoryLimit': 64,
                        'ActiveHardMemoryLimit': 64,
                        'InactiveHardMemoryLimit': 48,
                        'JetsamPriority': 80,
                    },
                    'com.apple.geod': {
                        'ActiveSoftMemoryLimit': 96,
                        'ActiveHardMemoryLimit': 96,
                        'InactiveHardMemoryLimit': 64,
                        'JetsamPriority': 140,
                    },
                }
            },
            'XPCService': {
                'Override': {
                    'com.apple.springboard.SBRendererService': {
                        'ActiveSoftMemoryLimit': 400,
                        'ActiveHardMemoryLimit': 400,
                        'InactiveHardMemoryLimit': 192,
                        'JetsamPriority': 120,
                    }
                }
            },
            'Angel': {
                'Override': {
                    'com.apple.InputUI': {
                        'ActiveSoftMemoryLimit': 220,
                        'InactiveSoftMemoryLimit': 220,
                    }
                }
            },
        }
    }
    fake_cloudd = {
        'Label': 'com.apple.cloudd',
        'ProgramArguments': ['/System/Library/PrivateFrameworks/CloudKitDaemon.framework/Support/cloudd'],
        'MachServices': {
            'com.apple.cloudd': True,
            'com.apple.cloudasset.cloudd': True,
            'com.apple.cloudd.cache-delete': True,
        },
        'EnablePressuredExit': True,
        'EnableTransactions': True,
        'ThrottleInterval': 300,
        'UserName': 'mobile',
        'CFBundleName': 'cloudd',
    }
    files: dict[str, tuple[int, int, int, bytes]] = {
        JETSAM_PLIST_PATH: (0o100644, 0, 0, plistlib.dumps(fake_jetsam, fmt=plistlib.FMT_BINARY)),
        CLOUDD_PLIST_PATH: (0o100644, 0, 0, plistlib.dumps(fake_cloudd, fmt=plistlib.FMT_BINARY)),
    }

    changes1 = apply_fix28_daemon_patches(files)
    assert len(changes1) == 5, f'expected 5 changes on first pass, got {len(changes1)}: {changes1}'

    out_j = plistlib.loads(files[JETSAM_PLIST_PATH][3])['Version4']
    dov = out_j['Daemon']['Override']
    assert dov['com.apple.deviceaccessd'] == {
        'ActiveSoftMemoryLimit': 64,
        'ActiveHardMemoryLimit': 64,
        'InactiveHardMemoryLimit': 48,
        'JetsamPriority': 80,
    }
    assert dov['com.apple.nehelper'] == {
        'ActiveSoftMemoryLimit': 48,
        'ActiveHardMemoryLimit': 48,
        'InactiveHardMemoryLimit': 32,
    }
    assert dov['com.apple.ctcategories.service']['ActiveSoftMemoryLimit'] == 96
    assert dov['com.apple.geod']['ActiveSoftMemoryLimit'] == 96
    assert out_j['XPCService']['Override']['com.apple.springboard.SBRendererService']['ActiveSoftMemoryLimit'] == 400
    assert out_j['Angel']['Override']['com.apple.InputUI']['ActiveSoftMemoryLimit'] == 220

    out_c = plistlib.loads(files[CLOUDD_PLIST_PATH][3])
    assert out_c['ThrottleInterval'] == 300
    assert out_c['EnableTransactions'] is False
    assert out_c['EnablePressuredExit'] is True
    assert 'CFBundleName' not in out_c
    assert out_c['MachServices'] == fake_cloudd['MachServices']

    # Idempotency check
    changes2 = apply_fix28_daemon_patches(files)
    assert changes2 == [], f'expected idempotent second pass, got {changes2}'

    # Monotonicity check: higher pre-existing limit must never be lowered
    high_j = deepcopy(fake_jetsam)
    high_j['Version4']['Daemon']['Override']['com.apple.deviceaccessd'] = {
        'ActiveSoftMemoryLimit': 128,
        'ActiveHardMemoryLimit': 128,
        'InactiveHardMemoryLimit': 96,
        'JetsamPriority': 100,
    }
    high_out, high_ch = patch_jetsam_plist(plistlib.dumps(high_j, fmt=plistlib.FMT_BINARY))
    high_da = plistlib.loads(high_out)['Version4']['Daemon']['Override']['com.apple.deviceaccessd']
    assert high_da['ActiveSoftMemoryLimit'] == 128 and high_da['JetsamPriority'] == 100
    assert all('deviceaccessd' not in c for c in high_ch)

    # Guardrail check: auth/DRM services must be rejected
    for bad in ('com.apple.fairplayd', 'com.apple.itunescloudd', 'com.apple.mobileactivationd', 'com.apple.passd'):
        try:
            _assert_allowed_target(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f'guardrail failed to block {bad}')

    print('SELF-TEST OK: jetsam bumps, cloudd cleanup, idempotency, monotonicity, auth guardrails passed')


def run_dry_run(source: Path) -> None:
    if not source.exists():
        raise FileNotFoundError(f'source APFS not found: {source}')
    sys.path.insert(0, str(HERE))
    from build_from_pair import RawApfsFile, apfs, inventory  # noqa: E402

    apfs.open_image = RawApfsFile
    volume_name, files = inventory(source)
    print(f'DRY-RUN source={source.name} volume={volume_name} entries={len(files)}')
    changes = apply_fix28_daemon_patches(files)
    for line in changes:
        print(f'  - {line}')

    # Verify post-conditions in memory only
    out_j = plistlib.loads(files[JETSAM_PLIST_PATH][3])['Version4']['Daemon']['Override']
    assert out_j['com.apple.deviceaccessd']['ActiveSoftMemoryLimit'] >= 64
    assert out_j['com.apple.nehelper']['ActiveSoftMemoryLimit'] >= 48
    assert out_j['com.apple.ctcategories.service']['ActiveSoftMemoryLimit'] >= 96
    out_c = plistlib.loads(files[CLOUDD_PLIST_PATH][3])
    assert out_c['ThrottleInterval'] == 300
    assert out_c['EnableTransactions'] is False
    # Re-apply must be a no-op
    assert apply_fix28_daemon_patches(files) == []
    print(f'DRY-RUN OK ({len(changes)} changes verified in memory; idempotent; no files written)')


def main() -> None:
    parser = argparse.ArgumentParser(description='fix28 non-auth background daemon stability patch helper')
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE, help='Read-only source APFS image')
    parser.add_argument('--dry-run', action='store_true', help='Verify patches against --source in memory')
    parser.add_argument('--self-test', action='store_true', help='Run synthetic in-memory unit checks')
    args = parser.parse_args()

    if not args.dry_run and not args.self_test:
        args.self_test = True
        args.dry_run = True

    if args.self_test:
        run_self_test()
    if args.dry_run:
        run_dry_run(args.source)


if __name__ == '__main__':
    main()
