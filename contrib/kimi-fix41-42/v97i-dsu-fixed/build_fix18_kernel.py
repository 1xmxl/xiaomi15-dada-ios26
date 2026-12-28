"""Build fix18 kernel (xnu-dada-v97i-cell-en3f-fix18.macho + kernel-stage-cell-en3f-fix18.xnup).

Builds directly on fix17 (keeping 100% identical flicker-free fix15 display path + fast_pri=37):
1. Switch cmdline `dadacpu_profile=0` -> `dadacpu_profile=1`:
   - In fix17 live logs, BOTH Perf and Prime were slamming flat into the profile-0 caps
     (Perf 2.40 GHz L10/15, Prime 2.25 GHz L5/15 — half speed!) while thermals stayed at
     45-60 C (peak 67.2 C).
   - Profile 1 (hakios_dada_cpu.c:816-822) raises the cool ceiling to Perf 3.07 GHz /
     Prime 3.53 GHz with smooth 90/83/98 C thermal step-down and 95 C backstop.
2. Switch `eff_arg = 2u` -> `eff_arg = 1u` in hakios_dada_cpu.c:
   - Raises touch Stage-1 floor from 1.56/1.96 GHz -> 1.79/2.25 GHz and Stage-2 from
     0.96/1.36 GHz -> 1.15/1.69 GHz (still drops to pure schedutil after 700 ms, and
     still eases down after 3 s idle via gov_ease=1!).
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

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix18.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix18.xnup'


def patch_cpu_fix18(s):
    s = f11.patch_cpu_fix11(s)
    s = r1(s, 'uint32_t eff_arg = 2u;', 'uint32_t eff_arg = 1u;')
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = patch_cpu_fix18
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f16.patch_sched_prim_fix16
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9
    f4.main()

    # Repack XNUP cmdline with dadacpu_profile=1 (without modifying build_fix4_kernel.py).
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
            raise ValueError(f'fix18 kernel missing marker {m!r}')
    if b'dadascan_zc_all3' in kb:
        raise ValueError('fix18 kernel must NOT contain dadascan_zc_all3')
    print(f'FIX18 cmdline ({len(new_cmd)} B): dadacpu_profile=1 verified')
    print(f'FIX18 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
