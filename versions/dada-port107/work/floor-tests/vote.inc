static inline uint32_t
gpu_auto_cap_idx(void)
{
	uint32_t top = GPU_SPEEDS > 1u ? GPU_SPEEDS - 1u : 1u;
	uint32_t thermal = __atomic_load_n(&gpu_therm_cap_idx, __ATOMIC_ACQUIRE);
	uint32_t limit = __atomic_load_n(&gpu_max_idx, __ATOMIC_ACQUIRE);
	if (gpu_boot_cap_idx && gpu_boot_cap_idx < top) top = gpu_boot_cap_idx;
	if (thermal && thermal < top) top = thermal;
	return limit && limit < top ? limit : top;
}

bool
hakios_dada_gpu_set_thermal_cap(uint32_t cap_idx)
{
	uint32_t cap = cap_idx >= 1u && cap_idx < GPU_SPEEDS ? cap_idx : 0u;
	uint32_t old = __atomic_load_n(&gpu_therm_cap_idx, __ATOMIC_ACQUIRE);
	if (cap != old) __atomic_store_n(&gpu_therm_cap_idx, cap, __ATOMIC_RELEASE);
	return cap != old || __atomic_load_n(&gpu_cur_speed, __ATOMIC_ACQUIRE) > gpu_auto_cap_idx();
}

static uint32_t
dada_gpu_clamp_speed_index(uint32_t requested, uint32_t min_idx, uint32_t max_idx,
    uint32_t lock_idx, uint32_t speed_count)
{
	if (speed_count <= 1) {
		return 0;
	}
	uint32_t top = speed_count - 1;
	if (lock_idx >= 1 && lock_idx <= top) {
		return lock_idx;
	}
	uint32_t eff = requested < 1 ? 1 : (requested > top ? top : requested);
	uint32_t lo = (min_idx >= 1 && min_idx <= top) ? min_idx : 1;
	uint32_t hi = (max_idx >= 1 && max_idx <= top) ? max_idx : top;
	if (hi < lo) {
		hi = lo;
	}
	if (eff < lo) {
		eff = lo;
	}
	if (eff > hi) {
		eff = hi;
	}
	return eff;
}

static inline uint32_t
dada_gpu_smooth_target_speed(uint32_t target_idx, uint32_t cur_idx, uint32_t max_idx,
    uint32_t lock_idx, bool panel_dark_or_idle, uint32_t speed_count)
{
	if (speed_count <= 1u) {
		return 0u;
	}
	uint32_t top = speed_count - 1u;
	uint32_t tgt = target_idx < 1u ? 1u : (target_idx > top ? top : target_idx);
	if (cur_idx < 1u || cur_idx > top || tgt >= cur_idx) {
		return tgt;
	}
	if (panel_dark_or_idle || lock_idx != 0u || (max_idx >= 1u && cur_idx > max_idx)) {
		return tgt;
	}
	uint32_t step_floor = cur_idx > 2u ? (cur_idx - 2u) : 1u;
	return tgt < step_floor ? step_floor : tgt;
}

static bool
gpu_apply_effective_speed_ex(uint32_t requested, bool wake_idle_bw)
{
	uint32_t active_floor = preempt_on ? gpu_current_active_floor() : 0u;
	uint32_t min_i = __atomic_load_n(&gpu_min_idx, __ATOMIC_ACQUIRE);
	uint32_t max_i = __atomic_load_n(&gpu_max_idx, __ATOMIC_ACQUIRE);
	uint32_t lock_i = __atomic_load_n(&gpu_lock_idx, __ATOMIC_ACQUIRE);
	uint32_t eff_min = min_i > active_floor ? min_i : active_floor;
	uint32_t eff = dada_gpu_clamp_speed_index(requested, eff_min, max_i, lock_i, GPU_SPEEDS);

	if (eff == 0 || !core_powered || !gmu_runs) {
		return false;
	}
	if (gpu_speed_lock == NULL) {
		gpu_speed_grp = lck_grp_alloc_init("dada gpu speed", LCK_GRP_ATTR_NULL);
		gpu_speed_lock = lck_mtx_alloc_init(gpu_speed_grp, LCK_ATTR_NULL);
	}
	lck_mtx_lock(gpu_speed_lock);
	/* Never send HFI perf/bus votes while GX IFPC slumbering; callers must wake slumber first. */
	if (__atomic_load_n(&gpu_slumbering, __ATOMIC_ACQUIRE)) {
		lck_mtx_unlock(gpu_speed_lock);
		return false;
	}
	if (!wake_idle_bw && (__atomic_load_n(&gpu_idle_bw, __ATOMIC_ACQUIRE) ||
	    __atomic_load_n(&gpu_slumbering, __ATOMIC_ACQUIRE))) {
		lck_mtx_unlock(gpu_speed_lock);
		return false;
	}
	max_i = gpu_auto_cap_idx();
	if (eff > max_i) eff = max_i;
	uint32_t cur = __atomic_load_n(&gpu_cur_speed, __ATOMIC_RELAXED);
	bool dark_or_idle = gpu_panel_is_dark() || __atomic_load_n(&gpu_idle_bw, __ATOMIC_ACQUIRE);
	uint32_t smooth_eff = dada_gpu_smooth_target_speed(eff, cur, max_i, lock_i, dark_or_idle, GPU_SPEEDS);
	uint32_t target_bus = gpu_bus_index(smooth_eff);
	uint32_t cur_b = __atomic_load_n(&gpu_cur_bus, __ATOMIC_RELAXED);
	if (smooth_eff == cur && cur_b == target_bus && !__atomic_load_n(&gpu_idle_bw, __ATOMIC_ACQUIRE)) {
		lck_mtx_unlock(gpu_speed_lock);
		return true;
	}
	/* Dekker-paired with OOB_GPU clear: guarantees HFI perf/bus vote never overlaps slumber entry. */
	__atomic_add_fetch(&gpu_hfi_inflight, 1u, __ATOMIC_SEQ_CST);
	if (__atomic_load_n(&gpu_slumbering, __ATOMIC_SEQ_CST)) {
		__atomic_sub_fetch(&gpu_hfi_inflight, 1u, __ATOMIC_SEQ_CST);
		lck_mtx_unlock(gpu_speed_lock);
		return false;
	}
	uint32_t vote[4] = { 0, 1, smooth_eff, target_bus };
	hfi_quiet = true;
	bool ok = hfi_send("a speed", HFI_MSG_GX_BW_PERF_VOTE, vote, 4);
	hfi_quiet = false;
	if (ok) {
		if (smooth_eff != eff) {
			__atomic_add_fetch(&gpu_smooth_steps, 1ull, __ATOMIC_RELAXED);
		}
		__atomic_store_n(&gpu_cur_speed, smooth_eff, __ATOMIC_RELEASE);
		__atomic_store_n(&gpu_cur_bus, target_bus, __ATOMIC_RELEASE);
		__atomic_store_n(&gpu_idle_bw, false, __ATOMIC_RELEASE);
	}
	__atomic_sub_fetch(&gpu_hfi_inflight, 1u, __ATOMIC_SEQ_CST);
	lck_mtx_unlock(gpu_speed_lock);
	return ok;
}
