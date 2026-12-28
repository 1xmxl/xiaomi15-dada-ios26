"""Build fix31 kernel (xnu-dada-v97i-cell-en3f-fix31.macho + kernel-stage-cell-en3f-fix31.xnup).

Builds directly on fix30's 22-26 us 100% dynamic Stage-1 SMMU zero-copy to fix:
- Occasional lower-half screen flash ("偶尔会下半屏闪一下下")
- Return of intermittent transparent icons ("图标透明又来了")

Root cause:
- `dgpu` reports `hardware IO-coherency self-test: PASS (cached-coherent enabled)`.
- `fix29`/`fix30` mapped `0x40000000..0x45ffffff` as `DD_ATTR_NC` (`MAIR0[0]=0x44`,
  non-cacheable) and skipped cache clean whenever `s->drawn != 0`.
- Unflushed dirty lines in CPU/coherent LLC cache (fresh lower-half tiles or icon sprites)
  are bypassed by a non-cacheable DPU read, producing stale-DRAM flashes and transparent
  icon patches (which never occurred on fix27's CPU-cached memcpy).

Fix31 adds two clean tunables:
- `dadascan_dd_flush=1` (default ON): runs `dc cvac` (clean to PoC, never invalidate) on
  the frame pixels right before DPU scanout, mathematically guaranteeing DPU sees 100% of
  dirty CPU and coherent-GPU writes even if SM8750 MDSS is non-coherent.
- `dadascan_dd_wb=0` (default OFF; opt-in A/B): switches dynamic ZC PTEs to `MAIR0[1]=0xff`
  (Normal WB, ISH, AP=RW) to test hardware cache snooping at zero clean overhead.
- Also adds `AP[2:1]=01` (`1ULL << 6`) to `DD_ATTR_NC` matching pandora-ios.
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
import build_fix30_kernel as f30  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix31.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix31.xnup'


def patch_dpu_fix31(s):
    s = f30.patch_dpu_fix30(s)
    s = r1(
        s,
        'static TUNABLE(uint32_t, scan_dd_cfg, "dadascan_dd", 1);',
        'static TUNABLE(uint32_t, scan_dd_cfg, "dadascan_dd", 1);\n'
        'static TUNABLE(uint32_t, scan_dd_wb, "dadascan_dd_wb", 0);\n'
        'static TUNABLE(uint32_t, scan_dd_flush, "dadascan_dd_flush", 1);',
    )
    s = r1(
        s,
        '#define DD_ATTR_NC        ((1ULL << 10) | (3ULL << 8) | (0ULL << 2)) /* AF | ISH | MAIR0[0]=NC */',
        '#define DD_ATTR_NC        ((1ULL << 10) | (3ULL << 8) | (1ULL << 6) | (0ULL << 2)) /* AF | ISH | AP=RW | MAIR0[0]=NC */\n'
        '#define DD_ATTR_WB        ((1ULL << 10) | (3ULL << 8) | (1ULL << 6) | (1ULL << 2)) /* AF | ISH | AP=RW | MAIR0[1]=WB */',
    )
    s = r1(
        s,
        '\tuint64_t map_ticks, flush_ticks;\n\tuint32_t last_iova;',
        '\tuint64_t map_ticks, flush_ticks, clean_ticks;\n\tuint32_t last_iova;',
    )
    s = r1(
        s,
        '\tsay("dd: READY! 6-slot dynamic SMMU zero-copy ON (cb=%u, IOVA %#llx..%#llx, sctlr=%08x, FSR=%08x, frames=+%u)\\n",\n'
        '\t    DD_CB, (unsigned long long)DD_IOVA_BASE,\n'
        '\t    (unsigned long long)(DD_IOVA_BASE + (uint64_t)DD_SLOTS * DD_SLOT_BYTES),\n'
        '\t    rb_sctlr, fsr, f1 - f0);',
        '\tsay("dd: READY! 6-slot dynamic SMMU zero-copy ON (cb=%u, wb=%u, flush=%u, IOVA %#llx..%#llx, sctlr=%08x, FSR=%08x, frames=+%u)\\n",\n'
        '\t    DD_CB, scan_dd_wb ? 1u : 0u, scan_dd_flush ? 1u : 0u, (unsigned long long)DD_IOVA_BASE,\n'
        '\t    (unsigned long long)(DD_IOVA_BASE + (uint64_t)DD_SLOTS * DD_SLOT_BYTES),\n'
        '\t    rb_sctlr, fsr, f1 - f0);',
    )
    s = r1(
        s,
        '\t\tuint64_t want = pa_pg | DD_ATTR_NC | 3ULL;',
        '\t\tuint64_t want = pa_pg | (scan_dd_wb ? DD_ATTR_WB : DD_ATTR_NC) | 3ULL;',
    )
    s = r1(
        s,
        '\tuint32_t bytes = stride * h;\n'
        '\tuint64_t t0 = mach_absolute_time();',
        '\tuint32_t bytes = stride * h;\n'
        '\tif (scan_dd_flush && !scan_dd_wb) {\n'
        '\t\tuint64_t tc0 = mach_absolute_time();\n'
        '\t\tdd_clean(pixels, bytes);\n'
        '\t\tdd.clean_ticks += mach_absolute_time() - tc0;\n'
        '\t}\n'
        '\tuint64_t t0 = mach_absolute_time();',
    )
    s = r1(
        s,
        '\t\tif (dd.shows == 1u || (dd.shows & 511u) == 1u) {\n'
        '\t\t\tuint64_t map_ns = 0, flush_ns = 0;\n'
        '\t\t\tabsolutetime_to_nanoseconds(dd.map_ticks, &map_ns);\n'
        '\t\t\tabsolutetime_to_nanoseconds(dd.flush_ticks, &flush_ns);\n'
        '\t\t\tsay("dd: %llu dynamic ZC frames (hits=%llu remaps=%llu tlb=%llu map_avg=%llu us flush_avg=%llu us last_iova=%#x FSR=%08x SGFSR=%08x)\\n",\n'
        '\t\t\t    dd.shows, dd.hits, dd.remaps, dd.tlb_flushes,\n'
        '\t\t\t    map_ns / dd.shows / 1000ULL, flush_ns / dd.shows / 1000ULL,\n'
        '\t\t\t    iova, fsr, sgfsr);\n'
        '\t\t}',
        '\t\tif (dd.shows == 1u || (dd.shows & 511u) == 1u) {\n'
        '\t\t\tuint64_t map_ns = 0, flush_ns = 0, clean_ns = 0;\n'
        '\t\t\tabsolutetime_to_nanoseconds(dd.map_ticks, &map_ns);\n'
        '\t\t\tabsolutetime_to_nanoseconds(dd.flush_ticks, &flush_ns);\n'
        '\t\t\tabsolutetime_to_nanoseconds(dd.clean_ticks, &clean_ns);\n'
        '\t\t\tsay("dd: %llu dynamic ZC frames (hits=%llu remaps=%llu tlb=%llu clean_avg=%llu us map_avg=%llu us flush_avg=%llu us wb=%u last_iova=%#x FSR=%08x SGFSR=%08x)\\n",\n'
        '\t\t\t    dd.shows, dd.hits, dd.remaps, dd.tlb_flushes,\n'
        '\t\t\t    clean_ns / dd.shows / 1000ULL, map_ns / dd.shows / 1000ULL, flush_ns / dd.shows / 1000ULL,\n'
        '\t\t\t    scan_dd_wb ? 1u : 0u, iova, fsr, sgfsr);\n'
        '\t\t}',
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix31
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f29.patch_fb_fix29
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
    patched_imu_dir = OUT / 'fix31-imu-src'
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

        def fix31_run(cmd, *rargs, **rkwargs):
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

        f4.rd.subprocess.run = fix31_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix31: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    for m in (b'dadascan_dd_wb', b'dadascan_dd_flush', b'clean_avg='):
        if m not in kb:
            raise ValueError(f'fix31 kernel missing marker {m!r}')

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
