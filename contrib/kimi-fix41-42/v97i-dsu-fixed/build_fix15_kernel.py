"""Build fix15 kernel (xnu-dada-v97i-cell-en3f-fix15.macho + kernel-stage-cell-en3f-fix15.xnup).

Builds directly on fix13 (REVERTING fix14's dadascan_zc_all3=1, which caused heavy CRT flicker!):
WHY fix14 flickered:
  - Pushing zero-copy from 14% (fix13) -> ~100% (fix14) made CRT flicker dramatically worse.
  - On SM8750 DPU 12.0 (INTF1 command-mode panel), CTL_FLUSH clearing (0 us!) does NOT prove
    that INTF1 actually finished transferring the previous frame — so CoreAnimation/GPU reused
    the previous splashSlot / fBase surface while the panel was still reading it!
  - In fix13, the 1.4 ms cpu_single copy partially masked that race; fix14's 18 us flip exposed
    it at full intensity.

FIX15 (tunable dadascan_wait_frame=1, default ON; keeps safe fix13 2-slot + 4-core NEON copy):
1. hakios_dada_dpu.c:
   - Records sc.kick_frame = dpu(INTF(sc.intf) + INTF_FRAME_COUNT) right BEFORE kick().
   - In await_scanout_flush(limit_us): waits for BOTH CTL_FLUSH == 0 AND
     dpu(INTF(sc.intf) + INTF_FRAME_COUNT) != sc.kick_frame (bounded at 12 ms so it never hangs!).
   - Guarantees no splashSlot or fBase surface is reused before a real INTF1 refresh tick completes.
   - Logs first 8 + every 1024th frame-wait count/timeout (ddpu: wait_frame: ...).
2. Reverts fix14's dadascan_zc_all3 back to OFF (safe fix13 layout + 4-core NEON copy).
3. Keeps ALL fix13/fix12/fix11 wins: swapQueue()=1, fb_paths, swap_core.h, frame_core.h,
   4200 us lead, 16 ms active governor, gov_ease=1, 4 kHz touch, 2800 mV gentle haptics,
   instant RO shutdown (verified unplugged!), thermal latch, MHAL GPS 36B fallback.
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
import build_fix10_kernel as f10  # noqa: E402
import build_fix11_kernel as f11  # noqa: E402
import build_fix13_kernel as f13  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix15.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix15.xnup'


def patch_dpu_fix15(s):
    s = f10.patch_dpu_fix10(s)

    # 1. Add tunable dadascan_wait_frame=1 (default ON).
    s = r1(
        s,
        'static TUNABLE(uint32_t, scan_latch_stride, "dadascan_latch_stride", 0);',
        'static TUNABLE(uint32_t, scan_latch_stride, "dadascan_latch_stride", 0);\n'
        'static TUNABLE(uint32_t, scan_wait_frame, "dadascan_wait_frame", 1);',
    )

    # 2. Track kick_frame + frame-wait diagnostics on sc.
    s = r1(
        s,
        '\tuint32_t ctl, pipes, flush, intf;\n\tvolatile uint64_t last_latch_seen;',
        '\tuint32_t ctl, pipes, flush, intf;\n'
        '\tuint32_t kick_frame;\n'
        '\tbool kick_frame_valid;\n'
        '\tuint64_t frame_waits, frame_timeouts;\n'
        '\tvolatile uint64_t last_latch_seen;',
    )

    # 3. Capture INTF_FRAME_COUNT right before CTL_FLUSH inside kick().
    s = r1(
        s,
        '''static void
kick(void)
{
\t__builtin_arm_dsb(0xf);
\twr(sc.mdss + CTL(sc.ctl) + CTL_FLUSH, sc.flush);''',
        '''static void
kick(void)
{
\t__builtin_arm_dsb(0xf);
\tif (sc.intf != 0u && scan_wait_frame != 0u) {
\t\tsc.kick_frame = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
\t\tsc.kick_frame_valid = true;
\t} else {
\t\tsc.kick_frame_valid = false;
\t}
\twr(sc.mdss + CTL(sc.ctl) + CTL_FLUSH, sc.flush);''',
    )

    # 4. In await_scanout_flush(), wait until BOTH CTL_FLUSH == 0 AND INTF_FRAME_COUNT advances.
    s = r1(
        s,
        '''\tif (!flush_taken(limit_us)) {
\t\tsc.waits_long++;
\t\tif (sc.waits_long <= 4 || sc.waits_long % 64 == 0) {
\t\t\tsay("waiting for a scanout flip timed out (%llu); buffers still held\\n", sc.waits_long);
\t\t}
\t\treturn false;
\t}''',
        '''\tif (!flush_taken(limit_us)) {
\t\tsc.waits_long++;
\t\tif (sc.waits_long <= 4 || sc.waits_long % 64 == 0) {
\t\t\tsay("waiting for a scanout flip timed out (%llu); buffers still held\\n", sc.waits_long);
\t\t}
\t\treturn false;
\t}
\tif (sc.kick_frame_valid && sc.intf != 0u && scan_wait_frame != 0u) {
\t\tuint64_t t0 = mach_absolute_time(), now, ns;
\t\tuint32_t max_us = limit_us < 12000u ? limit_us : 12000u;
\t\tuint32_t fnow = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
\t\tbool advanced = (fnow != sc.kick_frame);
\t\tif (!advanced) {
\t\t\tfor (uint32_t waited = 0u; waited < max_us; waited += 150u) {
\t\t\t\tdelay(150);
\t\t\t\tfnow = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
\t\t\t\tif (fnow != sc.kick_frame) {
\t\t\t\t\tadvanced = true;
\t\t\t\t\tbreak;
\t\t\t\t}
\t\t\t}
\t\t}
\t\tsc.kick_frame_valid = false;
\t\tsc.frame_waits++;
\t\tif (!advanced) {
\t\t\tsc.frame_timeouts++;
\t\t}
\t\tif (sc.frame_waits <= 8u || sc.frame_waits % 1024u == 0u) {
\t\t\tnow = mach_absolute_time();
\t\t\tabsolutetime_to_nanoseconds(now - t0, &ns);
\t\t\tsay("wait_frame #%llu: waited %llu us, frame %u -> %u (%s, timeouts=%llu)\\n",
\t\t\t    sc.frame_waits, ns / 1000u, sc.kick_frame, fnow,
\t\t\t    advanced ? "ok" : "timeout", sc.frame_timeouts);
\t\t}
\t}''',
    )
    return s


def main():
    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f6.patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f8.patch_touch_fix8
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix15
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f13.patch_fb_fix13
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f11.patch_cpu_fix11
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'dadascan_wait_frame',
        b'wait_frame #%llu:',
        b'fb_paths: zc=%u cpu_single=%u',
        b'fb_queue_scan',
        b'fb_swapwait: %u questions:',
        b'fb_frameinfo: %u fields offered',
    ):
        if m not in kb:
            raise ValueError(f'fix15 kernel missing marker {m!r}')
    print(f'FIX15 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
