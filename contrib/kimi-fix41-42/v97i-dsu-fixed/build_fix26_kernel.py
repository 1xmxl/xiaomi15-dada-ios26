"""Build fix26 kernel (xnu-dada-v97i-cell-en3f-fix26.macho + kernel-stage-cell-en3f-fix26.xnup).

Builds directly on fix25 (keeping fix25 untouched!) and adds:
1. `bsd/dev/redwood_input.c`: exposes read-only sysctl `kern.hakios.untouched`
   (1 when >= 3 s since last touch, 0 otherwise) for `libdada-anim-ease.dylib`.
2. `bsd/dev/redwood_adsp.c`: exports read-only `hakios_rpmh_cmd_db_exists(const char *name)`
   (pure `cmd_db_lookup_entry()` check, zero TCS writes).
3. `bsd/dev/hakios_dada_camera.c`: extends strictly READ-ONLY `camera_readonly_probe()`
   for 4-sensor M2 discovery (zero writes to RPMh/GCC/camcc/mclkcc/GPIO):
   - Dumps front/ultra/tele pins (`gpio93/7`, `gpio91/3`, `gpio92/113/129`).
   - Samples `gpio91/92/93` (1000 iterations each).
   - When `mclk_ahb` `CLK_OFF=0`, dumps non-zero words in `cambistmclkcc` `0x4000..0x4110`
     to verify MCLK2/3/4 offsets directly from silicon before any write code.
   - Checks `cmd_db` presence for `bobb2, ldob2, ldob10, ldob11, ldoi1, ldom1..7`.
"""
from hashlib import sha256
from pathlib import Path
import shutil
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
import build_fix9_kernel as f9  # noqa: E402
import build_fix11_kernel as f11  # noqa: E402
import build_fix19_kernel as f19  # noqa: E402
import build_fix21_kernel as f21  # noqa: E402
import build_fix23_kernel as f23  # noqa: E402
import build_fix24_kernel as f24  # noqa: E402
import build_fix25_kernel as f25  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix26.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix26.xnup'

UNTOUCHED_SYSCTL_CODE = r'''
#include <sys/sysctl.h>
SYSCTL_NODE(_kern, OID_AUTO, hakios, CTLFLAG_RD | CTLFLAG_LOCKED, 0, "Hakios runtime state");
static int
sysctl_hakios_untouched SYSCTL_HANDLER_ARGS
{
	uint64_t last = __atomic_load_n(&redwood_touch_last, __ATOMIC_ACQUIRE);
	uint64_t now = mach_absolute_time();
	uint64_t ns = 0;
	int untouched = 0;
	if (last != 0 && now >= last) {
		absolutetime_to_nanoseconds(now - last, &ns);
		untouched = (ns >= 3ULL * NSEC_PER_SEC) ? 1 : 0;
	}
	return SYSCTL_OUT(req, &untouched, sizeof(untouched));
}
SYSCTL_PROC(_kern_hakios, OID_AUTO, untouched, CTLTYPE_INT | CTLFLAG_RD | CTLFLAG_LOCKED,
    NULL, 0, sysctl_hakios_untouched, "I", "1 if >=3s since last touch");
'''

M2_PROBE_EXTRA = r'''
	/* M2 4-sensor strictly READ-ONLY pin + mclkcc + cmd_db discovery (zero writes) */
	dump_pin_ro("front_mclk4", 93);
	dump_pin_ro("front_rst", 7);
	dump_pin_ro("ultra_mclk2", 91);
	dump_pin_ro("ultra_rst", 3);
	dump_pin_ro("tele_mclk3", 92);
	dump_pin_ro("tele_rst", 113);
	dump_pin_ro("tele_vana", 129);
	{
		static const unsigned mclk_pins[] = { 91, 92, 93 };
		static const char *const mclk_names[] = { "ultra_mclk2", "tele_mclk3", "front_mclk4" };
		for (unsigned k = 0; k < 3; k++) {
			vm_offset_t p = pin(mclk_pins[k]);
			if (!p) continue;
			unsigned ones = 0;
			for (unsigned i = 0; i < 1000; i++) ones += rd(p + 4) & 1u;
			say("probe: %s gpio%u sample: %u/1000 high (%s)\n",
			    mclk_names[k], mclk_pins[k], ones, (ones > 0 && ones < 1000) ? "toggling" : "STILL");
		}
	}
	if (mclk_ahb_on) {
		vm_offset_t mc2 = ml_io_map(MCLKCC_PHYS, 0x10000);
		if (mc2 != 0) {
			for (uint32_t off = 0x4000u; off <= 0x4110u; off += 4u) {
				uint32_t v = rd(mc2 + off);
				if (v != 0u) say("probe: mclkcc[%#x]=%#010x\n", off, v);
			}
		}
	}
	{
		extern bool hakios_rpmh_cmd_db_exists(const char *name) __attribute__((weak));
		static const char *const rails[] = {
			"bobb2", "ldob2", "ldob10", "ldob11", "ldoi1",
			"ldom1", "ldom2", "ldom3", "ldom4", "ldom5", "ldom6", "ldom7",
		};
		if (hakios_rpmh_cmd_db_exists != NULL) {
			for (unsigned i = 0; i < sizeof(rails) / sizeof(rails[0]); i++) {
				say("probe: cmd_db %-7s present=%u\n", rails[i], hakios_rpmh_cmd_db_exists(rails[i]) ? 1u : 0u);
			}
		}
	}
'''


def patch_input_fix26(s):
    return r1(
        s,
        '\ttouch_post(type, finger, x, y, true);\n}',
        '\ttouch_post(type, finger, x, y, true);\n}\n' + UNTOUCHED_SYSCTL_CODE,
    )


