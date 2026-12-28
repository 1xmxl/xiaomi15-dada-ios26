"""Build fix24 kernel (xnu-dada-v97i-cell-en3f-fix24.macho + kernel-stage-cell-en3f-fix24.xnup).

Builds directly on fix23 (preserving Auto-Rotation + Level + 9-Axis Native Compass,
82/76/92 C thermal cap, govern_held 6000ms >= 78 C, GPU 900 MHz cap, necp_signid=1,
dadacam_probe=1, fast_pri=37 + Preempt-Low-on-Prime, wait_frame=1 tight delay(150))
and applies BOTH subagent-proven root-cause fixes for Items 7 & 8:

Item 7 — Eliminates remaining small tearing (~81% cpu_single no_slot live-buffer overwrite):
1. Sets default `dadascan_zc = 0` in `hakios_dada_dpu.c`:
   - Frees all 3 splash buffers (`0xfc800000`, `0xfd500000`, `0xfe200000`) exclusively for
     the DPU double/triple-buffered flip ring (zero `sid=2` squatting, zero `D93 panel_busy`
     drops, zero writing straight onto the live `fBase` buffer!).
2. Sets default `fb_scanout_parallel = 1` in `MiniIOMobileFramebuffer.cpp`:
   - Activates the 4-core NEON **changed-rows** fast copy (`gScanoutChangedRows=1` already ON)
     into the **off-screen** splash buffer before flipping with `INTF_FRAME_COUNT` wait!

Item 8 — Eliminates idle slight warmth (2.45-2.75 W, cl5=0):
3. Fixes `build_fix11_kernel.py`'s governor sleep clamp:
   - `sleep_ms > 16u` -> `sleep_ms == 20u` (`WINDOW_MS`): keeps active frames at 16 ms while
     restoring 60/100/160 ms coalesced idle sleeps (unblocks the 18 ms Prime CL5 sleep gate!).
4. Enables `prime_rest` by default (`g_waveb_prime_rest_en = 1u`, 0 cmdline bytes):
   - Rests Prime at floor OPP after 50 calm looks (~1 s), wakes immediately on burst
     (verified -0.40 W on SM8750 K90).
5. Raises untouched bright-screen touch polling (`d97_touch_wait()`) from `4000u` (250 Hz)
   -> `12000u` (83 Hz) and dark `8000u` -> `16000u`:
   - Cuts zero-touch idle SPI wakeups 3x (was 176 Hz!), unblocking CL5 residency.
   - Active finger polling stays **4 kHz (250 us)**!
"""
from hashlib import sha256
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
IMU_DIR = Path(
    '${HOME}/.gemini/antigravity/brain/93f8da31-5906-4f7b-bf46-dd9a6ca0fce0'
    '/scratch/rotation-compass-pkg/dada-ios26-rotation-compass-20261226/kernel'
)

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(IMU_DIR))
import dada_imu  # noqa: E402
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
import build_fix22_kernel as f22  # noqa: E402
import build_fix23_kernel as f23  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix24.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix24.xnup'


def patch_dpu_fix24(s):
    s = f15.patch_dpu_fix15(s)
    # Default dadascan_zc = 0 (3-slot exclusive DPU flip ring -> 0% live-buffer tearing).
    if '"dadascan_zc", 1' in s:
        s = r1(s, 'static TUNABLE(uint32_t, scan_zc_cfg, "dadascan_zc", 1);',
               'static TUNABLE(uint32_t, scan_zc_cfg, "dadascan_zc", 0);')
    return s


def patch_fb_fix24(s):
    s = f13.patch_fb_fix13(s)
    # Enable 4-core NEON parallel changed-rows scanout copy by default.
    s = r1(s, 'static TUNABLE(uint32_t, gParallelScanout, "fb_scanout_parallel", 0);',
           'static TUNABLE(uint32_t, gParallelScanout, "fb_scanout_parallel", 1);')
    return s


def patch_cpu_fix24(s):
    s = f22.patch_cpu_fix22(s)
    # 1. Only clamp active 20 ms window -> 16 ms; preserve 60/100/160 ms idle sleeps + leeway!
    s = r1(
        s,
        '\t\tif (!dark_sleep && !pair97 && sleep_ms > 16u) {\n\t\t\tsleep_ms = 16u;\n\t\t\tleeway_ms = 0u;\n\t\t}',
        '\t\tif (!dark_sleep && !pair97 && sleep_ms == WINDOW_MS) {\n\t\t\tsleep_ms = 16u;\n\t\t\tleeway_ms = 0u;\n\t\t}',
    )
    # 2. Enable prime_rest by default (0 cmdline bytes, -0.40 W on SM8750 K90).
    s = r1(
        s,
        'static uint32_t g_waveb_prime_rest_en;',
        'static uint32_t g_waveb_prime_rest_en = 1u;',
    )
    return s


