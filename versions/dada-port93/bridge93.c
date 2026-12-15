#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <assert.h>
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
#define WINDOW_MS               20
#define DADA_GPU_BRIGHT_IDLE_TICKS 100u /* 100 * 20 ms = 2.0 s continuous zero GPU work & no touch */
#define DADA_DDR_DARK_FADEOUT_TICKS_W26 5u      /* 100 ms screen-off fadeout before 0x600 -> 0x200 drop */
#define DADA_GPU_BURST_CPU_WIN_NS_W23E      350000000ULL    /* 350 ms active Ring-1 compute burst window */
#define DADA_DDR_PEAK_MIN_IB_W47        0x2000u
#define DADA_DDR_PEAK_MAX_IB_W47        0x3fffu
#define DADA_DDR_PEAK_DROP_HOLD_MS_W49  100u    /* crisp 100 ms hold when releasing 0x3fff peak into idle */
#define DADA_GPU_THERM_CRIT_DC_V68      1050    /* 105.0 C true Adreno 830 critical drop to gpu_low */
#define DADA_GBURST_ARM_MS_W54          140u    /* >=140 ms active Ring-1/heavy GPU load arms sustained bridge */
#define DADA_GBURST_REL_MS_W54          1500u   /* 1500 ms release spans GB5 Compute inter-test pauses */
#define DADA_GBURST_GPU_COOL_DC_W54     700     /* <70.0 C GPU junction required for instant 1100 MHz snap */
#define DADA_GBURST_GPU_COOL_DC_V70     800     /* <80.0 C GPU junction (aligned under 81 C floor & 85 C hot) */
struct dada_gpu_bridge_w54 {
	uint16_t hi_ms;
	uint16_t lo_ms;
	uint8_t  sustained;
};
static inline uint32_t
dada_gpu_next_level_v28(int eff_mode, bool panel_dark, uint32_t touch_stage, uint32_t gpu,
    uint32_t gpu_busy, uint32_t gpu_ema, uint32_t gpu_low, uint32_t gpu_cap,
    uint32_t eff_boost_lvl, uint32_t mid_idx, uint32_t gpu_speeds, uint32_t *gpu_down)
{
	uint32_t want = gpu;
	uint32_t hi_up1 = (eff_mode >= 2) ? 680u : 620u;
	uint32_t hi_up2 = (eff_mode >= 2) ? 800u : 760u;
	uint32_t hi_dn  = (eff_mode >= 2) ? 520u : 480u;

	if (mid_idx < gpu_low) {
		mid_idx = gpu_low;
	}
	if (mid_idx > gpu_cap) {
		mid_idx = gpu_cap;
	}
	if (panel_dark) {
		want = gpu_low;
		*gpu_down = 0u;
	} else if (gpu < mid_idx) {
		if (gpu_busy > 700u && gpu < gpu_cap) {
			want = MIN(MAX(gpu + 2u, mid_idx), gpu_cap);
			*gpu_down = 0u;
		} else if ((gpu_ema > 520u || gpu_busy > 600u) && gpu < gpu_cap) {
			want = gpu + 1u;
			*gpu_down = 0u;
		} else if (gpu_ema < 300u && gpu > gpu_low) {
			if (++(*gpu_down) >= (gpu_busy == 0u ? 3u : 5u)) {
				want = gpu - 1u;
				*gpu_down = 0u;
			}
		} else {
			*gpu_down = 0u;
		}
	} else {
		if (gpu_ema > hi_up2 && gpu < gpu_cap) {
			want = MIN(gpu + 2u, gpu_cap);
			*gpu_down = 0u;
		} else if (gpu_ema > hi_up1 && gpu < gpu_cap) {
			want = gpu + 1u;
			*gpu_down = 0u;
		} else if (gpu > mid_idx && gpu_ema < hi_dn) {
			if (++(*gpu_down) >= (gpu_busy == 0u ? 2u : 4u)) {
				want = gpu - 1u;
				*gpu_down = 0u;
			}
		} else if (gpu == mid_idx && gpu_ema < 300u && gpu > gpu_low) {
			if (++(*gpu_down) >= (gpu_busy == 0u ? 3u : 5u)) {
				want = gpu - 1u;
				*gpu_down = 0u;
			}
		} else {
			*gpu_down = 0u;
		}
	}
	if (!panel_dark && touch_stage != 0u && eff_boost_lvl != 0u &&
	    want < eff_boost_lvl && eff_boost_lvl < gpu_speeds) {
		want = eff_boost_lvl;
		*gpu_down = 0u;
	}
	return MIN(want, gpu_cap);
}
static inline uint32_t
dada_ddr_target_ib_v28(int eff_mode, bool panel_dark, bool cam_live, uint32_t touch_stage,
    uint32_t gpu_idx, uint32_t gpu_busy, uint32_t gpu_ema, uint32_t perf_lvl, uint32_t perf_khz,
    uint32_t perf_busy, uint32_t prime_lvl, uint32_t prime_khz, uint32_t prime_busy,
    uint32_t ddr_active_ib, uint32_t ddr_idle_ib, uint32_t ddr_dark_ib)
{
	if (panel_dark) {
		return cam_live ? ddr_active_ib : MIN(ddr_idle_ib, ddr_dark_ib);
	}
	if (eff_mode <= 0) {
		bool active = cam_live || (touch_stage != 0u || gpu_busy > 150u || perf_lvl >= 2u ||
		    perf_busy > 750u || prime_lvl >= 1u || prime_busy > 650u);
		return active ? ddr_active_ib : ddr_idle_ib;
	}
	bool high = cam_live || touch_stage == 1u || gpu_idx >= 9u || gpu_ema >= 350u ||
	    perf_khz >= 2200000u || prime_khz >= 2476800u || perf_busy > 750u || prime_busy > 650u;
	if (high) {
		return ddr_active_ib;
	}
	bool mid = (touch_stage == 2u || gpu_ema >= 100u || gpu_busy > 150u || perf_lvl >= 2u || prime_lvl >= 1u);
	if (mid) {
		uint32_t mid_ib = 0x1000u;
		if (mid_ib > ddr_active_ib) {
			mid_ib = ddr_active_ib;
		}
		if (mid_ib < ddr_idle_ib) {
			mid_ib = ddr_idle_ib;
		}
		return mid_ib;
	}
	return ddr_idle_ib;
}
static inline uint32_t
dada_ddr_target_ib_v56(int eff_mode, bool panel_dark, bool cam_live, uint32_t touch_stage,
    uint32_t gpu_idx, uint32_t gpu_busy, uint32_t gpu_ema,
    uint32_t perf_lvl, uint32_t perf_khz, uint32_t perf_busy, uint32_t perf_demand_khz,
    uint32_t prime_lvl, uint32_t prime_khz, uint32_t prime_busy, uint32_t prime_demand_khz,
    uint32_t ddr_active_ib, uint32_t ddr_idle_ib, uint32_t ddr_dark_ib)
{
	if (panel_dark || eff_mode <= 0) {
		return dada_ddr_target_ib_v28(eff_mode, panel_dark, cam_live, touch_stage,
		    gpu_idx, gpu_busy, gpu_ema, perf_lvl, perf_khz, perf_busy,
		    prime_lvl, prime_khz, prime_busy, ddr_active_ib, ddr_idle_ib, ddr_dark_ib);
	}
	bool high = cam_live || touch_stage == 1u || gpu_idx >= 9u || gpu_ema >= 350u ||
	    perf_khz >= 2400000u || prime_khz >= 2476800u ||
	    perf_demand_khz >= 1700000u || prime_demand_khz >= 1900000u;
	if (high) {
		return ddr_active_ib;
	}
	uint32_t mid_perf_khz = (eff_mode >= 2) ? 1996800u : 1785600u;
	bool mid = (touch_stage == 2u || gpu_ema >= 100u || gpu_busy > 200u ||
	    perf_khz >= mid_perf_khz || prime_khz >= 1958400u ||
	    perf_demand_khz >= 950000u || prime_demand_khz >= 1150000u);
	if (mid) {
		uint32_t mid_ib = 0x1000u;
		if (mid_ib > ddr_active_ib) {
			mid_ib = ddr_active_ib;
		}
		if (mid_ib < ddr_idle_ib) {
			mid_ib = ddr_idle_ib;
		}
		return mid_ib;
	}
	return ddr_idle_ib;
}
static inline uint32_t
dada_ddr_hold_ticks_v56(int eff_mode, bool panel_dark, uint32_t touch_stage,
    uint32_t target_ib, uint32_t ddr_idle_ib, uint32_t gpu_ema, uint32_t window_ms)
{
	if (panel_dark) {
		return 1u;
	}
	if (window_ms < WINDOW_MS) {
		window_ms = WINDOW_MS;
	}
	uint32_t hold_ms;
	if (eff_mode <= 0) {
		hold_ms = 1500u;
	} else if (target_ib > ddr_idle_ib) {
		hold_ms = 200u;
	} else if (touch_stage == 0u && gpu_ema == 0u) {
		hold_ms = (eff_mode >= 2) ? 160u : 240u;
	} else {
		hold_ms = 800u;
	}
	uint32_t ticks = (hold_ms + window_ms - 1u) / window_ms;
	return (ticks < 1u) ? 1u : ticks;
}
static inline uint32_t
dada_ddr_smooth_target_ib_w26(int eff_mode, bool panel_dark, bool cam_live, uint32_t touch_stage,
    uint32_t cur_ib, uint32_t base_target_ib, uint32_t gpu_ema,
    uint32_t perf_khz, uint32_t perf_demand_khz, uint32_t prime_khz, uint32_t prime_demand_khz,
    uint32_t ddr_active_ib, uint32_t ddr_idle_ib)
{
	if (eff_mode <= 0 || panel_dark || cam_live || touch_stage != 0u) {
		return base_target_ib;
	}
	uint32_t mid_ib = 0x1000u;
	if (mid_ib > ddr_active_ib) {
		mid_ib = ddr_active_ib;
	}
	if (mid_ib < ddr_idle_ib) {
		mid_ib = ddr_idle_ib;
	}
	uint32_t mid_perf_khz = (eff_mode >= 2) ? 1996800u : 1785600u;
	if (cur_ib <= ddr_idle_ib && base_target_ib == mid_ib && mid_ib > ddr_idle_ib &&
	    gpu_ema < 80u && perf_khz < mid_perf_khz && prime_khz < 1958400u &&
	    perf_demand_khz < 950000u && prime_demand_khz < 1150000u) {
		return ddr_idle_ib;
	}
	return base_target_ib;
}
static inline uint32_t
dada_ddr_step_down_ib_w26(int eff_mode, bool panel_dark, uint32_t dark_ticks,
    uint32_t cur_ib, uint32_t target_ib, uint32_t ddr_active_ib, uint32_t ddr_idle_ib, uint32_t ddr_dark_ib)
{
	if (eff_mode <= 0 || target_ib >= cur_ib) {
		return target_ib;
	}
	if (panel_dark) {
		uint32_t dark_floor = (ddr_dark_ib < ddr_idle_ib) ? ddr_dark_ib : ddr_idle_ib;
		if (dark_ticks < DADA_DDR_DARK_FADEOUT_TICKS_W26 &&
		    cur_ib > ddr_idle_ib && target_ib < ddr_idle_ib) {
			return ddr_idle_ib;
		}
		return (target_ib < dark_floor) ? dark_floor : target_ib;
	}
	uint32_t mid_ib = 0x1000u;
	if (mid_ib > ddr_active_ib) {
		mid_ib = ddr_active_ib;
	}
	if (mid_ib < ddr_idle_ib) {
		mid_ib = ddr_idle_ib;
	}
	if (cur_ib > mid_ib && target_ib < mid_ib) {
		return mid_ib;
	}
	return target_ib;
}
static inline uint32_t
dada_ddr_target_ib_w47(int eff_mode, bool panel_dark, bool cam_live, uint32_t touch_stage,
    bool compute_burst, uint32_t gpu_idx, uint32_t gpu_busy, uint32_t gpu_ema,
    uint32_t perf_lvl, uint32_t perf_khz, uint32_t perf_busy, uint32_t perf_demand_khz,
    uint32_t prime_lvl, uint32_t prime_khz, uint32_t prime_busy, uint32_t prime_demand_khz,
    uint32_t ddr_peak_ib, uint32_t ddr_active_ib, uint32_t ddr_idle_ib, uint32_t ddr_dark_ib)
{
	uint32_t base = dada_ddr_target_ib_v56(eff_mode, panel_dark, cam_live, touch_stage,
	    gpu_idx, gpu_busy, gpu_ema, perf_lvl, perf_khz, perf_busy, perf_demand_khz,
	    prime_lvl, prime_khz, prime_busy, prime_demand_khz,
	    ddr_active_ib, ddr_idle_ib, ddr_dark_ib);

	if (panel_dark || eff_mode <= 0 || ddr_peak_ib <= ddr_active_ib) {
		return base;
	}
	uint32_t peak = (ddr_peak_ib > DADA_DDR_PEAK_MAX_IB_W47) ? DADA_DDR_PEAK_MAX_IB_W47 : ddr_peak_ib;
	bool heavy_peak = (prime_khz >= 3513600u && (prime_busy >= 500u || compute_burst)) ||
	    (compute_burst && perf_khz >= 3072000u && perf_busy >= 800u) ||
	    (gpu_idx >= 11u && gpu_ema >= 450u);
	if (heavy_peak && base >= ddr_active_ib) {
		return peak;
	}
	return base;
}
static inline uint32_t
dada_ddr_step_down_ib_w47(int eff_mode, bool panel_dark, uint32_t dark_ticks,
    uint32_t cur_ib, uint32_t target_ib, uint32_t ddr_active_ib, uint32_t ddr_idle_ib, uint32_t ddr_dark_ib)
{
	if (!panel_dark && eff_mode > 0 && cur_ib > ddr_active_ib && target_ib < ddr_active_ib) {
		return ddr_active_ib;
	}
	return dada_ddr_step_down_ib_w26(eff_mode, panel_dark, dark_ticks, cur_ib, target_ib,
	    ddr_active_ib, ddr_idle_ib, ddr_dark_ib);
}
static inline uint32_t
dada_gpu_next_level_w48(int eff_mode, bool panel_dark, uint32_t touch_stage,
    bool gpu_burst_active, uint32_t gpu, uint32_t gpu_busy, uint32_t gpu_ema,
    uint32_t gpu_low, uint32_t gpu_cap, uint32_t eff_boost_lvl, uint32_t mid_idx,
    uint32_t gpu_speeds, uint32_t *gpu_down)
{
	uint32_t want = dada_gpu_next_level_v28(eff_mode, panel_dark, touch_stage, gpu,
	    gpu_busy, gpu_ema, gpu_low, gpu_cap, eff_boost_lvl, mid_idx, gpu_speeds, gpu_down);

	if (panel_dark || eff_mode <= 0) {
		return want;
	}
	uint32_t eff_mid = mid_idx;
	if (eff_mid < gpu_low) {
		eff_mid = gpu_low;
	}
	if (eff_mid > gpu_cap) {
		eff_mid = gpu_cap;
	}
	/* Ring-1 heavy compute/3D burst (NEVER Ring-0 UI/reading/video): jump immediately to mid_idx (734 MHz). */
	if (gpu_burst_active && want < eff_mid) {
		want = eff_mid;
		*gpu_down = 0u;
	}
	/* Genuine heavy GPU saturation (>=85% busy & >=65% EMA): climb +4 OPP/tick straight to cap (1100 MHz). */
	if (gpu_busy >= 850u && gpu_ema >= 650u && want < gpu_cap) {
		uint32_t fast = (gpu + 4u < gpu_cap) ? (gpu + 4u) : gpu_cap;
		if (fast > want) {
			want = fast;
		}
		*gpu_down = 0u;
	}
	return MIN(want, gpu_cap);
}
static inline uint32_t
dada_ddr_hold_ticks_w49(int eff_mode, bool panel_dark, uint32_t touch_stage,
    uint32_t cur_ib, uint32_t target_ib, uint32_t ddr_active_ib, uint32_t ddr_idle_ib,
    uint32_t gpu_ema, uint32_t window_ms)
{
	if (!panel_dark && eff_mode > 0 && touch_stage == 0u &&
	    cur_ib > ddr_active_ib && target_ib <= ddr_idle_ib) {
		uint32_t w = (window_ms < WINDOW_MS) ? WINDOW_MS : window_ms;
		uint32_t ticks = (DADA_DDR_PEAK_DROP_HOLD_MS_W49 + w - 1u) / w;
		return (ticks < 1u) ? 1u : ticks;
	}
	return dada_ddr_hold_ticks_v56(eff_mode, panel_dark, touch_stage, target_ib,
	    ddr_idle_ib, gpu_ema, window_ms);
}
static inline uint32_t
dada_ddr_step_down_ib_w49(int eff_mode, bool panel_dark, uint32_t dark_ticks,
    uint32_t cur_ib, uint32_t target_ib, uint32_t ddr_active_ib, uint32_t ddr_idle_ib, uint32_t ddr_dark_ib)
{
	if (!panel_dark && eff_mode > 0 && cur_ib > ddr_active_ib && target_ib <= ddr_idle_ib) {
		uint32_t mid_ib = 0x1000u;
		if (mid_ib > ddr_active_ib) {
			mid_ib = ddr_active_ib;
		}
		if (mid_ib < ddr_idle_ib) {
			mid_ib = ddr_idle_ib;
		}
		return mid_ib;
	}
	return dada_ddr_step_down_ib_w47(eff_mode, panel_dark, dark_ticks, cur_ib, target_ib,
	    ddr_active_ib, ddr_idle_ib, ddr_dark_ib);
}
static inline bool
dada_gpu_bridge_update_w54(struct dada_gpu_bridge_w54 *st, int eff_mode, bool panel_dark,
    uint32_t window_ms, bool gpu_burst_active, uint32_t gpu_busy)
{
	if (st == NULL) {
		return false;
	}
	if (eff_mode <= 0 || panel_dark) {
		st->hi_ms = 0u;
		st->lo_ms = 0u;
		st->sustained = 0u;
		return false;
	}
	uint32_t dt = (window_ms < WINDOW_MS) ? WINDOW_MS : (window_ms > 60000u ? 60000u : window_ms);
	bool heavy = (gpu_busy >= 500u) || (gpu_burst_active && gpu_busy >= 200u);
	bool keep = (gpu_busy >= 250u) || gpu_burst_active;

	if (st->sustained == 0u) {
		st->lo_ms = 0u;
		if (heavy) {
			uint32_t next_hi = (uint32_t)st->hi_ms + dt;
			st->hi_ms = (next_hi > 60000u) ? 60000u : (uint16_t)next_hi;
			if (st->hi_ms >= DADA_GBURST_ARM_MS_W54) {
				st->sustained = 1u;
			}
		} else {
			st->hi_ms = 0u;
		}
	} else {
		if (keep) {
			st->lo_ms = 0u;
		} else {
			uint32_t next_lo = (uint32_t)st->lo_ms + dt;
			st->lo_ms = (next_lo > 60000u) ? 60000u : (uint16_t)next_lo;
			if (st->lo_ms >= DADA_GBURST_REL_MS_W54) {
				st->sustained = 0u;
				st->hi_ms = 0u;
				st->lo_ms = 0u;
			}
		}
	}
	return st->sustained != 0u;
}
static inline uint32_t
dada_gpu_next_level_w54(int eff_mode, int profile, bool panel_dark, uint32_t touch_stage,
    bool gpu_burst_active, bool gpu_sustained, uint32_t batt_therm_lvl, int32_t gpu_temp_dc,
    uint32_t gpu, uint32_t gpu_busy, uint32_t gpu_ema, uint32_t gpu_low, uint32_t gpu_cap,
    uint32_t eff_boost_lvl, uint32_t mid_idx, uint32_t gpu_speeds, uint32_t *gpu_down)
{
	uint32_t want = dada_gpu_next_level_w48(eff_mode, panel_dark, touch_stage, gpu_burst_active,
	    gpu, gpu_busy, gpu_ema, gpu_low, gpu_cap, eff_boost_lvl, mid_idx, gpu_speeds, gpu_down);

	if (panel_dark || eff_mode <= 0) {
		return want;
	}
	bool cool_ok = (batt_therm_lvl == 0u) &&
	    (gpu_temp_dc <= -2000 || gpu_temp_dc >= 1500 || gpu_temp_dc < DADA_GBURST_GPU_COOL_DC_W54);
	if (!cool_ok) {
		return MIN(want, gpu_cap);
	}
	uint32_t eff_mid = mid_idx;
	if (eff_mid < gpu_low) {
		eff_mid = gpu_low;
	}
	if (eff_mid > gpu_cap) {
		eff_mid = gpu_cap;
	}
	if (gpu_sustained) {
		if (gpu_burst_active || gpu_busy >= 300u) {
			/* Active sub-test inside sustained compute/3D workload: snap straight to cap (1100 MHz). */
			want = gpu_cap;
			*gpu_down = 0u;
		} else if (want < eff_mid) {
			/* Inter-workload pause (<1500 ms): hold warm mid_idx (734 MHz) instead of collapsing to 342 MHz. */
			want = eff_mid;
			*gpu_down = 0u;
		}
	} else if (gpu_burst_active && want < gpu_cap) {
		if (profile == 2 || (gpu_busy >= 650u && gpu_ema >= 250u)) {
			/* Cold-start heavy Ring-1 burst or Gaming profile: fast +4 OPP/tick ramp to cap. */
			uint32_t fast = (gpu + 4u < gpu_cap) ? (gpu + 4u) : gpu_cap;
			if (fast > want) {
				want = fast;
			}
			*gpu_down = 0u;
		}
	}
	return MIN(want, gpu_cap);
}
static inline uint32_t
dada_ddr_target_ib_w54(int eff_mode, bool panel_dark, bool cam_live, uint32_t touch_stage,
    bool compute_burst, bool gpu_burst_active, bool gpu_sustained,
    uint32_t gpu_idx, uint32_t gpu_busy, uint32_t gpu_ema,
    uint32_t perf_lvl, uint32_t perf_khz, uint32_t perf_busy, uint32_t perf_demand_khz,
    uint32_t prime_lvl, uint32_t prime_khz, uint32_t prime_busy, uint32_t prime_demand_khz,
    uint32_t ddr_peak_ib, uint32_t ddr_active_ib, uint32_t ddr_idle_ib, uint32_t ddr_dark_ib)
{
	uint32_t base = dada_ddr_target_ib_w47(eff_mode, panel_dark, cam_live, touch_stage,
	    compute_burst, gpu_idx, gpu_busy, gpu_ema, perf_lvl, perf_khz, perf_busy, perf_demand_khz,
	    prime_lvl, prime_khz, prime_busy, prime_demand_khz,
	    ddr_peak_ib, ddr_active_ib, ddr_idle_ib, ddr_dark_ib);

	if (panel_dark || eff_mode <= 0 || ddr_peak_ib <= ddr_active_ib) {
		return base;
	}
	uint32_t peak = (ddr_peak_ib > DADA_DDR_PEAK_MAX_IB_W47) ? DADA_DDR_PEAK_MAX_IB_W47 : ddr_peak_ib;
	if (gpu_sustained && (gpu_burst_active || gpu_busy >= 300u) && gpu_idx >= 11u && base >= ddr_active_ib) {
		return peak;
	}
	return base;
}
static inline uint32_t
dada_gpu_next_level_v70(int eff_mode, int profile, bool panel_dark, uint32_t touch_stage,
    bool gpu_burst_active, bool gpu_sustained, uint32_t batt_therm_lvl, int32_t gpu_temp_dc,
    uint32_t gpu, uint32_t gpu_busy, uint32_t gpu_ema, uint32_t gpu_low, uint32_t gpu_cap,
    uint32_t eff_boost_lvl, uint32_t mid_idx, uint32_t gpu_speeds, uint32_t *gpu_down)
{
	uint32_t want = dada_gpu_next_level_w54(eff_mode, profile, panel_dark, touch_stage,
	    gpu_burst_active, gpu_sustained, batt_therm_lvl, gpu_temp_dc, gpu, gpu_busy, gpu_ema,
	    gpu_low, gpu_cap, eff_boost_lvl, mid_idx, gpu_speeds, gpu_down);

	if (panel_dark || eff_mode <= 0 || batt_therm_lvl != 0u) {
		return want;
	}
	if (gpu_temp_dc < DADA_GBURST_GPU_COOL_DC_W54 || gpu_temp_dc >= DADA_GBURST_GPU_COOL_DC_V70) {
		return want;
	}
	uint32_t eff_mid = mid_idx;
	if (eff_mid < gpu_low) {
		eff_mid = gpu_low;
	}
	if (eff_mid > gpu_cap) {
		eff_mid = gpu_cap;
	}
	if (gpu_sustained) {
		if (gpu_burst_active || gpu_busy >= 300u) {
			want = gpu_cap;
			*gpu_down = 0u;
		} else if (want < eff_mid) {
			want = eff_mid;
			*gpu_down = 0u;
		}
	} else if (gpu_burst_active && want < gpu_cap) {
		if (profile == 2 || (gpu_busy >= 650u && gpu_ema >= 250u)) {
			uint32_t fast = (gpu + 4u < gpu_cap) ? (gpu + 4u) : gpu_cap;
			if (fast > want) {
				want = fast;
			}
			*gpu_down = 0u;
		}
	}
	return MIN(want, gpu_cap);
}

