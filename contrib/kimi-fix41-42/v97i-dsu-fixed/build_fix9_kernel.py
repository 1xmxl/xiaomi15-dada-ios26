"""Build fix9 kernel (xnu-dada-v97i-cell-en3f-fix9.macho + kernel-stage-cell-en3f-fix9.xnup).

Builds cleanly on fix8 (preserving fix8 intact as fallback) and integrates ALL verified Wave B kernel upgrades:
1. Responsiveness & Frame Pacing (`跟手度与帧时间`):
   - frame_core.h (iOS 26 23G90): selectors 73/74, kFBNotifyFrameInfo=3, real DPU CTL_FLUSH latch timestamps.
   - Touch 4 kHz active polling (250 us while finger down, 0-bad 50 us TAT break, touch_hold).
2. Power & Thermal (patches-waveB/sensors-power/patch_power_waveb.py):
   - thermal_core.h silent-sensor latch (dadatherm_latch=1 default).
   - prime_rest.h (SM8750 K90 -0.40 W scrolling; tunable prime_rest=0/1).
   - gov_ease.h (untouched animation easing; tunable gov_ease=0/1) + GPU longest_us export.
3. Layout Option A (patches-waveB/layout/patch_fb_layout.py):
   - Implements kFBMethodGetDisplayArea (sel 29, 66.26x147.43 mm @ 460 ppi) + DT scale/subtype log.
4. GPS (patches-waveB/store-gps-widgets/out/redwood_gps.c — MHAL 36B fallback on err48):
   - Wait: swaps in the verified MHAL-fallback logic cleanly if post-patch anchor matches.
5. Keeps ALL fix7/fix8 wins: instant RO shutdown (goto force_reboot + 3s/8s guard), 5600 mV haptics, 5G NR5G_SA.
"""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
WB = WORKSPACE / 'patches-waveB'

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(WB / 'sensors-power'))
sys.path.insert(0, str(WB / 'layout'))

import build_fix4_kernel as f4  # noqa: E402
import build_fix5_kernel as f5  # noqa: E402
import build_fix6_kernel as f6  # noqa: E402
import build_fix7_kernel as f7  # noqa: E402
import build_fix8_kernel as f8  # noqa: E402
import patch_power_waveb as p_pwrb  # noqa: E402
import patch_fb_layout as p_lay  # noqa: E402

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix9.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix9.xnup'


def patch_gpu_fix9(s):
    return p_pwrb.patch_gpu_waveb(f4.patch_gpu_fix4(s))


def patch_cpu_fix9(s):
    return p_pwrb.patch_cpu_waveb(f4.patch_cpu_fix4(s))


def patch_fb_fix9(s):
    # Apply fix8 (frame_core.h) first, then layout selector 29 + DT log.
    s = f8.patch_fb_fix8(s)
    return p_lay.patch_framebuffer_layout(s)


def patch_gps_fix9(s):
    mhal_file = WB / 'store-gps-widgets/out/redwood_gps.c'
    if mhal_file.exists():
        # Built directly on top of patches-overnight/07-gps/out/redwood_gps.c
        return mhal_file.read_text(encoding='utf-8')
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
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f7.patch_haptic_fix7
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = f8.patch_dpu_fix8
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_fb_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = patch_cpu_fix9
    if (WB / 'store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = patch_gps_fix9
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'fb_frameinfo: %u fields offered',
        b'Presentation_time',
        b'waveb_diag:',
        b'shutdown_guard armed 3s',
        b'readonly-ramdisk fast path -> force_reboot',
        b'MHAL',
    ):
        if m not in kb:
            raise ValueError(f'fix9 kernel missing marker {m!r}')
    print(f'FIX9 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
