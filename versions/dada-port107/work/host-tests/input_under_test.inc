#define RW_GUARD_MAX_SLOTS            16u
#define RW_GUARD_PRE_LOCK_DRAIN_MS    16u
#define RW_GUARD_PRE_LOCK_DRAIN_NS    (16ULL * 1000000ULL)
#define RW_GUARD_LOCK_SHORT_MAX_NS    (550ULL * 1000000ULL)
#define RW_GUARD_LOCK_GRACE_NS        (650ULL * 1000000ULL)
#define RW_GUARD_DARK_SETTLE_NS       (500ULL * 1000000ULL)
#define RW_GUARD_EDGE_LO              3277u
#define RW_GUARD_EDGE_HI              62258u

struct rw_touch_guard_state {
	uint32_t active_mask, suppressed_mask, waking_mask, other_btn_mask;
	uint32_t last_x[RW_GUARD_MAX_SLOTS], last_y[RW_GUARD_MAX_SLOTS];
	bool     panel_dark, lock_down, lock_rearm_inhibit;
	uint64_t dark_entered_ns, lock_down_ns, lock_grace_until_ns, last_pre_lock_release_ns;
	uint32_t pre_lock_releases, dark_releases, grace_drops, dark_drops, palm_drops, orphan_drops;
};

struct rw_touch_guard_out {
	uint32_t release_mask;
	bool     forward_event;
	bool     need_drain_delay;
};

static struct rw_touch_guard_state rw_guard;

static inline bool rw_touch_guard_is_edge_palm(uint32_t x) { return x < RW_GUARD_EDGE_LO || x > RW_GUARD_EDGE_HI; }

static inline uint32_t
rw_touch_guard_on_panel_dark(struct rw_touch_guard_state *st, bool enabled, bool dark, uint64_t now_ns)
{
	st->panel_dark = dark;
	st->lock_grace_until_ns = 0ULL;
	st->lock_rearm_inhibit = false;
	if (!dark) return 0u;
	st->dark_entered_ns = now_ns;
	if (!enabled || st->active_mask == 0u) return 0u;
	uint32_t rel = st->active_mask;
	st->suppressed_mask |= rel;
	st->active_mask = 0u;
	st->dark_releases += (uint32_t)__builtin_popcount(rel);
	return rel;
}

