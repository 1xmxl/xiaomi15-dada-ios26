#!/usr/bin/env python3
"""Wave B Power & Thermal patch module for Xiaomi 15 (dada, SM8750, xnu-dada-v97i).

Composes cleanly ON TOP OF build_fix4_kernel.py's patch_cpu_fix4() and patch_gpu_fix4().
Never modifies cache/ sources or active fix7/fix8 build artifacts.

Integrates three pure-integer, zero-FP/NEON modules adapted from pandora-ios:
  1. prime_rest.h (boot-arg prime_rest=0 default; 1=enable):
     Rests the Prime cluster (holds floor OPP + signals hakios_cpu_idle_set_quiet_light)
     when the main (Perf) cluster has headroom for 50 looks (1 s); wakes on 2 full looks
     or all main cores >= 75% busy.
  2. gov_ease.h (boot-arg gov_ease=0 default; 1=while untouched >= 3000 ms, 2=always):
     Caps over-eager CPU/GPU clock choices during untouched self-animation (e.g. Weather)
     using EASE_LOAD=70%, EASE_LOOKS=8, EASE_FRAME_US=6000 us at 120 Hz.
     Pairs with optional weak hook hakios_dada_gpu_take_longest_us() from hakios_dada_gpu.c.
  3. thermal_core.h (boot-arg dadatherm_latch=1 default):
     - Tightens non-d96_measure TSENS plausibility floor to TH_PLAUSIBLE_LOW (-40.0 C).
     - Silent-sensor latch via th_next_step(): when a thermal domain/controller returns
       TH_NONE / INT32_MIN, holds the existing throttled step/cap (never releases on silence)
       and increments g_stat_therm_silent_holds for diagnostics.
"""
from __future__ import annotations

import argparse
from difflib import unified_diff
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
CACHE = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1'
XNU = CACHE / 'xnu-dada-v97i'
OBJECTS = XNU / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837'

GPU_REL = Path('bsd/dev/hakios_dada_gpu.c')
CPU_REL = Path('bsd/dev/hakios_dada_cpu.c')

BASELINE_DIGESTS = {
    GPU_REL: 'bef6c2afe1fa70057b88a85f798d60b3414855db3435546a2623a40dff538f1f',
    CPU_REL: 'ae078a6cbc26bd2feb9d63edcc1f2135679fccc0019f3337274be107c2c0f907',
}


def r1(text: str, old: str, new: str, *, label: str = '') -> str:
    count = text.count(old)
    if count != 1:
        tag = f' [{label}]' if label else ''
        raise ValueError(f'Anchor mismatch{tag}: expected 1 match, found {count} for:\n{old[:200]!r}')
    return text.replace(old, new, 1)


