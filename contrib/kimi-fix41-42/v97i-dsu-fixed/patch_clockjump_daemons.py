#!/usr/bin/env python3
"""Standalone patch helper for P2 #8 (clock jump observability) & P2 #9 (daemons/widgets).

Does NOT modify cache/, existing .apfs/.xnup images, or v97i-dsu-fixed/fix27h/.
Writes files only when an explicit --out-* path is supplied (and refuses forbidden paths).

Included safe patches (strictly non-auth / non-DRM / non-account):
  1. Ramdisk plists (apply_ramdisk_patches(files)):
     - /LaunchDaemons/com.apple.jetsamproperties.V53.plist (monotonic floors, never lowers):
       * com.apple.deviceaccessd: 64/64/48 MB, prio=80
       * com.apple.nehelper:      48/48/32 MB
       * com.apple.ctcategories.service: 96/96/64 MB, prio=80
     - /LaunchDaemons/com.apple.cloudd.plist:
       * ThrottleInterval=300
       * EnableTransactions=False AND EnablePressuredExit=False
         (fixes launchd lint error observed in boot-fix34-fix28-95s.log:1902 where
          EnableTransactions=false + EnablePressuredExit=true forced Transactions back on)
       * strips known unknown plist keys while preserving MachServices/ProgramArguments
     - /LaunchDaemons/com.apple.timed.plist:
       * RunAtLoad=True, KeepAlive={'SuccessfulExit': False}
     - /LaunchDaemons/com.apple.chronod.plist:
       * KeepAlive={'Crashed': True}, RW_CHRONO_RETRY_COOLDOWN_SEC='30',
         inline JetsamProperties (198/64 MB, prio=150)
     - /LaunchDaemons/com.apple.lsd.plist:
       * inline JetsamProperties (128/96 MB, prio=140)
  2. out/waveC/dada_widget_lsfix.m (patch_lsfix_source):
     - Shortens nil-retry loop 150x100ms (15s) -> 15x100ms (1.5s) + url-fallback + 10x100ms (1s)
     - Sets CA_DISABLE_FILTER_MERGING=1 (overwrite=0) in WidgetRenderer_* / *Widget*
  3. Optional kernel caller logger (patch_kern_time_source / patch_kern_ntptime_source):
     - Uses loader_log_line() with "exec: " prefix (kept by loader_return.c:105 in BOTH
       live RAM-ring captures and loader_keep on rollover), instead of printf() which
       goes only to msgbufp and is invisible in live ring captures!
     - Logs settimeofday() caller pid/comm, old -> new wall time, delta (first 8 or |delta|>=2s).
     - Logs adjtime() caller pid/comm and requested delta (first 8 or |delta|>=1s).
     - Never alters or blocks clock-setting semantics.

Usage:
  python3 v97i-dsu-fixed/patch_clockjump_daemons.py --self-test --verify-anchors --dry-run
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
DEFAULT_SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix27g.apfs'

XNU_ROOT = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i'
KERN_TIME_C = XNU_ROOT / 'bsd/kern/kern_time.c'
KERN_NTPTIME_C = XNU_ROOT / 'bsd/kern/kern_ntptime.c'
LOADER_RETURN_C = XNU_ROOT / 'osfmk/arm64/loader_return.c'
LSFIX_M = WORKSPACE / 'out/waveC/dada_widget_lsfix.m'

JETSAM_PLIST_PATH = '/LaunchDaemons/com.apple.jetsamproperties.V53.plist'
CLOUDD_PLIST_PATH = '/LaunchDaemons/com.apple.cloudd.plist'
TIMED_PLIST_PATH = '/LaunchDaemons/com.apple.timed.plist'
CHRONOD_PLIST_PATH = '/LaunchDaemons/com.apple.chronod.plist'
LSD_PLIST_PATH = '/LaunchDaemons/com.apple.lsd.plist'

# (ActiveSoft/ActiveHard MB, InactiveHard MB, JetsamPriority or None)
DAEMON_JETSAM_BUMPS: dict[str, tuple[int, int, int | None]] = {
    'com.apple.deviceaccessd': (64, 48, 80),
    'com.apple.nehelper': (48, 32, None),
    'com.apple.ctcategories.service': (96, 64, 80),
}

INLINE_JETSAM_FLOORS: dict[str, dict[str, int]] = {
    'com.apple.lsd': {
        'ActiveSoftMemoryLimit': 128,
        'InactiveHardMemoryLimit': 96,
        'JetsamMemoryLimit': 128,
        'JetsamPriority': 140,
    },
    'com.apple.chronod': {
        'ActiveSoftMemoryLimit': 198,
        'InactiveHardMemoryLimit': 64,
        'JetsamMemoryLimit': 198,
        'JetsamPriority': 150,
    },
}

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

# --- Kernel anchors (bsd/kern/kern_time.c) ---
KERN_TIME_SIG_OLD = 'settimeofday(__unused struct proc *p, struct settimeofday_args  *uap, __unused int32_t *retval)'
KERN_TIME_SIG_NEW = 'settimeofday(struct proc *p, struct settimeofday_args  *uap, __unused int32_t *retval)'

KERN_TIME_BODY_OLD = (
    '\t\tif (!timeval_fixusec(&atv)) {\n'
    '\t\t\treturn EPERM;\n'
    '\t\t}\n'
    '\t\tsetthetime(&atv);\n'
)

KERN_TIME_BODY_NEW = (
    '\t\tif (!timeval_fixusec(&atv)) {\n'
    '\t\t\treturn EPERM;\n'
    '\t\t}\n'
    '\t\t{\n'
    '\t\t\textern void loader_log_line(const char *line);\n'
    '\t\t\tstatic uint32_t st_log_cnt;\n'
    '\t\t\tstruct timeval _old_tv;\n'
    '\t\t\tmicrotime(&_old_tv);\n'
    '\t\t\tlong _dsec = (long)(atv.tv_sec - _old_tv.tv_sec);\n'
    '\t\t\tif (st_log_cnt < 8u || _dsec >= 2 || _dsec <= -2) {\n'
    '\t\t\t\tchar _line[160];\n'
    '\t\t\t\tst_log_cnt++;\n'
    '\t\t\t\tsnprintf(_line, sizeof(_line),\n'
    '\t\t\t\t    "exec: settimeofday pid=%d(%s) %ld.%06d -> %ld.%06d (delta=%+lds)\\n",\n'
    '\t\t\t\t    p ? proc_pid(p) : -1, p ? p->p_comm : "?",\n'
    '\t\t\t\t    (long)_old_tv.tv_sec, (int)_old_tv.tv_usec,\n'
    '\t\t\t\t    (long)atv.tv_sec, (int)atv.tv_usec, _dsec);\n'
    '\t\t\t\tloader_log_line(_line);\n'
    '\t\t\t}\n'
    '\t\t}\n'
    '\t\tsetthetime(&atv);\n'
)

# --- Kernel anchors (bsd/kern/kern_ntptime.c) ---
KERN_ADJTIME_OLD = (
    '\tif (error) {\n'
    '\t\treturn error;\n'
    '\t}\n'
    '\n'
    '\tkern_adjtime(&atv);\n'
)

KERN_ADJTIME_NEW = (
    '\tif (error) {\n'
    '\t\treturn error;\n'
    '\t}\n'
    '\t{\n'
    '\t\textern void loader_log_line(const char *line);\n'
    '\t\tstatic uint32_t adj_log_cnt;\n'
    '\t\tif (adj_log_cnt < 8u || atv.tv_sec >= 1 || atv.tv_sec <= -1) {\n'
    '\t\t\tchar _line[144];\n'
    '\t\t\tadj_log_cnt++;\n'
    '\t\t\tsnprintf(_line, sizeof(_line),\n'
    '\t\t\t    "exec: adjtime pid=%d(%s) delta=%+ld.%06d\\n",\n'
    '\t\t\t    p ? proc_pid(p) : -1, p ? p->p_comm : "?",\n'
    '\t\t\t    (long)atv.tv_sec, (int)atv.tv_usec);\n'
    '\t\t\tloader_log_line(_line);\n'
    '\t\t}\n'
    '\t}\n'
    '\n'
    '\tkern_adjtime(&atv);\n'
)

# --- Optional loader_return.c keep-list anchor (if switching prefix from "exec: ") ---
LOADER_KEEP_OLD = (
    '\tstatic const char *const prefixes[] = { "dtouch: ", "dgpu: ", "redwood26: ", "exec: ", "hakios: crash ", "hakios:   x0 ",\n'
    '\t\t"hakios:   frame " };'
)

# --- lsfix anchors (out/waveC/dada_widget_lsfix.m) ---
LSFIX_INCLUDE_OLD = '#include <stdio.h>\n'
LSFIX_INCLUDE_NEW = '#include <stdio.h>\n#include <stdlib.h>\n'

LSFIX_LOOP_OLD = (
    '    snprintf(msg, sizeof(msg), "nil on first call for %s; retrying up to 15s", url.path.UTF8String ?: "?");\n'
    '    ls_say(msg);\n'
    '\n'
    '    for (int i = 1; i <= 150; i++) {'
)

LSFIX_LOOP_NEW = (
    '    snprintf(msg, sizeof(msg), "nil on first call for %s; retrying up to 1.5s before url-fallback", url.path.UTF8String ?: "?");\n'
    '    ls_say(msg);\n'
    '\n'
    '    for (int i = 1; i <= 15; i++) {'
)

LSFIX_TAIL_OLD = '    ls_say("still nil after 15s retry");\n    return nil;'
LSFIX_TAIL_NEW = (
    '    for (int i = 1; i <= 10; i++) {\n'
    '        usleep(100000);\n'
    '        rec = orig_bundleRecordForCurrentProcess(self, _cmd);\n'
    '        if (rec != nil) {\n'
    '            g_cached_record = rec;\n'
    '            snprintf(msg, sizeof(msg), "recovered post-fallback after %d ms (%s)", 1500 + i * 100, class_getName([rec class]));\n'
    '            ls_say(msg);\n'
    '            return rec;\n'
    '        }\n'
    '    }\n'
    '    ls_say("still nil after 1.5s+fallback+1s retry");\n'
    '    return nil;'
)

LSFIX_INIT_OLD = (
    '__attribute__((constructor))\n'
    'static void lsfix_init(void) {\n'
    '    Class recCls = objc_getClass("LSBundleRecord");'
)

LSFIX_INIT_NEW = (
    '__attribute__((constructor))\n'
    'static void lsfix_init(void) {\n'
    '    const char *_p = getprogname();\n'
    '    if (_p && (strncmp(_p, "WidgetRenderer", 14) == 0 || strstr(_p, "Widget") != NULL)) {\n'
    '        setenv("CA_DISABLE_FILTER_MERGING", "1", 0);\n'
    '    }\n'
    '    Class recCls = objc_getClass("LSBundleRecord");'
)


def _assert_allowed_target(name: str) -> None:
    low = name.lower()
    for tok in FORBIDDEN_SUBSTRINGS:
        if tok in low:
            raise ValueError(f'refusing to modify auth/DRM/account target: {name!r} (matched {tok!r})')


def _assert_safe_out_path(dst: Path) -> None:
    resolved = dst.resolve()
    forbidden_roots = (
        (WORKSPACE / 'cache').resolve(),
        (HERE / 'fix27h').resolve(),
    )
    for root in forbidden_roots:
        if resolved == root or root in resolved.parents:
            raise ValueError(f'refusing to write inside protected path: {resolved}')
    if resolved.suffix in ('.apfs', '.xnup'):
        raise ValueError(f'refusing to write directly to image file: {resolved}')


def replace_once(text: str, old: str, new: str, label: str) -> str:
    cnt = text.count(old)
    if cnt != 1:
        raise ValueError(f'Anchor "{label}" expected 1 match, found {cnt}')
    return text.replace(old, new, 1)


def _locate_override_bucket(v4: dict[str, Any], name: str) -> tuple[dict[str, Any], str]:
    for bucket in ('XPCService', 'App', 'Angel', 'Daemon'):
        ov = v4.get(bucket, {}).get('Override')
        if isinstance(ov, dict) and name in ov:
            return ov, bucket
    return v4.setdefault('Daemon', {}).setdefault('Override', {}), 'Daemon'


def patch_jetsam_plist(
    jraw: bytes,
    bumps: dict[str, tuple[int, int, int | None]] = DAEMON_JETSAM_BUMPS,
) -> tuple[bytes, list[str]]:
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
            changes.append(
                f'jetsam [{bucket}] {name}: '
                f'{old_entry.get("ActiveSoftMemoryLimit")}/{old_entry.get("ActiveHardMemoryLimit")}/'
                f'{old_entry.get("InactiveHardMemoryLimit")} prio={old_entry.get("JetsamPriority")} -> '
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
        changes.append(f'cloudd EnableTransactions: {old.get("EnableTransactions")} -> False')
        cpl['EnableTransactions'] = False

    # Must match EnableTransactions=False; otherwise launchd lint re-enables Transactions.
    if cpl.get('EnablePressuredExit') is not False:
        changes.append(f'cloudd EnablePressuredExit: {old.get("EnablePressuredExit")} -> False (fixes launchd lint)')
        cpl['EnablePressuredExit'] = False

    removed = [k for k in UNKNOWN_PLIST_KEYS if k in cpl]
    for k in removed:
        del cpl[k]
    if removed:
        changes.append(f'cloudd removed unknown keys: {removed}')

    assert cpl.get('MachServices') == old.get('MachServices'), 'cloudd MachServices unexpectedly modified'
    assert cpl.get('ProgramArguments') == old.get('ProgramArguments'), 'cloudd ProgramArguments unexpectedly modified'
    return plistlib.dumps(cpl, fmt=plistlib.FMT_BINARY), changes


def _apply_inline_jetsam(job: dict[str, Any], label: str) -> list[str]:
    _assert_allowed_target(label)
    jp = job.setdefault('JetsamProperties', {})
    changes: list[str] = []
    for k, target in INLINE_JETSAM_FLOORS[label].items():
        prev = jp.get(k)
        if prev is None or (isinstance(prev, int) and prev < target):
            jp[k] = target
            changes.append(f'{label} JetsamProperties.{k}: {prev} -> {target}')
    return changes


def patch_timed_plist(raw: bytes) -> tuple[bytes, list[str]]:
    job = plistlib.loads(raw)
    changes: list[str] = []
    if job.get('RunAtLoad') is not True:
        changes.append(f'timed RunAtLoad: {job.get("RunAtLoad")} -> True')
        job['RunAtLoad'] = True
    want_ka = {'SuccessfulExit': False}
    if job.get('KeepAlive') != want_ka:
        changes.append(f'timed KeepAlive: {job.get("KeepAlive")} -> {want_ka}')
        job['KeepAlive'] = want_ka
    return plistlib.dumps(job, fmt=plistlib.FMT_BINARY, sort_keys=False), changes


def patch_chronod_plist(raw: bytes, cooldown_sec: int = 30) -> tuple[bytes, list[str]]:
    job = plistlib.loads(raw)
    changes: list[str] = []
    want_ka = {'Crashed': True}
    if job.get('KeepAlive') != want_ka:
        changes.append(f'chronod KeepAlive: {job.get("KeepAlive")} -> {want_ka}')
        job['KeepAlive'] = want_ka
    env = job.setdefault('EnvironmentVariables', {})
    if env.get('RW_CHRONO_RETRY_COOLDOWN_SEC') != str(cooldown_sec):
        changes.append(f'chronod RW_CHRONO_RETRY_COOLDOWN_SEC: {env.get("RW_CHRONO_RETRY_COOLDOWN_SEC")} -> {cooldown_sec}')
        env['RW_CHRONO_RETRY_COOLDOWN_SEC'] = str(cooldown_sec)
    changes.extend(_apply_inline_jetsam(job, 'com.apple.chronod'))
    return plistlib.dumps(job, fmt=plistlib.FMT_BINARY, sort_keys=False), changes


def patch_lsd_plist(raw: bytes) -> tuple[bytes, list[str]]:
    job = plistlib.loads(raw)
    changes = _apply_inline_jetsam(job, 'com.apple.lsd')
    return plistlib.dumps(job, fmt=plistlib.FMT_BINARY, sort_keys=False), changes


def apply_ramdisk_patches(files: dict[str, tuple[int, int, int, bytes]], cooldown_sec: int = 30) -> list[str]:
    """Apply all P2 #8/#9 safe ramdisk plist patches to an in-memory inventory() dict."""
    changes: list[str] = []

    def _apply(path: str, fn) -> None:
        if path not in files:
            changes.append(f'note: {path} missing; skipped')
            return
        mode, uid, gid, raw = files[path]
        new_raw, ch = fn(raw)
        if ch:
            files[path] = (mode, uid, gid, new_raw)
            changes.extend(ch)

    _apply(JETSAM_PLIST_PATH, patch_jetsam_plist)
    _apply(CLOUDD_PLIST_PATH, patch_cloudd_plist)
    _apply(TIMED_PLIST_PATH, patch_timed_plist)
    _apply(CHRONOD_PLIST_PATH, lambda r: patch_chronod_plist(r, cooldown_sec=cooldown_sec))
    _apply(LSD_PLIST_PATH, patch_lsd_plist)
    return changes


