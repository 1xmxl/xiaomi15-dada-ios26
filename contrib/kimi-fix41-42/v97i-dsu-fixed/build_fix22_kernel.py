"""Build fix22 kernel (xnu-dada-v97i-cell-en3f-fix22.macho + kernel-stage-cell-en3f-fix22.xnup).

Builds directly on fix21 (keeping GPU 900 MHz cap + necp_signid=1 + dadacam_probe=1
+ ALL fix19 fast cold-launch CPU scheduling + fix15 flicker-free display path) and
fixes the brief exit-app hitch reported on fix21:
1. Relaxes `profile 1` passive thermal thresholds from `780/720/880` -> `820/760/920`
   (82/76/92 C — sweet spot between fix19's 98 C spike and fix21's 78 C clamp).
2. Tunes `govern_held_f21()` sustained-peak backoff:
   - Budget: `2000 ms` -> `6000 ms` (`dadagov_sustain_ms=`).
   - Only accumulates/holds when `temp >= 780` (78.0 C), so cool app exits (like 68.8 C
     in fix21's after log!) ALWAYS burst straight to 3.07 / 3.53 GHz with zero hitch.
3. Keeps GPU default ceiling at 900 MHz (77 C peak in fix21!).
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
import build_fix21_kernel as f21  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix22.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix22.xnup'


def patch_cpu_fix22(s):
    s = f21.patch_cpu_fix21(s)
    # 1. Sweet-spot thermal cap: 78/72/88 C -> 82/76/92 C.
    s = r1(
        s,
        '\t\tout->cpu_hot_dc = 780;\n\t\tout->cpu_cool_dc = 720;\n\t\tout->cpu_too_hot_dc = 880;',
        '\t\tout->cpu_hot_dc = 820;\n\t\tout->cpu_cool_dc = 760;\n\t\tout->cpu_too_hot_dc = 920;',
    )
    # 2. govern_held_f21(): budget 2000 -> 6000 ms, and only engage when temp >= 78.0 C.
    s = r1(
        s,
        'static uint32_t g_gov_sustain_ms_f21 = 2000u;',
        'static uint32_t g_gov_sustain_ms_f21 = 6000u;',
    )
    s = r1(
        s,
        '\t\t\t\tif (govern_held_f21(&gburst_f21[d], dom[d].khz[level[d]], sus_khz, busy[d], window_ms, g_gov_sustain_ms_f21)) {',
        '\t\t\t\tif (temp >= 780 && govern_held_f21(&gburst_f21[d], dom[d].khz[level[d]], sus_khz, busy[d], window_ms, g_gov_sustain_ms_f21)) {',
    )
    return s


def main():
    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
        (Path('osfmk/kern/sched_prim.c'), 'a53b0aed86d74abe95d07d88403c441303df18f336bad391ab7a462b3e47e5a0'),
        (Path('bsd/net/necp.c'), '6414ab599f4c60680e6c80670dab8da33af9f341e4ab4d35a3c0997b597fef06'),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f6.patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f8.patch_touch_fix8
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = f15.patch_dpu_fix15
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f13.patch_fb_fix13
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = patch_cpu_fix22
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9

    def patch_necp_c_self_contained(s):
        s = f21.patch_necp_c_fix21(s)
        return r1(
            s,
            'static uint32_t necp_signid_retry = 1;',
            '#ifndef NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER\n'
            '#define NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER 0x08\n'
            '#endif\n'
            '#ifndef NECP_KERNEL_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER\n'
            '#define NECP_KERNEL_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER\n'
            '#endif\n'
            'static uint32_t necp_signid_retry = 1;',
        )
    f4.PATCHERS[Path('bsd/net/necp.c')] = patch_necp_c_self_contained

    f4.main()

    # Repack XNUP cmdline with dadacpu_profile=1 + dadacam_probe=1.
    entries = f4.unpack_payload(XNUP_OUT.read_bytes())
    flags, raw = entries['cmdline']
    text = raw.rstrip(b'\x00 ').decode('ascii')
    if 'dadacpu_profile=0' not in text:
        raise ValueError(f'expected dadacpu_profile=0 in cmdline: {text}')
    new_text = text.replace('dadacpu_profile=0', 'dadacpu_profile=1', 1)
    if 'dadacam_probe=' not in new_text:
        new_text = new_text + ' dadacam_probe=1'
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
        b'dadagov_sustain_ms',
        b'necp_signid=1: Darwin 27 CHECK_SIGNING_IDENTIFIER',
        b'dadacam_probe',
        b'dadascan_wait_frame',
        b'wait_frame #%llu:',
        b'fb_paths: zc=%u cpu_single=%u',
    ):
        if m not in kb:
            raise ValueError(f'fix22 kernel missing marker {m!r}')
    if b'dadascan_zc_all3' in kb:
        raise ValueError('fix22 kernel must NOT contain dadascan_zc_all3')
    print(f'FIX22 cmdline ({len(new_cmd)}/933 B): dadacpu_profile=1 + dadacam_probe=1 verified')
    print(f'FIX22 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