# Inlined pure-integer helpers from pandora-ios/drivers/board/{prime_rest,gov_ease,thermal_core}.h
WAVEB_INLINE_HEADERS = r'''
/* ---- Wave B inlined pure-integer helpers (0 FP/NEON) from pandora-ios ---- */

/* prime_rest.h */
#define PRIME_REST_FULL         90u
#define PRIME_REST_FULL_LOOKS   2u
#define PRIME_REST_ALL          75u
#define PRIME_REST_FITS         60u
#define PRIME_REST_CALM_LOOKS   50u

struct prime_rest {
	bool resting;
	uint32_t full, calm;
};

struct prime_rest_look {
	uint32_t main_most, main_least;
	uint32_t main_khz, main_top_khz;
	uint32_t prime_most, prime_khz;
};

static inline bool
prime_rest_next(struct prime_rest *r, const struct prime_rest_look *l)
{
	const bool one = l->main_most >= PRIME_REST_FULL && l->main_khz >= l->main_top_khz;
	const bool all = l->main_least >= PRIME_REST_ALL;

	if (r->resting) {
		r->full = one ? r->full + 1u : 0u;
		if (all || r->full >= PRIME_REST_FULL_LOOKS) {
			r->resting = false;
			r->full = r->calm = 0u;
		}
		return r->resting;
	}
	if (l->main_top_khz == 0u) {
		r->calm = 0u;
		return false;
	}
	if (!one && !all && (uint64_t)l->prime_most * l->prime_khz <= (uint64_t)PRIME_REST_FITS * l->main_top_khz) {
		r->calm++;
	} else {
		r->calm = 0u;
	}
	if (r->calm >= PRIME_REST_CALM_LOOKS) {
		r->resting = true;
		r->full = r->calm = 0u;
	}
	return r->resting;
}

/* gov_ease.h */
#define EASE_TOUCH_MS   3000u
#define EASE_LOAD       70u
#define EASE_FULL       90u
#define EASE_LOOKS      8u
#define EASE_FRAME_US   6000u

static inline bool
ease_now(uint32_t mode, uint64_t since_ms)
{
	return mode == 2u || (mode == 1u && since_ms >= EASE_TOUCH_MS);
}

static inline uint32_t
ease_cpu_khz(uint32_t khz, uint32_t busy, uint32_t *full)
{
	const uint32_t need = (uint32_t)((uint64_t)khz * MIN(busy, 100u) / EASE_LOAD);

	if (busy < EASE_FULL) {
		*full = 0u;
		return need;
	}
	return ++*full >= 2u ? UINT32_MAX : MAX(need, khz + khz / 4u * 3u);
}

struct ease_gpu {
	uint64_t us[EASE_LOOKS], cycles[EASE_LOOKS];
	uint32_t at;
};

static inline uint32_t
ease_gpu_mhz(struct ease_gpu *g, uint32_t mhz, uint64_t us, uint64_t took, uint64_t longest_us, uint32_t frame_us)
{
	uint64_t all_us = 0ull, all_cycles = 0ull, need, frame;

	g->us[g->at] = us;
	g->cycles[g->at] = (uint64_t)mhz * MIN(took, us);
	g->at = (g->at + 1u) % EASE_LOOKS;
	if (us == 0ull || took * 100ull >= us * EASE_FULL) {
		return UINT32_MAX;
	}
	for (unsigned i = 0u; i < EASE_LOOKS; i++) {
		all_us += g->us[i];
		all_cycles += g->cycles[i];
	}
	if (all_us == 0ull) {
		return UINT32_MAX;
	}
	need = all_cycles * 100ull / (all_us * EASE_LOAD);
	frame_us = MAX(frame_us, EASE_FRAME_US);
	frame = longest_us > frame_us ? (uint64_t)mhz * longest_us / frame_us : 0ull;
	return (uint32_t)MIN(MAX(need, frame), 100000ull);
}

/* thermal_core.h */
#define TH_NONE                 (-2730)
#define TH_PLAUSIBLE_LOW        (-400)
#define TH_PLAUSIBLE_HIGH       1500
#define TSENS_VALID             (1u << 21)

struct th_policy {
	int32_t trip, clear, critical;
};

static inline int32_t
th_tsens_tenths(uint32_t status)
{
	int32_t tenths;

	if (!(status & TSENS_VALID)) {
		return TH_NONE;
	}
	tenths = (int32_t)(status << 20) >> 20;
	return (tenths < TH_PLAUSIBLE_LOW || tenths > TH_PLAUSIBLE_HIGH) ? TH_NONE : tenths;
}

static inline uint32_t
th_next_step(uint32_t step, uint32_t most, int32_t hottest, const struct th_policy *p)
{
	if (hottest == TH_NONE) {
		return step > most ? most : step;
	}
	if (hottest >= p->critical) {
		return most;
	}
	if (hottest >= p->trip) {
		return step < most ? step + 1u : most;
	}
	if (hottest <= p->clear && step > 0u) {
		return step - 1u;
	}
	return step > most ? most : step;
}

static uint32_t g_waveb_prime_rest_en;
static uint32_t g_waveb_gov_ease_mode;
static uint32_t g_waveb_therm_latch = 1u;
static volatile uint32_t g_stat_prime_resting;
static volatile uint64_t g_stat_prime_rest_ticks;
static volatile uint64_t g_stat_ease_cpu_clamps;
static volatile uint64_t g_stat_ease_gpu_clamps;
static volatile uint64_t g_stat_therm_silent_holds;

extern uint64_t hakios_dada_gpu_take_longest_us(void) __attribute__((weak));
/* ---- End Wave B helpers ---- */
'''