def patch_kern_time_source(text: str) -> str:
    if 'exec: settimeofday pid=' in text:
        return text
    text = replace_once(text, KERN_TIME_SIG_OLD, KERN_TIME_SIG_NEW, 'kern_time.c:sig')
    return replace_once(text, KERN_TIME_BODY_OLD, KERN_TIME_BODY_NEW, 'kern_time.c:setthetime')


def patch_kern_ntptime_source(text: str) -> str:
    if 'exec: adjtime pid=' in text:
        return text
    return replace_once(text, KERN_ADJTIME_OLD, KERN_ADJTIME_NEW, 'kern_ntptime.c:adjtime')


def patch_lsfix_source(text: str) -> str:
    if 'retrying up to 1.5s before url-fallback' in text:
        return text
    text = replace_once(text, LSFIX_INCLUDE_OLD, LSFIX_INCLUDE_NEW, 'lsfix:stdlib')
    text = replace_once(text, LSFIX_LOOP_OLD, LSFIX_LOOP_NEW, 'lsfix:retry-loop')
    text = replace_once(text, LSFIX_TAIL_OLD, LSFIX_TAIL_NEW, 'lsfix:tail-fallback')
    return replace_once(text, LSFIX_INIT_OLD, LSFIX_INIT_NEW, 'lsfix:ca-filter-env')