static inline struct rw_touch_guard_out
rw_touch_guard_step(struct rw_touch_guard_state *st, bool enabled, uint32_t type,
    uint32_t finger, uint32_t x, uint32_t y, uint64_t now_ns)
{
	struct rw_touch_guard_out out = { 0u, true, false };
	if (!enabled) return out;
	if (type == REDWOOD_BUTTON_DOWN || type == REDWOOD_BUTTON_UP) {
		if (finger != REDWOOD_BUTTON_LOCK) {
			if (finger < 32u) {
				if (type == REDWOOD_BUTTON_DOWN) {
					st->other_btn_mask |= (1u << finger);
					if (st->lock_down) st->lock_rearm_inhibit = true;
				} else {
					st->other_btn_mask &= ~(1u << finger);
				}
			}
			return out;
		}
		if (st->panel_dark) {
			st->lock_down = (type == REDWOOD_BUTTON_DOWN);
			st->lock_grace_until_ns = 0ULL;
			st->lock_rearm_inhibit = false;
			return out;
		}
		if (type == REDWOOD_BUTTON_DOWN) {
			st->lock_down = true;
			st->lock_down_ns = now_ns;
			if ((st->lock_grace_until_ns != 0ULL && now_ns < st->lock_grace_until_ns) || st->other_btn_mask != 0u) {
				st->lock_grace_until_ns = 0ULL;
				st->lock_rearm_inhibit = true;
			} else {
				st->lock_rearm_inhibit = false;
			}
			if (st->active_mask != 0u) {
				out.release_mask = st->active_mask;
				st->suppressed_mask |= st->active_mask;
				st->active_mask = 0u;
				st->last_pre_lock_release_ns = now_ns;
				st->pre_lock_releases += (uint32_t)__builtin_popcount(out.release_mask);
			}
		} else {
			bool short_click = !st->lock_down || (now_ns >= st->lock_down_ns && (now_ns - st->lock_down_ns) < RW_GUARD_LOCK_SHORT_MAX_NS);
			st->lock_down = false;
			if (st->active_mask != 0u) {
				out.release_mask = st->active_mask;
				st->suppressed_mask |= st->active_mask;
				st->active_mask = 0u;
				st->last_pre_lock_release_ns = now_ns;
				st->pre_lock_releases += (uint32_t)__builtin_popcount(out.release_mask);
				out.need_drain_delay = true;
			} else if (st->last_pre_lock_release_ns != 0ULL && now_ns >= st->last_pre_lock_release_ns &&
			    (now_ns - st->last_pre_lock_release_ns) < RW_GUARD_PRE_LOCK_DRAIN_NS) {
				out.need_drain_delay = true;
			}
			if (st->lock_rearm_inhibit || !short_click || st->other_btn_mask != 0u) {
				st->lock_rearm_inhibit = false;
			} else {
				st->lock_grace_until_ns = now_ns + RW_GUARD_LOCK_GRACE_NS;
			}
		}
		return out;
	}
	if (finger >= RW_GUARD_MAX_SLOTS) return out;
	uint32_t bit = 1u << finger;
	bool in_grace = (st->lock_grace_until_ns != 0ULL && now_ns < st->lock_grace_until_ns);
	if (type == REDWOOD_TOUCH_DOWN) {
		if (in_grace) { st->suppressed_mask |= bit; st->grace_drops++; out.forward_event = false; return out; }
		if (st->panel_dark) {
			bool edge_palm = rw_touch_guard_is_edge_palm(x);
			bool settling = (now_ns < st->dark_entered_ns || (now_ns - st->dark_entered_ns) < RW_GUARD_DARK_SETTLE_NS);
			if (st->suppressed_mask != 0u || settling || edge_palm) {
				st->suppressed_mask |= bit;
				if (edge_palm) st->palm_drops++; else st->dark_drops++;
				out.forward_event = false;
				return out;
			}
			st->waking_mask |= bit;
			out.forward_event = true;
			return out;
		}
		st->suppressed_mask &= ~bit;
		st->waking_mask &= ~bit;
		st->active_mask |= bit;
		st->last_x[finger] = x > 65535u ? 65535u : x;
		st->last_y[finger] = y > 65535u ? 65535u : y;
		return out;
	}
	if (type == REDWOOD_TOUCH_MOVE) {
		if (st->panel_dark) { st->dark_drops++; out.forward_event = false; return out; }
		if (in_grace) { st->grace_drops++; out.forward_event = false; return out; }
		if ((st->suppressed_mask & bit) != 0u || (st->waking_mask & bit) != 0u) { st->dark_drops++; out.forward_event = false; return out; }
		if ((st->active_mask & bit) == 0u) { st->orphan_drops++; out.forward_event = false; return out; }
		st->last_x[finger] = x > 65535u ? 65535u : x;
		st->last_y[finger] = y > 65535u ? 65535u : y;
		return out;
	}
	if (type == REDWOOD_TOUCH_UP) {
		if ((st->waking_mask & bit) != 0u) { st->waking_mask &= ~bit; out.forward_event = true; return out; }
		if ((st->suppressed_mask & bit) != 0u) { st->suppressed_mask &= ~bit; out.forward_event = false; return out; }
		if ((st->active_mask & bit) == 0u) { st->orphan_drops++; out.forward_event = false; return out; }
		st->active_mask &= ~bit;
		return out;
	}
	return out;
}

extern uint64_t redwood_touch_last, redwood_touch_activity;
extern void hakios_dada_cpu_touch_hint(void) __attribute__((weak));
extern uint32_t dada_flow_enabled, dada_bench_round, dada_bench_seq;
extern uint64_t dada_bench_start, dada_bench_up, dada_motion_tick;

