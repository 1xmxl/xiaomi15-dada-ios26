"""Build fix19 kernel (xnu-dada-v97i-cell-en3f-fix19.macho + kernel-stage-cell-en3f-fix19.xnup).

Builds directly on fix17/fix18 (preserving 100% identical flicker-free fix15 display path,
NO dadascan_zc_all3) and optimizes SM8750 CPU scheduling & DVFS for cold app launches:
1. `dadacpu_profile=1` in cmdline (Perf 3.07 GHz / Prime 3.53 GHz, 90/83/98 C smooth
   thermal step-down + 95 C backstop) — fixes the 2.40/2.25 GHz ceiling saturation seen
   in fix17 live logs (where normal thermals were only 45-60 C, peak 67.2 C).
2. `eff_arg = 1u` in hakios_dada_cpu.c (touch Stage-1 1.79/2.25 GHz, Stage-2 1.15/1.69 GHz,
   Prime knee 2.25 GHz, calm mult 125, hi_ema 680).
3. Cold-launch touch window: `s1_ms=350, s2_ms=1000` (eff_mode==1) + `touch_boost_ms=1000`
   (still drops to pure schedutil at 1.0 s and eases down at 3.0 s via gov_ease=1).
4. Faster non-touch Turbo unlock in `dada_cpu_target_khz_v56()`:
   - `high_demand` gate: 70% -> 50% of knee_khz (heavy bursts unlock Turbo in 1-2 ticks).
   - Removes sluggish `cur_khz >= 748800u` gate on `eff_busy >= 900u && cpu_ema >= hi_ema`
     so Perf snaps from idle directly to knee_khz (1.79 GHz) instead of stalling at 960 MHz.
5. `osfmk/kern/sched_prim.c` (`choose_processor()`, `fast_pri=37`):
   - Adds lock-safe Preempt-Low-on-Prime: when a high-priority UI/launch thread
     (`sched_pri >= fast_pri`) finds no idle Prime core, it scans recommended Prime cores
     without pending urgent AST and preempts the lowest-priority core running a background
     thread (`current_pri < fast_pri`) instead of spilling onto Perf.
"""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'

sys.path.insert(0, str(HERE))
import build_fix4_kernel as f4  # noqa: E402
import build_fix5_kernel as f5  # noqa: E402
import build_fix6_kernel as f6  # noqa: E402
import build_fix8_kernel as f8  # noqa: E402
import build_fix9_kernel as f9  # noqa: E402
import build_fix11_kernel as f11  # noqa: E402
import build_fix13_kernel as f13  # noqa: E402
import build_fix15_kernel as f15  # noqa: E402
import build_fix16_kernel as f16  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix19.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix19.xnup'


def patch_sched_prim_fix19(s):
    s = f16.patch_sched_prim_fix16(s)
    # Add Preempt-Low-on-Prime when a high-priority thread finds no idle Prime core.
    old_block = '''\t\t\t\tif (idle != 0) {
\t\t\t\t\tif (processor != PROCESSOR_NULL && processor->processor_set == pset && bit_test(idle, processor->cpu_id)) {
\t\t\t\t\t\treturn processor;
\t\t\t\t\t}
\t\t\t\t\tcpuid = lsb_first(idle);
\t\t\t\t\tif (cpuid >= 0 && processor_array[cpuid] != PROCESSOR_NULL) {
\t\t\t\t\t\treturn processor_array[cpuid];
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tif (pset != starting_pset) {
\t\t\t\t\tpset = change_locked_pset(pset, starting_pset);
\t\t\t\t}'''

    new_block = '''\t\t\t\tif (idle != 0) {
\t\t\t\t\tif (processor != PROCESSOR_NULL && processor->processor_set == pset && bit_test(idle, processor->cpu_id)) {
\t\t\t\t\t\treturn processor;
\t\t\t\t\t}
\t\t\t\t\tcpuid = lsb_first(idle);
\t\t\t\t\tif (cpuid >= 0 && processor_array[cpuid] != PROCESSOR_NULL) {
\t\t\t\t\t\treturn processor_array[cpuid];
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tif (high) {
\t\t\t\t\tuint64_t busy_map = pset->cpu_state_map[PROCESSOR_RUNNING] & pset->recommended_bitmask &
\t\t\t\t\t    ~pset->pending_AST_URGENT_cpu_mask & kind;
\t\t\t\t\tprocessor_t victim = PROCESSOR_NULL;
\t\t\t\t\tint victim_pri = (int)hakios_fast_pri;

\t\t\t\t\twhile (busy_map != 0) {
\t\t\t\t\t\tint c = lsb_first(busy_map);
\t\t\t\t\t\tbusy_map &= ~(1ull << c);
\t\t\t\t\t\tprocessor_t p = processor_array[c];
\t\t\t\t\t\tif (p != PROCESSOR_NULL && p->processor_set == pset && p->current_pri < victim_pri) {
\t\t\t\t\t\t\tvictim_pri = p->current_pri;
\t\t\t\t\t\t\tvictim = p;
\t\t\t\t\t\t}
\t\t\t\t\t}
\t\t\t\t\tif (victim != PROCESSOR_NULL) {
\t\t\t\t\t\treturn victim;
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tif (pset != starting_pset) {
\t\t\t\t\tpset = change_locked_pset(pset, starting_pset);
\t\t\t\t}'''

    s = r1(s, old_block, new_block)
    # Also allow entering want_pset for `high` threads even when no Prime core is idle (so Preempt-Low runs).
    s = r1(
        s,
        '''\t\t\tif (want_pset != PROCESSOR_SET_NULL && (want_pset == pset ||
\t\t\t    (os_atomic_load(&want_pset->cpu_state_map[PROCESSOR_IDLE], relaxed) &
\t\t\t    os_atomic_load(&want_pset->recommended_bitmask, relaxed) & kind) != 0)) {''',
        '''\t\t\tif (want_pset != PROCESSOR_SET_NULL && (want_pset == pset || high ||
\t\t\t    (os_atomic_load(&want_pset->cpu_state_map[PROCESSOR_IDLE], relaxed) &
\t\t\t    os_atomic_load(&want_pset->recommended_bitmask, relaxed) & kind) != 0)) {''',
    )
    return s


