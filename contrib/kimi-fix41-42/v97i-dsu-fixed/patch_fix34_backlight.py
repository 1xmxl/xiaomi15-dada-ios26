"""Pure fix34 backlight patch helper eliminating sleep/wake fade-out DBV=25/0 jitter.

Root cause (verified across boot-fix33-fix25-after.log & boot-fix33-fix26-after.log):
- During the sub-1-nit tail of CoreBrightness (23G90) sleep fade-out (and start of wake
  fade-in), CoreBrightness emits pairs per frame:
    1) DisplayBrightness={ NitsPhysical=0 Brightness=0 Nits=0 }  (integer truncation)
       -> bl_take() immediately calls bl_schedule_blank_locked() -> dcs_write(0) (dark=1).
    2) brightness-nits=X with 0 < X < 65536 (e.g. 26 = 0.0004 nits, 71 = 0.0011 nits)
       -> bl_take() clamps millinits UP to kBLMilliNitsMin=5000 (dbv=25) -> sets
          bl.service_off=false -> dcs_write(25) (dark=0), firing panel_wake callbacks!
- Each cycle flips the OLED panel 0 <-> 25 (0 <-> 5 nits) 3-4 times (~80 ms apart), and if
  brightness-nits=26 arrives last (fix25 cycle 2 L11212-L11213), the panel stays stuck
  unblanked at dbv=25 (dark=0) for the entire sleep duration.
- On wake (fix26 L5763-L5864), fix33 ignores the initial DisplayBrightness={0,0,0},
  then brightness-nits=<1 nit clears bl.service_off, allowing the next frame's
  DisplayBrightness={0,0,0} to re-blank to dbv=0 before bouncing back to dbv=25.
- Additionally, bl_apply_worker() released bl.lock before calling hakios_dada_panel_*()
  and gated hakios_dada_panel_blank_dbv() behind !hakios_dada_panel_is_off(), which can
  leave a queued dcs.want=25 uncancelled when blanking races with a pending apply.

Fix (builds on top of patch_backlight_fix33, preserving wake_v/wake_mn & db_nits fallback):
1. In bl_apply_worker(), hold bl.lock across the non-blocking atomic dcs.want store
   (matching MiniIOMobileFramebufferDCS's documented contract), always call
   hakios_dada_panel_blank_dbv() on do_blank to cancel any queued non-zero dcs.want,
   and skip non-zero writes if bl.service_off is true.
2. In bl_take() blank path, skip redundant bl_schedule_blank_locked() if already blanked
   and idle (bl.service_off && bl.applied_v == 0 && !bl.apply_pending).
3. In bl_take() right after the blank branch, suppress sub-1-nit 16.16 brightness-nits
   (0 < n16 < 65536ULL) when from_service && bl.service_off, keeping the panel cleanly
   at dbv=0 until brightness-nits reaches >= 1.000 nit (65536). Real screen-ON low
   brightness (lMinPanel=5 nits, DisplayBrightness Nits=5, or any write while
   !bl.service_off) is unaffected.
"""
from difflib import unified_diff
from pathlib import Path
import sys

FIX34_MARKER = '/* fix34: suppress sub-1-nit sleep/wake ramp bounces */'


def _replace_once(src: str, old: str, new: str, label: str) -> str:
    count = src.count(old)
    if count != 1:
        raise ValueError(f'fix34 anchor {label!r} matched {count} times (expected 1)')
    return src.replace(old, new, 1)


