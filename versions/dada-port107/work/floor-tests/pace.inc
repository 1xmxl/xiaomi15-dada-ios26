#define DADA_GP_W73_SPARE_STEP_US      500000u
#define DADA_GP_W73_FAST_BUSY          880u
#define DADA_GP_W73_FAST_EMA           820u
#define DADA_GP_W73_DDR_COOL_DC        425
#define DADA_GP_W73_DDR_BURST_DC       435
#define DADA_GP_W73_CPU_WARM_DC        415
#define DADA_GP_W73_CPU_HEADROOM_PCT   135ull
#define DADA_GP_W73_PERF_MIN_FLOOR     1555200ull
#define DADA_GP_W73_PRIME_MIN_FLOOR    1785600ull

struct dada_game_pace_state_w73 {
	uint32_t cap_idx;
	uint32_t spare_us;
	uint8_t  fps_band;
	uint8_t  pad[3];
};

static inline uint8_t
dada_game_pace_detect_band_w73(uint64_t elapsed_us, uint64_t frames, bool was_capped, uint8_t prev_band)
{
	if (elapsed_us == 0ull || elapsed_us > 750000ull || frames == 0ull || frames > 120ull) return 0u;
	uint64_t fps_x10 = (frames * 10000000ull) / elapsed_us;
	if (was_capped && prev_band == 120u) { if (fps_x10 >= 1120ull && fps_x10 <= 1280ull) return 120u; }
	else if (fps_x10 >= 1160ull && fps_x10 <= 1280ull) return 120u;
	if (was_capped && prev_band == 90u) { if (fps_x10 >= 840ull && fps_x10 <= 960ull) return 90u; }
	else if (fps_x10 >= 870ull && fps_x10 <= 950ull) return 90u;
	if (was_capped && prev_band == 60u) { if (fps_x10 >= 540ull && fps_x10 <= 660ull) return 60u; }
	else if (fps_x10 >= 570ull && fps_x10 <= 650ull) return 60u;
	if (was_capped && prev_band == 30u) { if (fps_x10 >= 265ull && fps_x10 <= 335ull) return 30u; }
	else if (fps_x10 >= 280ull && fps_x10 <= 330ull) return 30u;
	return 0u;
}

static inline bool
dada_game_pace_fast_release_w73(struct dada_game_pace_state_w73 *st, bool gpu_burst_active,
    uint32_t gpu_busy, uint32_t gpu_ema)
{
	if (st == NULL || st->cap_idx == 0u) return false;
	if (gpu_burst_active || gpu_busy >= DADA_GP_W73_FAST_BUSY || gpu_ema >= DADA_GP_W73_FAST_EMA) {
		st->cap_idx = 0u; st->spare_us = 0u; st->fps_band = 0u;
		return true;
	}
	return false;
}