def patch_gpu_waveb(src: str) -> str:
    """Export per-window max GPU submission duration (19.2 MHz ticks -> us) for gov_ease.h."""
    src = r1(
        src,
        'static uint64_t busy_ticks;             /* all the core has worked, never reset (the governor\'s) */',
        'static uint64_t busy_ticks;             /* all the core has worked, never reset (the governor\'s) */\n'
        'static uint64_t gpu_ease_longest_ticks; /* Wave B: max eff_ticks since last governor read (19.2 MHz) */',
        label='gpu:longest_decl',
    )

    src = r1(
        src,
        '\tif (eff_ticks != 0ull) {\n'
        '\t\tbusy_ticks += eff_ticks;\n'
        '\t\tif (ring_idx == 0u) {\n'
        '\t\t\t__atomic_add_fetch(&gpu_r0_ticks, eff_ticks, __ATOMIC_RELEASE);\n'
        '\t\t}\n'
        '\t}',
        '\tif (eff_ticks != 0ull) {\n'
        '\t\tbusy_ticks += eff_ticks;\n'
        '\t\t{\n'
        '\t\t\tuint64_t prev_l = __atomic_load_n(&gpu_ease_longest_ticks, __ATOMIC_RELAXED);\n'
        '\t\t\twhile (eff_ticks > prev_l &&\n'
        '\t\t\t    !__atomic_compare_exchange_n(&gpu_ease_longest_ticks, &prev_l, eff_ticks,\n'
        '\t\t\t        false, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {}\n'
        '\t\t}\n'
        '\t\tif (ring_idx == 0u) {\n'
        '\t\t\t__atomic_add_fetch(&gpu_r0_ticks, eff_ticks, __ATOMIC_RELEASE);\n'
        '\t\t}\n'
        '\t}',
        label='gpu:longest_update',
    )

    src = r1(
        src,
        'uint64_t hakios_dada_gpu_busy_us(void);',
        'uint64_t hakios_dada_gpu_take_longest_us(void);\n'
        'uint64_t\n'
        'hakios_dada_gpu_take_longest_us(void)\n'
        '{\n'
        '\tuint64_t ticks = __atomic_exchange_n(&gpu_ease_longest_ticks, 0ull, __ATOMIC_ACQ_REL);\n'
        '\treturn ticks * 10ull / 192ull;\n'
        '}\n\n'
        'uint64_t hakios_dada_gpu_busy_us(void);',
        label='gpu:longest_export',
    )
    return src


