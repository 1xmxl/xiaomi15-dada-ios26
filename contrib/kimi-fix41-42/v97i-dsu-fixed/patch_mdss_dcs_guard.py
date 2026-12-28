#!/usr/bin/env python3
"""Standalone, idempotent patch helper for MDSS/DSI0 stale-bus collapse diagnostics & DCS retry.

Fixes/mitigates the exact failure mode documented in DSI0_COLLAPSE_ROOTCAUSE.md:
- boot-fix34-fix28-95s.log:9095:  all DSI0 regs returned 0x00020003 (CTL_FLUSH)
- boot-fix36-fix30b-stuck.log:4356: all DSI0 regs returned 0x00002a03 (INTF_FRAME_COUNT = f0+4495)
- boot-fix37-fix30d-95s.log:4739:  all DSI0 regs returned 0x000023a0 (INTF_FRAME_COUNT = f0+4505)

What this patch helper adds:
1. bsd/dev/hakios_dada_dpu.c:
   - Saves mapped `gcc_cbcr` and `dispcc` bases in `clocks()`.
   - Exposes `bool hakios_dada_mdss_diag_recover(const char *tag)` which:
     * logs gcc_disp_ahb_clk, mdss_gdsc, disp_cc_mdss_ahb_clk, non_gdsc_ahb, ahb1, mdp, vsync,
       plus ctl_flush / intf_frame / intf_line;
     * if mdss_gdsc is still powered on (bit 31), safely re-asserts bit 0 (CBCR_ENABLE) on
       gcc_disp_ahb_clk / disp_cc_mdss_ahb_clk / disp_cc_mdss_mdp_clk if cleared or CLK_OFF,
       waiting up to 1 ms for CLK_OFF to clear.
   - Calls `hakios_dada_mdss_diag_recover("flush_timeout")` on scanout flip timeouts
     (1..4 and every 64th) so the very next reproduction captures exact clock/GDSC state.
2. iokit/Kernel/MiniFramebufferDCS.inc:
   - Detects the collapsed/stale-bus signature where all 8 snapped DSI0 registers match
     (`ctrl == status == fifo == dma == trig == ints == timeout == ack`).
   - Invokes `hakios_dada_mdss_diag_recover("dcs_stale_bus")` and retries with a 100 ms
     backoff (up to 5 consecutive stale-bus hits) instead of latching permanent `DCS_FAILED`
     (which otherwise forces `hakios_dada_panel_is_off() == true` -> `dark=1` -> `GPU 342 MHz`).

Pure source-transform helper: does NOT modify cache/, .apfs, or .xnup files.
Run directly to self-test anchors and idempotency against the cached sources.
"""
from __future__ import annotations

import difflib
from pathlib import Path
import sys

DPU_MARKER = 'hakios_dada_mdss_diag_recover'
DCS_MARKER = 'dcs_is_stale_bus'


def _replace_once(src: str, old: str, new: str, label: str) -> str:
    n = src.count(old)
    if n != 1:
        raise ValueError(f'{label}: expected 1 match, found {n}')
    return src.replace(old, new, 1)


