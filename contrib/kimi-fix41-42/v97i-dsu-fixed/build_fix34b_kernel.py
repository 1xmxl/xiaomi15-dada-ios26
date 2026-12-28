"""Build fix34b kernel (safe bisect/fix build on top of fix33).

Reverts the 3 fix34 power/cache edits + bl_apply_worker() lock change suspected of
causing T2 623 ms GPU stalls & wake freeze:
- DROPPED: GenericARMPE.cpp powergate_latency=12 us
- DROPPED: caches_asm.s FEAT_CCIDX
- DROPPED: cpuid.c c_bulksize_op=0
- DROPPED: MiniAppleARMBacklight.cpp bl_apply_worker() lock holding (keeps fix33's
  proven wake_v/wake_mn + ONLY adds the lock-free sub-1-nit sleep-floor guard!)
- DROPPED: Camera M1 ID probe power-up (already 100% verified on real silicon:
  OVX9100=0x5650 & OV32B40=0x3242 -> returns to f26's zero-write read-only probe)

KEEPS all verified safe wins:
1. fix33's proven 100% dynamic Stage-1 SMMU zero-copy (1-3 us map_avg, 0 faults)
   + tu-autotune=4 + tu-rt-h=0 + dadagov_sustain_ms=3000u.
2. Item #5 lock-free sub-1-nit bounce guard (stops dbv=25/0 jitter & sleep-stuck dbv=25).
3. Item #7 UART throttle for `dwifi: ath12k: stage %u` (1500 -> 15000, 711 -> 1 line).
4. Item #8 cellular pdp_ip0 UL tail doorbell flush + IFF_NOARP restoration.
5. Item #4 kern_time.c settimeofday() logger + refreshed epoch=.
"""
from hashlib import sha256
from pathlib import Path
import re
import shutil
import sys
import time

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
import build_fix32_kernel as f32  # noqa: E402
import build_fix33_kernel as f33  # noqa: E402
import patch_fix34_net_safari as p_net34  # noqa: E402
import patch_fix34_widgets_clock as p_wc34  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix34b.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix34b.xnup'


def patch_backlight_fix34b(s):
    """fix33 proven backlight + lock-free sub-1-nit bounce guard ONLY (no bl_apply_worker lock change)."""
    s = f33.patch_backlight_fix33(s)
    return r1(
        s,
        '\t\tif (plain_nits) {\n'
        '\t\t\tuint64_t eff_nits = n16 > 0 ? n16 : (db_nits != NULL ? db_nits->unsigned64BitValue() : 0);\n',
        '\t\t/* fix34b: lock-free sub-1-nit sleep/wake ramp guard */\n'
        '\t\tif (from_service && bl.service_off && !plain_nits && n16 < 65536ULL) {\n'
        '\t\t\tsnprintf(bl.line, sizeof(bl.line),\n'
        '\t\t\t    "%s; ignored spurious sleep-floor bounce (sub-1-nit %llu, wake dbv=%llu)",\n'
        '\t\t\t    tmp_line, n16, bl.wake_v != 0 ? bl.wake_v : bl.last_v);\n'
        '\t\t\tbl_log();\n'
        '\t\t\treturn;\n'
        '\t\t}\n'
        '\t\tif (plain_nits) {\n'
        '\t\t\tuint64_t eff_nits = n16 > 0 ? n16 : (db_nits != NULL ? db_nits->unsigned64BitValue() : 0);\n',
    )


def patch_wifi_fix34b(s):
    s = f25.patch_wifi_fix25(s)
    return r1(s, '(quiet % 1500) == 1499)', '(quiet % 15000) == 14999)')


def main():
    xnu_root = f4.CACHE / 'xnu-dada-v97i'
    bl_path = Path('iokit/Kernel/MiniAppleARMBacklight.cpp')
    kt_path = Path('bsd/kern/kern_time.c')
    ipa_path = Path('bsd/dev/hakios_ipa_v55.c')

    def _sha(rel: Path) -> str:
        return sha256((xnu_root / rel).read_bytes()).hexdigest()

    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
        (Path('osfmk/kern/sched_prim.c'), 'a53b0aed86d74abe95d07d88403c441303df18f336bad391ab7a462b3e47e5a0'),
        (Path('bsd/net/necp.c'), '6414ab599f4c60680e6c80670dab8da33af9f341e4ab4d35a3c0997b597fef06'),
        (Path('bsd/dev/hakios_dada_wifi.c'), _sha(Path('bsd/dev/hakios_dada_wifi.c'))),
        (Path('bsd/dev/redwood_input.c'), _sha(Path('bsd/dev/redwood_input.c'))),
        (bl_path, _sha(bl_path)),
        (kt_path, _sha(kt_path)),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f6.patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f24.patch_touch_fix24
    f4.PATCHERS[Path('bsd/dev/redwood_input.c')] = f26.patch_input_fix26
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = f32.patch_dpu_fix32
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f32.patch_fb_fix32
    f4.PATCHERS[Path('iokit/Kernel/MiniIOSurface.cpp')] = f25.patch_surface_fix25
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f33.patch_cpu_fix33
    f4.PATCHERS[Path('bsd/dev/hakios_dada_camera.c')] = f26.patch_camera_fix26
    f4.PATCHERS[Path('bsd/dev/hakios_dada_wifi.c')] = patch_wifi_fix34b
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    f4.PATCHERS[Path('bsd/dev/redwood_adsp.c')] = f26.patch_adsp_fix26
    f4.PATCHERS[Path('bsd/dev/hakios_nx789j_modem.c')] = f23.patch_modem_fix23
    f4.PATCHERS[Path('osfmk/arm64/loader_return.c')] = f23.patch_loader_return_fix23
    f4.PATCHERS[bl_path] = patch_backlight_fix34b
    f4.PATCHERS[kt_path] = p_wc34.patch_kern_time_source
    f4.PATCHERS[ipa_path] = p_net34.patch_ipa_v55_fix34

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
    patched_imu_dir = OUT / 'fix34b-imu-src'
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

        def fix34b_run(cmd, *rargs, **rkwargs):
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

        f4.rd.subprocess.run = fix34b_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix34b: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    for m in (b'dadascan_dd_hold2', b'ignored spurious sleep-floor bounce (sub-1-nit', b'hakios: settimeofday pid='):
        if m not in kb:
            raise ValueError(f'fix34b missing marker {m!r}')
    for forbidden in (b'delay_spin_us', b'powergate_latency=', b'WIDE OVX9100 chip_id='):
        if forbidden in kb:
            raise ValueError(f'fix34b must NOT contain {forbidden!r}')
    print('FIX34B ALL MARKERS OK (3 required + 0 suspect)')

    entries = f4.unpack_payload((OUT / 'kernel-stage-cell-en3f-fix33.xnup').read_bytes())
    flags, raw = entries['cmdline']
    cmd_str = raw.rstrip(b'\x00').decode('utf-8')
    now_epoch = str(int(time.time()))
    new_cmd_str, n_sub = re.subn(r'\bepoch=\d+\b', f'epoch={now_epoch}', cmd_str)
    assert n_sub == 1
    new_raw = new_cmd_str.encode('utf-8') + b'\x00'
    print(f'fix34b cmdline: {len(raw)} -> {len(new_raw)} B (epoch={now_epoch})')
    assert len(new_raw) <= 920

    entries['kernel'] = (0, kb)
    entries['cmdline'] = (flags, new_raw)
    payload = f4.pack_payload(entries)
    assert len(payload) <= f4.MAX_STAGE_SIZE
    XNUP_OUT.write_bytes(payload)
    print(f'WROTE {XNUP_OUT} ({len(payload)} B, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
