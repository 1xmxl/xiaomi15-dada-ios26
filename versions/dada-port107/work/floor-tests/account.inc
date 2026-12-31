static inline uint32_t
dada_gpu_classify_submit_ticks(uint64_t ticks, uint32_t ring_idx, bool preempted, bool panel_dark,
    uint64_t *busy_ticks_out)
{
	if (ticks == 0ull || ticks > 9600000ull) {
		if (busy_ticks_out != NULL) {
			*busy_ticks_out = 0ull;
		}
		return 0u;
	}
	if (ring_idx != 0u && preempted) {
		if (busy_ticks_out != NULL) {
			*busy_ticks_out = 0ull;
		}
		return 0u;
	}
	if (busy_ticks_out != NULL) {
		*busy_ticks_out = ticks;
	}
	if (panel_dark) {
		return 0u;
	}
	if (ticks >= 57600ull) {
		return 2u;
	}
	if (ticks >= 28800ull) {
		return 1u;
	}
	return 0u;
}

static inline uint32_t
dada_gpu_r1_preempt_net_ticks(uint64_t wall_ticks, uint64_t r0_delta_ticks, uint32_t ring_idx,
    bool preempted, bool panel_dark, uint64_t *busy_ticks_out)
{
	if (busy_ticks_out != NULL) {
		*busy_ticks_out = 0ull;
	}
	if (ring_idx == 0u || !preempted || wall_ticks == 0ull || wall_ticks > 9600000ull) {
		return 0u;
	}
	uint64_t net = (wall_ticks > r0_delta_ticks) ? (wall_ticks - r0_delta_ticks) : 0ull;
	if (busy_ticks_out != NULL) {
		*busy_ticks_out = net;
	}
	if (panel_dark || net == 0ull) {
		return 0u;
	}
	if (net >= 288000ull) {
		return 3u;
	}
	if (net >= 57600ull) {
		return 2u;
	}
	if (net >= 28800ull) {
		return 1u;
	}
	return 0u;
}

static inline uint32_t
dada_gpu_r1_preempt_floor_tier(uint64_t ticks, uint32_t ring_idx, bool preempted, bool panel_dark)
{
	if (panel_dark || ring_idx == 0u || !preempted) {
		return 0u;
	}
	if (ticks < 384000ull || ticks > 9600000ull) {
		return 0u;
	}
	if (ticks >= 768000ull) {
		return 2u;
	}
	return 1u;
}

static inline uint32_t
dada_gpu_compute_burst_floor_tier(uint64_t ticks, bool panel_dark)
{
	if (panel_dark || ticks < 288000ull || ticks > 9600000ull) {
		return 0u;
	}
	return 3u;
}