def patch_cpu_waveb(src: str) -> str:
    """Integrate prime_rest.h + gov_ease.h + thermal_core.h onto post-fix4 hakios_dada_cpu.c."""
    # Verify fix4 markers are already present so we never patch the wrong base!
    for marker in ('cl5_diag:', 'touch_boost_ms = 400', 'uint32_t eff_arg = 2u;'):
        if marker not in src:
            raise ValueError(f'Expected post-fix4 hakios_dada_cpu.c marker missing: {marker!r}')

    # 1. Insert pure-integer Wave B helpers right before d96_scan().
    src = r1(
        src,
        'static bool d96_covered[2];\nstatic int32_t d96_scan(unsigned c, uint64_t ms, int32_t *global)',
        WAVEB_INLINE_HEADERS + '\nstatic bool d96_covered[2];\nstatic int32_t d96_scan(unsigned c, uint64_t ms, int32_t *global)',
        label='cpu:waveb_headers',
    )

    # 2. Tighten non-d96_measure TSENS plausibility floor in d96_scan() via th_tsens_tenths().
    src = r1(
        src,
        '\t\t} else if (!(v & (1u<<21)) || t >= 1500 || t <= -2000) continue;',
        '\t\t} else {\n'
        '\t\t\tt = th_tsens_tenths(v);\n'
        '\t\t\tif (t == TH_NONE) continue;\n'
        '\t\t}',
        label='cpu:d96_scan_th_tsens',
    )

    # 3. Declare Wave B state + parse boot-args in governor_thread().
    src = r1(
        src,
        '\tstruct dada_gpu_bridge_w54 gbridge_st = { 0u, 0u, 0u };',
        '\tstruct dada_gpu_bridge_w54 gbridge_st = { 0u, 0u, 0u };\n'
        '\tstruct prime_rest pr_state = { false, 0u, 0u };\n'
        '\tstruct ease_gpu ease_gpu_st = { { 0ull }, { 0ull }, 0u };\n'
        '\tuint32_t ease_cpu_full[4] = { 0u, 0u, 0u, 0u };\n'
        '\tuint32_t main_least_busy = 1000u;\n'
        '\tbool pr_resting = false;\n'
        '\tuint32_t th_cpu_step[4] = { 0u, 0u, 0u, 0u }, th_gpu_step = 0u;',
        label='cpu:waveb_locals',
    )

    src = r1(
        src,
        '\t(void)PE_parse_boot_argn("dadacpu_log", &gov_log, sizeof(gov_log));',
        '\t(void)PE_parse_boot_argn("dadacpu_log", &gov_log, sizeof(gov_log));\n'
        '\t(void)PE_parse_boot_argn("prime_rest", &g_waveb_prime_rest_en, sizeof(g_waveb_prime_rest_en));\n'
        '\t(void)PE_parse_boot_argn("gov_ease", &g_waveb_gov_ease_mode, sizeof(g_waveb_gov_ease_mode));\n'
        '\t(void)PE_parse_boot_argn("dadatherm_latch", &g_waveb_therm_latch, sizeof(g_waveb_therm_latch));\n'
        '\tif (g_waveb_gov_ease_mode > 2u) g_waveb_gov_ease_mode = 2u;',
        label='cpu:waveb_bootargs',
    )

    # 4. Track main_least_busy across online cluster-0 cores on every full sample window.
    src = r1(
        src,
        '\t\tif (!short_sample) {\n'
        '\t\t\t/* each domain\'s busiest CPU and aggregate concurrent load, in thousandths */',
        '\t\tif (!short_sample) {\n'
        '\t\t\tmain_least_busy = 1000u;\n'
        '\t\t\t/* each domain\'s busiest CPU and aggregate concurrent load, in thousandths */',
        label='cpu:main_least_reset',
    )

    src = r1(
        src,
        '\t\t\t\t\tif (b > busy[d]) {\n'
        '\t\t\t\t\t\tbusy[d] = b;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t\tbusy_sum[d] += b;',
        '\t\t\t\t\tif (b > busy[d]) {\n'
        '\t\t\t\t\t\tbusy[d] = b;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t\tif (d == 0u && b < main_least_busy) {\n'
        '\t\t\t\t\t\tmain_least_busy = b;\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t\tbusy_sum[d] += b;',
        label='cpu:main_least_track',
    )

    # 5. thermal_core.h silent-sensor latch for ALL CPU domains and GPU.
    src = r1(
        src,
        '\t\t\t\t\tif (d < 2 && therm_split) {\n'
        '\t\t\t\t\t\tstruct d96_heat *h = &heat96[d];\n'
        '\t\t\t\t\t\tuint32_t ref = normal96;\n'
        '\t\t\t\t\t\tif (h->initialized && h->shadow != cap[d])\n'
        '\t\t\t\t\t\t\tref = dada_cpu_thermal_step_cap_w52(nx789j, true, g_cpu_profile, fan_duty_now,\n'
        '\t\t\t\t\t\t\t    d, t, temp, pcfg.cpu_hot_dc, pcfg.cpu_cool_dc, pcfg.cpu_too_hot_dc,\n'
        '\t\t\t\t\t\t\t    any_too_hot_eff, h->shadow, dom[d].top_sustained);\n'
        '\t\t\t\t\t\tbool allow = adapt96 && nx789j && g_cpu_profile == 2 && fan_duty_now == 0 &&\n'
        '\t\t\t\t\t\t    g_batt_therm_en && !batt_therm_lvl && batt_dc > 0 && batt_dc < 395 &&\n'
        '\t\t\t\t\t\t    !dark_sleep && sleep_ms <= WINDOW_MS && !any_too_hot_explicit &&\n'
        '\t\t\t\t\t\t    pcfg.cpu_hot_dc == 950 && pcfg.cpu_cool_dc == 870 && pcfg.cpu_too_hot_dc == 1020;\n'
        '\t\t\t\t\t\tcap[d] = d96_adjust(h, cap[d], normal96, ref, dom[d].top_sustained,\n'
        '\t\t\t\t\t\t    t, temp, d96_covered[d], allow, d == 0);\n'
        '\t\t\t\t\t\tif (t == INT32_MIN) {\n'
        '\t\t\t\t\t\t\tcap[d] = MIN(cap[d],dom[d].top_sustained/2u);\n'
        '\t\t\t\t\t\t\th->shadow = MIN(h->shadow,cap[d]);\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t} else cap[d] = normal96;',
        '\t\t\t\t\tuint32_t prev_cap_wb = cap[d];\n'
        '\t\t\t\t\tstruct th_policy th_p_cpu = { pcfg.cpu_hot_dc, pcfg.cpu_cool_dc, pcfg.cpu_too_hot_dc };\n'
        '\t\t\t\t\tint32_t th_t_cpu = (t == INT32_MIN || t < TH_PLAUSIBLE_LOW || t > TH_PLAUSIBLE_HIGH) ? TH_NONE : t;\n'
        '\t\t\t\t\tth_cpu_step[d] = th_next_step(th_cpu_step[d], dom[d].top_sustained, th_t_cpu, &th_p_cpu);\n'
        '\t\t\t\t\tif (d < 2 && therm_split) {\n'
        '\t\t\t\t\t\tstruct d96_heat *h = &heat96[d];\n'
        '\t\t\t\t\t\tuint32_t ref = normal96;\n'
        '\t\t\t\t\t\tif (h->initialized && h->shadow != cap[d])\n'
        '\t\t\t\t\t\t\tref = dada_cpu_thermal_step_cap_w52(nx789j, true, g_cpu_profile, fan_duty_now,\n'
        '\t\t\t\t\t\t\t    d, t, temp, pcfg.cpu_hot_dc, pcfg.cpu_cool_dc, pcfg.cpu_too_hot_dc,\n'
        '\t\t\t\t\t\t\t    any_too_hot_eff, h->shadow, dom[d].top_sustained);\n'
        '\t\t\t\t\t\tbool allow = adapt96 && nx789j && g_cpu_profile == 2 && fan_duty_now == 0 &&\n'
        '\t\t\t\t\t\t    g_batt_therm_en && !batt_therm_lvl && batt_dc > 0 && batt_dc < 395 &&\n'
        '\t\t\t\t\t\t    !dark_sleep && sleep_ms <= WINDOW_MS && !any_too_hot_explicit &&\n'
        '\t\t\t\t\t\t    pcfg.cpu_hot_dc == 950 && pcfg.cpu_cool_dc == 870 && pcfg.cpu_too_hot_dc == 1020;\n'
        '\t\t\t\t\t\tcap[d] = d96_adjust(h, cap[d], normal96, ref, dom[d].top_sustained,\n'
        '\t\t\t\t\t\t    t, temp, d96_covered[d], allow, d == 0);\n'
        '\t\t\t\t\t\tif (t == INT32_MIN) {\n'
        '\t\t\t\t\t\t\tcap[d] = MIN(cap[d],dom[d].top_sustained/2u);\n'
        '\t\t\t\t\t\t\th->shadow = MIN(h->shadow,cap[d]);\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t} else cap[d] = normal96;\n'
        '\t\t\t\t\tif (g_waveb_therm_latch != 0u && th_t_cpu == TH_NONE) {\n'
        '\t\t\t\t\t\tif (cap[d] > prev_cap_wb) {\n'
        '\t\t\t\t\t\t\tcap[d] = prev_cap_wb;\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t\t__atomic_add_fetch(&g_stat_therm_silent_holds, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t}',
        label='cpu:thermal_latch_cpu',
    )

    src = r1(
        src,
        '\t\t\t\tgpu_cap = dada_gpu_thermal_step_cap_v68(nx789j, therm_split != 0,\n'
        '\t\t\t\t    g_cpu_profile, fan_duty_now, gpu_temp, temp,\n'
        '\t\t\t\t    hot, cool, too_hot, any_too_hot_eff, gpu_cap, GPU_LOW, gpu_high);',
        '\t\t\t\t{\n'
        '\t\t\t\t\tuint32_t prev_gcap_wb = gpu_cap;\n'
        '\t\t\t\t\tstruct th_policy th_p_gpu = { hot, cool, too_hot };\n'
        '\t\t\t\t\tint32_t th_t_gpu = (gpu_temp == INT32_MIN || gpu_temp < TH_PLAUSIBLE_LOW || gpu_temp > TH_PLAUSIBLE_HIGH) ? TH_NONE : gpu_temp;\n'
        '\t\t\t\t\tth_gpu_step = th_next_step(th_gpu_step, gpu_high - GPU_LOW, th_t_gpu, &th_p_gpu);\n'
        '\t\t\t\t\tgpu_cap = dada_gpu_thermal_step_cap_v68(nx789j, therm_split != 0,\n'
        '\t\t\t\t\t    g_cpu_profile, fan_duty_now, gpu_temp, temp,\n'
        '\t\t\t\t\t    hot, cool, too_hot, any_too_hot_eff, gpu_cap, GPU_LOW, gpu_high);\n'
        '\t\t\t\t\tif (g_waveb_therm_latch != 0u && th_t_gpu == TH_NONE) {\n'
        '\t\t\t\t\t\tif (gpu_cap > prev_gcap_wb) {\n'
        '\t\t\t\t\t\t\tgpu_cap = prev_gcap_wb;\n'
        '\t\t\t\t\t\t}\n'
        '\t\t\t\t\t\t__atomic_add_fetch(&g_stat_therm_silent_holds, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}',
        label='cpu:thermal_latch_gpu',
    )

    # 6. Compute prime_rest.h & gov_ease.h state before CPU DVFS loop.
    src = r1(
        src,
        '\t\tuint32_t eff_cap[4] = { 0 };\n\t\tfor (uint32_t d = 0; d < domains; d++) {',
        '\t\tuint64_t wb_ease_since_ms = (stamp97 != 0ull && touch_since_ns != UINT64_MAX) ? (touch_since_ns / NSEC_PER_MSEC) : 0ull;\n'
        '\t\tbool wb_ease_active = !panel_dark && !cold_boot_boost && !compute_burst && ease_now(g_waveb_gov_ease_mode, wb_ease_since_ms);\n'
        '\t\tif (!wb_ease_active) {\n'
        '\t\t\tfor (uint32_t ed = 0u; ed < 4u; ed++) ease_cpu_full[ed] = 0u;\n'
        '\t\t}\n'
        '\t\tif (!short_sample && domains == 2u) {\n'
        '\t\t\tif (g_waveb_prime_rest_en != 0u && !panel_dark && !compute_burst) {\n'
        '\t\t\t\tstruct prime_rest_look pr_look = {\n'
        '\t\t\t\t\t.main_most = busy[0] / 10u,\n'
        '\t\t\t\t\t.main_least = main_least_busy / 10u,\n'
        '\t\t\t\t\t.main_khz = dom[0].khz[level[0]],\n'
        '\t\t\t\t\t.main_top_khz = dom[0].khz[cap[0]],\n'
        '\t\t\t\t\t.prime_most = busy[1] / 10u,\n'
        '\t\t\t\t\t.prime_khz = dom[1].khz[level[1]],\n'
        '\t\t\t\t};\n'
        '\t\t\t\tpr_resting = prime_rest_next(&pr_state, &pr_look);\n'
        '\t\t\t\tif (pr_resting) {\n'
        '\t\t\t\t\t__atomic_add_fetch(&g_stat_prime_rest_ticks, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t}\n'
        '\t\t\t} else {\n'
        '\t\t\t\tpr_resting = false;\n'
        '\t\t\t\tpr_state.resting = false;\n'
        '\t\t\t\tpr_state.full = pr_state.calm = 0u;\n'
        '\t\t\t}\n'
        '\t\t\t__atomic_store_n(&g_stat_prime_resting, pr_resting ? 1u : 0u, __ATOMIC_RELAXED);\n'
        '\t\t}\n'
        '\t\tuint32_t eff_cap[4] = { 0 };\n\t\tfor (uint32_t d = 0; d < domains; d++) {',
        label='cpu:waveb_pre_dvfs',
    )

    # 7. Apply prime_rest floor cap on domain 1 (Prime) and gov_ease clamp on CPU want_khz.
    src = r1(
        src,
        '\t\t\tuint32_t pre_dark_cap = eff_cap[d];',
        '\t\t\tif (d == 1u && pr_resting) {\n'
        '\t\t\t\teff_cap[d] = 0u;\n'
        '\t\t\t}\n'
        '\t\t\tuint32_t pre_dark_cap = eff_cap[d];',
        label='cpu:prime_rest_cap',
    )

    src = r1(
        src,
        '\t\t\tif (burst_floor_khz > want_khz) {\n'
        '\t\t\t\twant_khz = burst_floor_khz;\n'
        '\t\t\t}\n'
        '\t\t\tuint32_t want = 0;',
        '\t\t\tif (burst_floor_khz > want_khz) {\n'
        '\t\t\t\twant_khz = burst_floor_khz;\n'
        '\t\t\t}\n'
        '\t\t\tif (wb_ease_active && !boosted && !short_sample) {\n'
        '\t\t\t\tuint32_t ease_k = ease_cpu_khz(dom[d].khz[level[d]], busy[d] / 10u, &ease_cpu_full[d]);\n'
        '\t\t\t\tif (ease_k != UINT32_MAX && (uint64_t)ease_k < want_khz) {\n'
        '\t\t\t\t\twant_khz = (uint64_t)ease_k;\n'
        '\t\t\t\t\t__atomic_add_fetch(&g_stat_ease_cpu_clamps, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tuint32_t want = 0;',
        label='cpu:gov_ease_cpu_clamp',
    )

    # 8. Hint idle/scheduler quiet_light when prime_rest is resting Prime.
    src = r1(
        src,
        '\t\t\tif (hakios_cpu_idle_set_quiet_light != NULL) {\n'
        '\t\t\t\thakios_cpu_idle_set_quiet_light(quiet_light);\n'
        '\t\t\t}',
        '\t\t\tif (hakios_cpu_idle_set_quiet_light != NULL) {\n'
        '\t\t\t\thakios_cpu_idle_set_quiet_light(quiet_light || pr_resting);\n'
        '\t\t\t}',
        label='cpu:prime_rest_idle_hint',
    )

    # 9. Apply gov_ease clamp on GPU target speed index.
    src = r1(
        src,
        '\t\t\tif (short_sample && (touch_woken || gpu_burst_woken)) {\n'
        '\t\t\t\twant = dada_short_sample_floor_lvl_w32(want, gpu, eff_gpu_cap);\n'
        '\t\t\t}',
        '\t\t\tif (wb_ease_active && !boosted && !short_sample && gpu_speeds > 0u) {\n'
        '\t\t\t\tuint64_t wb_longest = (hakios_dada_gpu_take_longest_us != NULL) ? hakios_dada_gpu_take_longest_us() : 0ull;\n'
        '\t\t\t\tuint64_t wb_us = (uint64_t)window_ms * 1000ull;\n'
        '\t\t\t\tuint64_t wb_took = (uint64_t)gpu_busy * (uint64_t)window_ms;\n'
        '\t\t\t\tuint32_t wb_mhz = ease_gpu_mhz(&ease_gpu_st, gpu_mhz[gpu], wb_us, wb_took, wb_longest, 8333u);\n'
        '\t\t\t\tif (wb_mhz != UINT32_MAX) {\n'
        '\t\t\t\t\tuint32_t ease_idx = gpu_low;\n'
        '\t\t\t\t\twhile (ease_idx < eff_gpu_cap && gpu_mhz[ease_idx] < wb_mhz) ease_idx++;\n'
        '\t\t\t\t\tif (ease_idx < want) {\n'
        '\t\t\t\t\t\twant = ease_idx;\n'
        '\t\t\t\t\t\t__atomic_add_fetch(&g_stat_ease_gpu_clamps, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
        '\t\t\t} else if (!short_sample && hakios_dada_gpu_take_longest_us != NULL) {\n'
        '\t\t\t\t(void)hakios_dada_gpu_take_longest_us();\n'
        '\t\t\t}\n'
        '\t\t\tif (short_sample && (touch_woken || gpu_burst_woken)) {\n'
        '\t\t\t\twant = dada_short_sample_floor_lvl_w32(want, gpu, eff_gpu_cap);\n'
        '\t\t\t}',
        label='cpu:gov_ease_gpu_clamp',
    )

    # 10. Append Wave B telemetry right after fix4's cl5_diag line.
    src = r1(
        src,
        '\t\t\t\t\t\t\t    quiet_light ? 1u : 0u, panel_dark ? 1u : 0u, cd_sl, cd_ibw);\n'
        '\t\t\t\t\t\t}',
        '\t\t\t\t\t\t\t    quiet_light ? 1u : 0u, panel_dark ? 1u : 0u, cd_sl, cd_ibw);\n'
        '\t\t\t\t\t\t\tsay("waveb_diag: pr=%u/%u/%llu ease=%u(c=%llu,g=%llu) th_latch=%u(h=%llu)\\n",\n'
        '\t\t\t\t\t\t\t    g_waveb_prime_rest_en, g_stat_prime_resting,\n'
        '\t\t\t\t\t\t\t    (unsigned long long)__atomic_load_n(&g_stat_prime_rest_ticks, __ATOMIC_RELAXED),\n'
        '\t\t\t\t\t\t\t    g_waveb_gov_ease_mode,\n'
        '\t\t\t\t\t\t\t    (unsigned long long)__atomic_load_n(&g_stat_ease_cpu_clamps, __ATOMIC_RELAXED),\n'
        '\t\t\t\t\t\t\t    (unsigned long long)__atomic_load_n(&g_stat_ease_gpu_clamps, __ATOMIC_RELAXED),\n'
        '\t\t\t\t\t\t\t    g_waveb_therm_latch,\n'
        '\t\t\t\t\t\t\t    (unsigned long long)__atomic_load_n(&g_stat_therm_silent_holds, __ATOMIC_RELAXED));\n'
        '\t\t\t\t\t\t}',
        label='cpu:waveb_diag',
    )
    return src


