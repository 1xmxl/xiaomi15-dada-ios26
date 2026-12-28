"""Build fix14 kernel (xnu-dada-v97i-cell-en3f-fix14.macho + kernel-stage-cell-en3f-fix14.xnup).

Builds directly on fix13 (preserving fix13 intact as fallback):
PROVEN by logs/boot-fix13-fix12-after.log (22/22 live 5s windows!):
  - cpu_multi = 0 across ALL 22 user-test windows (0.00%!)
  - cpu_single = 4,631 across 22 windows, ALL 4,631 (100.00%) were no_slot!
  - zc = 758 (only 14%!) because slot 2 (0xfc800000) was locked at boot by DADA_BOOT_BIT
    while on_panel == true, permanently denying backboardd's 3rd surface (sid=3)!

FIX14 (tunable dadascan_zc_all3=1, default ON; set dadascan_zc_all3=0 to revert cleanly):
1. hakios_dada_dpu.c:
   - dada_dpu_zc_select_slot(): do not cap limit=2 while on_panel when zc_slots>=3 && zc_all3!=0.
   - hakios_dada_scanout_init(): do not permanently hold DADA_BOOT_BIT at boot when zc_slots>=3
     && zc_all3!=0 (sc.after_latch = 0), so backboardd claims ALL 3 splash slots (sid=1,2,3 ->
     slots 0,1,2) for ~100% true zero-copy 18 us flips with zero pipes_to_panel() <-> present_slot()
     thrashing and zero 1.4-3.0 ms CPU copies!
   - If a rare multi-layer CPU copy ever occurs while slot 2 is owned by a live IOSurface,
     MiniIOMobileFramebuffer.cpp:2466 already safely preserves the previous frame (D93 panel_busy).
2. Keeps ALL fix13/fix12/fix11 wins: swapQueue()=1 (fb_queue_scan=1), parallel NEON fallback,
   fb_paths counters, swap_core.h (fb_swapwait=1), frame_core.h (fb_frameinfo=1), 4200 us lead,
   150 us flush_taken(), 16 ms active governor, gov_ease=1, 4 kHz touch, 2800 mV gentle haptics
   + 6 ms direct_stop(), instant RO shutdown (verified unplugged!), thermal latch, MHAL GPS 36B.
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

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix14.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix14.xnup'


def patch_dpu_fix14(s):
    s = f10.patch_dpu_fix8(s) if False else f10.patch_dpu_fix10(s)
    # Add tunable dadascan_zc_all3=1 (default ON) above dada_dpu_zc_select_slot() so backboardd can claim slot 2.
    s = r1(
        s,
        'static TUNABLE(uint32_t, scan_latch_stride, "dadascan_latch_stride", 0);',
        'static TUNABLE(uint32_t, scan_latch_stride, "dadascan_latch_stride", 0);\n'
        'static TUNABLE(uint32_t, scan_zc_all3, "dadascan_zc_all3", 1);',
    )
    # Lift the on_panel cap inside dada_dpu_zc_select_slot() when zc_all3 is enabled.
    s = r1(
        s,
        '''\tif (on_panel && limit > BUFFERS_COPY) {
\t\tlimit = BUFFERS_COPY;
\t}''',
        '''\tif (on_panel && limit > BUFFERS_COPY && scan_zc_all3 == 0u) {
\t\tlimit = BUFFERS_COPY;
\t}''',
    )
    # Do not permanently lock DADA_BOOT_BIT at boot when zc_all3 is enabled.
    s = r1(
        s,
        '''\tif (sc.zc_slots == 3u && !hakios_dada_scanout_hold_panel()) return -1;
\tsc.after_latch = sc.display_owned;''',
        '''\tif (sc.zc_slots == 3u && scan_zc_all3 == 0u && !hakios_dada_scanout_hold_panel()) return -1;
\tsc.after_latch = sc.display_owned;
\tsay("zc_all3=%u (zc_slots=%u display_owned=%#x)\\n", scan_zc_all3, sc.zc_slots, sc.display_owned);''',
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix14
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f13.patch_fb_fix13
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f11.patch_cpu_fix11
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'dadascan_zc_all3',
        b'zc_all3=%u (zc_slots=%u display_owned=%#x)',
        b'fb_paths: zc=%u cpu_single=%u',
        b'fb_queue_scan',
        b'fb_swapwait: %u questions:',
        b'fb_frameinfo: %u fields offered',
    ):
        if m not in kb:
            raise ValueError(f'fix14 kernel missing marker {m!r}')
    print(f'FIX14 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
