"""Build fix25 kernel (xnu-dada-v97i-cell-en3f-fix25.macho + kernel-stage-cell-en3f-fix25.xnup).

Builds directly on fix24 (keeping fix24 untouched!) and adds:

Zero-Copy Preparation (all safe & read-only / opt-in; preserves fix24's zero-tearing baseline):
1. Read-only QSMMU-v500 display stream probe (`dadascan_smmu_probe=1`, default ON, ZERO writes)
   in `hakios_dada_dpu.c`:
   - Maps `0x15000000` (1 MiB), reads `IDR0/IDR1/CR0/SGFSR/SGFSYNR0/1`, page size, `nsmr`, `ncb`.
   - Dumps every valid `SMR[n]`/`S2CR[n]` matching stream `0x800..0x8ff` plus its context bank's
     `CBAR`, `CBA2R`, `SCTLR`, `TCR2`, `TCR`, `TTBR0`, `MAIR0`, `FSR`, `FAR`.
   - Reports first 2 free `SMR` slots & free `CB` banks so next boot definitively proves whether
     display stream `0x800` is Stage-2 locked or just missing `CBA2R=1` / `ASID` / `TLBIASID`.
2. Non-swapchain `sid=2` squatter filter (`dadascan_zc_filter_exact=1`, default ON) +
   `ZC_META` diagnostic logger (first 16 `backboardd` >=1100x2500 surfaces) in `MiniIOSurface.cpp`.
3. `no_slot` live `fBase` tearing guard in `MiniIOMobileFramebuffer.cpp` + `hakios_dada_dpu.c`:
   - Exports `hakios_dada_scanout_wait_panel_tick(uint32_t limit_us)` so if `dadascan_zc=1` is
     A/B tested later, consecutive `no_slot` `full1to1` copies wait for an `INTF_FRAME_COUNT`
     tick instead of tearing live `fBase`.

Camera Probe Unblock (M1):
4. Adds unconditional `dcam: init: dadacam=%u probe=%u` log line in `hakios_dada_camera.c`
   and moves `dadacam_probe=1` near the front of `cmdline` (right after `dadascan=1`).

Kernel Log Noise Reduction (~211 fewer UART lines per boot, zero functional impact):
5. `hakios_dada_wifi.c`: `bt_vsc_answered` cap `120` -> `8`.
6. `MiniIOSurface.cpp`: `no object behind the port` cap `48` -> `4`.
7. `dada_adsp_fastrpc.c`: `apps_std open` cap `64u` -> `8u` (patched in build copy only).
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

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix25.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix25.xnup'

SMMU_PROBE_CODE = r'''
static TUNABLE(uint32_t, scan_smmu_probe, "dadascan_smmu_probe", 1);

static void
smmu_probe_dump(void)
{
	if (!scan_smmu_probe) return;
	vm_offset_t smmu = ml_io_map(0x15000000UL, 0x100000UL);
	if (smmu == 0) {
		say("smmu: 0x15000000 map failed\n");
		return;
	}
	uint32_t idr0 = rd(smmu + 0x20u);
	uint32_t idr1 = rd(smmu + 0x24u);
	uint32_t cr0 = rd(smmu + 0x00u);
	uint32_t sgfsr = rd(smmu + 0x48u);
	uint32_t sgfsynr0 = rd(smmu + 0x50u);
	uint32_t sgfsynr1 = rd(smmu + 0x54u);
	uint32_t pg = (idr1 & (1u << 28)) ? 0x10000u : 0x1000u;
	uint32_t npg = 1u << (((idr1 >> 28) & 0x7u) + 1u);
	uint32_t nsmr = idr0 & 0xffu;
	uint32_t ncb = idr1 & 0xffu;
	if (nsmr > 128u) nsmr = 128u;
	if (ncb > 64u) ncb = 64u;
	if (npg == 0u || (uint64_t)npg * pg + (uint64_t)ncb * pg > 0x100000ULL) {
		say("smmu: unexpected geom pg=%#x npg=%u ncb=%u idr1=%08x\n", pg, npg, ncb, idr1);
		return;
	}
	say("smmu: IDR0=%08x IDR1=%08x CR0=%08x SGFSR=%08x SYNR=%08x/%08x pg=%#x npg=%u nsmr=%u ncb=%u\n",
	    idr0, idr1, cr0, sgfsr, sgfsynr0, sgfsynr1, pg, npg, nsmr, ncb);
	uint64_t cb_used = 0;
	int free_smr[2] = { -1, -1 }, nfree_smr = 0;
	for (uint32_t n = 0; n < nsmr; n++) {
		uint32_t smr = rd(smmu + 0x800u + 4u * n);
		uint32_t s2cr = rd(smmu + 0xc00u + 4u * n);
		if (!(smr & (1u << 31))) {
			if (nfree_smr < 2) free_smr[nfree_smr] = (int)n;
			nfree_smr++;
			continue;
		}
		uint32_t sid = smr & 0x7fffu;
		uint32_t mask = (smr >> 16) & 0x7fffu;
		uint32_t type = (s2cr >> 16) & 0x3u;
		uint32_t cb = s2cr & 0xffu;
		if (type == 0u && cb < 64u) cb_used |= 1ULL << cb;
		bool match_disp = ((0x800u & ~mask) == (sid & ~mask)) || (sid >= 0x800u && sid < 0x900u);
		if (!match_disp) continue;
		if (type == 0u && cb < ncb) {
			uint32_t cbar = rd(smmu + pg + 4u * cb);
			uint32_t cba2r = rd(smmu + pg + 0x800u + 4u * cb);
			vm_offset_t cbase = smmu + (npg + cb) * pg;
			uint32_t sctlr = rd(cbase + 0x00u);
			uint32_t tcr2 = rd(cbase + 0x10u);
			uint32_t ttbr0_lo = rd(cbase + 0x20u);
			uint32_t ttbr0_hi = rd(cbase + 0x24u);
			uint32_t tcr = rd(cbase + 0x30u);
			uint32_t mair0 = rd(cbase + 0x38u);
			uint32_t fsr = rd(cbase + 0x58u);
			uint32_t far_lo = rd(cbase + 0x60u);
			uint32_t far_hi = rd(cbase + 0x64u);
			say("smmu: DISP smr[%u]=%08x(sid=%#x mask=%#x) s2cr=%08x -> cb=%u CBAR=%08x CBA2R=%08x SCTLR=%08x TCR2=%08x TCR=%08x TTBR0=%08x%08x MAIR0=%08x FSR=%08x FAR=%08x%08x\n",
			    n, smr, sid, mask, s2cr, cb, cbar, cba2r, sctlr, tcr2, tcr, ttbr0_hi, ttbr0_lo, mair0, fsr, far_hi, far_lo);
		} else {
			say("smmu: DISP smr[%u]=%08x(sid=%#x mask=%#x) s2cr=%08x type=%u cb=%u\n",
			    n, smr, sid, mask, s2cr, type, cb);
		}
	}
	int free_cb[2] = { -1, -1 }, nfree_cb = 0;
	for (uint32_t c = 0; c < ncb; c++) {
		if (c < 64u && (cb_used & (1ULL << c))) continue;
		if (nfree_cb < 2) free_cb[nfree_cb] = (int)c;
		nfree_cb++;
	}
	say("smmu: free_smr=%d(%d,%d) free_cb=%d(%d,%d) [read-only probe complete]\n",
	    nfree_smr, free_smr[0], free_smr[1], nfree_cb, free_cb[0], free_cb[1]);
}

bool hakios_dada_scanout_wait_panel_tick(uint32_t limit_us);
bool
hakios_dada_scanout_wait_panel_tick(uint32_t limit_us)
{
	if (!sc.ready || sc.intf == 0 || !__atomic_load_n(&sc.on_panel, __ATOMIC_ACQUIRE)) {
		return true;
	}
	uint32_t start = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
	for (uint32_t waited = 0; waited < limit_us; waited += 150u) {
		if (dpu(INTF(sc.intf) + INTF_FRAME_COUNT) != start) {
			return true;
		}
		delay(150);
	}
	return false;
}
'''


def patch_dpu_fix25(s):
    s = f24.patch_dpu_fix24(s)
    s = r1(
        s,
        'int hakios_dada_scanout_init(uint64_t fb, uint32_t panel_w, uint32_t panel_h, uint32_t row_bytes, uint32_t frame_bytes);',
        SMMU_PROBE_CODE + '\nint hakios_dada_scanout_init(uint64_t fb, uint32_t panel_w, uint32_t panel_h, uint32_t row_bytes, uint32_t frame_bytes);',
    )
    s = r1(
        s,
        '\tlook(fb);\n',
        '\tlook(fb);\n\tsmmu_probe_dump();\n',
    )
    return s


def patch_fb_fix25(s):
    s = f24.patch_fb_fix24(s)
    s = r1(
        s,
        'extern "C" bool hakios_dada_panel_is_off(void);',
        'extern "C" bool hakios_dada_panel_is_off(void);\nextern "C" bool hakios_dada_scanout_wait_panel_tick(uint32_t limit_us);',
    )
    # Tearing guard if someone flips dadascan_zc=1 back on and hits full1to1 live fBase writes.
    s = r1(
        s,
        '\t\tif (full1to1 && fThreads > 1 && s->splashMem == NULL) {\n\t\t\tRowJob pjob = {};',
        '\t\tif (full1to1 && fThreads > 1 && s->splashMem == NULL) {\n'
        '\t\t\tif (fScan) (void)hakios_dada_scanout_wait_panel_tick(12000);\n'
        '\t\t\tRowJob pjob = {};',
    )
    return s


def patch_surface_fix25(s):
    s = f4.f2.patch_surface(s)
    # Add tunable dadascan_zc_filter_exact=1 to stop sid=2 exact-linear-size squatter claiming slot 1
    # + concise ZC_META log for first 16 backboardd >=1100x2500 surfaces.
    s = r1(
        s,
        '\tbool useSplashZc = false; uint64_t splashPa = 0; uint8_t * splashKva = NULL; uint32_t splashCap = 0; int splashSlot = -1;\n'
        '\tif (wrapped == NULL && planeCount == 0 && bpe == 4 && format == 0x42475241u && offset == 0) {\n'
        '\t\tchar zcProc[32] = ""; uint64_t gpuMapped64 = round_page_64((uint64_t) alloc + 4ull * (uint64_t) bpr) + PAGE_SIZE;\n'
        '\t\tproc_selfname(zcProc, sizeof(zcProc));\n'
        '\t\tif (strcmp(zcProc, "backboardd") == 0 && gpuMapped64 <= 0xffffffffull &&\n'
        '\t\t    hakios_dada_scanout_zc_eligible(width, height, (uint32_t) gpuMapped64)) {\n'
        '\t\t\tsplashSlot = hakios_dada_scanout_claim_slot((uint32_t) gpuMapped64, &splashPa, &splashKva, &splashCap);',
        '\tstatic TUNABLE(uint32_t, gZcFilterExact, "dadascan_zc_filter_exact", 1);\n'
        '\tbool useSplashZc = false; uint64_t splashPa = 0; uint8_t * splashKva = NULL; uint32_t splashCap = 0; int splashSlot = -1;\n'
        '\tif (wrapped == NULL && planeCount == 0 && bpe == 4 && format == 0x42475241u && offset == 0) {\n'
        '\t\tchar zcProc[32] = ""; uint64_t gpuMapped64 = round_page_64((uint64_t) alloc + 4ull * (uint64_t) bpr) + PAGE_SIZE;\n'
        '\t\tuint64_t exactBytes = round_page_64((uint64_t) bpr * (uint64_t) height);\n'
        '\t\tuint32_t skipExact = (gZcFilterExact != 0u && alloc <= exactBytes) ? 1u : 0u;\n'
        '\t\tproc_selfname(zcProc, sizeof(zcProc));\n'
        '\t\tif (strcmp(zcProc, "backboardd") == 0 && width >= 1100 && height >= 2500) {\n'
        '\t\t\tstatic uint32_t zc_meta_n;\n'
        '\t\t\tif (zc_meta_n < 16u) {\n'
        '\t\t\t\tIOLog("ZC_META #%u alloc=%u exact=%llu gpu=%llu bpr=%u %ux%u fmt=%.4s skip_exact=%u\\n",\n'
        '\t\t\t\t    ++zc_meta_n, alloc, (unsigned long long)exactBytes, (unsigned long long)gpuMapped64,\n'
        '\t\t\t\t    bpr, width, height, (const char *)&format, skipExact);\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (strcmp(zcProc, "backboardd") == 0 && skipExact == 0u && gpuMapped64 <= 0xffffffffull &&\n'
        '\t\t    hakios_dada_scanout_zc_eligible(width, height, (uint32_t) gpuMapped64)) {\n'
        '\t\t\tsplashSlot = hakios_dada_scanout_claim_slot((uint32_t) gpuMapped64, &splashPa, &splashKva, &splashCap);',
    )
    # Noise reduction: cap "no object behind the port" log 48 -> 4.
    s = r1(s, '\t\tif (said++ < 48) {', '\t\tif (said++ < 4) {')
    return s


def patch_camera_fix25(s):
    s = f4.patch_camera_fix4(s)
    # Always log parsed boot-args so we can immediately confirm dadacam_probe visibility.
    s = r1(
        s,
        '\tif (level == 0 && probe == 0) {\n\t\treturn;\n\t}',
        '\tsay("init: dadacam=%u probe=%u\\n", level, probe);\n\tif (level == 0 && probe == 0) {\n\t\treturn;\n\t}',
    )
    return s


def patch_wifi_fix25(s):
    # Noise reduction: cap bt_vsc_answered 0x2031 echo spam 120 -> 8.
    return r1(s, '\tif (bt_vsc_answered++ < 120) {', '\tif (bt_vsc_answered++ < 8) {')


def main():
    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
        (Path('osfmk/kern/sched_prim.c'), 'a53b0aed86d74abe95d07d88403c441303df18f336bad391ab7a462b3e47e5a0'),
        (Path('bsd/net/necp.c'), '6414ab599f4c60680e6c80670dab8da33af9f341e4ab4d35a3c0997b597fef06'),
        (Path('bsd/dev/hakios_dada_wifi.c'), sha256((f4.CACHE / 'xnu-dada-v97i/bsd/dev/hakios_dada_wifi.c').read_bytes()).hexdigest()),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f6.patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f24.patch_touch_fix24
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix25
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_fb_fix25
    f4.PATCHERS[Path('iokit/Kernel/MiniIOSurface.cpp')] = patch_surface_fix25
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f24.patch_cpu_fix24
    f4.PATCHERS[Path('bsd/dev/hakios_dada_camera.c')] = patch_camera_fix25
    f4.PATCHERS[Path('bsd/dev/hakios_dada_wifi.c')] = patch_wifi_fix25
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

    # Make a patched copy of dada_adsp_fastrpc.c (cap std_open_logs 64u -> 8u) without touching original zip.
    orig_imu_here = dada_imu.HERE
    patched_imu_dir = OUT / 'fix25-imu-src'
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

        def fix25_run(cmd, *rargs, **rkwargs):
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

        f4.rd.subprocess.run = fix25_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix25: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    need = (
        *dada_imu.IMU_MARKERS,
        b'fast_pri',
        b'dadagov_sustain_ms',
        b'necp_signid=1: Darwin 27 CHECK_SIGNING_IDENTIFIER',
        b'dadacam_probe',
        b'dcam: init: dadacam=',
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
            raise ValueError(f'fix25 kernel missing marker {m!r}')
    if b'dadascan_zc_all3' in kb:
        raise ValueError('fix25 kernel must NOT contain dadascan_zc_all3')

    # Build cmdline with dadacam_probe=1 placed EARLY (right after dadascan=1) and trimmed redundant tokens.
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
    assert len(new_cmd) < 920, f'cmdline too long for loader prefix: {len(new_cmd)}'
    entries['kernel'] = (0, kb)
    entries['cmdline'] = (flags, new_cmd)
    payload = f4.pack_payload(entries)
    assert len(payload) <= f4.MAX_STAGE_SIZE
    XNUP_OUT.write_bytes(payload)
    print(f'FIX25 cmdline ({len(new_cmd)}/920 B): OK (dadacam_probe=1 right after dadascan=1)')
    print(f'FIX25 ALL MARKERS OK ({len(need)} markers + 0 forbidden)!')
    print(f'WROTE {XNUP_OUT} ({len(payload)} B, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
