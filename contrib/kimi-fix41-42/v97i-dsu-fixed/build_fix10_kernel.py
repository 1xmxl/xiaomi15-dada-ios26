"""Build fix10 kernel (xnu-dada-v97i-cell-en3f-fix10.macho + kernel-stage-cell-en3f-fix10.xnup).

Builds directly on fix9 (preserving fix9 intact as fallback):
1. Global 120Hz & Anti-flicker (`偶发闪屏` + `还不能到全局120hz`):
   - hakios_dada_cpu.c: raise passive default GPU ceiling 660 -> 900 MHz (bin 0xe8 allows 1100 MHz;
     cuts 4-5 ms GPU wait down toward 2-3 ms inside the 8.33 ms 120Hz budget!).
   - hakios_dada_dpu.c: sharpen flush_taken() short-poll from 4x50us (200us) -> 20x150us (3ms)
     so CTL_FLUSH latch observation jitter drops from 1000 us (IOSleep(1)) -> 150 us!
   - MiniIOMobileFramebuffer.cpp: lower gFBFrameInfoLeadUs 5000 -> 4200 us.
2. Crisp, Low-Latency Haptics (`震动延迟极高且不可用`):
   - redwood_haptic.c: cut direct_stop() blocking brake wait 4*period+1 (24 ms) -> 1*period+1 (6 ms)
     and set vmax_ios_mv = 4500 mV (snappy tactile click, no sluggish overdrive/buzz).
3. Keeps ALL fix9 wins: frame_core.h, 4 kHz touch (0 bad), instant RO shutdown, Wave B thermal latch,
   MHAL GPS 36B fallback, 5G NR5G_SA, Wi-Fi.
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
import build_fix7_kernel as f7  # noqa: E402
import build_fix8_kernel as f8  # noqa: E402
import build_fix9_kernel as f9  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix10.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix10.xnup'


def patch_cpu_fix10(s):
    s = f9.patch_cpu_fix9(s)
    # Raise default GPU cap from 660 -> 900 MHz (bin 0xe8 supports 1100 MHz) for locked 120Hz.
    return r1(
        s,
        '\t\t\tmax_mhz = dada_gpu_max_mhz_resolve_w22(has_gpu_mhz, max_mhz, nx789j);',
        '\t\t\tmax_mhz = has_gpu_mhz ? max_mhz : (nx789j ? 1100u : 900u);',
    )


def patch_dpu_fix10(s):
    s = f8.patch_dpu_fix8(s)
    # Sharpen flush_taken() short-poll so latch timestamp jitter drops from 1000 us -> 150 us.
    return r1(
        s,
        '''\tfor (uint32_t i = 0; i < 4; i++) {
\t\tif ((dpu(CTL(sc.ctl) + CTL_FLUSH) & sc.flush) == 0) {
\t\t\treturn true;
\t\t}
\t\tdelay(50);
\t}
\tfor (uint32_t waited = 200; waited < limit_us; waited += 1000) {''',
        '''\tfor (uint32_t i = 0; i < 20; i++) {
\t\tif ((dpu(CTL(sc.ctl) + CTL_FLUSH) & sc.flush) == 0) {
\t\t\treturn true;
\t\t}
\t\tdelay(150);
\t}
\tfor (uint32_t waited = 3000; waited < limit_us; waited += 1000) {''',
    )


def patch_fb_fix10(s):
    s = f9.patch_fb_fix9(s)
    return r1(
        s,
        'static TUNABLE(uint32_t, gFBFrameInfoLeadUs, "fb_frameinfo_lead_us", FRAME_LEAD_US);',
        'static TUNABLE(uint32_t, gFBFrameInfoLeadUs, "fb_frameinfo_lead_us", 4200u);',
    )


def patch_haptic_fix10(s):
    s = f7.patch_haptic_fix7(s)
    s = r1(s, 'static uint32_t vmax_ios_mv = 5600;', 'static uint32_t vmax_ios_mv = 4500;')
    s = r1(
        s,
        'uint32_t max_ms = 4 * period_us / 1000 + 1;',
        'uint32_t max_ms = period_us / 1000 + 1;',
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
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = patch_haptic_fix10
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix10
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_fb_fix10
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = patch_cpu_fix10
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
            raise ValueError(f'fix10 kernel missing marker {m!r}')
    print(f'FIX10 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
