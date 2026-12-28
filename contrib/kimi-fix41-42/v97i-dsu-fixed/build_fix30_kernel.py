"""Build fix30 kernel (xnu-dada-v97i-cell-en3f-fix30.macho + kernel-stage-cell-en3f-fix30.xnup).

Builds directly on fix29's verified 100% dynamic Stage-1 SMMU zero-copy (1201/1201 ZC,
0 faults, visually verified on hardware).

Micro-optimization:
- In dd_map(), on an LRU slot cache hit (key == pixels && bytes == bytes), verify only
  4 sample pages (0, pages/3, 2*pages/3, pages-1) via kvtophys() instead of re-walking
  all ~3,130 pages (~12.2 MiB) every frame.
- On any mismatch (VA reuse), fall through seamlessly to the full page walk + dc cvac +
  TLBIASID.
- Tracks hits/remaps/tlb and map_avg_us/flush_avg_us per 512 frames for exact timing proof.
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

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix30.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix30.xnup'

OLD_DD_SLOT = r'''	struct {
		const void *key;
		uint32_t bytes;
		uint64_t used;
	} slot[DD_SLOTS];
	uint64_t shows, remaps, tlb_flushes;
	uint32_t last_iova;'''

NEW_DD_SLOT = r'''	struct {
		const void *key;
		uint32_t bytes;
		uint32_t pages;
		uint64_t used;
		uint64_t pa_chk[4];
	} slot[DD_SLOTS];
	uint64_t shows, hits, remaps, tlb_flushes;
	uint64_t map_ticks, flush_ticks;
	uint32_t last_iova;'''

OLD_DD_MAP = r'''	if (s == DD_SLOTS) {
		s = oldest;
		dd.slot[s].key = pixels;
		dd.slot[s].bytes = bytes;
		dd.remaps++;
	}
	dd.slot[s].used = now;

	bool changed = false;
	for (uint32_t p = 0; p < pages; p++) {
		uint64_t pa = kvtophys((vm_offset_t)(first + ((uintptr_t)p << 12)));
		if (pa == 0) return 0u;
		volatile uint64_t *entry = &dd_tbl(2u + s * DD_SLOT_TABLES + (p >> 9))[p & 511u];
		uint64_t want = (pa & ~0xfffULL) | DD_ATTR_NC | 3ULL;
		if (*entry != want) {
			*entry = want;
			changed = true;
		}
	}
	if (changed) {
		dd_clean((const void *)dd_tbl(2u + s * DD_SLOT_TABLES), DD_SLOT_TABLES * 4096u);
		dd_tlb_flush();
	}
	return (uint32_t)(DD_IOVA_BASE + (uint64_t)s * DD_SLOT_BYTES + ((uintptr_t)pixels & 0xfffu));'''

NEW_DD_MAP = r'''	uint32_t chk_idx[4] = { 0u, pages / 3u, (pages * 2u) / 3u, pages - 1u };
	if (s != DD_SLOTS && dd.slot[s].pages == pages) {
		bool fast_ok = true;
		for (unsigned k = 0; k < 4u; k++) {
			uint64_t pa = kvtophys((vm_offset_t)(first + ((uintptr_t)chk_idx[k] << 12)));
			if (pa == 0 || (pa & ~0xfffULL) != dd.slot[s].pa_chk[k]) {
				fast_ok = false;
				break;
			}
		}
		if (fast_ok) {
			dd.slot[s].used = now;
			dd.hits++;
			return (uint32_t)(DD_IOVA_BASE + (uint64_t)s * DD_SLOT_BYTES + ((uintptr_t)pixels & 0xfffu));
		}
	}
	if (s == DD_SLOTS) {
		s = oldest;
		dd.slot[s].key = pixels;
		dd.slot[s].bytes = bytes;
		dd.slot[s].pages = pages;
		dd.remaps++;
	} else {
		dd.slot[s].pages = pages;
		dd.remaps++;
	}
	dd.slot[s].used = now;

	bool changed = false;
	for (uint32_t p = 0; p < pages; p++) {
		uint64_t pa = kvtophys((vm_offset_t)(first + ((uintptr_t)p << 12)));
		if (pa == 0) return 0u;
		uint64_t pa_pg = pa & ~0xfffULL;
		for (unsigned k = 0; k < 4u; k++) {
			if (p == chk_idx[k]) dd.slot[s].pa_chk[k] = pa_pg;
		}
		volatile uint64_t *entry = &dd_tbl(2u + s * DD_SLOT_TABLES + (p >> 9))[p & 511u];
		uint64_t want = pa_pg | DD_ATTR_NC | 3ULL;
		if (*entry != want) {
			*entry = want;
			changed = true;
		}
	}
	if (changed) {
		dd_clean((const void *)dd_tbl(2u + s * DD_SLOT_TABLES), DD_SLOT_TABLES * 4096u);
		dd_tlb_flush();
	}
	return (uint32_t)(DD_IOVA_BASE + (uint64_t)s * DD_SLOT_BYTES + ((uintptr_t)pixels & 0xfffu));'''

OLD_DD_SHOW_TIMING = r'''	uint32_t iova = dd_map(pixels, bytes);
	if (iova == 0u) return false;
	if (!await_scanout_flush(20000)) return false;'''

NEW_DD_SHOW_TIMING = r'''	uint64_t t0 = mach_absolute_time();
	uint32_t iova = dd_map(pixels, bytes);
	uint64_t t1 = mach_absolute_time();
	dd.map_ticks += t1 - t0;
	if (iova == 0u) return false;
	if (!await_scanout_flush(20000)) return false;
	dd.flush_ticks += mach_absolute_time() - t1;'''

OLD_DD_LOG = r'''		if (dd.shows == 1u || (dd.shows & 511u) == 1u) {
			say("dd: %llu dynamic ZC frames (remaps=%llu tlb=%llu last_iova=%#x FSR=%08x SGFSR=%08x)\n",
			    dd.shows, dd.remaps, dd.tlb_flushes, iova, fsr, sgfsr);
		}'''

NEW_DD_LOG = r'''		if (dd.shows == 1u || (dd.shows & 511u) == 1u) {
			uint64_t map_ns = 0, flush_ns = 0;
			absolutetime_to_nanoseconds(dd.map_ticks, &map_ns);
			absolutetime_to_nanoseconds(dd.flush_ticks, &flush_ns);
			say("dd: %llu dynamic ZC frames (hits=%llu remaps=%llu tlb=%llu map_avg=%llu us flush_avg=%llu us last_iova=%#x FSR=%08x SGFSR=%08x)\n",
			    dd.shows, dd.hits, dd.remaps, dd.tlb_flushes,
			    map_ns / dd.shows / 1000ULL, flush_ns / dd.shows / 1000ULL,
			    iova, fsr, sgfsr);
		}'''


def patch_dpu_fix30(s):
    s = f29.patch_dpu_fix29(s)
    s = r1(s, OLD_DD_SLOT, NEW_DD_SLOT)
    s = r1(s, OLD_DD_MAP, NEW_DD_MAP)
    s = r1(s, OLD_DD_SHOW_TIMING, NEW_DD_SHOW_TIMING)
    s = r1(s, OLD_DD_LOG, NEW_DD_LOG)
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix30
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
    patched_imu_dir = OUT / 'fix30-imu-src'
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

        def fix30_run(cmd, *rargs, **rkwargs):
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

        f4.rd.subprocess.run = fix30_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix30: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    for m in (b'dadascan_dd', b'dd: READY! 6-slot dynamic SMMU zero-copy ON', b'map_avg=', b'flush_avg='):
        if m not in kb:
            raise ValueError(f'fix30 kernel missing marker {m!r}')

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