def verify_anchors() -> None:
    kt_src = KERN_TIME_C.read_text(encoding='utf-8')
    ntp_src = KERN_NTPTIME_C.read_text(encoding='utf-8')
    lr_src = LOADER_RETURN_C.read_text(encoding='utf-8')
    ls_src = LSFIX_M.read_text(encoding='utf-8')

    kt_new = patch_kern_time_source(kt_src)
    ntp_new = patch_kern_ntptime_source(ntp_src)
    ls_new = patch_lsfix_source(ls_src)

    assert 'exec: settimeofday pid=' in kt_new and 'loader_log_line(_line);' in kt_new
    assert 'exec: adjtime pid=' in ntp_new and 'loader_log_line(_line);' in ntp_new
    assert lr_src.count(LOADER_KEEP_OLD) == 1, 'loader_return.c keep-list anchor mismatch'
    assert 'retrying up to 1.5s before url-fallback' in ls_new
    assert 'CA_DISABLE_FILTER_MERGING' in ls_new
    assert patch_kern_time_source(kt_new) == kt_new
    assert patch_kern_ntptime_source(ntp_new) == ntp_new
    assert patch_lsfix_source(ls_new) == ls_new

    print(
        'ANCHORS OK: '
        f'kern_time.c (+{len(kt_new) - len(kt_src)} B), '
        f'kern_ntptime.c (+{len(ntp_new) - len(ntp_src)} B), '
        f'loader_return.c (keep-list verified), '
        f'dada_widget_lsfix.m (+{len(ls_new) - len(ls_src)} B)'
    )


