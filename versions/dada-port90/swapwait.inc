static unsigned gScanZcPipe=2;
static inline bool
fb_swap_id_gt(uint32_t a, uint32_t b)
{
	return (int32_t) (a - b) > 0;
}

static inline void
fb_swap_id_advance_atomic(uint32_t * slot, uint32_t candidate)
{
	uint32_t cur = __atomic_load_n(slot, __ATOMIC_ACQUIRE);

	while (candidate != 0u && (cur == 0u || fb_swap_id_gt(candidate, cur))) {
		if (__atomic_compare_exchange_n(slot, &cur, candidate, true, __ATOMIC_RELEASE, __ATOMIC_ACQUIRE)) {
			break;
		}
	}
}

static inline bool
fb_swap_wait_is_pending(uint32_t swap_id, uint32_t latched_id, uint32_t presented_id,
    uint32_t zc_slots, int32_t enabled, bool panel_off, bool shutting_down)
{
	if (enabled == 0 || zc_slots < 2u || (zc_slots == 2u && gScanZcPipe != 1u) || panel_off || shutting_down || swap_id == 0u) {
		return false;
	}
	/* Never stall on orphan/unsubmitted swap_ids (SwapBegin without SwapEnd). */
	if (fb_swap_id_gt(swap_id, presented_id)) {
		return false;
	}
	return fb_swap_id_gt(swap_id, latched_id);
}

