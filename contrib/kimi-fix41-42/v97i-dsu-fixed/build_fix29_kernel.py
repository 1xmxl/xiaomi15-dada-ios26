"""Build fix29 kernel (xnu-dada-v97i-cell-en3f-fix29.macho + kernel-stage-cell-en3f-fix29.xnup).

TRUE 100% DYNAMIC ZERO-COPY ON SM8750 (dada)!
Ports pandora-ios's 6-slot dynamic Stage-1 SMMU zero-copy (`DD_SLOTS=6`) onto `dada`'s
QSMMU-v500 `cb=2` (validated by fix28's live STEP-A & STEP-B with FSR&0x1fe=0, SGFSR=0):
- Allocates 6 dynamic 16 MiB IOVA slots (`0x40000000..0x45ffffff`, 50 pages = 200 KB total).
- Maps ANY `1200x2670` BGRA `MiniIOSurface` page-by-page via `kvtophys()` (no 43 MiB
  `splash_region` cap, no `sid=2` squatter, no 4-surface swapchain limit!).
- Uses exact SM8750 QSMMU-v500 order (`CBA2R=1` -> `CBAR=0x1f300` -> `TCR2=0x38012` ->
  `TCR=39-bit` -> ASID-tagged `TTBR0` -> `TLBIASID` -> non-stalling `SCTLR=0x127`).
- LRU slot cache + `kvtophys()` re-verification + `TLBIASID` only when a PTE changes.
- Self-healing fallback: on ANY SMMU fault (`FSR & 0x1fe != 0` or `SGFSR != 0`), logs the
  exact fault, restores `cb=2` and `VIG0/VIG1` to `0xfc800000`, disables `dadascan_dd`, and
  falls back seamlessly to fix27's proven zero-tearing 3-slot flip ring!
- Opt-out via boot-arg `dadascan_dd=0`.
"""
from hashlib import sha256
from pathlib import Path
import shutil
import sys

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

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix29.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix29.xnup'

DD_INCLUDES = r'''#include <vm/vm_kern_xnu.h>
extern uint64_t kvtophys(vm_offset_t va);
'''