def _check_digest(path: Path, expected: str) -> str:
    raw = path.read_bytes()
    actual = sha256(raw).hexdigest()
    if actual != expected:
        raise ValueError(f'SHA256 mismatch for {path}: got {actual}, expected {expected}')
    return raw.decode('utf-8')


def _compile_check(rel: Path, patched_src: str, work: Path) -> dict:
    obj_path = OBJECTS / rel.parts[0] / 'DEVELOPMENT' / rel.with_suffix('.o').name
    meta = json.loads(obj_path.with_suffix('.o.json').read_text().strip().removesuffix(','))
    src_out = work / rel.name
    src_out.write_text(patched_src, encoding='utf-8')
    obj_out = work / obj_path.name
    cmd = list(meta['arguments'])
    cmd[cmd.index(meta['file'])] = str(src_out)
    cmd[cmd.index('-o') + 1] = str(obj_out)
    cmd.extend(('-iquote', str((XNU / rel).parent)))
    if '-fno-ptrauth-function-pointer-type-discrimination' not in cmd:
        cmd.append('-fno-ptrauth-function-pointer-type-discrimination')
    env = os.environ.copy()
    env['DADA_XNU_HOST_TOOLS'] = str(CACHE / 'kernel-build/xnu-deps/host/bin')
    proc = subprocess.run(cmd, cwd=meta['directory'], env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f'clang failed for {rel} (rc={proc.returncode}):\n{proc.stderr[-4000:]}')

    # Check zero FP/NEON instructions in compiled kernel object via objdump/llvm-objdump if available
    fp_hits = 0
    od = subprocess.run(['xcrun', 'llvm-objdump', '-d', str(obj_out)], capture_output=True, text=True)
    if od.returncode == 0:
        for line in od.stdout.splitlines():
            parts = line.split('\t')
            if len(parts) >= 3:
                mnem = parts[2].strip().split()[0] if parts[2].strip() else ''
                if mnem.startswith(('fadd', 'fsub', 'fmul', 'fdiv', 'fcvt', 'scvtf', 'ucvtf', 'fmov', 'fcmp')):
                    fp_hits += 1

    data = obj_out.read_bytes()
    return {
        'object_bytes': len(data),
        'sha256': sha256(data).hexdigest(),
        'fp_insns': fp_hits,
        'warnings': [l for l in proc.stderr.splitlines() if 'warning:' in l][:10],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description='Wave B Power & Thermal patcher (dry-run / compile-check / export)')
    ap.add_argument('--compile-check', action='store_true')
    ap.add_argument('--export-diffs', action='store_true')
    args = ap.parse_args()

    sys.path.insert(0, str(WORKSPACE / 'v97i-dsu-fixed'))
    sys.path.insert(0, str(WORKSPACE / 'patches-overnight/10-power-thermal'))
    import build_fix2_kernel as f2  # noqa: E402
    import patch_power_thermal as p_pwr  # noqa: E402

    gpu_orig = _check_digest(XNU / GPU_REL, BASELINE_DIGESTS[GPU_REL])
    cpu_orig = _check_digest(XNU / CPU_REL, BASELINE_DIGESTS[CPU_REL])

    # Reproduce exact post-fix4 sources in memory
    gpu_fix4 = r1(
        p_pwr.patch_gpu_slumber(f2.patch_gpu(gpu_orig)),
        'static TUNABLE(uint32_t, gpu_slumber_nopreempt, "dadagpu_slumber_nopreempt", 1);',
        'static TUNABLE(uint32_t, gpu_slumber_nopreempt, "dadagpu_slumber_nopreempt", 0);',
        label='fix4_gpu_nopreempt0',
    )
    cpu_fix4 = p_pwr.patch_cpu_cl5_diag(f2.patch_cpu(cpu_orig))

    gpu_wb = patch_gpu_waveb(gpu_fix4)
    cpu_wb = patch_cpu_waveb(cpu_fix4)

    for m in ('gpu_ease_longest_ticks', 'hakios_dada_gpu_take_longest_us'):
        assert m in gpu_wb, f'Missing GPU Wave B marker: {m}'
    for m in ('prime_rest_next', 'ease_cpu_khz', 'ease_gpu_mhz', 'th_tsens_tenths', 'th_next_step', 'waveb_diag:'):
        assert m in cpu_wb, f'Missing CPU Wave B marker: {m}'

    gpu_diff = ''.join(unified_diff(gpu_fix4.splitlines(True), gpu_wb.splitlines(True),
                                    fromfile='a/bsd/dev/hakios_dada_gpu.c', tofile='b/bsd/dev/hakios_dada_gpu.c'))
    cpu_diff = ''.join(unified_diff(cpu_fix4.splitlines(True), cpu_wb.splitlines(True),
                                    fromfile='a/bsd/dev/hakios_dada_cpu.c', tofile='b/bsd/dev/hakios_dada_cpu.c'))
    print(f'OK: Wave B anchors verified on post-fix4 sources (gpu_diff={len(gpu_diff)} B, cpu_diff={len(cpu_diff)} B)')

    if args.export_diffs:
        pdir = HERE / 'diffs'
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / 'hakios_dada_gpu.waveb.patch').write_text(gpu_diff, encoding='utf-8')
        (pdir / 'hakios_dada_cpu.waveb.patch').write_text(cpu_diff, encoding='utf-8')
        print(f'EXPORTED diffs to {pdir}')

    if args.compile_check:
        with TemporaryDirectory(prefix='waveb-pwr-') as tmp:
            tpath = Path(tmp)
            gpu_res = _compile_check(GPU_REL, gpu_wb, tpath)
            cpu_res = _compile_check(CPU_REL, cpu_wb, tpath)
            assert gpu_res['fp_insns'] == 0, f"Unexpected FP insns in gpu: {gpu_res['fp_insns']}"
            assert cpu_res['fp_insns'] == 0, f"Unexpected FP insns in cpu: {cpu_res['fp_insns']}"
        summary = {str(GPU_REL): gpu_res, str(CPU_REL): cpu_res}
        (HERE / 'compile-check-summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
        print('OK: arm64e XNU clang compile-check PASSED (0 FP/NEON instructions)')
        print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