static inline uint32_t
dada_game_pace_update_w73(struct dada_game_pace_state_w73 *st, bool enabled, bool gpu_burst_active,
    bool slow_120, uint64_t elapsed_us, uint64_t frames, uint64_t wait_us,
    uint32_t gpu_ema, uint32_t gpu_busy, uint32_t gpu_low, uint32_t gpu_cap, bool *released_out)
{
	if (released_out != NULL) *released_out = false;
	if (st == NULL) return 0u;
	bool had_cap = (st->cap_idx != 0u);
	if (!enabled || gpu_burst_active || gpu_ema >= 840u || gpu_busy >= 900u || gpu_cap <= gpu_low) {
		st->cap_idx = 0u; st->spare_us = 0u; st->fps_band = 0u;
		if (had_cap && released_out != NULL) *released_out = true;
		return 0u;
	}
	uint8_t band = dada_game_pace_detect_band_w73(elapsed_us, frames, had_cap, st->fps_band);
	if (band == 0u || (band == 120u && slow_120) || (had_cap && st->fps_band != 0u && band > st->fps_band)) {
		st->cap_idx = 0u; st->spare_us = 0u; st->fps_band = 0u;
		if (had_cap && released_out != NULL) *released_out = true;
		return 0u;
	}
	uint32_t floor_idx, start_idx, ema_dn, ema_up;
	uint64_t wait_enter, wait_hold;
	if (band == 120u) { floor_idx = 10u; start_idx = 11u; wait_enter = 3800ull; wait_hold = 4400ull; ema_dn = 680u; ema_up = 760u; }
	else if (band == 90u) { floor_idx = 9u; start_idx = 11u; wait_enter = 5000ull; wait_hold = 5800ull; ema_dn = 660u; ema_up = 760u; }
	else if (band == 60u) { floor_idx = 8u; start_idx = 10u; wait_enter = 6500ull; wait_hold = 7800ull; ema_dn = 650u; ema_up = 760u; }
	else { floor_idx = 6u; start_idx = 9u; wait_enter = 9500ull; wait_hold = 12000ull; ema_dn = 600u; ema_up = 720u; }
	if (floor_idx < gpu_low) floor_idx = gpu_low;
	if (floor_idx >= gpu_cap) { st->cap_idx = 0u; st->spare_us = 0u; st->fps_band = 0u; return 0u; }
	if (!had_cap) {
		if (gpu_ema >= ema_dn || wait_us > frames * wait_enter) { st->spare_us = 0u; st->fps_band = 0u; return 0u; }
		uint32_t init_cap = (start_idx < gpu_cap) ? start_idx : (gpu_cap - 1u);
		st->cap_idx = (init_cap < floor_idx) ? floor_idx : init_cap;
		st->spare_us = 0u; st->fps_band = band;
		return st->cap_idx;
	}
	if (st->cap_idx > gpu_cap) st->cap_idx = gpu_cap;
	st->fps_band = band;
	if (gpu_ema >= ema_up || gpu_busy >= 840u || wait_us > frames * wait_hold) {
		st->spare_us = 0u;
		if (released_out != NULL) *released_out = true;
		if (st->cap_idx + 1u >= gpu_cap) { st->cap_idx = 0u; st->fps_band = 0u; return 0u; }
		st->cap_idx++;
		return st->cap_idx;
	}
	if (gpu_ema < ema_dn && wait_us <= frames * wait_enter) {
		uint32_t add = (elapsed_us > DADA_GP_W73_SPARE_STEP_US) ? DADA_GP_W73_SPARE_STEP_US : (uint32_t)elapsed_us;
		uint32_t next_spare = st->spare_us + add;
		if (next_spare >= DADA_GP_W73_SPARE_STEP_US) {
			if (st->cap_idx > floor_idx) { st->cap_idx--; st->spare_us = 0u; }
			else { st->spare_us = DADA_GP_W73_SPARE_STEP_US; }
		} else { st->spare_us = next_spare; }
		return st->cap_idx;
	}
	st->spare_us = 0u;
	return st->cap_idx;
}

static inline uint32_t
dada_ddr_target_ib_w73(uint32_t base_ib, bool enabled, int profile, bool panel_dark,
    bool gpu_burst_active, uint32_t game_pace_cap, uint32_t gpu_ema, int32_t batt_dc,
    uint32_t ddr_active_ib, bool *saved_out)
{
	if (saved_out != NULL) *saved_out = false;
	if (!enabled || panel_dark || profile == 2 || base_ib <= ddr_active_ib) return base_ib;
	bool valid_batt = (batt_dc > -2000 && batt_dc <= 1000);
	if (gpu_burst_active && (!valid_batt || batt_dc < DADA_GP_W73_DDR_BURST_DC)) return base_ib;
	if (game_pace_cap == 0u && gpu_ema >= 600u && (!valid_batt || batt_dc < DADA_GP_W73_DDR_COOL_DC)) return base_ib;
	if (saved_out != NULL) *saved_out = true;
	return ddr_active_ib;
}