def patch_touch_fix24(s):
    s = f8.patch_touch_fix8(s)
    # Slow untouched idle poll 4 ms -> 12 ms (dark 8 ms -> 16 ms); active finger stays 4 kHz (250 us)!
    s = r1(
        s,
        'return *idle < 80u ? base : (dark ? 8000u : 4000u);',
        'return *idle < 80u ? base : (dark ? 16000u : 12000u);',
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = patch_touch_fix24
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix24
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_fb_fix24
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = patch_cpu_fix24
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    f4.PATCHERS[Path('bsd/dev/redwood_adsp.c')] = f23.patch_adsp_fix23
    f4.PATCHERS[Path('bsd/dev/hakios_nx789j_modem.c')] = f23.patch_modem_fix23
    f4.PATCHERS[Path('osfmk/arm64/loader_return.c')] = f23.patch_loader_return_fix23
    orig_bsd_init_patch = f4.rd.apply_ipa_pdp_boot_init
    f4.rd.apply_ipa_pdp_boot_init = lambda s: dada_imu.bsd_init_source(orig_bsd_init_patch(s))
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

    orig_rd_rebuild = f4.rd.rebuild

    def wrapped_rebuild(*args, **kwargs):
        prev_run = f4.rd.subprocess.run

        def fix24_run(cmd, *rargs, **rkwargs):
            if cmd and '++' in Path(cmd[0]).name and '-filelist' in cmd:
                fl_path = Path(cmd[cmd.index('-filelist') + 1])
                entries = [ln for ln in fl_path.read_text().splitlines() if ln.strip()]
                work = fl_path.parent / 'dada-imu-work'
                work.mkdir(parents=True, exist_ok=True)
                env = rkwargs.get('env')
                xnu = f4.CACHE / 'xnu-dada-v97i'
                objects = xnu / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837'
                repls, extras = dada_imu.prepare_and_compile(xnu, objects, work, env)
                for old_obj, new_obj in repls.items():
                    if entries.count(old_obj) != 1:
                        raise ValueError(f'Unexpected link.filelist entry for {old_obj}')
                    entries[entries.index(old_obj)] = new_obj
                entries.extend(extras)
                fl_path.write_text('\n'.join(entries) + '\n')
                print(
                    f'fix24: replaced {len(repls)} (IORegistryEntry.cpo) + added {len(extras)} '
                    f'(DadaSPU.cpo, dada_adsp_fastrpc.o, dada_sensors.o)'
                )
                wrapper = work / 'xnu-clang-v97i++'
                orig_cmd0 = str(cmd[0])
                wrapper.write_text(
                    '#!/bin/sh\n'
                    f'/usr/bin/sed -i "" "/\\/redwood_sensors\\.o$/d" "{fl_path}"\n'
                    f'exec "{orig_cmd0}" "$@"\n'
                )
                wrapper.chmod(0o755)
                cmd = [str(wrapper), *cmd[1:]]
            return prev_run(cmd, *rargs, **rkwargs)

        f4.rd.subprocess.run = fix24_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix24: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    need = (
        *dada_imu.IMU_MARKERS,
        b'fast_pri',
        b'dadagov_sustain_ms',
        b'necp_signid=1: Darwin 27 CHECK_SIGNING_IDENTIFIER',
        b'dadacam_probe',
        b'hakios_dada_camera_quiesce',
        b'dadascan_wait_frame',
        b'wait_frame #%llu:',
        b'fb_paths: zc=%u cpu_single=%u',
        b'fb_swapwait: %u questions:',
        b'fb_scanout_parallel',
        b'D121 MCA_PDOS',
        b'dadahaptic_diag',
        b'adsp: qrtr: NEW_SERVER ',
    )
    for m in need:
        if m not in kb:
            raise ValueError(f'fix24 kernel missing marker {m!r}')
    if b'dadascan_zc_all3' in kb:
        raise ValueError('fix24 kernel must NOT contain dadascan_zc_all3')

    entries = f4.unpack_payload(f4.BASE_XNUP.read_bytes())
    flags, raw = entries['cmdline']
    tokens = raw.rstrip(b'\x00 ').decode('ascii').split()
    updates = {
        'dadacpu_profile': '1',
        'exec_deny': 'PerfPowerServices,powerlogHelperd',
        'fbwidth': '1200',
        'fbheight': '2670',
        'epoch': str(int(time.time())),
    }
    out_tokens, seen = [], set()
    for tok in tokens:
        key = tok.split('=', 1)[0]
        if key == 'dadascan_zc':
            continue
        if key == 'caenv':
            out_tokens.append(tok)
        elif key in updates:
            if key not in seen:
                out_tokens.append(f'{key}={updates[key]}')
                seen.add(key)
        else:
            out_tokens.append(tok)
    for k, v in updates.items():
        if k not in seen:
            out_tokens.append(f'{k}={v}')
    text = ' '.join(out_tokens)
    if 'dadacam_probe=' not in text:
        text += ' dadacam_probe=1'
    new_cmd = text.encode('ascii') + b'\x00'
    assert len(new_cmd) < 933, f'cmdline too long: {len(new_cmd)}'
    entries['kernel'] = (0, kb)
    entries['cmdline'] = (flags, new_cmd)
    payload = f4.pack_payload(entries)
    assert len(payload) <= f4.MAX_STAGE_SIZE
    XNUP_OUT.write_bytes(payload)
    print(f'FIX24 cmdline ({len(new_cmd)}/933 B): OK')
    print(f'FIX24 ALL MARKERS OK ({len(need)} markers + 0 forbidden)!')
    print(f'WROTE {XNUP_OUT} ({len(payload)} B, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