def run_self_test() -> None:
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
                }
            }
        }
    }
    fake_cloudd = {
        'Label': 'com.apple.cloudd',
        'ProgramArguments': ['/System/Library/PrivateFrameworks/CloudKitDaemon.framework/Support/cloudd'],
        'MachServices': {'com.apple.cloudd': True},
        'EnablePressuredExit': True,
        'EnableTransactions': True,
        'ThrottleInterval': 10,
        'CFBundleName': 'cloudd',
    }
    fake_timed = {'Label': 'com.apple.timed', 'ProgramArguments': ['/usr/libexec/timed']}
    fake_chronod = {'Label': 'com.apple.chronod', 'ProgramArguments': ['/System/Library/PrivateFrameworks/ChronoCore.framework/Support/chronod']}
    fake_lsd = {'Label': 'com.apple.lsd', 'ProgramArguments': ['/usr/libexec/lsd']}

    files: dict[str, tuple[int, int, int, bytes]] = {
        JETSAM_PLIST_PATH: (0o100644, 0, 0, plistlib.dumps(fake_jetsam, fmt=plistlib.FMT_BINARY)),
        CLOUDD_PLIST_PATH: (0o100644, 0, 0, plistlib.dumps(fake_cloudd, fmt=plistlib.FMT_BINARY)),
        TIMED_PLIST_PATH: (0o100644, 0, 0, plistlib.dumps(fake_timed, fmt=plistlib.FMT_BINARY)),
        CHRONOD_PLIST_PATH: (0o100644, 0, 0, plistlib.dumps(fake_chronod, fmt=plistlib.FMT_BINARY)),
        LSD_PLIST_PATH: (0o100644, 0, 0, plistlib.dumps(fake_lsd, fmt=plistlib.FMT_BINARY)),
    }

    ch1 = apply_ramdisk_patches(files)
    assert ch1, 'expected changes on first pass'

    c = plistlib.loads(files[CLOUDD_PLIST_PATH][3])
    assert c['ThrottleInterval'] == 300
    assert c['EnableTransactions'] is False
    assert c['EnablePressuredExit'] is False
    assert 'CFBundleName' not in c

    t = plistlib.loads(files[TIMED_PLIST_PATH][3])
    assert t['RunAtLoad'] is True and t['KeepAlive'] == {'SuccessfulExit': False}

    ch = plistlib.loads(files[CHRONOD_PLIST_PATH][3])
    assert ch['KeepAlive'] == {'Crashed': True}
    assert ch['EnvironmentVariables']['RW_CHRONO_RETRY_COOLDOWN_SEC'] == '30'
    assert ch['JetsamProperties']['ActiveSoftMemoryLimit'] == 198

    ls = plistlib.loads(files[LSD_PLIST_PATH][3])
    assert ls['JetsamProperties']['ActiveSoftMemoryLimit'] == 128

    j = plistlib.loads(files[JETSAM_PLIST_PATH][3])['Version4']['Daemon']['Override']
    assert j['com.apple.deviceaccessd']['ActiveSoftMemoryLimit'] == 64
    assert j['com.apple.nehelper']['ActiveSoftMemoryLimit'] == 48
    assert j['com.apple.ctcategories.service']['ActiveSoftMemoryLimit'] == 96

    # Idempotency
    assert apply_ramdisk_patches(files) == [], 'second pass must be a no-op'

    # Auth/DRM guardrail
    for bad in ('com.apple.fairplayd', 'com.apple.itunescloudd', 'com.apple.mobileactivationd', 'com.apple.passd'):
        try:
            _assert_allowed_target(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f'guardrail failed to block {bad}')

    print(f'SELF-TEST OK ({len(ch1)} changes on pass 1; idempotent on pass 2; guardrails passed)')


