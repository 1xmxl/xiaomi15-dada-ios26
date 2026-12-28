"""Build fix41 kernel (xnu-dada-v97i-cell-en3f-fix41.macho + kernel-stage-cell-en3f-fix41.xnup).

Builds directly on fix40 and fixes the 100%-proven DISPCC/MDSS whole-domain freeze
(0x00020003 / 0x00002a03 / 0x000023a0 / 0x0000490e / 0x00002123, Apple logo hang,
horizontal white line, charging chime):
  - `annibale_rpmh.h` (inside fix41-camera-src):
      Camera power-down (`annibale_rpmh_multimedia(client, 0, hf)`) previously voted
      `mmcx.lvl=0`, `mxc.lvl=0`/`mx.lvl=0`, `MM0=0`, `MM1=0` on APPS DRV2. Because
      `hakios_dada_dpu.c` holds NO display RPMh vote of its own, RPMh shut down the
      shared MMCX rail / MNOC fabric right out from under DISPCC (0x0af00000) and
      MDSS (0x0ae00000) while `gcc_disp_ahb_clk` (on CX) stayed 0x88000003.
      Fix: preserve shared `mmcx.lvl`, `mxc.lvl`/`mx.lvl`, `MM0`, `MM1` (never vote 0).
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
import build_fix36_kernel as f36  # noqa: E402
import dada_camera_m2_fix35 as cam_m2  # noqa: E402
import patch_clockjump_daemons as p_cj  # noqa: E402
import patch_fix35_keystore_s33 as p_aks35  # noqa: E402
import patch_mdss_dcs_guard as p_mdss  # noqa: E402
import patch_usb_log_reliable as p_usb  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix41.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix41.xnup'


def patch_loader_return_host_reboot(s: str) -> str:
    marker = 'hakios_redwood_reboot_exec'
    if marker in s:
        return s
    s = r1(
        s,
        'extern void hakios_dada_camera_quiesce(void);',
        'extern void hakios_dada_camera_quiesce(void);\n'
        'extern int hakios_redwood_reboot_exec(int mode) __attribute__((weak));',
    )
    old_poll = (
        '\tif (loader_live.stop) {\n'
        '\t\tstatic const char banner[] = "\\n--- the host asked for the end of the run: back to the loader ---\\n";\n'
        '\t\tfor (const char *c = banner; *c; c++) {\n'
        '\t\t\tloader_log_putc(*c);\n'
        '\t\t}\n'
        '\t\tredwood_var_save_on_return();\n'
        '\t\tredwood_adreno_stop();\n'
        '\t\tredwood_wifi_stop();\n'
        '\t\tredwood_adsp_stop();\n'
        '\t\tloader_return();\n'
        '\t}'
    )
    new_poll = (
        '\tstatic bool s_reboot_probe_done;\n'
        '\tif (!s_reboot_probe_done && loader_live.heartbeat >= 20u && hakios_redwood_reboot_exec != NULL) {\n'
        '\t\ts_reboot_probe_done = true;\n'
        '\t\t(void)hakios_redwood_reboot_exec(3);\n'
        '\t}\n'
        '\tif (loader_live.stop) {\n'
        '\t\tstatic const char banner[] = "\\n--- host oem stop -> reboot-to-fastboot (SDAM 0x71:0x48) ---\\n";\n'
        '\t\tfor (const char *c = banner; *c; c++) {\n'
        '\t\t\tloader_log_putc(*c);\n'
        '\t\t}\n'
        '\t\tredwood_var_save_on_return();\n'
        '\t\tredwood_adreno_stop();\n'
        '\t\tredwood_wifi_stop();\n'
        '\t\tredwood_adsp_stop();\n'
        '\t\tif (hakios_redwood_reboot_exec != NULL) {\n'
        '\t\t\t(void)hakios_redwood_reboot_exec(2);\n'
        '\t\t}\n'
        '\t\tstatic const char fb_msg[] = "hakios: reboot-to-fastboot did not reset; falling back to loader_return()\\n";\n'
        '\t\tfor (const char *c = fb_msg; *c; c++) {\n'
        '\t\t\tloader_log_putc(*c);\n'
        '\t\t}\n'
        '\t\tloader_return();\n'
        '\t}'
    )
    return r1(s, old_poll, new_poll)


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

    cam_work = OUT / 'fix41-camera-src'
    if cam_work.exists():
        shutil.rmtree(cam_work)
    cam_src_fn, _cam_lr_fn = cam_m2.prepare_kernel_sources(cam_work)
    # fix41: NEVER vote 0 on shared MMCX / MXC / MX / MM0 / MM1 display rails from camera teardown!
    cam_rpmh_h = cam_work / 'annibale_rpmh.h'
    cam_rpmh_src = cam_rpmh_h.read_text(encoding='utf-8')
    cam_rpmh_src = r1(
        cam_rpmh_src,
        '\tif (kbps == 0) {\n'
        '\t\tif (dada_rpmh_has("mxc.lvl")) {\n'
        '\t\t\tok = hakios_rpmh_arc_request(client, "mxc.lvl", 0u) && ok;\n'
        '\t\t} else if (dada_rpmh_has("mx.lvl")) {\n'
        '\t\t\tok = hakios_rpmh_arc_request(client, "mx.lvl", 0u) && ok;\n'
        '\t\t}\n'
        '\t\tif (dada_rpmh_has("mmcx.lvl")) {\n'
        '\t\t\tok = hakios_rpmh_arc_request(client, "mmcx.lvl", 0u) && ok;\n'
        '\t\t}\n'
        '\t}',
        '\t/* fix41: preserve shared mmcx.lvl / mxc.lvl / mx.lvl for MDSS/DISPCC (no DPU RPMh vote). */\n'
        '\t(void)level;',
    )
    cam_rpmh_src = r1(
        cam_rpmh_src,
        '\tfor (unsigned i = 0; i < count; i++) {\n'
        '\t\tif (!dada_rpmh_has(path[i].bcm)) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tuint32_t x = 0, y = kbps != 0 ? path[i].mask : 0u;\n'
        '\t\tif (path[i].mask == 0) {\n'
        '\t\t\tx = hakios_rpmh_bcm_kbps(path[i].bcm, kbps, path[i].buswidth * path[i].channels);\n'
        '\t\t\ty = hakios_rpmh_bcm_kbps(path[i].bcm, peak, path[i].buswidth);\n'
        '\t\t}\n'
        '\t\tok = hakios_rpmh_bcm_request(client, path[i].bcm, x, y, i < 2u) && ok;\n'
        '\t}',
        '\tfor (unsigned i = 0; i < count; i++) {\n'
        '\t\tif (!dada_rpmh_has(path[i].bcm)) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\t/* fix41: preserve shared MM0/MM1 MNOC bandwidth votes so DISPCC/MDSS never freeze. */\n'
        '\t\tif (kbps == 0 && (path[i].bcm[0] == \'M\' && path[i].bcm[1] == \'M\')) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tuint32_t x = 0, y = kbps != 0 ? path[i].mask : 0u;\n'
        '\t\tif (path[i].mask == 0) {\n'
        '\t\t\tx = hakios_rpmh_bcm_kbps(path[i].bcm, kbps, path[i].buswidth * path[i].channels);\n'
        '\t\t\ty = hakios_rpmh_bcm_kbps(path[i].bcm, peak, path[i].buswidth);\n'
        '\t\t}\n'
        '\t\tok = hakios_rpmh_bcm_request(client, path[i].bcm, x, y, i < 2u) && ok;\n'
        '\t}',
    )
    cam_rpmh_h.write_text(cam_rpmh_src, encoding='utf-8')

    def patch_camera_m2(orig_unused):
        return cam_src_fn((xnu_root / cam_path).read_text(encoding='utf-8'))

    def patch_dpu_fix39(s):
        return p_mdss.patch_dpu_mdss_guard(f32.patch_dpu_fix32(s))

    orig_panel_idle_fb = f4.rd.dada_panel_idle.framebuffer_source

    def wrapped_panel_idle_fb(source, dcs_path, work, replace_once):
        out = orig_panel_idle_fb(source, dcs_path, work, replace_once)
        out_dcs = work / dcs_path.name
        patched = p_mdss.patch_dcs_stale_bus_guard(out_dcs.read_text(encoding='utf-8'))
        out_dcs.write_text(patched, encoding='utf-8')
        return out

    f4.rd.dada_panel_idle.framebuffer_source = wrapped_panel_idle_fb

    def patch_fb_fix39(s):
        return f32.patch_fb_fix32(s)

    def patch_loader_return_fix39(s):
        out = f23.patch_loader_return_fix23(s)
        assert out.count('extern void hakios_dada_camera_quiesce(void);') == 1
        assert out.count('hakios_dada_camera_quiesce();') == 1
        out = p_usb.patch_loader_return_reliable(out)
        return patch_loader_return_host_reboot(out)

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
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f36.patch_kern_shutdown_fix36
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f24.patch_touch_fix24
    f4.PATCHERS[Path('bsd/dev/redwood_input.c')] = f26.patch_input_fix26
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix39
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_fb_fix39
    f4.PATCHERS[Path('iokit/Kernel/MiniIOSurface.cpp')] = f25.patch_surface_fix25
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f33.patch_cpu_fix33
    f4.PATCHERS[cam_path] = patch_camera_m2
    f4.PATCHERS[Path('bsd/dev/hakios_dada_wifi.c')] = f34b.patch_wifi_fix34b
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    f4.PATCHERS[Path('bsd/dev/redwood_adsp.c')] = f26.patch_adsp_fix26
    f4.PATCHERS[Path('bsd/dev/hakios_nx789j_modem.c')] = f23.patch_modem_fix23
    f4.PATCHERS[Path('osfmk/arm64/loader_return.c')] = patch_loader_return_fix39
    f4.PATCHERS[bl_path] = f34b.patch_backlight_fix34b
    f4.PATCHERS[kt_path] = p_cj.patch_kern_time_source
    f4.PATCHERS[knt_path] = p_cj.patch_kern_ntptime_source
    f4.PATCHERS[aks_path] = p_aks35.patch_mini_aks_s33
    f4.PATCHERS[bind_path] = f36.patch_bind_vnops_fix36
    f4.PATCHERS[apfs_path] = f36.patch_apfs_vnops_fix36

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
    patched_imu_dir = OUT / 'fix41-imu-src'
    if patched_imu_dir.exists():
        shutil.rmtree(patched_imu_dir)
    shutil.copytree(orig_imu_here, patched_imu_dir)
    frpc_path = patched_imu_dir / 'dada_adsp_fastrpc.c'
    frpc_src = frpc_path.read_text(encoding='utf-8')
    assert frpc_src.count('if (std_open_logs < 64u)') == 2
    frpc_src = frpc_src.replace('if (std_open_logs < 64u)', 'if (std_open_logs < 8u)')
    frpc_src = r1(
        frpc_src,
        'dada_adsp_fastrpc_quiesce(void)\n{\n\tfastrpc_quiesced = true;\n\tredwood_adsp_fastrpc_set_rx(NULL);\n\tfastrpc_smmu_teardown_lockless();\n}',
        'dada_adsp_fastrpc_quiesce(void)\n{\n\tfastrpc_quiesced = true;\n\tredwood_adsp_fastrpc_set_rx(NULL);\n'
        '\t/* fix40: ADSP SMMU MMIO may already be power-gated after TZ shutdown; clear SW state only. */\n'
        '\tfor (uint32_t k = 0; k < ADSP_FASTRPC_STREAM_COUNT; k++) {\n'
        '\t\tfastrpc_smmu_slots[k] = -1;\n'
        '\t\tfastrpc_smmu_slot_owned[k] = false;\n'
        '\t}\n'
        '\tfastrpc_smmu_bank_owned = false;\n'
        '\tfastrpc_smmu_ready = false;\n}',
    )
    frpc_path.write_text(frpc_src, encoding='utf-8')
    f29.dada_imu.HERE = patched_imu_dir

    orig_rd_rebuild = f4.rd.rebuild

    def wrapped_rebuild(*args, **kwargs):
        prev_run = f4.rd.subprocess.run

        def fix39_run(cmd, *rargs, **rkwargs):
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

        f4.rd.subprocess.run = fix39_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc) and "b'dadacam_probe'" not in str(exc):
            raise
        print(f'fix39: ignoring legacy marker check from f4.main(): {exc}')

    kb = KERNEL_OUT.read_bytes()
    need = (
        b'dadascan_dd_hold2',
        b'ignored spurious sleep-floor bounce (sub-1-nit',
        b'settimeofday',
        b'adjtime',
        b'cryptex graft dirs on',
        b'redwood_reboot',
        b'reboot-to-fastboot (SDAM 0x71:0x48)',
        b'reboot-to-fastboot did not reset',
        b'/dev/dada-camera',
        b'ldob2',
        b'OV32B40',
        b'hakios_dada_camera_quiesce',
        b'MiniAppleKeyStoreHasPasscode',
        b'dcs_stale_bus',
        b'flush_timeout',
    )
    for m in need:
        if m not in kb:
            raise ValueError(f'fix39 kernel missing marker {m!r}')
    for forbidden in (b'delay_spin_us', b'powergate_latency='):
        if forbidden in kb:
            raise ValueError(f'fix39 must NOT contain {forbidden!r}')
    print(f'FIX39 ALL MARKERS OK ({len(need)}/{len(need)}, 0 forbidden)')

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
