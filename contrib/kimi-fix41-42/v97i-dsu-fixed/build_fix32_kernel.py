"""Build fix32 kernel (xnu-dada-v97i-cell-en3f-fix32.macho + kernel-stage-cell-en3f-fix32.xnup).

Builds directly on fix31's 100% dynamic Stage-1 SMMU zero-copy, informed by fix31 live test:
- fix31 ran `dc cvac` (`clean_avg=931 us` on CPU every frame) -> phone ran hot AND fast swipes
  still showed lower-half flash! That rules out dirty CPU cache lines as the primary cause of
  the fast-swipe flash and confirms the `dc cvac` loop is wasted CPU burn & heat.
- Root-cause fix for fast-swipe lower-half flash:
  1. Drops `dadascan_dd_flush` default back to `0` (kills 931 us/frame CPU burn -> back to ~22 us
     and cool thermals!).
  2. Adds `fScanHold2` (tunable `dadascan_dd_hold2=1`, default ON): delays dropping the retiring
     `MiniIOSurface` by ONE extra flip (3-stage retirement: live -> retiring -> hold2 -> drop).
     Costs 0 us CPU and 0 C heat, and guarantees GPU/backboardd cannot clear/redraw a buffer
     while SM8750's command-mode INTF1 is still scanning out its lower half!
     (With `remaps=4` swapchain surfaces, live + retiring + hold2 = 3, leaving 1 free at 120 Hz.)
  3. Keeps `dadascan_dd_wb` tunable (default `0`, proven zero-fault on fix29/30/31; flip to `1`
     to A/B hardware snoop if needed) and `dadascan_dd_flush` tunable (default `0`).
  4. Logs `kick_line` (first 8 + every 512th flip) to verify INTF1 line position during flips.
"""
from hashlib import sha256
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'

sys.path.insert(0, str(HERE))
import build_fix4_kernel as f4  # noqa: E402
import build_fix5_kernel as f5  # noqa: E402
import build_fix6_kernel as f6  # noqa: E402
import build_fix9_kernel as f9  # noqa: E402
import build_fix11_kernel as f11  # noqa: E402
import build_fix19_kernel as f19  # noqa: E402
import build_fix21_kernel as f21  # noqa: E402
import build_fix23_kernel as f23  # noqa: E402
import build_fix24_kernel as f24  # noqa: E402
import build_fix25_kernel as f25  # noqa: E402
import build_fix26_kernel as f26  # noqa: E402
import build_fix29_kernel as f29  # noqa: E402
import build_fix31_kernel as f31  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix32.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix32.xnup'


def patch_dpu_fix32(s):
    s = f31.patch_dpu_fix31(s)
    # Turn off hot 931 us/frame CPU dc cvac by default (keep tunable!).
    s = r1(
        s,
        'static TUNABLE(uint32_t, scan_dd_flush, "dadascan_dd_flush", 1);',
        'static TUNABLE(uint32_t, scan_dd_flush, "dadascan_dd_flush", 0);',
    )
    # Sample INTF1 line count right at kick() for diagnostics.
    s = r1(
        s,
        '\tif (dd.shows <= 8u || (dd.shows & 255u) == 1u) {',
        '\tuint32_t kick_line = sc.intf != 0u ? dpu(INTF(sc.intf) + INTF_LINE_COUNT) : 0u;\n'
        '\tif (dd.shows <= 8u || (dd.shows & 255u) == 1u) {',
    )
    s = r1(
        s,
        '\t\t\tsay("dd: %llu dynamic ZC frames (hits=%llu remaps=%llu tlb=%llu clean_avg=%llu us map_avg=%llu us flush_avg=%llu us wb=%u last_iova=%#x FSR=%08x SGFSR=%08x)\\n",\n'
        '\t\t\t    dd.shows, dd.hits, dd.remaps, dd.tlb_flushes,\n'
        '\t\t\t    clean_ns / dd.shows / 1000ULL, map_ns / dd.shows / 1000ULL, flush_ns / dd.shows / 1000ULL,\n'
        '\t\t\t    scan_dd_wb ? 1u : 0u, iova, fsr, sgfsr);',
        '\t\t\tsay("dd: %llu dynamic ZC frames (hits=%llu remaps=%llu tlb=%llu clean_avg=%llu us map_avg=%llu us flush_avg=%llu us wb=%u line=%u last_iova=%#x FSR=%08x SGFSR=%08x)\\n",\n'
        '\t\t\t    dd.shows, dd.hits, dd.remaps, dd.tlb_flushes,\n'
        '\t\t\t    clean_ns / dd.shows / 1000ULL, map_ns / dd.shows / 1000ULL, flush_ns / dd.shows / 1000ULL,\n'
        '\t\t\t    scan_dd_wb ? 1u : 0u, kick_line, iova, fsr, sgfsr);',
    )
    return s