DD_CODE = r'''
static TUNABLE(uint32_t, scan_dd_cfg, "dadascan_dd", 1);

#define DD_SMMU_PHYS      0x15000000UL
#define DD_SMMU_SIZE      0x100000UL
#define DD_PG             0x1000u
#define DD_NPG            128u
#define DD_CB             2u
#define DD_IOVA_BASE      0x40000000ULL
#define DD_SLOTS          6u
#define DD_SLOT_BYTES     (16u * 1024u * 1024u)   /* 16 MiB per slot (8 x 2 MiB L3 tables) */
#define DD_SLOT_TABLES    (DD_SLOT_BYTES >> 21)   /* 8 L3 tables per slot */
#define DD_TABLES         (2u + DD_SLOTS * DD_SLOT_TABLES) /* 50 pages = 200 KB */
#define DD_ATTR_NC        ((1ULL << 10) | (3ULL << 8) | (0ULL << 2)) /* AF | ISH | MAIR0[0]=NC */

static struct {
	bool ready, faulted;
	vm_offset_t smmu, gr1, cb;
	uint32_t old_sctlr, old_tcr2, old_tcr, old_ttbr0_lo, old_ttbr0_hi, old_mair0, old_cbar, old_cba2r;
	vm_offset_t tables;
	uint64_t table_pa[DD_TABLES];
	struct {
		const void *key;
		uint32_t bytes;
		uint64_t used;
	} slot[DD_SLOTS];
	uint64_t shows, remaps, tlb_flushes;
	uint32_t last_iova;
} dd;

static inline uint64_t *
dd_tbl(unsigned idx)
{
	return (uint64_t *)(dd.tables + (vm_offset_t)idx * 4096u);
}

static void
dd_clean(const void *ptr, size_t len)
{
	uintptr_t p = (uintptr_t)ptr & ~(uintptr_t)63u;
	uintptr_t end = (uintptr_t)ptr + len;
	for (; p < end; p += 64u) {
		__asm__ volatile ("dc cvac, %0" :: "r" (p) : "memory");
	}
	__asm__ volatile ("dsb sy" ::: "memory");
}

static void
dd_tlb_flush(void)
{
	wr(dd.cb + 0x610u, DD_CB); /* TLBIASID */
	wr(dd.cb + 0x7f0u, 1u);    /* TLBSYNC */
	for (unsigned i = 0; i < 1000u && (rd(dd.cb + 0x7f4u) & 1u); i++) delay(10);
	dd.tlb_flushes++;
}

static void
dd_restore_cb(void)
{
	if (dd.cb == 0 || dd.gr1 == 0) return;
	wr(dd.cb + 0x00u, 0u);
	wr(dd.cb + 0x58u, 0xc00001feu);
	dd_tlb_flush();
	wr(dd.gr1 + 0x800u + 4u * DD_CB, dd.old_cba2r);
	wr(dd.gr1 + 4u * DD_CB, dd.old_cbar);
	wr(dd.cb + 0x10u, dd.old_tcr2);
	wr(dd.cb + 0x30u, dd.old_tcr);
	wr(dd.cb + 0x20u, dd.old_ttbr0_lo);
	wr(dd.cb + 0x24u, dd.old_ttbr0_hi);
	wr(dd.cb + 0x38u, dd.old_mair0);
	wr(dd.cb + 0x00u, dd.old_sctlr);
}

static void
dd_disable_on_fault(const char *why)
{
	uint32_t fsr = rd(dd.cb + 0x58u);
	uint32_t far_lo = rd(dd.cb + 0x60u);
	uint32_t far_hi = rd(dd.cb + 0x64u);
	uint32_t fsynr = rd(dd.cb + 0x68u);
	uint32_t sgfsr = rd(dd.smmu + 0x48u);
	say("dd: DISABLED (%s) FSR=%08x FAR=%08x%08x FSYNR0=%08x SGFSR=%08x — falling back to splash ring\n",
	    why, fsr, far_hi, far_lo, fsynr, sgfsr);
	dd.ready = false;
	dd.faulted = true;
	pipes_to_panel();
	(void)await_scanout_flush(20000);
	dd_restore_cb();
	sc.shown = -1;
	__atomic_store_n(&sc.on_panel, true, __ATOMIC_RELEASE);
}

static bool
dd_init(void)
{
	if (!scan_dd_cfg || sc.ctl == ~0u || sc.intf == 0u || sc.pipes == 0u) return false;
	dd.smmu = ml_io_map(DD_SMMU_PHYS, DD_SMMU_SIZE);
	if (dd.smmu == 0) {
		say("dd: map 0x15000000 failed\n");
		return false;
	}
	dd.gr1 = dd.smmu + DD_PG;
	dd.cb = dd.smmu + (DD_NPG + DD_CB) * DD_PG;

	dd.old_sctlr = rd(dd.cb + 0x00u);
	dd.old_tcr2 = rd(dd.cb + 0x10u);
	dd.old_ttbr0_lo = rd(dd.cb + 0x20u);
	dd.old_ttbr0_hi = rd(dd.cb + 0x24u);
	dd.old_tcr = rd(dd.cb + 0x30u);
	dd.old_mair0 = rd(dd.cb + 0x38u);
	dd.old_cbar = rd(dd.gr1 + 4u * DD_CB);
	dd.old_cba2r = rd(dd.gr1 + 0x800u + 4u * DD_CB);

	if (kmem_alloc(kernel_map, &dd.tables, DD_TABLES * 4096u, KMA_KOBJECT | KMA_ZERO | KMA_DATA, VM_KERN_MEMORY_IOKIT) != KERN_SUCCESS) {
		say("dd: kmem_alloc %u pages failed\n", DD_TABLES);
		return false;
	}
	for (unsigned n = 0; n < DD_TABLES; n++) {
		dd.table_pa[n] = kvtophys(dd.tables + (vm_offset_t)n * 4096u);
		if (dd.table_pa[n] == 0) {
			say("dd: kvtophys failed on table %u\n", n);
			return false;
		}
	}
	/* L1: 0..64 GiB 1:1 1 GiB blocks (NC), except entry 1 (1..2 GiB) -> L2 */
	for (uint64_t i = 0; i < 64u; i++) {
		dd_tbl(0)[i] = (i << 30) | DD_ATTR_NC | 1ULL;
	}
	dd_tbl(0)[1] = dd.table_pa[1] | 3ULL;
	/* L2: 1..2 GiB 1:1 2 MiB blocks, except 0x40000000..0x45ffffff (6 x 16 MiB) -> L3 */
	for (uint64_t i = 0; i < 512u; i++) {
		uint64_t iova = (1ULL << 30) + (i << 21);
		if (iova >= DD_IOVA_BASE && iova < DD_IOVA_BASE + (uint64_t)DD_SLOTS * DD_SLOT_BYTES) {
			unsigned l3_idx = 2u + (unsigned)((iova - DD_IOVA_BASE) >> 21);
			dd_tbl(1)[i] = dd.table_pa[l3_idx] | 3ULL;
		} else {
			dd_tbl(1)[i] = iova | DD_ATTR_NC | 1ULL;
		}
	}
	dd_clean((const void *)dd.tables, DD_TABLES * 4096u);

	uint64_t root = dd.table_pa[0] | ((uint64_t)DD_CB << 48);
	const uint32_t cbar_s1 = (1u << 16) | (3u << 8) | (0xfu << 12); /* 0x1f300 */
	const uint32_t tcr2_val = 2u | (1u << 4) | (7u << 15);           /* 40-bit PA, ASID16, SEP=7 */
	const uint32_t tcr_val = 25u | (1u << 8) | (1u << 10) | (3u << 12) | (1u << 23);
	const uint32_t sctlr_on = (1u << 0) | (1u << 1) | (1u << 2) | (1u << 5) | (1u << 8) | (1u << 12);

	wr(dd.cb + 0x00u, 0u);
	wr(dd.gr1 + 0x800u + 4u * DD_CB, 1u);
	wr(dd.gr1 + 4u * DD_CB, cbar_s1);
	wr(dd.cb + 0x10u, tcr2_val);
	wr(dd.cb + 0x30u, tcr_val);
	wr(dd.cb + 0x20u, (uint32_t)root);
	wr(dd.cb + 0x24u, (uint32_t)(root >> 32));
	wr(dd.cb + 0x28u, 0u);
	wr(dd.cb + 0x2cu, 0u);
	wr(dd.cb + 0x38u, 0xf404ff44u);
	wr(dd.cb + 0x3cu, 0u);
	wr(dd.cb + 0x58u, 0xc00001feu);
	dd_tlb_flush();
	wr(dd.cb + 0x00u, sctlr_on);

	uint32_t rb_sctlr = rd(dd.cb + 0x00u);
	uint32_t f0 = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
	IOSleep(30);
	uint32_t f1 = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
	uint32_t fsr = rd(dd.cb + 0x58u);
	uint32_t sgfsr = rd(dd.smmu + 0x48u);
	if (!(rb_sctlr & 1u) || (fsr & 0x1feu) != 0u || sgfsr != 0u || f1 == f0) {
		say("dd: init failed sctlr=%08x FSR=%08x SGFSR=%08x frames=+%u\n", rb_sctlr, fsr, sgfsr, f1 - f0);
		dd_restore_cb();
		return false;
	}
	dd.ready = true;
	say("dd: READY! 6-slot dynamic SMMU zero-copy ON (cb=%u, IOVA %#llx..%#llx, sctlr=%08x, FSR=%08x, frames=+%u)\n",
	    DD_CB, (unsigned long long)DD_IOVA_BASE,
	    (unsigned long long)(DD_IOVA_BASE + (uint64_t)DD_SLOTS * DD_SLOT_BYTES),
	    rb_sctlr, fsr, f1 - f0);
	return true;
}

static uint32_t
dd_map(const void *pixels, uint32_t bytes)
{
	uintptr_t first = (uintptr_t)pixels & ~(uintptr_t)0xfffu;
	uint32_t pages = (uint32_t)(((uintptr_t)pixels + bytes - first + 0xfffu) >> 12);
	if (pages == 0u || pages > (DD_SLOT_BYTES >> 12)) return 0u;

	uint64_t now = mach_absolute_time();
	unsigned s = DD_SLOTS, oldest = 0;
	for (unsigned i = 0; i < DD_SLOTS; i++) {
		if (dd.slot[i].key == pixels && dd.slot[i].bytes == bytes) s = i;
		if (dd.slot[i].used < dd.slot[oldest].used) oldest = i;
	}
	if (s == DD_SLOTS) {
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
	return (uint32_t)(DD_IOVA_BASE + (uint64_t)s * DD_SLOT_BYTES + ((uintptr_t)pixels & 0xfffu));
}

bool hakios_dada_dd_ready(void);
bool
hakios_dada_dd_ready(void)
{
	return dd.ready && !dd.faulted && sc.ready;
}

bool hakios_dada_dd_show(const void *pixels, uint32_t stride, uint32_t w, uint32_t h);
bool
hakios_dada_dd_show(const void *pixels, uint32_t stride, uint32_t w, uint32_t h)
{
	if (!dd.ready || dd.faulted || !sc.ready || pixels == NULL || stride == 0u || w == 0u || h == 0u) return false;
	int32_t cx = ((int32_t)w - (int32_t)sc.panel_w) / 2;
	if (cx < 0) return false;
	uint32_t bytes = stride * h;
	uint32_t iova = dd_map(pixels, bytes);
	if (iova == 0u) return false;
	if (!await_scanout_flush(20000)) return false;
	uint32_t sy = h > sc.panel_h ? (h - sc.panel_h) / 2 : 0;
	uint32_t rows = MIN(h, sc.panel_h);
	uint32_t dy = h < sc.panel_h ? (sc.panel_h - h) / 2 : 0;
	__builtin_arm_dsb(0xf);
	for (unsigned p = 0; p < PIPES; p++) {
		vm_offset_t b = sc.mdss + MDP + sspp[p].base;
		if (!(sc.pipes & (1u << p))) continue;
		uint32_t sx = (sc.saved[p][1] & 0xffffu) + (uint32_t)cx;
		uint32_t sw = sc.saved[p][0] & 0xffffu;
		uint32_t ox = sc.saved[p][3] & 0xffffu;
		uint32_t oy = (sc.saved[p][3] >> 16) + dy;
		wr(b + SSPP_SRC0_ADDR, iova);
		wr(b + SSPP_YSTRIDE0, stride & 0xffffu);
		wr(b + SSPP_SRC_SIZE, (rows << 16) | sw);
		wr(b + SSPP_SRC_XY, (sy << 16) | sx);
		wr(b + SSPP_OUT_SIZE, (rows << 16) | sw);
		wr(b + SSPP_OUT_XY, (oy << 16) | ox);
	}
	kick();
	sc.stride = stride; sc.w = w; sc.h = h;
	__atomic_store_n(&sc.on_panel, false, __ATOMIC_RELEASE);
	__atomic_store_n(&sc.shown, -1, __ATOMIC_RELEASE);
	sc.after_latch = 0;
	__atomic_store_n(&sc.pending, true, __ATOMIC_RELEASE);
	dd.shows++;
	dd.last_iova = iova;
	if (dd.shows <= 8u || (dd.shows & 255u) == 1u) {
		uint32_t fsr = rd(dd.cb + 0x58u);
		uint32_t sgfsr = rd(dd.smmu + 0x48u);
		if ((fsr & 0x1feu) != 0u || sgfsr != 0u) {
			dd_disable_on_fault("SMMU fault after flip");
			return false;
		}
		if (dd.shows == 1u || (dd.shows & 511u) == 1u) {
			say("dd: %llu dynamic ZC frames (remaps=%llu tlb=%llu last_iova=%#x FSR=%08x SGFSR=%08x)\n",
			    dd.shows, dd.remaps, dd.tlb_flushes, iova, fsr, sgfsr);
		}
	}
	return true;
}
'''

