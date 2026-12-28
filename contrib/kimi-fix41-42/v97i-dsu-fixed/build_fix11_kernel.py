"""Build fix11 kernel (xnu-dada-v97i-cell-en3f-fix11.macho + kernel-stage-cell-en3f-fix11.xnup).

Builds directly on fix10 (preserving fix10 intact as fallback) aligning strictly to pandora-ios:
1. 17pm (pandora-ios) GPU/CPU scheduler:
   - GPU ceiling: 900 MHz (matches pandora-ios gpu8_wake_mhz=902; idle still drops to 342 MHz).
   - Active governor look interval capped at 16 ms while awake/active (matches gpu8_look_ms=16,
     tracks 120Hz load up and down within 2 frames!).
   - Enables gov_ease.h by default (g_waveb_gov_ease_mode = 1): after 3s without touch, eases
     CPU/GPU down to 70% load / 6 ms frame budget (exact pandora-ios behavior!).
2. Gentle, refined, non-scary Haptics (`震动小一点 关机的震动太吓人了`):
   - vmax_ios_mv: 4500 -> 2800 mV (just above Xiaomi 15 DTBO VMAX_MV=2050 mV!).
   - Boot tap amplitude: 0xa0 -> 0x48 (subtle, quiet startup tap).
   - Restores pandora-ios haptic_feel.h curve (feel_attenuation / 3u).
   - Keeps fix10's fast 6 ms direct_stop() (4x lower latency than 24 ms wait).
3. Keeps ALL fix10 wins: frame_core.h, 150 us flush_taken() latch, 4200 us lead, 4 kHz touch,
   instant RO shutdown (goto force_reboot + 3s/8s guard), thermal latch, MHAL GPS 36B fallback.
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

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix11.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix11.xnup'


def patch_cpu_fix11(s):
    s = f10.patch_cpu_fix10(s)
    # 1. Enable pandora-ios gov_ease.h by default (mode 1: ease after 3s without touch).
    s = r1(
        s,
        'static uint32_t g_waveb_gov_ease_mode;',
        'static uint32_t g_waveb_gov_ease_mode = 1u;',
    )
    # 2. Align active governor look interval to pandora-ios gpu8_look_ms = 16 ms (2 frames @ 120Hz).
    s = r1(
        s,
        '\t\tg_stat_gov_sleep_ms = sleep_ms;',
        '\t\tif (!dark_sleep && !pair97 && sleep_ms > 16u) {\n\t\t\tsleep_ms = 16u;\n\t\t\tleeway_ms = 0u;\n\t\t}\n\t\tg_stat_gov_sleep_ms = sleep_ms;',
    )
    return s


def patch_haptic_fix11(s):
    s = f10.patch_haptic_fix10(s)
    s = r1(s, 'static uint32_t vmax_ios_mv = 4500;', 'static uint32_t vmax_ios_mv = 2800;')
    s = r1(s, 'static uint32_t amplitude = 0xa0;', 'static uint32_t amplitude = 0x48;')
    s = r1(s, 'unsigned qdb = feel_attenuation(strength) / 6u;', 'unsigned qdb = feel_attenuation(strength) / 3u;')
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
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = f10.patch_dpu_fix10
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f10.patch_fb_fix10
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = patch_cpu_fix11
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'fb_frameinfo: %u fields offered',
        b'waveb_diag:',
        b'shutdown_guard armed 3s',
        b'readonly-ramdisk fast path -> force_reboot',
    ):
        if m not in kb:
            raise ValueError(f'fix11 kernel missing marker {m!r}')
    print(f'FIX11 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