def patch_cpu_fix19(s):
    s = f11.patch_cpu_fix11(s)
    # 1. Switch eff_mode 2 -> 1 (snappier touch floor, 1.25x schedutil, 2.25 GHz Prime knee).
    s = r1(s, 'uint32_t eff_arg = 2u;', 'uint32_t eff_arg = 1u;')
    # 2. Stretch cold-launch touch window: touch_boost_ms 400 -> 1000, eff_mode==1 s1=350/s2=1000.
    s = r1(s, 'touch_boost_ms = 400', 'touch_boost_ms = 1000')
    s = r1(
        s,
        '''\t} else {
\t\ts1_ms = 240u;
\t\ts2_ms = 700u;
\t}''',
        '''\t} else {
\t\ts1_ms = 350u;
\t\ts2_ms = 1000u;
\t}''',
    )
    # 3. Faster non-touch Turbo unlock (50% of knee_khz instead of 70%).
    s = r1(
        s,
        'bool high_demand = ((uint64_t)demand_ema_khz * 100ull >= (uint64_t)knee_khz * 70ull);',
        'bool high_demand = ((uint64_t)demand_ema_khz * 100ull >= (uint64_t)knee_khz * 50ull);',
    )
    # 4. Drop sluggish cur_khz >= 748800u gate on 2-tick saturation so idle Perf jumps straight to knee_khz.
    s = r1(
        s,
        '''\t\t\tif (eff_busy >= 900u && cpu_ema >= hi_ema && cur_khz >= 748800u) {
\t\t\t\tif (want_khz < (uint64_t)knee_khz) {
\t\t\t\t\twant_khz = (uint64_t)knee_khz;
\t\t\t\t}
\t\t\t} else if (eff_busy >= 900u && cpu_ema >= 480u && cur_khz >= 748800u) {''',
        '''\t\t\tif (eff_busy >= 900u && cpu_ema >= hi_ema) {
\t\t\t\tif (want_khz < (uint64_t)knee_khz) {
\t\t\t\t\twant_khz = (uint64_t)knee_khz;
\t\t\t\t}
\t\t\t} else if (eff_busy >= 900u && cpu_ema >= 480u) {''',
    )
    return s


def main():
    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
        (Path('osfmk/kern/sched_prim.c'), 'a53b0aed86d74abe95d07d88403c441303df18f336bad391ab7a462b3e47e5a0'),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f6.patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f8.patch_touch_fix8
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = f15.patch_dpu_fix15
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f13.patch_fb_fix13
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = patch_cpu_fix19
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = patch_sched_prim_fix19
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9
    f4.main()

    # Repack XNUP cmdline with dadacpu_profile=1.
    entries = f4.unpack_payload(XNUP_OUT.read_bytes())
    flags, raw = entries['cmdline']
    text = raw.rstrip(b'\x00 ').decode('ascii')
    if 'dadacpu_profile=0' not in text:
        raise ValueError(f'expected dadacpu_profile=0 in cmdline: {text}')
    new_text = text.replace('dadacpu_profile=0', 'dadacpu_profile=1', 1)
    assert 'dadacpu_profile=1' in new_text and 'dadacpu_profile=0' not in new_text
    new_cmd = new_text.encode('ascii') + b'\x00'
    if len(new_cmd) >= 933:
        raise ValueError(f'cmdline too long: {len(new_cmd)} >= 933')
    entries['cmdline'] = (flags, new_cmd)
    payload = f4.pack_payload(entries)
    if len(payload) > f4.MAX_STAGE_SIZE:
        raise ValueError(f'Stage too large: {len(payload)}')
    XNUP_OUT.write_bytes(payload)

    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'fast_pri',
        b'dadascan_wait_frame',
        b'wait_frame #%llu:',
        b'fb_paths: zc=%u cpu_single=%u',
        b'fb_swapwait: %u questions:',
    ):
        if m not in kb:
            raise ValueError(f'fix19 kernel missing marker {m!r}')
    if b'dadascan_zc_all3' in kb:
        raise ValueError('fix19 kernel must NOT contain dadascan_zc_all3')
    print(f'FIX19 cmdline ({len(new_cmd)} B): dadacpu_profile=1 verified')
    print(f'FIX19 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
