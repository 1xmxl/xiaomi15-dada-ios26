"""Build fix20 kernel (xnu-dada-v97i-cell-en3f-fix20.macho + kernel-stage-cell-en3f-fix20.xnup).

Builds directly on fix19 (preserving ALL fast cold-launch CPU scheduling + fix15 flicker-free
display path + NO dadascan_zc_all3) and adds Step-2 passive thermal & GPU ceiling guardrails:
1. Tightens `profile 1` passive thermal thresholds in `dada_cpu_profile_params()`:
   - `900/830/980` (90/83/98 C) -> `780/720/880` (78/72/88 C).
   - Keeps full 3.07 GHz Perf / 3.53 GHz Prime bursts when cool (< 78 C) so cold app launches
     stay snappy, while preventing cold-boot spikes to 98 C seen in fix19 live logs!
2. Caps GPU ceiling at 900 MHz (matching pandora-ios `gpu8_wake_mhz=902`):
   - Overrides `dada_gpu_max_mhz_resolve_w22()` default unlimited (1100 MHz) -> 900 MHz
     whenever no explicit `dadagpu_mhz=` boot-arg is given.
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
import build_fix19_kernel as f19  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix20.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix20.xnup'


def patch_cpu_fix20(s):
    s = f19.patch_cpu_fix19(s)
    # 1. Tighten profile 1 passive thermal cap: 90/83/98 C -> 78/72/88 C.
    s = r1(
        s,
        '''\t} else if (profile == 1) {
\t\t/* Performance ceiling (snappy UI / heavy apps) */
\t\tout->perf_max_khz = 3072000u;
\t\tout->prime_max_khz = 3532800u;
\t\tout->cpu_hot_dc = MAX(def_hot, 900);
\t\tout->cpu_cool_dc = MAX(def_cool, 830);
\t\tout->cpu_too_hot_dc = MAX(def_too, 980);''',
        '''\t} else if (profile == 1) {
\t\t/* Performance ceiling (snappy UI / heavy apps) + passive thermal guardrail (fix20) */
\t\tout->perf_max_khz = 3072000u;
\t\tout->prime_max_khz = 3532800u;
\t\tout->cpu_hot_dc = 780;
\t\tout->cpu_cool_dc = 720;
\t\tout->cpu_too_hot_dc = 880;''',
    )
    # 2. Enforce 900 MHz GPU default cap (matching pandora-ios gpu8_wake_mhz=902).
    s = r1(
        s,
        '\t\t\tmax_mhz = has_gpu_mhz ? max_mhz : (nx789j ? 1100u : 900u);',
        '\t\t\tmax_mhz = has_gpu_mhz ? max_mhz : 900u;',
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = patch_cpu_fix20
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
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
            raise ValueError(f'fix20 kernel missing marker {m!r}')
    if b'dadascan_zc_all3' in kb:
        raise ValueError('fix20 kernel must NOT contain dadascan_zc_all3')
    print(f'FIX20 cmdline ({len(new_cmd)} B): dadacpu_profile=1 verified (78/72/88 C, GPU cap 900 MHz)')
    print(f'FIX20 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