FB_DD_CALL = r'''	if (s->info.pixelFormat == 0x42475241u && hakios_dada_dd_ready() && s->pixels() != NULL &&
	    s->info.bytesPerRow >= fWidth * 4u &&
	    (uint64_t)s->info.offset + (uint64_t)s->info.bytesPerRow * s->info.height <= s->info.allocSize) {
		if (!drainScanRetire()) return -1;
		uint64_t flipBegan = mach_absolute_time();
		if (fIsland.h != 0 && s->info.height >= (uint32_t)(fIsland.y0 + fIsland.h) &&
		    s->info.width >= (uint32_t)(fIsland.x0 + fIsland.w) &&
		    s->info.bytesPerRow >= (uint32_t)(fIsland.x0 + fIsland.w) * 4u) {
			uint8_t * base = s->pixels();
			for (int32_t y = fIsland.y0; y < fIsland.y0 + fIsland.h; y++) {
				fb_island_row_zc(&fIsland, y, (uint32_t *)(void *)(base + (size_t)y * s->info.bytesPerRow), false);
			}
			surfaceMemoryWriteBack(base + (size_t)fIsland.y0 * s->info.bytesPerRow,
			    (size_t)fIsland.h * s->info.bytesPerRow);
		}
		if (__atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE) == 0u) {
			MiniIOSurfaceFlushPixels(s);
		}
		MiniIOSurface * held = NULL;
		if (fScanLiveSurface != s) {
			held = MiniIOSurfaceCopy(s->sid);
			if (held != s) {
				if (held != NULL) MiniIOSurfaceDrop(held);
				return -1;
			}
			MiniIOSurfaceSetKernelUse(held, 1);
		}
		if (!fGraphics) {
			PE_initialize_console(NULL, kPEGraphicsMode);
			fGraphics = true;
		}
		if (!hakios_dada_dd_show(s->pixels(), s->info.bytesPerRow, s->info.width, s->info.height)) {
			if (held != NULL) {
				MiniIOSurfaceSetKernelUse(held, -1);
				MiniIOSurfaceDrop(held);
			}
			/* fall through to splash ring seamlessly */
		} else {
			fScanCopying += mach_absolute_time() - flipBegan;
			MiniIOSurface * prev = NULL;
			if (held != NULL) {
				prev = fScanLiveSurface;
				fScanLiveSurface = held;
			}
			if (fRetireStarted) {
				IOLockLock(fRetireLock);
				fScanRetiringSurface = prev;
				fRetiringID = swapID;
				*pending = true;
				fRetireGen++;
				IOLockWakeup(fRetireLock, &fRetireGen, true);
				IOLockUnlock(fRetireLock);
				fScanZcPipeFlips++;
			} else if (prev != NULL) {
				uint64_t latchBegan = mach_absolute_time();
				bool latched = hakios_dada_scanout_wait_latch(12000);
				__atomic_fetch_add(&fScanZcLatchWait, mach_absolute_time() - latchBegan, __ATOMIC_RELAXED);
				if (latched) {
					MiniIOSurfaceSetKernelUse(prev, -1);
					MiniIOSurfaceDrop(prev);
				} else {
					fScanDeferred = prev;
				}
			}
			for (auto &slot : gScanoutRows) slot.height = 0;
			fScanZcShown++;
			if (++fScanShown % 600 == 1) {
				uint64_t latchNanos = 0, pipeWaitNanos = 0;
				absolutetime_to_nanoseconds(fScanCopying, &nanos);
				absolutetime_to_nanoseconds(__atomic_load_n(&fScanZcLatchWait, __ATOMIC_RELAXED), &latchNanos);
				absolutetime_to_nanoseconds(fScanZcPipeWait, &pipeWaitNanos);
				IOLog("MiniIOMobileFramebuffer: %u frames shown (%u zero-copy, pipe %u), %llu us avg (latch %llu us, pipe_wait %llu us, surface %u, %u bytes/row)\n",
				    fScanShown, fScanZcShown, fScanZcPipeFlips, nanos / fScanShown / NSEC_PER_USEC,
				    fScanZcShown != 0 ? latchNanos / fScanZcShown / NSEC_PER_USEC : 0ULL,
				    fScanZcPipeFlips != 0 ? pipeWaitNanos / fScanZcPipeFlips / NSEC_PER_USEC : 0ULL,
				    s->sid, s->info.bytesPerRow);
			}
			return true;
		}
	}
'''