DPU_DIAG_HELPER = r'''
static vm_offset_t g_dpu_gcc_cbcr;
static vm_offset_t g_dpu_dispcc;

static bool
dpu_cbcr_rearm(vm_offset_t cbcr, const char *name, uint32_t *before_out, uint32_t *after_out)
{
	uint32_t was = rd(cbcr);
	uint32_t now = was;
	bool touched = false;

	if (!(was & 1u)) {
		wr(cbcr, was | 1u);
		touched = true;
	}
	if (touched || (was & CBCR_OFF)) {
		for (int i = 0; i < 200 && (rd(cbcr) & CBCR_OFF); i++) {
			delay(5);
		}
		now = rd(cbcr);
		if (touched) {
			say("mdss_recover: re-armed %s %08x -> %08x\n", name, was, now);
		}
	}
	if (before_out != NULL) *before_out = was;
	if (after_out != NULL) *after_out = now;
	return !(now & CBCR_OFF) || (now & 2u);
}

bool hakios_dada_mdss_diag_recover(const char *tag);
bool
hakios_dada_mdss_diag_recover(const char *tag)
{
	uint32_t gcc_b = 0, gcc_a = 0, gdsc = 0;
	uint32_t ahb_b = 0, ahb_a = 0, ng_ahb = 0, ahb1 = 0;
	uint32_t mdp_b = 0, mdp_a = 0, vsync = 0;
	uint32_t fl = 0, fr = 0, ln = 0;
	bool ok = true;

	if (g_dpu_gcc_cbcr != 0) {
		ok = dpu_cbcr_rearm(g_dpu_gcc_cbcr, "gcc_disp_ahb_clk", &gcc_b, &gcc_a) && ok;
	}
	if (g_dpu_dispcc != 0) {
		gdsc = rd(g_dpu_dispcc + MDSS_GDSCR);
		if (gdsc >> 31) {
			ok = dpu_cbcr_rearm(g_dpu_dispcc + 0x80b0u, "disp_cc_mdss_ahb_clk", &ahb_b, &ahb_a) && ok;
			ng_ahb = rd(g_dpu_dispcc + 0xc004u);
			ahb1 = rd(g_dpu_dispcc + 0xa028u);
			ok = dpu_cbcr_rearm(g_dpu_dispcc + 0x8010u, "disp_cc_mdss_mdp_clk", &mdp_b, &mdp_a) && ok;
			vsync = rd(g_dpu_dispcc + 0x8030u);
		} else {
			ahb_b = ahb_a = rd(g_dpu_dispcc + 0x80b0u);
			ng_ahb = rd(g_dpu_dispcc + 0xc004u);
			ahb1 = rd(g_dpu_dispcc + 0xa028u);
			mdp_b = mdp_a = rd(g_dpu_dispcc + 0x8010u);
			vsync = rd(g_dpu_dispcc + 0x8030u);
			ok = false;
		}
	}
	if (sc.mdss != 0 && sc.ctl != ~0u) {
		fl = dpu(CTL(sc.ctl) + CTL_FLUSH);
	}
	if (sc.mdss != 0 && sc.intf != 0u) {
		fr = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
		ln = dpu(INTF(sc.intf) + INTF_LINE_COUNT);
	}
	say("mdss_diag[%s]: gcc=%08x->%08x gdsc=%08x ahb=%08x->%08x ng=%08x ahb1=%08x mdp=%08x->%08x vsync=%08x flush=%08x frame=%u line=%u ok=%u\n",
	    tag ? tag : "?", gcc_b, gcc_a, gdsc, ahb_b, ahb_a, ng_ahb, ahb1, mdp_b, mdp_a, vsync, fl, fr, ln, ok ? 1u : 0u);
	return ok && (gdsc >> 31) != 0u;
}
'''


def patch_dpu_mdss_guard(src: str) -> str:
    """Apply MDSS clock/GDSC diagnostics & safe CBCR re-arm to hakios_dada_dpu.c."""
    if DPU_MARKER in src:
        return src
    src = _replace_once(
        src,
        'static bool\nclocks(void)\n{',
        DPU_DIAG_HELPER + '\nstatic bool\nclocks(void)\n{',
        'dpu:insert_helper',
    )
    src = _replace_once(
        src,
        '\tif (gcc == 0 || !branch_on(gcc + (GCC_DISP_AHB_CBCR & 0xfff), "gcc_disp_ahb_clk")) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tdispcc = ml_io_map(DISPCC_PHYS, DISPCC_SIZE);\n'
        '\tif (dispcc == 0) {\n'
        '\t\treturn false;\n'
        '\t}',
        '\tif (gcc == 0) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tg_dpu_gcc_cbcr = gcc + (GCC_DISP_AHB_CBCR & 0xfff);\n'
        '\tif (!branch_on(g_dpu_gcc_cbcr, "gcc_disp_ahb_clk")) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tdispcc = ml_io_map(DISPCC_PHYS, DISPCC_SIZE);\n'
        '\tif (dispcc == 0) {\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\tg_dpu_dispcc = dispcc;',
        'dpu:save_bases',
    )
    src = _replace_once(
        src,
        '\t\tif (sc.waits_long <= 4 || sc.waits_long % 64 == 0) {\n'
        '\t\t\tsay("waiting for a scanout flip timed out (%llu); buffers still held\\n", sc.waits_long);\n'
        '\t\t}',
        '\t\tif (sc.waits_long <= 4 || sc.waits_long % 64 == 0) {\n'
        '\t\t\tsay("waiting for a scanout flip timed out (%llu); buffers still held\\n", sc.waits_long);\n'
        '\t\t\t(void)hakios_dada_mdss_diag_recover("flush_timeout");\n'
        '\t\t}',
        'dpu:flush_timeout_diag',
    )
    return src