static inline uint64_t
dada_cpu_burst_floor_khz_w73(uint64_t base_floor_khz, bool enabled, int profile, uint32_t domain,
    uint32_t demand_khz, bool panel_dark, bool gpu_burst_active, uint32_t game_pace_cap,
    int32_t batt_dc, bool *saved_out)
{
	if (saved_out != NULL) *saved_out = false;
	if (!enabled || panel_dark || profile == 2 || base_floor_khz == 0ull || gpu_burst_active || domain > 1u) return base_floor_khz;
	bool warm = (batt_dc >= DADA_GP_W73_CPU_WARM_DC && batt_dc <= 1000);
	if (game_pace_cap == 0u && !warm) return base_floor_khz;
	uint64_t min_floor = (domain == 1u) ? DADA_GP_W73_PRIME_MIN_FLOOR : DADA_GP_W73_PERF_MIN_FLOOR;
	uint64_t dem_headroom = ((uint64_t)demand_khz * DADA_GP_W73_CPU_HEADROOM_PCT) / 100ull;
	uint64_t paced = (dem_headroom > min_floor) ? dem_headroom : min_floor;
	if (paced < base_floor_khz) {
		if (saved_out != NULL) *saved_out = true;
		return paced;
	}
	return base_floor_khz;
}
static inline uint32_t
dada_touch_boost_stage_v28(int eff_mode, int profile, uint64_t since_ns, uint32_t touch_boost_ms)
{
	if (touch_boost_ms == 0u) {
		return 0u;
	}
	uint64_t max_ns = (uint64_t)touch_boost_ms * 1000000ull;
	if (since_ns >= max_ns) {
		return 0u;
	}
	if (eff_mode <= 0) {
		return 1u;
	}
	uint32_t s1_ms, s2_ms;
	if (eff_mode >= 2) {
		s1_ms = 180u;
		s2_ms = 450u;
	} else if (profile == 2) {
		s1_ms = 350u;
		s2_ms = 1000u;
	} else {
		s1_ms = 240u;
		s2_ms = 700u;
	}
	if (s2_ms > touch_boost_ms) {
		s2_ms = touch_boost_ms;
	}
	if (s1_ms > s2_ms) {
		s1_ms = s2_ms;
	}
	if (since_ns < (uint64_t)s1_ms * 1000000ull) {
		return 1u;
	}
	if (since_ns < (uint64_t)s2_ms * 1000000ull) {
		return 2u;
	}
	return 0u;
}
#define DADA_BOOT_THERM_WINDOW_S_W25    45u     /* cold-boot non-touch thermal envelope duration (s) */
#define DADA_BOOT_PERF_BASE_KHZ_W25     2400000u/* cold-boot non-touch Perf sweet-spot cap (L10) */
#define DADA_BOOT_PRIME_BASE_KHZ_W25    2476800u/* cold-boot non-touch Prime sweet-spot cap (L6) */
#define DADA_THERM_W66_MAX_TIER             6u
#define DADA_THERM_W66_CONFIRM              2u
#define DADA_STEADY_SOFT_L2_DC_W46      820     /* 82.0 C steady passive soft-cap L2 (vs 75.5 C w29) */
#define DADA_STEADY_SOFT_L3_DC_W46      860     /* 86.0 C steady passive soft-cap L3 (vs 78.0 C w29) */
struct dada_batt_therm_caps {
	uint32_t perf_max_khz;  /* 0 = no extra battery cap */
	uint32_t prime_max_khz; /* 0 = no extra battery cap */
	uint32_t gpu_max_idx;   /* 0 = no extra battery cap */
	uint32_t touch_cap;     /* 0 = normal, 1 = eco (180/450ms), 2 = short stage1 (120ms), 3 = off */
};
struct dada_therm_smooth_state_w66 {
	uint8_t  up_streak;
	uint8_t  pending_tier;
	uint32_t slew_p0_lvl;
	uint32_t slew_p1_lvl;
	uint32_t slew_gpu_idx;
};
static inline bool
dada_boot_hot(bool was_hot, uint32_t uptime_s, int32_t soc_dc)
{
	if (uptime_s >= DADA_BOOT_THERM_WINDOW_S_W25 || soc_dc <= -2000 || soc_dc >= 1500) return false;
	return soc_dc >= (was_hot ? DADA_STEADY_SOFT_L2_DC_W46 : DADA_STEADY_SOFT_L3_DC_W46);
}
static inline uint32_t
dada_batt_therm_tier_w66(struct dada_therm_smooth_state_w66 *st, bool enabled, bool paced, int profile,
    int fan_duty, int32_t batt_dc, uint32_t uptime_s, uint32_t prev_tier)
{
	if (!enabled || batt_dc <= -2000 || batt_dc > 1000) {
		if (st != NULL) { st->up_streak = 0u; st->pending_tier = 0u; }
		return 0u;
	}
	if (prev_tier > DADA_THERM_W66_MAX_TIER) prev_tier = DADA_THERM_W66_MAX_TIER;
	int32_t up[6];
	if (profile == 2 || fan_duty >= 80) { up[0]=418; up[1]=430; up[2]=440; up[3]=448; up[4]=454; up[5]=460; }
	else if (fan_duty >= 40) { up[0]=412; up[1]=424; up[2]=435; up[3]=444; up[4]=451; up[5]=457; }
	else if (paced) { up[0]=400; up[1]=412; up[2]=424; up[3]=434; up[4]=444; up[5]=455; }
	else { up[0]=405; up[1]=418; up[2]=430; up[3]=440; up[4]=448; up[5]=455; }
	uint32_t target = prev_tier;
	for (uint32_t t = DADA_THERM_W66_MAX_TIER; t >= 1u; t--) {
		if (batt_dc >= up[t - 1u]) { if (t > target) target = t; break; }
	}
	while (target > 0u) {
		int32_t hyst = (target == DADA_THERM_W66_MAX_TIER) ? 20 : 15;
		if (batt_dc <= up[target - 1u] - hyst) target--; else break;
	}
	if (uptime_s < DADA_BOOT_THERM_WINDOW_S_W25 && prev_tier == 0u && target <= 2u) target = 0u;
	if (target > prev_tier && target < DADA_THERM_W66_MAX_TIER && st != NULL) {
		if (st->pending_tier == (uint8_t)target) { if (st->up_streak < 255u) st->up_streak++; }
		else { st->pending_tier = (uint8_t)target; st->up_streak = 1u; }
		if (st->up_streak < DADA_THERM_W66_CONFIRM) return prev_tier;
		st->up_streak = 0u; st->pending_tier = 0u; return target;
	}
	if (st != NULL) { st->up_streak = 0u; st->pending_tier = 0u; }
	return target;
}
static inline void
dada_batt_therm_caps_w66(uint32_t tier, bool paced, int profile, int fan_duty, bool gpu_sustained,
    struct dada_batt_therm_caps *out)
{
	/* v78 W73 passive branch only. Retain legacy and gaming profiles. */
	if (paced && profile != 2 && fan_duty < 40) {
		static const uint32_t perf[]  = {0, 2572800, 2400000, 2227200, 1996800, 1785600, 1363200};
		static const uint32_t prime[] = {0, 2880000, 2668800, 2476800, 2246400, 1958400, 1478400};
		static const uint8_t gpu[]    = {0, 11, 10, 9, 8, 7, 5};
		static const uint8_t touch[]  = {0, 0, 1, 1, 2, 2, 3};
		tier = MIN(tier, DADA_THERM_W66_MAX_TIER);
		out->perf_max_khz = perf[tier]; out->prime_max_khz = prime[tier];
		out->gpu_max_idx = gpu[tier]; out->touch_cap = touch[tier];
		return;
	}
	bool high_headroom = (profile == 2 || fan_duty >= 80);
	bool game_bias = high_headroom || (gpu_sustained && fan_duty >= 40);
	out->perf_max_khz = 0u; out->prime_max_khz = 0u; out->gpu_max_idx = 0u; out->touch_cap = 0u;
	if (tier == 0u) return;
	if (tier == 1u) { out->perf_max_khz = high_headroom ? 2880000u : 2745600u; out->prime_max_khz = high_headroom ? 3283200u : 3072000u; out->gpu_max_idx = game_bias ? 13u : 12u; out->touch_cap = 0u; }
	else if (tier == 2u) { out->perf_max_khz = high_headroom ? 2745600u : 2572800u; out->prime_max_khz = high_headroom ? 3072000u : 2880000u; out->gpu_max_idx = game_bias ? 11u : 10u; out->touch_cap = 1u; }
	else if (tier == 3u) { out->perf_max_khz = high_headroom ? 2572800u : 2400000u; out->prime_max_khz = high_headroom ? 2880000u : 2668800u; out->gpu_max_idx = 10u; out->touch_cap = 1u; }
	else if (tier == 4u) { out->perf_max_khz = high_headroom ? 2400000u : 2227200u; out->prime_max_khz = high_headroom ? 2668800u : 2476800u; out->gpu_max_idx = 9u; out->touch_cap = 2u; }
	else if (tier == 5u) { out->perf_max_khz = high_headroom ? 2227200u : 1996800u; out->prime_max_khz = high_headroom ? 2476800u : 2246400u; out->gpu_max_idx = high_headroom ? 8u : 7u; out->touch_cap = 2u; }
	else { out->perf_max_khz = 1363200u; out->prime_max_khz = 1478400u; out->gpu_max_idx = 5u; out->touch_cap = 3u; }
}
static inline uint32_t
dada_therm_cap_slew_w66(uint32_t *state_p1, bool target_active, uint32_t target_lvl,
    bool emergency, uint32_t min_lvl, uint32_t unthrottled_max, bool *stepped)
{
	if (stepped != NULL) *stepped = false;
	if (unthrottled_max < min_lvl) unthrottled_max = min_lvl;
	uint32_t goal = target_active ? target_lvl : unthrottled_max;
	if (goal < min_lvl) goal = min_lvl;
	if (goal > unthrottled_max) goal = unthrottled_max;
	if (state_p1 == NULL) return goal;
	uint32_t cur_enc = *state_p1;
	if (cur_enc == 0u && goal >= unthrottled_max) return unthrottled_max;
	uint32_t cur = (cur_enc == 0u) ? unthrottled_max : (cur_enc - 1u);
	if (cur > unthrottled_max) cur = unthrottled_max;
	if (cur < min_lvl) cur = min_lvl;
	uint32_t next;
	if (emergency) next = goal;
	else if (goal < cur) { next = (cur > goal + 1u) ? (cur - 1u) : goal; if (next != goal && stepped != NULL) *stepped = true; }
	else if (goal > cur) { next = (cur + 1u < goal) ? (cur + 1u) : goal; if (next != goal && stepped != NULL) *stepped = true; }
	else next = cur;
	if (next >= unthrottled_max && goal >= unthrottled_max) { *state_p1 = 0u; return unthrottled_max; }
	*state_p1 = next + 1u;
	return next;
}