int main(void){
 struct dada_gpu_bridge_w54 b={0};
 uint32_t down=0;bool sustained=false;
 for(int i=0;i<10;i++) sustained=dada_gpu_bridge_update_w54(&b,1,false,20,true,900);
 assert(sustained);
 for(unsigned cap=3;cap<=14;cap++) for(int t=450;t<=950;t+=5) for(unsigned busy=0;busy<=1000;busy+=10){
  unsigned g=dada_gpu_next_level_v70(1,2,false,0,true,true,0,t,3,busy,busy,3,cap,9,9,15,&down);
  assert(g>=3 && g<=cap);
  if(t<800)assert(g==cap);
  unsigned ib=dada_ddr_target_ib_w54(1,false,false,0,false,true,true,g,busy,busy,0,384000,0,0,0,1017600,0,0,0x3fff,0x2000,0x600,0x200);
  assert(ib>=0x600 && ib<=0x3fff);
  if(g>=11)assert(ib==0x3fff);
 }
 assert(dada_ddr_target_ib_w54(1,true,false,0,true,true,true,14,900,900,15,3532800,990,3532800,13,4089600,990,4089600,0x3fff,0x2000,0x600,0x200)==0x200);
 for(int i=0;i<80;i++)sustained=dada_gpu_bridge_update_w54(&b,1,false,20,false,0);
 assert(!sustained);
 assert(dada_ddr_step_down_ib_w49(1,false,0,0x3fff,0x600,0x2000,0x600,0x200)==0x1000);
 puts("PASS 122412 GPU/DDR cases, active, dark, decay; 15 donor helpers");
}