def patch_dcs_stale_bus_guard(src: str) -> str:
    """Detect stale-bus DSI0 snapshots, log MDSS clocks, and retry before latching DCS_FAILED."""
    if DCS_MARKER in src:
        return src
    src = _replace_once(
        src,
        'extern "C" bool dada_o3_scan_ready(void);\nextern "C" uint32_t dada_o3_frames(void);',
        'extern "C" bool dada_o3_scan_ready(void);\n'
        'extern "C" uint32_t dada_o3_frames(void);\n'
        'extern "C" bool hakios_dada_mdss_diag_recover(const char *tag) __attribute__((weak));',
        'dcs:extern_diag',
    )
    src = _replace_once(
        src,
        '\tuint32_t        writes, checks;\n} dcs;',
        '\tuint32_t        writes, checks, stale_hits;\n} dcs;',
        'dcs:stale_hits_field',
    )
    src = _replace_once(
        src,
        'static void\ndcs_fail(const char * why)\n{\n'
        '\tstruct dcs_regs r;\n\n'
        '\tdcs_snap(&r);\n'
        '\tdcs.state = DCS_FAILED;\n'
        '\tIOLog("MiniIOMobileFramebuffer: dcs: %s: no DCS for the rest of the boot (ctrl %08x status %08x fifo %08x dma %08x "\n'
        '\t    "trig %08x int %08x timeout %08x ack %08x tpg %08x)\\n", why, r.ctrl, r.status, r.fifo, r.dma, r.trig, r.ints,\n'
        '\t    r.timeout, r.ack, r.tpg);\n'
        '}',
        'static bool\ndcs_is_stale_bus(const struct dcs_regs * r)\n{\n'
        '\treturn r->ctrl == r->status && r->status == r->fifo && r->fifo == r->dma &&\n'
        '\t    r->dma == r->trig && r->trig == r->ints && r->ints == r->timeout && r->timeout == r->ack;\n'
        '}\n\n'
        'static void\ndcs_fail(const char * why)\n{\n'
        '\tstruct dcs_regs r;\n\n'
        '\tdcs_snap(&r);\n'
        '\tif (dcs_is_stale_bus(&r)) {\n'
        '\t\tbool rec = hakios_dada_mdss_diag_recover != NULL && hakios_dada_mdss_diag_recover("dcs_stale_bus");\n'
        '\t\tdcs.stale_hits++;\n'
        '\t\tif (dcs.stale_hits < 5u) {\n'
        '\t\t\tuint64_t retry;\n'
        '\t\t\tIOLog("MiniIOMobileFramebuffer: dcs: %s: stale MDSS bus word %08x (hit %u/5, recover=%u), retrying\\n",\n'
        '\t\t\t    why, r.ctrl, dcs.stale_hits, rec ? 1u : 0u);\n'
        '\t\t\tclock_interval_to_deadline(100, kMillisecondScale, &retry);\n'
        '\t\t\tthread_call_enter_delayed(dcs.call, retry);\n'
        '\t\t\treturn;\n'
        '\t\t}\n'
        '\t}\n'
        '\tdcs.state = DCS_FAILED;\n'
        '\tIOLog("MiniIOMobileFramebuffer: dcs: %s: no DCS for the rest of the boot (ctrl %08x status %08x fifo %08x dma %08x "\n'
        '\t    "trig %08x int %08x timeout %08x ack %08x tpg %08x)\\n", why, r.ctrl, r.status, r.fifo, r.dma, r.trig, r.ints,\n'
        '\t    r.timeout, r.ack, r.tpg);\n'
        '}',
        'dcs:fail_stale_guard',
    )
    src = _replace_once(
        src,
        '\t__atomic_store_n(&dcs.sent, value, __ATOMIC_RELAXED);',
        '\tdcs.stale_hits = 0u;\n\t__atomic_store_n(&dcs.sent, value, __ATOMIC_RELAXED);',
        'dcs:reset_stale_hits',
    )
    return src


def _self_test() -> int:
    here = Path(__file__).resolve().parent
    xnu = here.parent / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i'
    dpu_p = xnu / 'bsd/dev/hakios_dada_dpu.c'
    dcs_p = xnu / 'iokit/Kernel/MiniFramebufferDCS.inc'

    dpu_orig = dpu_p.read_text(encoding='utf-8')
    dpu_new = patch_dpu_mdss_guard(dpu_orig)
    assert dpu_new != dpu_orig and patch_dpu_mdss_guard(dpu_new) == dpu_new

    dcs_orig = dcs_p.read_text(encoding='utf-8')
    dcs_new = patch_dcs_stale_bus_guard(dcs_orig)
    assert dcs_new != dcs_orig and patch_dcs_stale_bus_guard(dcs_new) == dcs_new

    for name, a, b in (
        ('hakios_dada_dpu.c', dpu_orig, dpu_new),
        ('MiniFramebufferDCS.inc', dcs_orig, dcs_new),
    ):
        diff = list(difflib.unified_diff(a.splitlines(True), b.splitlines(True), fromfile=name, tofile=name + ' (patched)', n=2))
        added = sum(1 for ln in diff if ln.startswith('+') and not ln.startswith('+++'))
        removed = sum(1 for ln in diff if ln.startswith('-') and not ln.startswith('---'))
        print(f'OK: {name} (+{added}/-{removed} lines, idempotent)')
    return 0


if __name__ == '__main__':
    raise SystemExit(_self_test())