def patch_adsp_fix26(s):
    s = f23.patch_adsp_fix23(s)
    return r1(
        s,
        'bool\nhakios_rpmh_regulator(const char *name, uint32_t mv, bool enable, uint32_t mode)',
        'bool hakios_rpmh_cmd_db_exists(const char *name);\n'
        'bool\nhakios_rpmh_cmd_db_exists(const char *name)\n{\n'
        '\treturn (name != NULL && cmd_db_lookup_entry(name, NULL, NULL, NULL) != 0);\n}\n\n'
        'bool\nhakios_rpmh_regulator(const char *name, uint32_t mv, bool enable, uint32_t mode)',
    )


def patch_camera_fix26(s):
    s = f25.patch_camera_fix25(s)
    return r1(
        s,
        '\tif (!try_i2c) {',
        M2_PROBE_EXTRA + '\tif (!try_i2c) {',
    )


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
    f4.PATCHERS[Path('bsd/dev/redwood_input.c')] = patch_input_fix26
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = f25.patch_dpu_fix25
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f25.patch_fb_fix25
    f4.PATCHERS[Path('iokit/Kernel/MiniIOSurface.cpp')] = f25.patch_surface_fix25
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f24.patch_cpu_fix24
    f4.PATCHERS[Path('bsd/dev/hakios_dada_camera.c')] = patch_camera_fix26
    f4.PATCHERS[Path('bsd/dev/hakios_dada_wifi.c')] = f25.patch_wifi_fix25
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    f4.PATCHERS[Path('bsd/dev/redwood_adsp.c')] = patch_adsp_fix26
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

    orig_imu_here = dada_imu.HERE
    patched_imu_dir = OUT / 'fix26-imu-src'
    if patched_imu_dir.exists():
        shutil.rmtree(patched_imu_dir)
    shutil.copytree(orig_imu_here, patched_imu_dir)
    frpc_path = patched_imu_dir / 'dada_adsp_fastrpc.c'
    frpc_src = frpc_path.read_text(encoding='utf-8')
    assert frpc_src.count('if (std_open_logs < 64u)') == 2
    frpc_path.write_text(frpc_src.replace('if (std_open_logs < 64u)', 'if (std_open_logs < 8u)'), encoding='utf-8')
    dada_imu.HERE = patched_imu_dir

    orig_rd_rebuild = f4.rd.rebuild

    def wrapped_rebuild(*args, **kwargs):
        prev_run = f4.rd.subprocess.run

        def fix26_run(cmd, *rargs, **rkwargs):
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

        f4.rd.subprocess.run = fix26_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix26: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    need = (
        *dada_imu.IMU_MARKERS,
        b'fast_pri',
        b'dadagov_sustain_ms',
        b'necp_signid=1: Darwin 27 CHECK_SIGNING_IDENTIFIER',
        b'dadacam_probe',
        b'dcam: init: dadacam=',
        b'front_mclk4',
        b'tele_rst',
        b'probe: cmd_db ',
        b'probe: mclkcc[',
        b'untouched',
        b'hakios_rpmh_cmd_db_exists',
        b'hakios_dada_camera_quiesce',
        b'dadascan_wait_frame',
        b'dadascan_smmu_probe',
        b'[read-only probe complete]',
        b'dadascan_zc_filter_exact',
        b'ZC_META #%u alloc=',
        b'hakios_dada_scanout_wait_panel_tick',
        b'fb_paths: zc=%u cpu_single=%u',
        b'fb_swapwait: %u questions:',
        b'fb_scanout_parallel',
        b'D121 MCA_PDOS',
        b'dadahaptic_diag',
        b'adsp: qrtr: NEW_SERVER ',
    )
    for m in need:
        if m not in kb:
            raise ValueError(f'fix26 kernel missing marker {m!r}')
    if b'dadascan_zc_all3' in kb:
        raise ValueError('fix26 kernel must NOT contain dadascan_zc_all3')

    entries = f4.unpack_payload(f4.BASE_XNUP.read_bytes())
    flags, raw = entries['cmdline']
    tokens = raw.rstrip(b'\x00 ').decode('ascii').split()
    updates = {
        'exec_deny': 'PerfPowerServices,powerlogHelperd',
        'fbwidth': '1200',
        'fbheight': '2670',
        'epoch': str(int(time.time())),
    }
    drop_keys = {'dadascan_zc', 'dadacpu_profile', 'dadacam_probe'}
    out_tokens, seen = [], set()
    for tok in tokens:
        key = tok.split('=', 1)[0]
        if key in drop_keys:
            continue
        if key == 'caenv':
            out_tokens.append(tok)
        elif key in updates:
            if key not in seen:
                out_tokens.append(f'{key}={updates[key]}')
                seen.add(key)
        else:
            out_tokens.append(tok)
        if key == 'dadascan':
            out_tokens.append('dadacam_probe=1')
    for k, v in updates.items():
        if k not in seen:
            out_tokens.append(f'{k}={v}')
    text = ' '.join(out_tokens)
    new_cmd = text.encode('ascii') + b'\x00'
    assert len(new_cmd) < 920, f'cmdline too long: {len(new_cmd)}'
    entries['kernel'] = (0, kb)
    entries['cmdline'] = (flags, new_cmd)
    payload = f4.pack_payload(entries)
    assert len(payload) <= f4.MAX_STAGE_SIZE
    XNUP_OUT.write_bytes(payload)
    print(f'FIX26 cmdline ({len(new_cmd)}/920 B): OK')
    print(f'FIX26 ALL MARKERS OK ({len(need)} markers + 0 forbidden)!')
    print(f'WROTE {XNUP_OUT} ({len(payload)} B, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