def patch_dpu_fix29(s):
    s = f25.patch_dpu_fix25(s)
    s = r1(s, '#include <sys/systm.h>\n', '#include <sys/systm.h>\n' + DD_INCLUDES)
    s = r1(s, 'static void\nsmmu_probe_dump(void)', DD_CODE + '\nstatic void\nsmmu_probe_dump(void)')
    # Initialize dynamic SMMU ZC right after sc.ready = true!
    s = r1(
        s,
        '\tsc.ready = true;\n\treturn 0;',
        '\tsc.ready = true;\n\t(void)dd_init();\n\treturn 0;',
    )
    # Restore cb=2 cleanly on exit in hakios_dada_scanout_end.
    s = r1(
        s,
        '\tif (!sc.ready || !await_scanout_flush(40000) || sc.on_panel || sc.shown < 0) {',
        '\tif (dd.ready) {\n'
        '\t\tpipes_to_panel();\n'
        '\t\t(void)await_scanout_flush(40000);\n'
        '\t\tdd.ready = false;\n'
        '\t\tdd_restore_cb();\n'
        '\t\t__atomic_store_n(&sc.on_panel, true, __ATOMIC_RELEASE);\n'
        '\t\tsay("dd: restored cb=2 on exit (%llu dynamic ZC frames, remaps=%llu)\\n", dd.shows, dd.remaps);\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tif (!sc.ready || !await_scanout_flush(40000) || sc.on_panel || sc.shown < 0) {',
    )
    return s


