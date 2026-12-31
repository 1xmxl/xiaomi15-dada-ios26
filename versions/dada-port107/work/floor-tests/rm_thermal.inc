static inline bool
rm_boot_hot(bool was_hot, uint32_t uptime_s, int32_t soc_dc)
{
	if (uptime_s >= DADA_BOOT_THERM_WINDOW_S_W25 || soc_dc <= -2000 || soc_dc >= 1500) {
		return false;
	}
	return soc_dc >= (was_hot ? DADA_STEADY_SOFT_L2_DC_W46 : DADA_STEADY_SOFT_L3_DC_W46);
}
static inline uint32_t
dada_batt_therm_tier_w73(struct dada_therm_smooth_state_w66 *st, bool enabled, bool w73_en,
    int profile, int fan_duty, int32_t batt_dc, uint32_t uptime_s, uint32_t prev_tier)
{
	if (!w73_en || profile == 2) {
		return dada_batt_therm_tier_w66(st, enabled, false, profile, fan_duty, batt_dc, uptime_s, prev_tier);
	}
	if (!enabled || batt_dc <= -2000 || batt_dc > 1000) {
		if (st != NULL) {
			st->up_streak = 0u;
			st->pending_tier = 0u;
		}
		return 0u;
	}
	if (prev_tier > DADA_THERM_W66_MAX_TIER) {
		prev_tier = DADA_THERM_W66_MAX_TIER;
	}
	int32_t up[6];
	if (fan_duty >= 80) {
		up[0] = 408; up[1] = 418; up[2] = 428; up[3] = 438; up[4] = 448; up[5] = 460;
	} else if (fan_duty >= 40) {
		up[0] = 405; up[1] = 415; up[2] = 425; up[3] = 435; up[4] = 445; up[5] = 457;
	} else {
		up[0] = 400; up[1] = 412; up[2] = 424; up[3] = 434; up[4] = 444; up[5] = 455;
	}

	uint32_t target = prev_tier;
	for (uint32_t t = DADA_THERM_W66_MAX_TIER; t >= 1u; t--) {
		if (batt_dc >= up[t - 1u]) {
			if (t > target) {
				target = t;
			}
			break;
		}
	}
	while (target > 0u) {
		int32_t hyst = (target == DADA_THERM_W66_MAX_TIER) ? 20 : 15;
		if (batt_dc <= up[target - 1u] - hyst) {
			target--;
		} else {
			break;
		}
	}
	if (uptime_s < DADA_BOOT_THERM_WINDOW_S_W25 && prev_tier == 0u && target <= 2u) {
		target = 0u;
	}
	if (target > prev_tier && target < DADA_THERM_W66_MAX_TIER && st != NULL) {
		if (st->pending_tier == (uint8_t)target) {
			if (st->up_streak < 255u) {
				st->up_streak++;
			}
		} else {
			st->pending_tier = (uint8_t)target;
			st->up_streak = 1u;
		}
		if (st->up_streak < DADA_THERM_W66_CONFIRM) {
			return prev_tier;
		}
		st->up_streak = 0u;
		st->pending_tier = 0u;
		return target;
	}
	if (st != NULL) {
		st->up_streak = 0u;
		st->pending_tier = 0u;
	}
	return target;
}
static inline void
dada_batt_therm_caps_w73(uint32_t tier, bool w73_en, int profile, int fan_duty, bool gpu_sustained,
    struct dada_batt_therm_caps *out)
{
	if (!w73_en || profile == 2) {
		dada_batt_therm_caps_w66(tier, false, profile, fan_duty, gpu_sustained, out);
		return;
	}
	bool high_fan = (fan_duty >= 80);
	bool mid_fan = (fan_duty >= 40);

	out->perf_max_khz = 0u;
	out->prime_max_khz = 0u;
	out->gpu_max_idx = 0u;
	out->touch_cap = 0u;
	if (tier == 0u) {
		return;
	}
	if (tier == 1u) {
		out->perf_max_khz = high_fan ? 2745600u : 2572800u;
		out->prime_max_khz = high_fan ? 3072000u : 2880000u;
		out->gpu_max_idx = (high_fan || (gpu_sustained && mid_fan)) ? 12u : 11u; /* 967 / 900 MHz */
		out->touch_cap = 0u;
	} else if (tier == 2u) {
		out->perf_max_khz = high_fan ? 2572800u : 2400000u;
		out->prime_max_khz = high_fan ? 2880000u : 2668800u;
		out->gpu_max_idx = 10u; /* 832 MHz SVS_L2 */
		out->touch_cap = 1u;
	} else if (tier == 3u) {
		out->perf_max_khz = high_fan ? 2400000u : 2227200u;
		out->prime_max_khz = high_fan ? 2668800u : 2476800u;
		out->gpu_max_idx = 9u;  /* 734 MHz SVS_L1 equilibrium */
		out->touch_cap = 1u;
	} else if (tier == 4u) {
		out->perf_max_khz = high_fan ? 2227200u : 1996800u;
		out->prime_max_khz = high_fan ? 2476800u : 2246400u;
		out->gpu_max_idx = 8u;  /* 660 MHz SVS+ steady 60 FPS cool zone */
		out->touch_cap = 2u;
	} else if (tier == 5u) {
		out->perf_max_khz = high_fan ? 1996800u : 1785600u;
		out->prime_max_khz = high_fan ? 2246400u : 1958400u;
		out->gpu_max_idx = 7u;  /* 607 MHz SVS smooth cool-down glide */
		out->touch_cap = 2u;
	} else {
		out->perf_max_khz = 1363200u;
		out->prime_max_khz = 1478400u;
		out->gpu_max_idx = 5u;  /* 443 MHz emergency redline */
		out->touch_cap = 3u;
	}
}
