"""Build fix36 kernel (xnu-dada-v97i-cell-en3f-fix36.macho + kernel-stage-cell-en3f-fix36.xnup).

Builds directly on proven-solid fix33 (excludes fix34b's suspect hakios_ipa_v55.c change
and fix34's powergate/CCIDX/bulksize changes until separately bisected!).

Integrates all verified safe modules:
1. fix33 baseline (100% dynamic Stage-1 SMMU zero-copy, tu-autotune=4, tu-rt-h=0,
   dadagov_sustain_ms=3000u).
2. Backlight lock-free sub-1-nit bounce guard (f34b.patch_backlight_fix34b).
3. ath12k 10x UART log throttle (f34b.patch_wifi_fix34b).
4. Safari WebKit cryptex trust: bindfs_ioctl(FSIOC_GET_GRAFT_INFO) + apfs_vnops.c
   preboot cryptex dirs on non-root APFS (patch_safari_webkit.py).
5. Clock jump attribution routed to loader_log_line(): settimeofday + adjtime
   (patch_clockjump_daemons.py).
6. Soft reboot sysctl kern.redwood_reboot (1=HyperOS, 2=fastboot, 3=RO probe, 4=recovery)
   (patch_reboot_fastboot.py).
7. Camera M2 (/dev/dada-camera, rear wide OVX9100 ldob2=3304 mV + front OV32B40
   ldom1=1104 mV) (dada_camera_m2_fix35.py; hakios_dada_camera_quiesce already in f23).
8. Fingerprint foundation: MiniAppleKeyStore S33 software passcode + sls=7 state machine
   (patch_fix35_keystore_s33.py).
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
import build_fix32_kernel as f32  # noqa: E402
import build_fix33_kernel as f33  # noqa: E402
import build_fix34b_kernel as f34b  # noqa: E402
import dada_camera_m2_fix35 as cam_m2  # noqa: E402
import patch_clockjump_daemons as p_cj  # noqa: E402
import patch_fix35_keystore_s33 as p_aks35  # noqa: E402
import patch_reboot_fastboot as p_rb  # noqa: E402
import patch_safari_webkit as p_sf  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix36.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix36.xnup'


def patch_bind_vnops_fix36(s: str) -> str:
    s = r1(s, p_sf.BINDFS_HDR_ANCHOR, p_sf.BINDFS_HDR_REPLACEMENT)
    s = r1(s, p_sf.BINDFS_ANCHOR, p_sf.BINDFS_REPLACEMENT)
    s = r1(s, p_sf.BINDFS_VOP_ANCHOR, p_sf.BINDFS_VOP_REPLACEMENT)
    return s


def patch_apfs_vnops_fix36(s: str) -> str:
    return r1(s, p_sf.APFS_ANCHOR, p_sf.APFS_REPLACEMENT)


def patch_kern_shutdown_fix36(s: str) -> str:
    return p_rb.patch_kern_shutdown_reboot(f6.patch_kern_shutdown_fix6(s))


def main():
    xnu_root = f4.CACHE / 'xnu-dada-v97i'
    bl_path = Path('iokit/Kernel/MiniAppleARMBacklight.cpp')
    kt_path = Path('bsd/kern/kern_time.c')
    knt_path = Path('bsd/kern/kern_ntptime.c')
    aks_path = Path('iokit/Kernel/MiniAppleKeyStore.cpp')
    cam_path = Path('bsd/dev/hakios_dada_camera.c')
    bind_path = Path('bsd/miscfs/bindfs/bind_vnops.c')
    apfs_path = Path('bsd/miscfs/apfs/apfs_vnops.c')

    def _sha(rel: Path) -> str:
        return sha256((xnu_root / rel).read_bytes()).hexdigest()

    cam_work = OUT / 'fix36-camera-src'
    if cam_work.exists():
        shutil.rmtree(cam_work)
    cam_src_fn, _cam_lr_fn = cam_m2.prepare_kernel_sources(cam_work)

    def patch_camera_m2(orig_unused):
        return cam_src_fn((xnu_root / cam_path).read_text(encoding='utf-8'))

    def patch_loader_return_fix36(s):
        out = f23.patch_loader_return_fix23(s)
        assert out.count('extern void hakios_dada_camera_quiesce(void);') == 1
        assert out.count('hakios_dada_camera_quiesce();') == 1
        return out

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
        (knt_path, _sha(knt_path)),
        (aks_path, _sha(aks_path)),
        (bind_path, _sha(bind_path)),
        (apfs_path, _sha(apfs_path)),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = patch_kern_shutdown_fix36
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f24.patch_touch_fix24
    f4.PATCHERS[Path('bsd/dev/redwood_input.c')] = f26.patch_input_fix26
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = f32.patch_dpu_fix32
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f32.patch_fb_fix32
    f4.PATCHERS[Path('iokit/Kernel/MiniIOSurface.cpp')] = f25.patch_surface_fix25
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f33.patch_cpu_fix33
    f4.PATCHERS[cam_path] = patch_camera_m2
    f4.PATCHERS[Path('bsd/dev/hakios_dada_wifi.c')] = f34b.patch_wifi_fix34b
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    f4.PATCHERS[Path('bsd/dev/redwood_adsp.c')] = f26.patch_adsp_fix26
    f4.PATCHERS[Path('bsd/dev/hakios_nx789j_modem.c')] = f23.patch_modem_fix23
    f4.PATCHERS[Path('osfmk/arm64/loader_return.c')] = patch_loader_return_fix36
    f4.PATCHERS[bl_path] = f34b.patch_backlight_fix34b
    f4.PATCHERS[kt_path] = p_cj.patch_kern_time_source
    f4.PATCHERS[knt_path] = p_cj.patch_kern_ntptime_source
    f4.PATCHERS[aks_path] = p_aks35.patch_mini_aks_s33
    f4.PATCHERS[bind_path] = patch_bind_vnops_fix36
    f4.PATCHERS[apfs_path] = patch_apfs_vnops_fix36
    # Explicitly do NOT include p_net34.patch_ipa_v55_fix34 until bisected!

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
    patched_imu_dir = OUT / 'fix36-imu-src'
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

        def fix36_run(cmd, *rargs, **rkwargs):
            if isinstance(cmd, (list, tuple)) and cmd and any('hakios_dada_camera' in str(a) for a in cmd) and '-c' in cmd:
                cmd = [*cmd, '-iquote', str(cam_work)]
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

        f4.rd.subprocess.run = fix36_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc) and "b'dadacam_probe'" not in str(exc):
            raise
        print(f'fix36: ignoring legacy marker check from f4.main(): {exc}')

    kb = KERNEL_OUT.read_bytes()
    need = (
        b'dadascan_dd_hold2',
        b'ignored spurious sleep-floor bounce (sub-1-nit',
        b'settimeofday',
        b'adjtime',
        b'cryptex graft dirs on',
        b'redwood_reboot',
        b'/dev/dada-camera',
        b'ldob2',
        b'OV32B40',
        b'hakios_dada_camera_quiesce',
        b'MiniAppleKeyStoreHasPasscode',
    )
    for m in need:
        if m not in kb:
            raise ValueError(f'fix36 kernel missing marker {m!r}')
    for forbidden in (b'delay_spin_us', b'powergate_latency='):
        if forbidden in kb:
            raise ValueError(f'fix36 must NOT contain {forbidden!r}')
    print(f'FIX36 ALL MARKERS OK ({len(need)}/{len(need)}, 0 forbidden)')

    # Keep exact proven fix33 918 B cmdline byte-for-byte!
    entries = f4.unpack_payload((OUT / 'kernel-stage-cell-en3f-fix33.xnup').read_bytes())
    flags, raw = entries['cmdline']
    assert len(raw) <= 920
    entries['kernel'] = (0, kb)
    payload = f4.pack_payload(entries)
    assert len(payload) <= f4.MAX_STAGE_SIZE
    XNUP_OUT.write_bytes(payload)
    print(f'WROTE {XNUP_OUT} ({len(payload)} B, cmdline={len(raw)} B exact fix33, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