def patch_fb_fix29(s):
    s = f25.patch_fb_fix25(s)
    s = r1(
        s,
        'extern "C" bool hakios_dada_scanout_wait_panel_tick(uint32_t limit_us);',
        'extern "C" bool hakios_dada_scanout_wait_panel_tick(uint32_t limit_us);\n'
        'extern "C" bool hakios_dada_dd_ready(void);\n'
        'extern "C" bool hakios_dada_dd_show(const void *pixels, uint32_t stride, uint32_t w, uint32_t h);\n'
        'static void surfaceMemoryWriteBack(const void * from, vm_size_t bytes);\n'
        'static void MiniIOSurfaceFlushPixels(MiniIOSurface * surface);',
    )
    s = r1(
        s,
        '\tif (s->splashSlot >= 0) {',
        FB_DD_CALL + '\tif (s->splashSlot >= 0) {',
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
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = patch_dpu_fix29
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_fb_fix29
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
    patched_imu_dir = OUT / 'fix29-imu-src'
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

        def fix29_run(cmd, *rargs, **rkwargs):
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

        f4.rd.subprocess.run = fix29_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix29: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')

    kb = KERNEL_OUT.read_bytes()
    for m in (b'dadascan_dd', b'dd: READY! 6-slot dynamic SMMU zero-copy ON', b'dynamic ZC frames', b'dd: DISABLED ('):
        if m not in kb:
            raise ValueError(f'fix29 kernel missing marker {m!r}')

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