static void
time_taken(uint64_t ticks, uint32_t which, int32_t pid, uint32_t ring_idx, bool preempted,
    uint64_t r0_delta_ticks)
{
	static const uint32_t under[6] = { 1920, 4800, 9600, 19200, 38400, 76800 };
	unsigned by = 0;
	uint64_t eff_ticks = 0ull;
	bool panel_dark = gpu_panel_is_dark();
	uint32_t floor_tier = dada_gpu_classify_submit_ticks(ticks, ring_idx, preempted, panel_dark, &eff_ticks);
	if (ring_idx != 0u && preempted) {
		uint32_t net_floor = dada_gpu_r1_preempt_net_ticks(ticks, r0_delta_ticks, ring_idx,
		    preempted, panel_dark, &eff_ticks);
		if (net_floor > floor_tier) {
			floor_tier = net_floor;
		}
	}
	uint32_t r1_floor = dada_gpu_r1_preempt_floor_tier(ticks, ring_idx, preempted, panel_dark);
	uint32_t burst_floor = dada_gpu_compute_burst_floor_tier(eff_ticks, panel_dark);
	if (r1_floor > floor_tier) {
		floor_tier = r1_floor;
	}
	if (burst_floor > floor_tier) {
		floor_tier = burst_floor;
	}

	if (gpu_log) {
		redwood_tl("tl: q %u took %llu\n", which, ticks * 10 / 192);
	}
	while (by < 6 && ticks >= under[by]) {
		by++;
	}
	timed_by[by]++;
	timed_ticks += ticks;
	if (eff_ticks != 0ull) {
		busy_ticks += eff_ticks;
		{
			uint64_t prev_l = __atomic_load_n(&gpu_ease_longest_ticks, __ATOMIC_RELAXED);
			while (eff_ticks > prev_l &&
			    !__atomic_compare_exchange_n(&gpu_ease_longest_ticks, &prev_l, eff_ticks,
			        false, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {}
		}
		if (ring_idx == 0u) {
			__atomic_add_fetch(&gpu_r0_ticks, eff_ticks, __ATOMIC_RELEASE);
		}
	} else if (ticks != 0ull) {
		__atomic_add_fetch(&gpu_spike_filtered, 1ull, __ATOMIC_RELAXED);
	}
	timed_count++;
	pid_add(pid, ticks);
	/* Stamp slow-submission clocks (>=1.5 ms = 28800 ticks, >=3.0 ms = 57600 ticks @ 19.2 MHz)
	 * so active UI scrolling/blur is never trapped at 342 MHz / bus 3 after touch-boost expires. */
	if (floor_tier >= 1u) {
		uint64_t now_ns = 0;

		absolutetime_to_nanoseconds(mach_absolute_time(), &now_ns);
		if (!preempt_on) {
			uint64_t submitted = __atomic_load_n(&gpu_last_submit_ns, __ATOMIC_ACQUIRE);
			if (submitted == 0 || submitted > now_ns) return;
			now_ns = submitted;
		}
		__atomic_store_n(&gpu_last_mid_ns, now_ns, __ATOMIC_RELEASE);
		if (floor_tier >= 2u) {
			__atomic_store_n(&gpu_last_heavy_ns, now_ns, __ATOMIC_RELEASE);
		}
		if (floor_tier >= 3u) {
			__atomic_store_n(&gpu_last_burst_ns, now_ns, __ATOMIC_RELEASE);
		}
	}
}

static inline uint32_t
dada_gpu_active_floor_index_hot(uint32_t active_floor_cfg, bool panel_dark_or_idle, int32_t soc_temp_dc,
    int32_t hot_dc, uint64_t now_ns, uint64_t last_mid_ns, uint64_t last_heavy_ns, uint32_t hold_ms,
    uint32_t boot_cap_idx, uint32_t speed_count)
{
	if (active_floor_cfg == 0u || panel_dark_or_idle || speed_count <= 1u) {
		return 0u;
	}
	int32_t cutoff = hot_dc < 600 ? 600 : (hot_dc > 840 ? 840 : hot_dc);
	if (soc_temp_dc >= cutoff) {
		return 0u;
	}
	uint32_t clamped_hold = hold_ms < 50u ? 50u : (hold_ms > 2000u ? 2000u : hold_ms);
	uint64_t hold_ns = (uint64_t)clamped_hold * 1000000ull;
	uint32_t top = speed_count - 1u;
	if (boot_cap_idx >= 1u && boot_cap_idx < top) {
		top = boot_cap_idx;
	}
	uint32_t floor = active_floor_cfg < top ? active_floor_cfg : top;
	if (last_heavy_ns != 0u && now_ns >= last_heavy_ns && (now_ns - last_heavy_ns) < hold_ns) {
		uint32_t heavy = floor + 2u;
		if (heavy < 9u) {
			heavy = 9u;
		}
		if (heavy > 10u) {
			heavy = 10u;
		}
		return heavy < top ? heavy : top;
	}
	if (last_mid_ns != 0u && now_ns >= last_mid_ns && (now_ns - last_mid_ns) < hold_ns) {
		return floor;
	}
	return 0u;
}

uint32_t
hakios_dada_gpu_scroll_floor(uint64_t now_ns, uint64_t motion_ns, int32_t temp_dc)
{
	if (preempt_on || motion_ns == 0 || motion_ns > now_ns ||
	    now_ns - motion_ns >= 400000000ull ||
	    __atomic_load_n(&gpu_idle_bw, __ATOMIC_ACQUIRE) ||
	    __atomic_load_n(&gpu_slumbering, __ATOMIC_ACQUIRE)) {
		return 0u;
	}
	uint64_t mid = __atomic_load_n(&gpu_last_mid_ns, __ATOMIC_ACQUIRE);
	uint64_t heavy = __atomic_load_n(&gpu_last_heavy_ns, __ATOMIC_ACQUIRE);
	/* Keep only the mid/heavy tiers, even on a very long single submit. */
	return dada_gpu_active_floor_index_hot(gpu_active_floor_cfg, false, temp_dc,
	    (int32_t)gpu_active_hot_dc, now_ns, mid, heavy, gpu_active_hold_ms,
	    gpu_boot_cap_idx, GPU_SPEEDS);
}
