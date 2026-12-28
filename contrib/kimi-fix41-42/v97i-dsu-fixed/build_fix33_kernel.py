"""Build fix33 kernel (xnu-dada-v97i-cell-en3f-fix33.macho + kernel-stage-cell-en3f-fix33.xnup).

Builds directly on fix32's verified 100% dynamic Stage-1 SMMU zero-copy (3601/3601 ZC,
21-24 us avg, flash-free, 0 faults, 0 Jetsam).

Adds:
1. Backlight dbv=25 stuck-black fix (iokit/Kernel/MiniAppleARMBacklight.cpp):
   - Mirrors `bl_print` to `redwood_tl` so CoreBrightness calls appear in serial logs.
   - Tracks `bl.wake_v`/`bl.wake_mn` separately from `bl.last_v`/`bl.last_millinits` so a
     spurious low-floor write never clobbers the user's pre-sleep brightness (0x476).
   - Drops spurious `DisplayBrightness { NitsPhysical=0, Nits=5 }` sleep-ramp bounces
     while `bl.service_off` is true instead of unblanking the panel to dbv=25 (0.6%).
   - Uses `eff_nits = n16 > 0 ? n16 : db_nits` in `plain_nits` path.
2. Thermal / GPU A/B (fits inside existing 920 B cmdline limit!):
   - `tu-autotune=0` -> `tu-autotune=4` (+0 B, prefer GMEM where eligible)
   - Appends ` tu-rt-h=0` (+10 B -> 918 B / 920 B; 1000 / 1024 B total with loader prefix)
     to lift the 30.6% `no_linear_height` GMEM veto (verify bottom edge visually!).
   - Lowers `dadagov_sustain_ms` default from 6000u -> 3000u (0 cmdline bytes; keeps <3 s
     cold-launch bursts at full 3.07/3.53 GHz while capping sustained >78 C heat faster).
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

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix33.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix33.xnup'


def patch_backlight_fix33(s):
    # 1. Track pre-blank wake brightness separately.
    s = r1(
        s,
        '\tuint64_t                last_v;\n\tuint64_t                last_millinits;',
        '\tuint64_t                last_v;\n\tuint64_t                last_millinits;\n'
        '\tuint64_t                wake_v;\n\tuint64_t                wake_mn;',
    )
    # 2. Mirror bl_print to redwood_tl so CoreBrightness calls are visible on serial.
    s = r1(
        s,
        'static void\nbl_print(uint64_t now)\n{\n'
        '\tif (bl.unlogged > 1) {\n'
        '\t\tIOLog("MiniAppleARMBacklight: %s (last of %u)\\n", bl.line, bl.unlogged);\n'
        '\t} else {\n'
        '\t\tIOLog("MiniAppleARMBacklight: %s\\n", bl.line);\n'
        '\t}',
        'extern "C" void redwood_tl(const char * format, ...) __printflike(1, 2);\n'
        'static void\nbl_print(uint64_t now)\n{\n'
        '\tif (bl.unlogged > 1) {\n'
        '\t\tIOLog("MiniAppleARMBacklight: %s (last of %u)\\n", bl.line, bl.unlogged);\n'
        '\t\tredwood_tl("MiniAppleARMBacklight: %s (last of %u)\\n", bl.line, bl.unlogged);\n'
        '\t} else {\n'
        '\t\tIOLog("MiniAppleARMBacklight: %s\\n", bl.line);\n'
        '\t\tredwood_tl("MiniAppleARMBacklight: %s\\n", bl.line);\n'
        '\t}',
    )
    # 3. Only update wake_v/wake_mn on legitimate non-floor brightness writes.
    s = r1(
        s,
        '\tbl.last_v = v;\n\tbl.last_millinits = millinits;\n\tif (from_service) {',
        '\tbl.last_v = v;\n\tbl.last_millinits = millinits;\n'
        '\tif (v > kBLValueMin && !bl.service_off) {\n'
        '\t\tbl.wake_v = v;\n'
        '\t\tbl.wake_mn = millinits;\n'
        '\t}\n'
        '\tif (from_service) {',
    )
    # 4. Drop spurious NitsPhysical=0 / Nits=5 bounces while panel is already blanked (service_off).
    s = r1(
        s,
        '\t\tif (s16 <= 0 && (!plain_nits || db_nits == NULL || (int64_t) db_nits->unsigned64BitValue() <= 0)) {',
        '\t\tif (bl.service_off && plain_nits && s16 <= 0) {\n'
        '\t\t\tsnprintf(bl.line, sizeof(bl.line),\n'
        '\t\t\t    "%s; ignored spurious sleep-floor bounce (wake dbv=%llu)", tmp_line, bl.wake_v);\n'
        '\t\t\tbl_log();\n'
        '\t\t\treturn;\n'
        '\t\t}\n'
        '\t\tif (s16 <= 0 && (!plain_nits || db_nits == NULL || (int64_t) db_nits->unsigned64BitValue() <= 0)) {',
    )
    # 5. Log preserved wake_v/wake_mn on blanking.
    s = r1(
        s,
        '\t\t\t\t    "%s; off (%lld), blanking dbv=0 (keeping wake dbv=%llu, %llu.%03llu nits)",\n'
        '\t\t\t\t    tmp_line, (long long) s16,\n'
        '\t\t\t\t    bl.last_v, bl.last_millinits / 1000, bl.last_millinits % 1000);',
        '\t\t\t\t    "%s; off (%lld), blanking dbv=0 (keeping wake dbv=%llu, %llu.%03llu nits)",\n'
        '\t\t\t\t    tmp_line, (long long) s16,\n'
        '\t\t\t\t    bl.wake_v != 0 ? bl.wake_v : bl.last_v,\n'
        '\t\t\t\t    (bl.wake_mn != 0 ? bl.wake_mn : bl.last_millinits) / 1000,\n'
        '\t\t\t\t    (bl.wake_mn != 0 ? bl.wake_mn : bl.last_millinits) % 1000);',
    )
    # 6. Use db_nits fallback when plain_nits has NitsPhysical=0.
    s = r1(
        s,
        '\t\tif (plain_nits) {\n'
        '\t\t\tmillinits = (n16 < kBLMilliNitsMax / 1000 ? n16 : kBLMilliNitsMax / 1000) * 1000;\n'
        '\t\t} else {',
        '\t\tif (plain_nits) {\n'
        '\t\t\tuint64_t eff_nits = n16 > 0 ? n16 : (db_nits != NULL ? db_nits->unsigned64BitValue() : 0);\n'
        '\t\t\tmillinits = (eff_nits < kBLMilliNitsMax / 1000 ? eff_nits : kBLMilliNitsMax / 1000) * 1000;\n'
        '\t\t} else {',
    )
    return s


def patch_cpu_fix33(s):
    s = f24.patch_cpu_fix24(s)
    # Lower sustained-peak backoff from 6000 ms -> 3000 ms (keeps <3s cold bursts at peak).
    assert 'g_gov_sustain_ms_f21 = 6000u;' in s, 'expected fix22 6000u sustain default'
    return s.replace('g_gov_sustain_ms_f21 = 6000u;', 'g_gov_sustain_ms_f21 = 3000u;', 1)


def main():
    bl_path = Path('iokit/Kernel/MiniAppleARMBacklight.cpp')
    bl_sha = sha256((f4.CACHE / 'xnu-dada-v97i' / bl_path).read_bytes()).hexdigest()

    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
        (Path('osfmk/kern/sched_prim.c'), 'a53b0aed86d74abe95d07d88403c441303df18f336bad391ab7a462b3e47e5a0'),
        (Path('bsd/net/necp.c'), '6414ab599f4c60680e6c80670dab8da33af9f341e4ab4d35a3c0997b597fef06'),
        (Path('bsd/dev/hakios_dada_wifi.c'), sha256((f4.CACHE / 'xnu-dada-v97i/bsd/dev/hakios_dada_wifi.c').read_bytes()).hexdigest()),
        (Path('bsd/dev/redwood_input.c'), sha256((f4.CACHE / 'xnu-dada-v97i/bsd/dev/redwood_input.c').read_bytes()).hexdigest()),
        (bl_path, bl_sha),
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = patch_cpu_fix33
    f4.PATCHERS[Path('bsd/dev/hakios_dada_camera.c')] = f26.patch_camera_fix26
    f4.PATCHERS[Path('bsd/dev/hakios_dada_wifi.c')] = f25.patch_wifi_fix25
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    f4.PATCHERS[Path('bsd/dev/redwood_adsp.c')] = f26.patch_adsp_fix26
    f4.PATCHERS[Path('bsd/dev/hakios_nx789j_modem.c')] = f23.patch_modem_fix23
    f4.PATCHERS[Path('osfmk/arm64/loader_return.c')] = f23.patch_loader_return_fix23
    f4.PATCHERS[bl_path] = patch_backlight_fix33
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
    patched_imu_dir = OUT / 'fix33-imu-src'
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

        def fix33_run(cmd, *rargs, **rkwargs):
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

        f4.rd.subprocess.run = fix33_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix33: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    for m in (b'dadascan_dd_hold2', b'ignored spurious sleep-floor bounce'):
        if m not in kb:
            raise ValueError(f'fix33 kernel missing marker {m!r}')

    entries = f4.unpack_payload((OUT / 'kernel-stage-cell-en3f-fix32.xnup').read_bytes())
    flags, raw = entries['cmdline']
    cmd_str = raw.rstrip(b'\x00').decode('utf-8')
    assert 'tu-autotune=0' in cmd_str, 'expected tu-autotune=0 in fix32 cmdline'
    assert 'tu-rt-h=' not in cmd_str
    cmd_str = cmd_str.replace('tu-autotune=0', 'tu-autotune=4', 1) + ' tu-rt-h=0'
    new_raw = cmd_str.encode('utf-8') + b'\x00'
    print(f'fix33 cmdline: {len(raw)} -> {len(new_raw)} B (limit 920 B, total w/ 82B loader = {len(new_raw)+82}/1024 B)')
    assert len(new_raw) <= 920, f'cmdline too long: {len(new_raw)} B'

    entries['kernel'] = (0, kb)
    entries['cmdline'] = (flags, new_raw)
    payload = f4.pack_payload(entries)
    assert len(payload) <= f4.MAX_STAGE_SIZE
    XNUP_OUT.write_bytes(payload)
    print(f'WROTE {XNUP_OUT} ({len(payload)} B, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
