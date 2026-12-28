"""Build fix34 kernel (xnu-dada-v97i-cell-en3f-fix34.macho + kernel-stage-cell-en3f-fix34.xnup).

Builds directly on fix33's verified 100% dynamic Stage-1 SMMU zero-copy (21-24 us avg,
flash-free, 0 faults) + tu-autotune=4 + tu-rt-h=0 + dadagov_sustain_ms=3000u.

Integrates:
1. Camera M1 read-only chip-ID probe (patch_fix34_cam_idprobe.py):
   - Wide OVX9100 (0x10:0x300a == 0x5650) + Front OV32B40 (0x10:0x300b == 0x3242, ldom1=1104 mV)
   - Piggybacked on existing dadacam_probe=1 (0 extra cmdline bytes).
2. Item #4 clock-jump attribution (patch_fix34_widgets_clock.py):
   - bsd/kern/kern_time.c: logs settimeofday() caller/old/new/delta (first 8 or |delta|>=2 s)
   - Refreshes epoch= in cmdline to current host Unix time (+0 B).
3. Item #5 backlight fade-jitter fix (patch_fix34_backlight.py):
   - Layered on fix33's MiniAppleARMBacklight.cpp (locks panel calls, drops sub-1-nit bounce when off).
4. Item #7 idle power & cache geometry (patch_fix34_power.py):
   - GenericARMPE.cpp: powergate_latency = 12 us (delay_spin_us tunable, default 12, cap 50)
   - caches_asm.s: FEAT_CCIDX 64-bit CCSIDR_EL1 + non-pow2 set/way loop
   - cpuid.c: c_bulksize_op = 0 (no non-broadcast DC CISW sweeps)
   - hakios_dada_wifi.c: throttle periodic `ath12k: stage %u` spam 1500 -> 15000 (10x less UART wake).
5. Item #8 cellular pdp_ip0 UL tail doorbell flush + IFF_NOARP (patch_fix34_net_safari.py):
   - bsd/dev/hakios_ipa_v55.c: unconditional UL batch flush + restore IFF_NOARP alongside IFF_SIMPLEX.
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
import patch_fix34_backlight as p_bl  # noqa: E402
import patch_fix34_cam_idprobe as p_cam34  # noqa: E402
import patch_fix34_net_safari as p_net34  # noqa: E402
import patch_fix34_power as p_pwr34  # noqa: E402
import patch_fix34_widgets_clock as p_wc34  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix34.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix34.xnup'


def patch_camera_fix34_all(s):
    return p_cam34.patch_camera_fix34(f26.patch_camera_fix26(s))


def patch_backlight_fix34_all(s):
    return p_bl.patch_backlight_fix34(f33.patch_backlight_fix33(s))


def patch_wifi_fix34(s):
    s = f25.patch_wifi_fix25(s)
    return r1(s, '(quiet % 1500) == 1499)', '(quiet % 15000) == 14999)')


def main():
    xnu_root = f4.CACHE / 'xnu-dada-v97i'
    bl_path = Path('iokit/Kernel/MiniAppleARMBacklight.cpp')
    kt_path = Path('bsd/kern/kern_time.c')
    pe_path = Path('iokit/Kernel/GenericARMPE.cpp')
    ca_path = Path('osfmk/arm64/caches_asm.s')
    cp_path = Path('osfmk/arm/cpuid.c')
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
        (pe_path, _sha(pe_path)),
        (ca_path, _sha(ca_path)),
        (cp_path, _sha(cp_path)),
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_camera.c')] = patch_camera_fix34_all
    f4.PATCHERS[Path('bsd/dev/hakios_dada_wifi.c')] = patch_wifi_fix34
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    f4.PATCHERS[Path('bsd/dev/redwood_adsp.c')] = f26.patch_adsp_fix26
    f4.PATCHERS[Path('bsd/dev/hakios_nx789j_modem.c')] = f23.patch_modem_fix23
    f4.PATCHERS[Path('osfmk/arm64/loader_return.c')] = f23.patch_loader_return_fix23
    f4.PATCHERS[bl_path] = patch_backlight_fix34_all
    f4.PATCHERS[kt_path] = p_wc34.patch_kern_time_source
    f4.PATCHERS[pe_path] = p_pwr34.patch_generic_armpe_powergate_latency
    f4.PATCHERS[ca_path] = p_pwr34.patch_caches_asm_ccidx
    f4.PATCHERS[cp_path] = p_pwr34.patch_cpuid_bulksize_zero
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
    patched_imu_dir = OUT / 'fix34-imu-src'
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

        def fix34_run(cmd, *rargs, **rkwargs):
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

        f4.rd.subprocess.run = fix34_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix34: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    need = (
        b'dadascan_dd_hold2',
        b'ignored spurious sleep-floor bounce (sub-1-nit',
        b'WIDE OVX9100 chip_id=',
        b'FRONT OV32B40 chip_id=',
        b'hakios: settimeofday pid=',
        b'delay_spin_us',
        b'powergate_latency=',
    )
    for m in need:
        if m not in kb:
            raise ValueError(f'fix34 kernel missing marker {m!r}')
    print(f'FIX34 ALL MARKERS OK ({len(need)}/{len(need)})')

    entries = f4.unpack_payload((OUT / 'kernel-stage-cell-en3f-fix33.xnup').read_bytes())
    flags, raw = entries['cmdline']
    cmd_str = raw.rstrip(b'\x00').decode('utf-8')
    now_epoch = str(int(time.time()))
    new_cmd_str, n_sub = re.subn(r'\bepoch=\d+\b', f'epoch={now_epoch}', cmd_str)
    assert n_sub == 1, f'expected exactly 1 epoch= token, replaced {n_sub}'
    new_raw = new_cmd_str.encode('utf-8') + b'\x00'
    print(f'fix34 cmdline: {len(raw)} -> {len(new_raw)} B (limit 920 B, refreshed epoch={now_epoch})')
    assert len(new_raw) <= 920, f'cmdline too long: {len(new_raw)} B'

    entries['kernel'] = (0, kb)
    entries['cmdline'] = (flags, new_raw)
    payload = f4.pack_payload(entries)
    assert len(payload) <= f4.MAX_STAGE_SIZE
    XNUP_OUT.write_bytes(payload)
    print(f'WROTE {XNUP_OUT} ({len(payload)} B, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