static void
touch_post(uint32_t type, uint32_t finger, uint32_t x, uint32_t y, bool from_driver, bool stationary, bool inject_boost)
{
	uint64_t now = mach_absolute_time(), now_ns = 0ULL;
	absolutetime_to_nanoseconds(now, &now_ns);
	bool en = touch_lock_guard_enabled();
	bool woke_early = false;
	lck_mtx_lock(&touch_lock);
	struct rw_touch_guard_out out = rw_touch_guard_step(&rw_guard, en, type, finger, x, y, now_ns);
	if (out.release_mask != 0u) {
		for (uint32_t f = 0u; f < RW_GUARD_MAX_SLOTS; f++) {
			if ((out.release_mask & (1u << f)) != 0u)
				touch_enqueue_locked(REDWOOD_TOUCH_UP, f, rw_guard.last_x[f], rw_guard.last_y[f], now, true);
		}
		if (out.need_drain_delay) {
			lck_mtx_unlock(&touch_lock);
			wakeup(&touch_queue);
			woke_early = true;
			delay_for_interval(RW_GUARD_PRE_LOCK_DRAIN_MS, NSEC_PER_MSEC);
			now = mach_absolute_time();
			lck_mtx_lock(&touch_lock);
		}
	} else if (out.need_drain_delay) {
		lck_mtx_unlock(&touch_lock);
		delay_for_interval(RW_GUARD_PRE_LOCK_DRAIN_MS, NSEC_PER_MSEC);
		now = mach_absolute_time();
		lck_mtx_lock(&touch_lock);
	}
	bool hint = false;
	if (out.forward_event) {
		/* Publish the event and its timing in the same order. A waiting reader
		 * must never observe a new gesture with the previous pass's time. */
		if (!stationary) {
			const bool flow = !from_driver && finger == 9 &&
			    __atomic_load_n(&dada_flow_enabled, __ATOMIC_ACQUIRE);
			const uint64_t stamp = mach_absolute_time();
			__atomic_store_n(&redwood_touch_activity, stamp, __ATOMIC_RELAXED);
			if (flow && type == REDWOOD_TOUCH_DOWN) {
				/* Serialized by touch_lock. Display skips an in-progress update. */
				__atomic_add_fetch(&dada_bench_seq, 1u, __ATOMIC_ACQ_REL);
				__atomic_store_n(&dada_bench_start, stamp, __ATOMIC_RELAXED);
				__atomic_store_n(&dada_bench_up, 0, __ATOMIC_RELAXED);
				__atomic_add_fetch(&dada_bench_round, 1u, __ATOMIC_RELEASE);
				__atomic_add_fetch(&dada_bench_seq, 1u, __ATOMIC_RELEASE);
			} else if (flow && type == REDWOOD_TOUCH_UP) {
				__atomic_store_n(&dada_bench_up, stamp, __ATOMIC_RELEASE);
			}
			if (from_driver || flow || inject_boost) {
				if (type == REDWOOD_TOUCH_MOVE)
					__atomic_store_n(&dada_motion_tick, stamp, __ATOMIC_RELEASE);
				__atomic_store_n(&redwood_touch_last, stamp, __ATOMIC_RELEASE);
				hint = type == REDWOOD_TOUCH_DOWN || type == REDWOOD_TOUCH_MOVE || type == REDWOOD_BUTTON_DOWN;
			}
		}
		touch_enqueue_locked(type, finger, x, y, now, from_driver);
	}
	lck_mtx_unlock(&touch_lock);
	if (hint && hakios_dada_cpu_touch_hint != NULL) hakios_dada_cpu_touch_hint();
	if (out.forward_event || (out.release_mask != 0u && !woke_early)) wakeup(&touch_queue);
}

void
redwood_touch_post(uint32_t type, uint32_t finger, uint32_t x, uint32_t y)
{
	touch_post(type, finger, x, y, true, false, false);
}

/* NX789J stationary keepalives maintain HID long presses without renewing boost. */
void redwood_touch_post_stationary(uint32_t finger, uint32_t x, uint32_t y);
void
redwood_touch_post_stationary(uint32_t finger, uint32_t x, uint32_t y)
{
	touch_post(REDWOOD_TOUCH_MOVE, finger, x, y, false, true, false);
}

static uint32_t
d97_touch_wait(unsigned *idle, uint32_t base, bool active, bool dark)
{
	if (active || base != 2000u) {
		*idle = 0;
		return base;
	}
	if (*idle < 80u) ++*idle;
	return *idle < 80u ? base : (dark ? 16000u : 6000u);
}