def run_dry_run(source: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(f'source APFS not found: {source}')
    sys.path.insert(0, str(HERE))
    from build_from_pair import RawApfsFile, apfs, inventory  # noqa: E402

    apfs.open_image = RawApfsFile
    volume_name, files = inventory(source)
    print(f'DRY-RUN source={source.name} volume={volume_name} entries={len(files)}')
    changes = apply_ramdisk_patches(files)
    for line in changes:
        print(f'  - {line}')

    # Post-condition checks in memory
    c = plistlib.loads(files[CLOUDD_PLIST_PATH][3])
    assert c['EnableTransactions'] is False and c['EnablePressuredExit'] is False
    assert c['ThrottleInterval'] == 300
    j = plistlib.loads(files[JETSAM_PLIST_PATH][3])['Version4']['Daemon']['Override']
    assert j['com.apple.deviceaccessd']['ActiveSoftMemoryLimit'] >= 64
    assert j['com.apple.nehelper']['ActiveSoftMemoryLimit'] >= 48
    assert j['com.apple.ctcategories.service']['ActiveSoftMemoryLimit'] >= 96
    assert apply_ramdisk_patches(files) == []
    print(f'DRY-RUN OK ({len(changes)} changes verified in memory; idempotent; no files written)')


def main() -> int:
    ap = argparse.ArgumentParser(description='Standalone P2 #8/#9 clock-jump & daemon/widget patcher')
    ap.add_argument('--source', type=Path, default=DEFAULT_SOURCE, help='Read-only source APFS image')
    ap.add_argument('--self-test', action='store_true', help='Run synthetic in-memory unit tests')
    ap.add_argument('--verify-anchors', action='store_true', help='Verify kernel & lsfix source anchors (read-only)')
    ap.add_argument('--dry-run', action='store_true', help='Verify ramdisk plist patches against --source in memory')
    ap.add_argument('--out-kern-time', type=Path, default=None, help='Write patched copy of kern_time.c')
    ap.add_argument('--out-kern-ntptime', type=Path, default=None, help='Write patched copy of kern_ntptime.c')
    ap.add_argument('--out-lsfix', type=Path, default=None, help='Write patched copy of dada_widget_lsfix.m')
    args = ap.parse_args()

    if not any((args.self_test, args.verify_anchors, args.dry_run, args.out_kern_time, args.out_kern_ntptime, args.out_lsfix)):
        args.self_test = True
        args.verify_anchors = True
        args.dry_run = True

    if args.self_test:
        run_self_test()
    if args.verify_anchors:
        verify_anchors()
    if args.dry_run:
        run_dry_run(args.source)

    for out_path, src_path, fn in (
        (args.out_kern_time, KERN_TIME_C, patch_kern_time_source),
        (args.out_kern_ntptime, KERN_NTPTIME_C, patch_kern_ntptime_source),
        (args.out_lsfix, LSFIX_M, patch_lsfix_source),
    ):
        if out_path is not None:
            _assert_safe_out_path(out_path)
            out_path.write_text(fn(src_path.read_text(encoding='utf-8')), encoding='utf-8')
            print(f'wrote {out_path}')

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
