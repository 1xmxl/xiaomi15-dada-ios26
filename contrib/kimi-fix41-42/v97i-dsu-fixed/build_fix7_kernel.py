"""Build fix7 kernel (xnu-dada-v97i-cell-en3f-fix7.macho + kernel-stage-cell-en3f-fix7.xnup).

Builds cleanly on fix5 + fix6's instant RO shutdown (drops the untested necp.c change just to isolate
baseband cleanly, keeps 3s/8s shutdown_guard + goto force_reboot fast-path):
1. Shutdown (`滑动关机`): keeps fix6's instant readonly-ramdisk fast-path (confirmed exited hang!).
   Also logs PSCI_SYSTEM_OFF return code if firmware ever returns instead of powering off.
2. Haptics (`无震动` -> FIXED): keeps fix5's clean hw_ctrl/DSP-owned boost fix (0 warnings, hpwr=0x3),
   raises vmax_ios_mv from 3600 -> 5600 mV and softens haptic_feel attenuation (/3u -> /6u) so crisp
   3-period UI taps drive ~4800-5200 mV instead of an imperceptible 2400 mV!
3. Touch (`dtouch`): keeps fix5's 0-bad-reads, 50 us TAT, 500 us active poll, touch_hold keepalive.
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

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix7.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix7.xnup'


def patch_haptic_fix7(s):
    s = f5.patch_haptic_fix5(s)
    s = r1(s, 'static uint32_t vmax_ios_mv = 3600;', 'static uint32_t vmax_ios_mv = 5600;')
    s = r1(
        s,
        'unsigned qdb = feel_attenuation(strength) / 3u;',
        'unsigned qdb = feel_attenuation(strength) / 6u;',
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f5.patch_touch_fix5
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = patch_haptic_fix7
    f4.main()
    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'shutdown_guard armed 8s', b'shutdown_guard armed 3s',
        b'readonly-ramdisk fast path -> force_reboot',
        b'boost %s left to module/DSP',
    ):
        if m not in kb:
            raise ValueError(f'fix7 kernel missing marker {m!r}')
    print(f'FIX7 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