def patch_backlight_fix34(src: str) -> str:
    """Apply fix34 fade-out/wake-floor jitter fix on top of fix33-patched MiniAppleARMBacklight.cpp."""
    if FIX34_MARKER in src:
        return src

    # Ensure fix33 is already applied.
    for req in (
        'bl.wake_v',
        'bl.wake_mn',
        'ignored spurious sleep-floor bounce',
        'uint64_t eff_nits =',
    ):
        if req not in src:
            raise ValueError(f'fix34 requires fix33 marker {req!r} to be applied first')

    # 1. Close bl_apply_worker() lock/cancel race against bl_schedule_blank_locked().
    src = _replace_once(
        src,
        '\tbl.apply_pending = false;\n'
        '\tbl.blank_pending = false;\n'
        '\tbl.last_apply = mach_absolute_time();\n'
        '\tIOLockUnlock(bl.lock);\n'
        '\n'
        '\tif (do_blank) {\n'
        '\t\tif (!hakios_dada_panel_is_off()) {\n'
        '\t\t\t(void) hakios_dada_panel_blank_dbv();\n'
        '\t\t}\n'
        '\t\tIOLockLock(bl.lock);\n'
        '\t\tif (!bl.apply_pending) {\n'
        '\t\t\tbl.applied_v = 0;\n'
        '\t\t}\n'
        '\t\tIOLockUnlock(bl.lock);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tif (v != 0 && hakios_dada_panel_set_brightness(v)) {\n'
        '\t\tIOLockLock(bl.lock);\n'
        '\t\tbl.applied_v = v;\n'
        '\t\tIOLockUnlock(bl.lock);\n'
        '\t}',
        '\tbl.apply_pending = false;\n'
        '\tbl.blank_pending = false;\n'
        '\tbl.last_apply = mach_absolute_time();\n'
        '\n'
        '\tif (do_blank) {\n'
        '\t\t(void) hakios_dada_panel_blank_dbv();\n'
        '\t\tif (!bl.apply_pending) {\n'
        '\t\t\tbl.applied_v = 0;\n'
        '\t\t}\n'
        '\t\tIOLockUnlock(bl.lock);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tif (v != 0 && !bl.service_off && hakios_dada_panel_set_brightness(v)) {\n'
        '\t\tbl.applied_v = v;\n'
        '\t}\n'
        '\tIOLockUnlock(bl.lock);',
        'bl_apply_worker',
    )

    # 2. Avoid redundant bl_schedule_blank_locked() if already blanked and idle.
    src = _replace_once(
        src,
        '\t\tif (s16 <= 0 && (!plain_nits || db_nits == NULL || (int64_t) db_nits->unsigned64BitValue() <= 0)) {\n'
        '\t\t\tbool may = bl_may_write(from_service);\n'
        '\n'
        '\t\t\tif (from_service) {\n'
        '\t\t\t\tbl.service_off = true;\n'
        '\t\t\t}\n'
        '\t\t\tif (may) {\n'
        '\t\t\t\tbl_def_drop_locked();\n'
        '\t\t\t\tbl.precise_valid = false;\n'
        '\t\t\t\tbl_schedule_blank_locked();',
        '\t\tif (s16 <= 0 && (!plain_nits || db_nits == NULL || (int64_t) db_nits->unsigned64BitValue() <= 0)) {\n'
        '\t\t\tbool may = bl_may_write(from_service);\n'
        '\t\t\tbool was_off = bl.service_off;\n'
        '\n'
        '\t\t\tif (from_service) {\n'
        '\t\t\t\tbl.service_off = true;\n'
        '\t\t\t}\n'
        '\t\t\tif (may) {\n'
        '\t\t\t\tbl_def_drop_locked();\n'
        '\t\t\t\tbl.precise_valid = false;\n'
        '\t\t\t\tif (!was_off || bl.applied_v != 0 || bl.apply_pending) {\n'
        '\t\t\t\t\tbl_schedule_blank_locked();\n'
        '\t\t\t\t}',
        'bl_take_blank_dedup',
    )

    # 3. Suppress sub-1-nit 16.16 sleep/wake ramp floor writes while bl.service_off is true.
    src = _replace_once(
        src,
        '\t\tif (plain_nits) {\n'
        '\t\t\tuint64_t eff_nits = n16 > 0 ? n16 : (db_nits != NULL ? db_nits->unsigned64BitValue() : 0);\n',
        f'\t\t{FIX34_MARKER}\n'
        '\t\tif (from_service && bl.service_off && !plain_nits && n16 < 65536ULL) {\n'
        '\t\t\tsnprintf(bl.line, sizeof(bl.line),\n'
        '\t\t\t    "%s; ignored spurious sleep-floor bounce (sub-1-nit %llu, wake dbv=%llu)",\n'
        '\t\t\t    tmp_line, n16, bl.wake_v != 0 ? bl.wake_v : bl.last_v);\n'
        '\t\t\tbl_log();\n'
        '\t\t\treturn;\n'
        '\t\t}\n'
        '\t\tif (plain_nits) {\n'
        '\t\t\tuint64_t eff_nits = n16 > 0 ? n16 : (db_nits != NULL ? db_nits->unsigned64BitValue() : 0);\n',
        'bl_take_sub_1nit_guard',
    )

    return src


def _self_test() -> None:
    here = Path(__file__).resolve().parent
    workspace = here.parent
    bl_file = workspace / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/iokit/Kernel/MiniAppleARMBacklight.cpp'
    assert bl_file.is_file(), f'missing base file: {bl_file}'

    # Load fix33's patch_backlight_fix33 directly without mutating any files.
    sys.path.insert(0, str(here))
    import build_fix33_kernel as f33  # noqa: E402

    base = bl_file.read_text(encoding='utf-8')
    after_fix33 = f33.patch_backlight_fix33(base)
    after_fix34 = patch_backlight_fix34(after_fix33)
    after_fix34_twice = patch_backlight_fix34(after_fix34)

    assert after_fix34 != after_fix33, 'fix34 produced no changes'
    assert after_fix34_twice == after_fix34, 'fix34 is not idempotent'

    # Confirm fix33 markers & wake_v/db_nits guarantees are preserved.
    for marker in (
        'bl.wake_v',
        'bl.wake_mn',
        'ignored spurious sleep-floor bounce',
        'uint64_t eff_nits = n16 > 0 ? n16 : (db_nits != NULL ? db_nits->unsigned64BitValue() : 0);',
        'redwood_tl("MiniAppleARMBacklight:',
        FIX34_MARKER,
    ):
        assert marker in after_fix34, f'missing preserved marker: {marker!r}'

    # Confirm fix34 rejects unpatched (pre-fix33) base source.
    try:
        patch_backlight_fix34(base)
    except ValueError:
        pass
    else:
        raise AssertionError('expected patch_backlight_fix34(base) to reject pre-fix33 source')

    diff = ''.join(unified_diff(
        after_fix33.splitlines(keepends=True),
        after_fix34.splitlines(keepends=True),
        fromfile='MiniAppleARMBacklight.cpp (fix33)',
        tofile='MiniAppleARMBacklight.cpp (fix34)',
    ))
    print(diff, end='')
    print('SELF-TEST OK: all anchors matched, idempotent, fix33 markers preserved, pre-fix33 rejected.')


if __name__ == '__main__':
    _self_test()
