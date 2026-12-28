"""Build fix28 kernel (xnu-dada-v97i-cell-en3f-fix28.macho + kernel-stage-cell-en3f-fix28.xnup).

Builds directly on fix26 + fix27 boot-args (`dadagpu_preempt=1`, `tu-autotune=0`) and adds a
100% reversible, self-healing **live QSMMU-v500 Stage-1 zero-copy test** (`dadascan_smmu_test=1`)
right inside `hakios_dada_dpu.c`:
- STEP-A: Programs `cb=2` in exact SM8750 QSMMU-v500 order (`CBA2R=1` -> `CBAR` -> `TCR2` ->
  `TCR` -> ASID-tagged `TTBR0` -> `TLBIASID` -> non-stalling `SCTLR_ON`) with a 1:1 39-bit
  identity table covering splash (`0xfc800000`) and all DRAM, waits 40 ms, logs `FSR/FAR/FSYNR0/
  SGFSR/frames`.
- STEP-B (only if STEP-A passes): Points `VIG0/VIG1` at IOVA `0x40000000` mapped to a single
  4 KB **normal kernel RAM** page (outside `splash_region`!) for 40 ms, logs `FSR/FAR/FSYNR0/
  SGFSR/frames`, then **always** restores `VIG0/VIG1` and original `cb=2` registers so the rest
  of the boot proceeds normally.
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
import build_fix26_kernel as f26  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix28.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix28.xnup'

SMMU_TEST_INCLUDES = r'''#include <vm/vm_kern_xnu.h>
extern uint64_t kvtophys(vm_offset_t va);
'''

SMMU_TEST_CODE = r'''
static TUNABLE(uint32_t, scan_smmu_test, "dadascan_smmu_test", 1);

static void
smmu_dcache_clean(const void *ptr, size_t len)
{
	uintptr_t p = (uintptr_t)ptr & ~(uintptr_t)63u;
	uintptr_t end = (uintptr_t)ptr + len;
	for (; p < end; p += 64u) {
		__asm__ volatile ("dc cvac, %0" :: "r" (p) : "memory");
	}
	__asm__ volatile ("dsb sy" ::: "memory");
}

static void
smmu_live_test(uint64_t fb)
{
	if (!scan_smmu_test || sc.ctl == ~0u || sc.intf == 0u || sc.pipes == 0u) return;
	vm_offset_t smmu = ml_io_map(0x15000000UL, 0x100000UL);
	if (smmu == 0) {
		say("smmu-test: map 0x15000000 failed\n");
		return;
	}
	const uint32_t pg = 0x1000u, npg = 128u, cb = 2u;
	vm_offset_t gr1 = smmu + pg;
	vm_offset_t cbase = smmu + (npg + cb) * pg;

	uint32_t old_sctlr = rd(cbase + 0x00u);
	uint32_t old_tcr2 = rd(cbase + 0x10u);
	uint32_t old_ttbr0_lo = rd(cbase + 0x20u);
	uint32_t old_ttbr0_hi = rd(cbase + 0x24u);
	uint32_t old_tcr = rd(cbase + 0x30u);
	uint32_t old_mair0 = rd(cbase + 0x38u);
	uint32_t old_cbar = rd(gr1 + 4u * cb);
	uint32_t old_cba2r = rd(gr1 + 0x800u + 4u * cb);

	/* Allocate 4 x 4 KB pages (L1, L2, L3, normal-RAM test pixel page) */
	vm_offset_t mem = 0;
	if (kmem_alloc(kernel_map, &mem, 4u * 4096u, KMA_KOBJECT | KMA_ZERO | KMA_DATA, VM_KERN_MEMORY_IOKIT) != KERN_SUCCESS) {
		say("smmu-test: kmem_alloc failed\n");
		return;
	}
	uint64_t *l1 = (uint64_t *)(mem + 0u * 4096u);
	uint64_t *l2 = (uint64_t *)(mem + 1u * 4096u);
	uint64_t *l3 = (uint64_t *)(mem + 2u * 4096u);
	uint32_t *pix = (uint32_t *)(mem + 3u * 4096u);
	for (unsigned i = 0; i < 1024u; i++) pix[i] = 0xff226688u; /* Normal RAM marker */

	uint64_t l1_pa = kvtophys((vm_offset_t)l1);
	uint64_t l2_pa = kvtophys((vm_offset_t)l2);
	uint64_t l3_pa = kvtophys((vm_offset_t)l3);
	uint64_t pix_pa = kvtophys((vm_offset_t)pix);
	const uint64_t block_attr = (1ULL << 10) /* AF */ | (3ULL << 8) /* ISH */ | (0ULL << 2) /* MAIR0[0]=NC */ | 1ULL;
	const uint64_t page_attr = (1ULL << 10) /* AF */ | (3ULL << 8) /* ISH */ | (0ULL << 2) /* MAIR0[0]=NC */ | 3ULL;

	/* L1: 0..64 GiB 1:1 1 GiB blocks, except index 1 (1..2 GiB) via L2 */
	for (uint64_t i = 0; i < 64u; i++) {
		l1[i] = (i << 30) | block_attr;
	}
	l1[1] = l2_pa | 3ULL;
	/* L2: 1..2 GiB 1:1 2 MiB blocks, except first 8 slots (0x40000000..0x40ffffff = 16 MiB) -> L3 */
	for (uint64_t i = 0; i < 512u; i++) {
		l2[i] = ((1ULL << 30) + (i << 21)) | block_attr;
	}
	for (uint64_t i = 0; i < 8u; i++) {
		l2[i] = l3_pa | 3ULL;
	}
	/* L3: every 4 KB page in 2 MiB points to our single normal-RAM page pix_pa */
	for (uint64_t i = 0; i < 512u; i++) {
		l3[i] = pix_pa | page_attr;
	}
	smmu_dcache_clean((const void *)mem, 4u * 4096u);

	/* Exact SM8750 QSMMU-v500 programming order (matches redwood_wifi.c & hakios_dada_gpu.c) */
	uint64_t root = l1_pa | ((uint64_t)cb << 48);
	const uint32_t cbar_s1 = (1u << 16) | (3u << 8) | (0xfu << 12); /* 0x1f300 */
	const uint32_t tcr2_val = 2u | (1u << 4) | (7u << 15); /* 40-bit PA, ASID16, SEP=7 */
	const uint32_t tcr_val = 25u | (1u << 8) | (1u << 10) | (3u << 12) | (1u << 23); /* 39-bit VA, cached walk */
	const uint32_t sctlr_on = (1u << 0) | (1u << 1) | (1u << 2) | (1u << 5) | (1u << 8) | (1u << 12);

	wr(cbase + 0x00u, 0u);
	wr(gr1 + 0x800u + 4u * cb, 1u);
	wr(gr1 + 4u * cb, cbar_s1);
	wr(cbase + 0x10u, tcr2_val);
	wr(cbase + 0x30u, tcr_val);
	wr(cbase + 0x20u, (uint32_t)root);
	wr(cbase + 0x24u, (uint32_t)(root >> 32));
	wr(cbase + 0x28u, 0u);
	wr(cbase + 0x2cu, 0u);
	wr(cbase + 0x38u, 0xf404ff44u);
	wr(cbase + 0x3cu, 0u);
	wr(cbase + 0x58u, 0xc00001feu);
	wr(cbase + 0x610u, cb); /* TLBIASID */
	wr(cbase + 0x7f0u, 1u); /* TLBSYNC */
	for (unsigned i = 0; i < 1000u && (rd(cbase + 0x7f4u) & 1u); i++) delay(10);
	wr(cbase + 0x00u, sctlr_on);

	uint32_t rb_sctlr = rd(cbase + 0x00u);
	uint32_t rb_cbar = rd(gr1 + 4u * cb);
	uint32_t rb_ttbr0 = rd(cbase + 0x20u);
	uint32_t f0 = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
	IOSleep(40);
	uint32_t f1 = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
	uint32_t fsr_a = rd(cbase + 0x58u);
	uint32_t far_a_lo = rd(cbase + 0x60u);
	uint32_t far_a_hi = rd(cbase + 0x64u);
	uint32_t fsynr_a = rd(cbase + 0x68u);
	uint32_t sgfsr_a = rd(smmu + 0x48u);
	say("smmu-test: STEP-A (1:1 splash %#llx) rb_sctlr=%08x rb_cbar=%08x rb_ttbr0=%08x FSR=%08x FAR=%08x%08x FSYNR0=%08x SGFSR=%08x frames=+%u -> %s\n",
	    (unsigned long long)fb, rb_sctlr, rb_cbar, rb_ttbr0, fsr_a, far_a_hi, far_a_lo, fsynr_a, sgfsr_a, f1 - f0,
	    ((rb_sctlr & 1u) && (fsr_a & 0x1feu) == 0u && f1 != f0) ? "PASS" : "FAIL");

	if ((rb_sctlr & 1u) && (fsr_a & 0x1feu) == 0u && f1 != f0) {
		wr(cbase + 0x58u, 0xc00001feu);
		/* Point active pipes at IOVA 0x40000000 -> normal kernel RAM pix_pa! */
		for (unsigned p = 0; p < PIPES; p++) {
			if (!(sc.pipes & (1u << p))) continue;
			vm_offset_t b = sc.mdss + MDP + sspp[p].base;
			wr(b + SSPP_SRC0_ADDR, 0x40000000u);
		}
		kick();
		(void)flush_taken(40000);
		uint32_t f2 = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
		IOSleep(40);
		uint32_t f3 = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
		uint32_t fsr_b = rd(cbase + 0x58u);
		uint32_t far_b_lo = rd(cbase + 0x60u);
		uint32_t far_b_hi = rd(cbase + 0x64u);
		uint32_t fsynr_b = rd(cbase + 0x68u);
		uint32_t sgfsr_b = rd(smmu + 0x48u);
		say("smmu-test: STEP-B (IOVA 0x40000000 -> normal RAM pa=%#llx) FSR=%08x FAR=%08x%08x FSYNR0=%08x SGFSR=%08x frames=+%u -> %s\n",
		    (unsigned long long)pix_pa, fsr_b, far_b_hi, far_b_lo, fsynr_b, sgfsr_b, f3 - f2,
		    ((fsr_b & 0x1feu) == 0u && f3 != f2) ? "PASS" : "FAIL");
		/* Restore pipes back to boot framebuffer before restoring SMMU! */
		for (unsigned p = 0; p < PIPES; p++) {
			if (!(sc.pipes & (1u << p))) continue;
			vm_offset_t b = sc.mdss + MDP + sspp[p].base;
			wr(b + SSPP_SRC0_ADDR, sc.saved[p][4]);
		}
		kick();
		(void)flush_taken(40000);
	}

	/* Always restore original cb=2 state so boot proceeds safely. */
	wr(cbase + 0x00u, 0u);
	wr(cbase + 0x58u, 0xc00001feu);
	wr(cbase + 0x610u, cb);
	wr(cbase + 0x7f0u, 1u);
	for (unsigned i = 0; i < 1000u && (rd(cbase + 0x7f4u) & 1u); i++) delay(10);
	wr(gr1 + 0x800u + 4u * cb, old_cba2r);
	wr(gr1 + 4u * cb, old_cbar);
	wr(cbase + 0x10u, old_tcr2);
	wr(cbase + 0x30u, old_tcr);
	wr(cbase + 0x20u, old_ttbr0_lo);
	wr(cbase + 0x24u, old_ttbr0_hi);
	wr(cbase + 0x38u, old_mair0);
	wr(cbase + 0x00u, old_sctlr);
	say("smmu-test: restored cb=2 (SCTLR=%08x CBAR=%08x)\n", rd(cbase + 0x00u), rd(gr1 + 4u * cb));
}
'''


def patch_dpu_fix28(s):
    s = f25.patch_dpu_fix25(s)
    s = r1(s, '#include <sys/systm.h>\n', '#include <sys/systm.h>\n' + SMMU_TEST_INCLUDES)
    s = r1(s, 'static void\nsmmu_probe_dump(void)', SMMU_TEST_CODE + '\nstatic void\nsmmu_probe_dump(void)')
    # Run smmu_live_test() right after sc.ctl/sc.intf/sc.pipes/sc.saved are populated!
    s = r1(
        s,
        '\tsc.flush |= CTL_FLUSH_CTL;\n',
        '\tsc.flush |= CTL_FLUSH_CTL;\n\tsmmu_live_test(fb);\n',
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix28
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f25.patch_fb_fix25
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
    patched_imu_dir = OUT / 'fix28-imu-src'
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

        def fix28_run(cmd, *rargs, **rkwargs):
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

        f4.rd.subprocess.run = fix28_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix28: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    for m in (b'dadascan_smmu_test', b'smmu-test: STEP-A', b'smmu-test: STEP-B', b'restored cb=2'):
        if m not in kb:
            raise ValueError(f'fix28 kernel missing marker {m!r}')

    # Reuse fix27's exact cmdline (dadagpu_preempt=1 default, tu-autotune=0, dadacam_probe=1)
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