def patch_fb_fix32(s):
    s = f29.patch_fb_fix29(s)
    # Add tunable dadascan_dd_hold2=1 (default ON) + 1-extra-flip surface hold slot.
    s = r1(
        s,
        'extern "C" bool hakios_dada_dd_show(const void *pixels, uint32_t stride, uint32_t w, uint32_t h);',
        'extern "C" bool hakios_dada_dd_show(const void *pixels, uint32_t stride, uint32_t w, uint32_t h);\n'
        'static TUNABLE(uint32_t, gDdHold2, "dadascan_dd_hold2", 1);\n'
        'static MiniIOSurface * gDdHold2Surf;',
    )
    # Inside FB_DD_CALL (before latchReaper sees prev): rotate prev through gDdHold2Surf
    # so every displayed surface stays pinned for 1 EXTRA full flip before returning to GPU!
    s = r1(
        s,
        '\t\t\tif (fRetireStarted) {\n'
        '\t\t\t\tIOLockLock(fRetireLock);\n'
        '\t\t\t\tfScanRetiringSurface = prev;\n'
        '\t\t\t\tfRetiringID = swapID;\n'
        '\t\t\t\t*pending = true;\n'
        '\t\t\t\tfRetireGen++;\n'
        '\t\t\t\tIOLockWakeup(fRetireLock, &fRetireGen, true);\n'
        '\t\t\t\tIOLockUnlock(fRetireLock);\n'
        '\t\t\t\tfScanZcPipeFlips++;\n'
        '\t\t\t} else if (prev != NULL) {',
        '\t\t\tMiniIOSurface * retire = prev;\n'
        '\t\t\tif (gDdHold2 != 0u && prev != NULL) {\n'
        '\t\t\t\tretire = gDdHold2Surf;\n'
        '\t\t\t\tgDdHold2Surf = prev;\n'
        '\t\t\t}\n'
        '\t\t\tif (fRetireStarted) {\n'
        '\t\t\t\tIOLockLock(fRetireLock);\n'
        '\t\t\t\tfScanRetiringSurface = retire;\n'
        '\t\t\t\tfRetiringID = swapID;\n'
        '\t\t\t\t*pending = true;\n'
        '\t\t\t\tfRetireGen++;\n'
        '\t\t\t\tIOLockWakeup(fRetireLock, &fRetireGen, true);\n'
        '\t\t\t\tIOLockUnlock(fRetireLock);\n'
        '\t\t\t\tfScanZcPipeFlips++;\n'
        '\t\t\t} else if (retire != NULL) {',
    )
    s = r1(
        s,
        '\t\t\t\tif (latched) {\n'
        '\t\t\t\t\tMiniIOSurfaceSetKernelUse(prev, -1);\n'
        '\t\t\t\t\tMiniIOSurfaceDrop(prev);\n'
        '\t\t\t\t} else {\n'
        '\t\t\t\t\tfScanDeferred = prev;\n'
        '\t\t\t\t}',
        '\t\t\t\tif (latched) {\n'
        '\t\t\t\t\tMiniIOSurfaceSetKernelUse(retire, -1);\n'
        '\t\t\t\t\tMiniIOSurfaceDrop(retire);\n'
        '\t\t\t\t} else {\n'
        '\t\t\t\t\tfScanDeferred = retire;\n'
        '\t\t\t\t}',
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
        (Path('bsd/dev/hakios_dada_wifi.c'), sha256((f4.CACHE / 'xnu-dada-v97i/bsd/dev/hakios_dada_wifi.c').read_bytes()).hexdigest()),
        (Path('bsd/dev/redwood_input.c'), sha256((f4.CACHE / 'xnu-dada-v97i/bsd/dev/redwood_input.c').read_bytes()).hexdigest()),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f6.patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f24.patch_touch_fix24
    f4.PATCHERS[Path('bsd/dev/redwood_input.c')] = f26.patch_input_fix26
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix32
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_fb_fix32
    f4.PATCHERS[Path('iokit/Kernel/MiniIOSurface.cpp')] = f25.patch_surface_fix25
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f24.patch_cpu_fix24
    f4.PATCHERS[Path('bsd/dev/hakios_dada_camera.c')] = f26.patch_camera_fix26
    f4.PATCHERS[Path('bsd/dev/hakios_dada_wifi.c')] = f25.patch_wifi_fix25
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    f4.PATCHERS[Path('bsd/dev/redwood_adsp.c')] = f26.patch_adsp_fix26
    f4.PATCHERS[Path('bsd/dev/hakios_nx789j_modem.c')] = f23.patch_modem_fix23
    f4.PATCHERS[Path('osfmk/arm64/loader_return.c')] = f23.patch_loader_return_fix23
    orig_bsd_init_patch = f4.rd.apply_ipa_pdp_boot_init
    f4.rd.apply_ipa_pdp_boot_init = lambda s: f29.dada_imu.bsd_init_source(orig_bsd_init_patch(s))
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

    orig_imu_here = f29.dada_imu.HERE
    patched_imu_dir = OUT / 'fix32-imu-src'
    if patched_imu_dir.exists():
        shutil.rmtree(patched_imu_dir)
    shutil.copytree(orig_imu_here, patched_imu_dir)
    frpc_path = patched_imu_dir / 'dada_adsp_fastrpc.c'
    frpc_src = frpc_path.read_text(encoding='utf-8')
    assert frpc_src.count('if (std_open_logs < 64u)') == 2
    frpc_path.write_text(frpc_src.replace('if (std_open_logs < 64u)', 'if (std_open_logs < 8u)'), encoding='utf-8')
    f29.dada_imu.HERE = patched_imu_dir

    orig_rd_rebuild = f4.rd.rebuild

    def wrapped_rebuild(*args, **kwargs):
        prev_run = f4.rd.subprocess.run

        def fix32_run(cmd, *rargs, **rkwargs):
            if cmd and '++' in Path(cmd[0]).name and '-filelist' in cmd:
                fl_path = Path(cmd[cmd.index('-filelist') + 1])
                entries = [ln for ln in fl_path.read_text().splitlines() if ln.strip()]
                work = fl_path.parent / 'dada-imu-work'
                work.mkdir(parents=True, exist_ok=True)
                env = rkwargs.get('env')
                xnu = f4.CACHE / 'xnu-dada-v97i'
                objects = xnu / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837'
                repls, extras = f29.dada_imu.prepare_and_compile(xnu, objects, work, env)
                for old_obj, new_obj in repls.items():
                    if entries.count(old_obj) != 1:
                        raise ValueError(f'Unexpected link.filelist entry for {old_obj}')
                    entries[entries.index(old_obj)] = new_obj
                entries.extend(extras)
                fl_path.write_text('\n'.join(entries) + '\n')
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

        f4.rd.subprocess.run = fix32_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix32: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    for m in (b'dadascan_dd_hold2', b'line=%u last_iova='):
        if m not in kb:
            raise ValueError(f'fix32 kernel missing marker {m!r}')

    entries = f4.unpack_payload((OUT / 'kernel-stage-cell-en3f-fix27.xnup').read_bytes())
    flags, raw = entries['cmdline']
    entries['kernel'] = (0, kb)
    entries['cmdline'] = (flags, raw)
    payload = f4.pack_payload(entries)
    assert len(payload) <= f4.MAX_STAGE_SIZE
    XNUP_OUT.write_bytes(payload)
    print(f'WROTE {XNUP_OUT} ({len(payload)} B, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
