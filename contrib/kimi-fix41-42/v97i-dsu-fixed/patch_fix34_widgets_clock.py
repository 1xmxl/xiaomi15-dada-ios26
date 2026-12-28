#!/usr/bin/env python3
"""Anchor-verified patch helper for Fix34 / audio21-fix28 (widgets & mid-boot clock jump).

Does NOT modify any existing workspace files unless an explicit --out-* path is passed.
Safe operations included:
  1. Kernel (xnu-dada-v97i/bsd/kern/kern_time.c):
     Logs settimeofday() caller pid/comm, old -> new wall time, and delta seconds
     (first 8 calls or |delta| >= 2 s) so NITZ/NTP jumps are attributed in real time.
     Never alters or blocks settimeofday() semantics.
  2. libdada-widget-lsfix (out/waveC/dada_widget_lsfix.m):
     - Shortens initial nil-retry loop from 150x100ms (15 s > 10 s chronod watchdog
       and > 5 s launchd poster timeout) to 15x100ms (1.5 s) before attempting the
       real LSApplicationExtensionRecord initWithURL:error: fallback.
     - Sets CA_DISABLE_FILTER_MERGING=1 (overwrite=0) in WidgetRenderer_* / *Widget*
       processes with 0 extra bytes in /etc/inject.conf (currently 3935/4095 B).
  3. Ramdisk plists (in-memory helper patch_ramdisk_files(files)):
     - com.apple.timed.plist: RunAtLoad=True, KeepAlive={'SuccessfulExit': False}
       (ported from k90-userland/userland/mkjobs.py:369,446 so timed runs early,
       before chronod spawns desktop widgets).
     - com.apple.chronod.plist: KeepAlive={'Crashed': True}, inline JetsamProperties
       (198/64 MB, prio 150), RW_CHRONO_RETRY_COOLDOWN_SEC='30'.
     - com.apple.lsd.plist: ActiveSoftMemoryLimit=128, InactiveHardMemoryLimit=96.

Usage:
  python3 v97i-dsu-fixed/patch_fix34_widgets_clock.py --verify-anchors
  python3 v97i-dsu-fixed/patch_fix34_widgets_clock.py --dry-run
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import plistlib
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
KERN_TIME_C = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/kern/kern_time.c'
LSFIX_M = WORKSPACE / 'out/waveC/dada_widget_lsfix.m'

KERN_TIME_SIG_OLD = 'settimeofday(__unused struct proc *p, struct settimeofday_args  *uap, __unused int32_t *retval)'
KERN_TIME_SIG_NEW = 'settimeofday(struct proc *p, struct settimeofday_args  *uap, __unused int32_t *retval)'

KERN_TIME_OLD = (
    '\t\tif (!timeval_fixusec(&atv)) {\n'
    '\t\t\treturn EPERM;\n'
    '\t\t}\n'
    '\t\tsetthetime(&atv);\n'
)

KERN_TIME_NEW = (
    '\t\tif (!timeval_fixusec(&atv)) {\n'
    '\t\t\treturn EPERM;\n'
    '\t\t}\n'
    '\t\t{\n'
    '\t\t\tstatic uint32_t st_log_cnt;\n'
    '\t\t\tstruct timeval _old_tv;\n'
    '\t\t\tmicrotime(&_old_tv);\n'
    '\t\t\tlong _dsec = (long)(atv.tv_sec - _old_tv.tv_sec);\n'
    '\t\t\tif (st_log_cnt < 8u || _dsec >= 2 || _dsec <= -2) {\n'
    '\t\t\t\tst_log_cnt++;\n'
    '\t\t\t\tprintf("hakios: settimeofday pid=%d(%s) %ld.%06d -> %ld.%06d (delta=%+lds)\\n",\n'
    '\t\t\t\t    p ? proc_pid(p) : -1, p ? p->p_comm : "?",\n'
    '\t\t\t\t    (long)_old_tv.tv_sec, (int)_old_tv.tv_usec,\n'
    '\t\t\t\t    (long)atv.tv_sec, (int)atv.tv_usec, _dsec);\n'
    '\t\t\t}\n'
    '\t\t}\n'
    '\t\tsetthetime(&atv);\n'
)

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

LSFIX_INCLUDE_OLD = '#include <stdio.h>\n'
LSFIX_INCLUDE_NEW = '#include <stdio.h>\n#include <stdlib.h>\n'

JETSAM_FLOORS = {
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


def replace_once(text: str, old: str, new: str, label: str) -> str:
    cnt = text.count(old)
    if cnt != 1:
        raise ValueError(f'Anchor "{label}" expected 1 match, found {cnt}')
    return text.replace(old, new, 1)


def patch_kern_time_source(text: str) -> str:
    if 'hakios: settimeofday pid=' in text:
        return text
    text = replace_once(text, KERN_TIME_SIG_OLD, KERN_TIME_SIG_NEW, 'kern_time.c:sig')
    return replace_once(text, KERN_TIME_OLD, KERN_TIME_NEW, 'kern_time.c:setthetime')


def patch_lsfix_source(text: str) -> str:
    if 'retrying up to 1.5s before url-fallback' in text:
        return text
    text = replace_once(text, LSFIX_INCLUDE_OLD, LSFIX_INCLUDE_NEW, 'lsfix:stdlib')
    text = replace_once(text, LSFIX_LOOP_OLD, LSFIX_LOOP_NEW, 'lsfix:retry-loop')
    text = replace_once(text, LSFIX_TAIL_OLD, LSFIX_TAIL_NEW, 'lsfix:tail-fallback')
    text = replace_once(text, LSFIX_INIT_OLD, LSFIX_INIT_NEW, 'lsfix:ca-filter-env')
    return text


def _apply_jetsam(job: dict, label: str) -> dict:
    jp = job.setdefault('JetsamProperties', {})
    changes = {}
    for k, target in JETSAM_FLOORS[label].items():
        prev = jp.get(k)
        if prev is None or (isinstance(prev, int) and prev < target):
            jp[k] = target
            changes[k] = {'before': prev, 'after': target}
    return changes


def patch_ramdisk_files(files: dict, cooldown_sec: int = 30) -> dict:
    """Apply minimal widget & early-timed plist fixes to an APFS inventory() dict."""
    report: dict = {'changed': [], 'details': {}}

    def _mutate(path: str, fn):
        if path not in files:
            report['details'][path] = 'missing'
            return
        mode, uid, gid, raw = files[path]
        job = plistlib.loads(raw)
        res = fn(job)
        files[path] = (mode, uid, gid, plistlib.dumps(job, fmt=plistlib.FMT_BINARY, sort_keys=False))
        report['changed'].append(path)
        report['details'][path] = res

    def _fix_timed(job: dict) -> dict:
        job['RunAtLoad'] = True
        job['KeepAlive'] = {'SuccessfulExit': False}
        return {'RunAtLoad': True, 'KeepAlive': {'SuccessfulExit': False}}

    def _fix_chronod(job: dict) -> dict:
        job['KeepAlive'] = {'Crashed': True}
        env = job.setdefault('EnvironmentVariables', {})
        env['RW_CHRONO_RETRY_COOLDOWN_SEC'] = str(cooldown_sec)
        return {
            'KeepAlive': {'Crashed': True},
            'RW_CHRONO_RETRY_COOLDOWN_SEC': str(cooldown_sec),
            'jetsam': _apply_jetsam(job, 'com.apple.chronod'),
        }

    def _fix_lsd(job: dict) -> dict:
        return {'jetsam': _apply_jetsam(job, 'com.apple.lsd')}

    _mutate('/LaunchDaemons/com.apple.timed.plist', _fix_timed)
    _mutate('/LaunchDaemons/com.apple.chronod.plist', _fix_chronod)
    _mutate('/LaunchDaemons/com.apple.lsd.plist', _fix_lsd)
    return report


def verify_anchors() -> dict:
    kt_src = KERN_TIME_C.read_text(encoding='utf-8')
    ls_src = LSFIX_M.read_text(encoding='utf-8')
    kt_patched = patch_kern_time_source(kt_src)
    ls_patched = patch_lsfix_source(ls_src)
    assert 'hakios: settimeofday pid=' in kt_patched
    assert 'retrying up to 1.5s before url-fallback' in ls_patched
    assert 'CA_DISABLE_FILTER_MERGING' in ls_patched
    assert 'for (int i = 1; i <= 15; i++)' in ls_patched
    return {
        'kern_time_c': str(KERN_TIME_C),
        'kern_time_delta_bytes': len(kt_patched) - len(kt_src),
        'lsfix_m': str(LSFIX_M),
        'lsfix_delta_bytes': len(ls_patched) - len(ls_src),
        'status': 'OK',
    }


def main() -> int:
    ap = argparse.ArgumentParser(description='Fix34 widgets & clock-jump patch helper')
    ap.add_argument('--verify-anchors', action='store_true', help='Read-only anchor verification')
    ap.add_argument('--dry-run', action='store_true', help='Print planned plist/source changes')
    ap.add_argument('--out-kern-time', default=None, help='Write patched copy of kern_time.c')
    ap.add_argument('--out-lsfix', default=None, help='Write patched copy of dada_widget_lsfix.m')
    args = ap.parse_args()

    if args.dry_run:
        print(json.dumps({
            'kern_time_c': str(KERN_TIME_C),
            'lsfix_m': str(LSFIX_M),
            'lsfix_retry': '150x100ms (15s) -> 15x100ms (1.5s) + url-fallback + 10x100ms (1s)',
            'lsfix_env': 'CA_DISABLE_FILTER_MERGING=1 (overwrite=0) in WidgetRenderer_*/*Widget*',
            'ramdisk_plists': {
                '/LaunchDaemons/com.apple.timed.plist': {'RunAtLoad': True, 'KeepAlive': {'SuccessfulExit': False}},
                '/LaunchDaemons/com.apple.chronod.plist': {'KeepAlive': {'Crashed': True}, 'RW_CHRONO_RETRY_COOLDOWN_SEC': '30', 'jetsam': JETSAM_FLOORS['com.apple.chronod']},
                '/LaunchDaemons/com.apple.lsd.plist': {'jetsam': JETSAM_FLOORS['com.apple.lsd']},
            },
        }, indent=2))
        return 0

    if args.verify_anchors or not (args.out_kern_time or args.out_lsfix):
        print(json.dumps(verify_anchors(), indent=2))

    if args.out_kern_time:
        dst = Path(args.out_kern_time).resolve()
        if dst == KERN_TIME_C.resolve():
            raise ValueError('Refusing to overwrite original kern_time.c in place')
        dst.write_text(patch_kern_time_source(KERN_TIME_C.read_text(encoding='utf-8')), encoding='utf-8')
        print(f'wrote {dst}')

    if args.out_lsfix:
        dst = Path(args.out_lsfix).resolve()
        if dst == LSFIX_M.resolve():
            raise ValueError('Refusing to overwrite original dada_widget_lsfix.m in place')
        dst.write_text(patch_lsfix_source(LSFIX_M.read_text(encoding='utf-8')), encoding='utf-8')
        print(f'wrote {dst}')

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
