#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <limits.h>
#define MAX(a,b) ((a)>(b)?(a):(b))
#define MIN(a,b) ((a)<(b)?(a):(b))
#define os_atomic_load(p,m) (*(p))
#define os_atomic_inc(p,m) (++*(p))
#define os_atomic_load_wide(p,m) (*(p))
static uint64_t mask;
static int hakios_prime_bias_mode,hakios_sched_panel_dark,hakios_sched_quiet_light;
static int hakios_sched_compute_mig,hakios_sched_to_prime,hakios_sched_to_perf,hakios_sched_quiet_perf,hakios_sched_prime_guard,hakios_sched_hint_migr,hakios_sched_quiet_keep;
static uint64_t hakios_prime_cpu_mask(void){return mask;}
static int touch_state,burst_state;
static bool hakios_compute_burst_active_now_w46(void){return burst_state;}
static bool hakios_touch_active_now(void){return touch_state==1;}
static bool hakios_gpu_burst_active_now_w32(void){return touch_state==2;}
static bool hakios_boot_boost_active_now_w29(void){return touch_state==3;}
/* ---- Pure Oryon Prime-aware idle CPU selection (host-testable, lock-free, FP_ARITH=0) ---------- */

static inline int
hakios_lsb_first64(uint64_t mask)
{
	return mask != 0ULL ? __builtin_ctzll(mask) : -1;
}

static inline int
hakios_lsb_next64(uint64_t mask, int prev)
{
	if (mask == 0ULL) {
		return -1;
	}
	if (prev >= 0 && prev < 63) {
		uint64_t above = mask & (~0ULL << (unsigned)(prev + 1));
		if (above != 0ULL) {
			return __builtin_ctzll(above);
		}
	}
	return __builtin_ctzll(mask);
}

/*
 * Classify a non-RT thread priority into a target Oryon cluster preference:
 *   +1 = prefer Prime cluster (Aff2 != 0, 4.09 GHz)
 *   -1 = prefer Perf cluster  (Aff2 == 0, 384 MHz..3.53 GHz; keeps Prime in deep PSCI C4)
 *    0 = neutral (stock lsb_first)
 *
 * Priority bands on XNU iOS 26:
 *   BG=4, UT=20, DEFAULT=31, USER_INITIATED=37, USER_INTERACTIVE=46/47,
 *   KERNEL=81..95 (periodic housekeeping timers), RT>=97.
 */
static inline int
hakios_prime_tier_for_pri(int pri, int mode)
{
	if (mode == 1) {
		if (pri >= 37 && pri < 80) {
			return 1;
		}
		/*
		 * Wave-6: pack pri=85 (4x MiniIOMobileFramebuffer 13 MiB scanout copy threads)
		 * onto Perf CPUs 0..4 so they cannot preempt backboardd (pri=47) off Prime CPUs 5/6;
		 * keep pri 86..92 (GPU preempt_thread=86, touch SPI IRQ=92) exempt as neutral.
		 */
		if (pri <= 31 || (pri >= 80 && pri <= 85) || (pri >= 93 && pri < 97)) {
			return -1;
		}
		return 0;
	}
	if (mode == 2) {
		if (pri >= 31 && pri < 80) {
			return 1;
		}
		if (pri <= 20 || (pri >= 80 && pri <= 85) || (pri >= 93 && pri < 97)) {
			return -1;
		}
		return 0;
	}
	return 0;
}

/*
 * Decide whether to override an idle last_processor hint to avoid pinning top-tier foreground/game
 * threads on Perf cores when Prime is idle, or waking Prime for background/kernel housekeeping timers
 * and pri=85 bandwidth-bound FB scanout threads when Perf is idle. Wave-5/6 narrow forced overrides
 * to pri>=46 (USER_INTERACTIVE) and pri<=20 / 80..85 so mid-tier pri 21..45 & pri 86..92 (GPU
 * preempt / touch IRQ) keep their warm L1/L2 cache instead of thrashing cross-cluster migrations.
 *
 * Wave-8/v22 P1-6 (panel_dark=true):
 *   - Strictly disable Perf -> Prime migrations while the OLED panel is off (zero dark-screen pmig
 *     waking Prime cores out of deep PSCI C4).
 *   - Consolidate any non-RT (pri < 97) thread whose last_processor was Prime onto an idle Perf core
 *     once on its first dark wakeup, after which last_processor is Perf and pmig settles to 0/s.
 */
static inline bool
hakios_should_override_idle_hint_pure_ex(int hint_cpu, uint64_t idle_map, uint64_t prime_mask,
    int pri, int mode, bool panel_dark)
{
	int tier;
	bool hint_is_prime;

	if (mode == 0 || prime_mask == 0ULL || idle_map == 0ULL || hint_cpu < 0 || hint_cpu >= 64) {
		return false;
	}
	hint_is_prime = ((prime_mask >> (unsigned)hint_cpu) & 1ULL) != 0ULL;
	if (panel_dark) {
		if (!hint_is_prime) {
			return false;   /* never pull a Perf thread onto Prime while screen is off */
		}
		if (pri < 97 && (idle_map & ~prime_mask) != 0ULL) {
			return true;    /* one-shot Prime -> Perf consolidation so Prime stays in C4 */
		}
		return false;
	}
	tier = hakios_prime_tier_for_pri(pri, mode);
	if (tier == 0) {
		return false;
	}
	if (tier > 0 && !hint_is_prime && (idle_map & prime_mask) != 0ULL) {
		return (mode == 2) ? (pri >= 37) : (pri >= 46);
	}
	if (tier < 0 && hint_is_prime && (idle_map & ~prime_mask) != 0ULL) {
		return (pri <= 20) || (pri >= 80 && pri <= 85);
	}
	return false;
}

static inline bool __attribute__((unused))
hakios_should_override_idle_hint_pure(int hint_cpu, uint64_t idle_map, uint64_t prime_mask,
    int pri, int mode)
{
	return hakios_should_override_idle_hint_pure_ex(hint_cpu, idle_map, prime_mask, pri, mode, false);
}

/*
 * Pick an idle CPU from idle_map (which is already masked by pset->recommended_bitmask).
 * High-QoS threads round-robin across idle Prime cores via *rr_cursor; low/housekeeping threads
 * pack onto lowest Perf CPUs; both seamlessly spill to any idle CPU when their preferred tier is busy.
 * While panel_dark=true (v22 P1-6), pack all non-RT (pri < 97) work onto idle Perf CPUs first and
 * spill to Prime only when all Perf CPUs are busy (e.g. heavy background compute/downloads).
 */
static inline int
hakios_pick_idle_cpu_pure_ex(uint64_t idle_map, uint64_t prime_mask, int pri, int mode, int *rr_cursor,
    bool panel_dark)
{
	int tier, chosen;

	if (idle_map == 0ULL) {
		return -1;
	}
	if (mode != 0 && prime_mask != 0ULL) {
		if (panel_dark && pri < 97) {
			uint64_t perf_idle = idle_map & ~prime_mask;
			if (perf_idle != 0ULL) {
				return hakios_lsb_first64(perf_idle);
			}
			/*
			 * v23 P0-B: While screen is dark and all Perf cores are momentarily busy,
			 * refuse to wake deep-sleeping Prime cores (PSCI C4) for low-priority /
			 * kernel housekeeping threads (pri < 37 or 80..96). Returning -1 lets
			 * sched_prim.c:5304-5398 enqueue onto the least-loaded active Perf core
			 * (deadlock-free via lsb_first(available_map)), eliminating p2p/pmig Prime
			 * ping-pong while still allowing high-priority wake work (37..79) to spill.
			 */
			if (pri < 37 || (pri >= 80 && pri < 97)) {
				return -1;
			}
			return hakios_lsb_first64(idle_map);
		}
		tier = hakios_prime_tier_for_pri(pri, mode);
		if (tier > 0) {
			uint64_t prime_idle = idle_map & prime_mask;
			if (prime_idle != 0ULL) {
				int prev = rr_cursor != NULL ? *rr_cursor : -1;
				chosen = hakios_lsb_next64(prime_idle, prev);
				if (rr_cursor != NULL && chosen >= 0) {
					*rr_cursor = chosen;
				}
				return chosen;
			}
		} else if (tier < 0) {
			uint64_t perf_idle = idle_map & ~prime_mask;
			if (perf_idle != 0ULL) {
				return hakios_lsb_first64(perf_idle);
			}
		}
	}
	return hakios_lsb_first64(idle_map);
}

static inline int __attribute__((unused))
hakios_pick_idle_cpu_pure(uint64_t idle_map, uint64_t prime_mask, int pri, int mode, int *rr_cursor)
{
	return hakios_pick_idle_cpu_pure_ex(idle_map, prime_mask, pri, mode, rr_cursor, false);
}

/* ---- End pure Oryon Prime-aware idle CPU selection --------------------------------------------- */

/* V54_PRIME_STICKY_PURE_START */
/*
 * v54 bright-screen Prime anti-ping-pong (host-testable, lock-free, FP_ARITH=0).
 *
 * Seen on the phone (99 min lit): p2p = pmig = 2.78 M (468/s). Every wakeup of a pri >= 46 thread whose
 * last CPU was an idle Perf core was overridden onto an idle Prime core (each a cross-cluster migration
 * with cold L1/L2 and a Prime core taken out of C4 onto its >= 1.0 GHz floor); the next time Prime was
 * busy it fell back to Perf, and the wakeup after that was pulled back to Prime again. pmig == p2p shows
 * that nearly every Prime placement came from this override.
 *
 * Only while a finger is (recently) on the glass is the latency of the 4.3 GHz cores worth it: then the
 * Wave-3/5/6 policy applies unchanged. On a lit screen without touch (reading, video, a clock ticking on
 * the home screen) a pri >= 37 thread keeps its warm idle Perf hint, an idle-CPU search tries Perf first,
 * and Prime is used only when every Perf core is busy (a real load still spills onto it at once).
 * Dark (v22 P1-6), gaming (mode 2) and off (mode 0) are exactly as before.
 */
#define HAKIOS_TOUCH_ACTIVE_NS          1500000000ULL   /* "touching": a touch report within 1.5 s */

static inline bool
hakios_touch_active_pure(uint64_t now, uint64_t last_touch, uint64_t window_ticks)
{
	return last_touch != 0ULL && window_ticks != 0ULL && now >= last_touch && now - last_touch < window_ticks;
}

static inline bool
hakios_quiet_bright_pure(int mode, bool panel_dark, bool touch_active)
{
	return mode == 1 && !panel_dark && !touch_active;
}

static inline bool
hakios_should_override_idle_hint_v54(int hint_cpu, uint64_t idle_map, uint64_t prime_mask,
    int pri, int mode, bool panel_dark, bool touch_active)
{
	if (hakios_quiet_bright_pure(mode, panel_dark, touch_active) && prime_mask != 0ULL &&
	    hint_cpu >= 0 && hint_cpu < 64 && ((prime_mask >> (unsigned)hint_cpu) & 1ULL) == 0ULL) {
		return false;   /* quiet bright: keep the warm idle Perf hint, never force-wake an idle Prime core */
	}
	return hakios_should_override_idle_hint_pure_ex(hint_cpu, idle_map, prime_mask, pri, mode, panel_dark);
}

static inline int
hakios_pick_idle_cpu_v54(uint64_t idle_map, uint64_t prime_mask, int pri, int mode, int *rr_cursor,
    bool panel_dark, bool touch_active)
{
	if (hakios_quiet_bright_pure(mode, panel_dark, touch_active) && prime_mask != 0ULL && pri < 97 &&
	    hakios_prime_tier_for_pri(pri, mode) > 0) {
		uint64_t perf_idle = idle_map & ~prime_mask;

		if (perf_idle != 0ULL) {
			return hakios_lsb_first64(perf_idle);   /* Perf first; Prime only when all Perf are busy */
		}
	}
	return hakios_pick_idle_cpu_pure_ex(idle_map, prime_mask, pri, mode, rr_cursor, panel_dark);
}
/* V54_PRIME_STICKY_PURE_END */

/* V56_QUIET_LIGHT_PURE_START */
/*
 * v56 quiet-bright light-load Prime consolidation & background-spill guard (FP_ARITH=0):
 *   - Active ONLY when the governor confirms sustained quiet bright light load (quiet_light=true:
 *     !panel_dark, !touch, mode==1, perf_ema<25%, prime_ema<20%, gpu_ema<15% for >=200 ms).
 *   - One-shot Prime -> Perf consolidation drains lingering UI threads (SpringBoard/backboardd)
 *     off Prime CPUs 5/6 once touch ends, allowing Prime to stay in deep PSCI C4 / CL5 without
 *     affecting sustained non-touch compute (Geekbench single-core keeps prime_ema>=20% -> off).
 *   - Low-priority/housekeeping spill guard (pri<37 or 80..96) refuses to wake sleeping Prime
 *     when all Perf cores are momentarily busy (matching v23 dark standby; deadlock-free).
 */
static inline bool
hakios_v56_should_drain_prime_hint(int hint_cpu, uint64_t idle_map, uint64_t prime_mask,
    int pri, int mode, bool panel_dark, bool touch_active, bool quiet_light)
{
	if (!quiet_light || !hakios_quiet_bright_pure(mode, panel_dark, touch_active)) {
		return false;
	}
	if (prime_mask == 0ULL || idle_map == 0ULL || hint_cpu < 0 || hint_cpu >= 64 || pri >= 97) {
		return false;
	}
	if (((prime_mask >> (unsigned)hint_cpu) & 1ULL) == 0ULL) {
		return false;
	}
	return (idle_map & ~prime_mask) != 0ULL;
}

static inline int
hakios_v56_filter_quiet_prime_spill(int chosen, uint64_t prime_mask, int pri,
    int mode, bool panel_dark, bool touch_active, bool quiet_light)
{
	if (!quiet_light || !hakios_quiet_bright_pure(mode, panel_dark, touch_active)) {
		return chosen;
	}
	if (chosen < 0 || chosen >= 64 || prime_mask == 0ULL) {
		return chosen;
	}
	if (((prime_mask >> (unsigned)chosen) & 1ULL) == 0ULL) {
		return chosen;
	}
	if (pri < 37 || (pri >= 80 && pri < 97)) {
		return -1;
	}
	return chosen;
}
/* V56_QUIET_LIGHT_PURE_END */

/* W23_PRIME_GUARD_PURE_START */
/*
 * Wave-23 Prime deep-sleep hint guard (host-testable, lock-free, FP_ARITH=0):
 *   Closes the last_processor bypass where a low-priority / housekeeping thread (pri < 37 or
 *   80..96) whose hint_cpu is an idle Prime core slips past hakios_pick_idle_cpu()'s v23/v56
 *   no-spill guard when all Perf cores are momentarily busy during panel_dark or quiet_light.
 *   Overriding the hint sends sched_prim.c into hakios_pick_idle_cpu(), which returns -1 so the
 *   thread queues onto the least-loaded active Perf core (deadlock-free) instead of waking
 *   Prime out of CL5 PLL-off sleep and causing cross-core CL5 DENIED churn.
 */
static inline bool
hakios_w23_should_guard_prime_lowpri_hint(int hint_cpu, uint64_t idle_map, uint64_t prime_mask,
    int pri, int mode, bool panel_dark, bool touch_active, bool quiet_light)
{
	if (mode == 0 || prime_mask == 0ULL || idle_map == 0ULL || hint_cpu < 0 || hint_cpu >= 64) {
		return false;
	}
	if (((prime_mask >> (unsigned)hint_cpu) & 1ULL) == 0ULL) {
		return false;
	}
	if (!(pri < 37 || (pri >= 80 && pri < 97))) {
		return false;
	}
	if (panel_dark) {
		return true;
	}
	if (quiet_light && hakios_quiet_bright_pure(mode, false, touch_active)) {
		return true;
	}
	return false;
}
/* W23_PRIME_GUARD_PURE_END */

/* W29_BOOT_BOOST_PURE_START */
/*
 * Wave-29 unattended cold-boot Prime scheduler boost (host-testable, lock-free, FP_ARITH=0):
 *   - Real v58-wave18..21 silicon showed unattended cold boot (redwood_touch_last == 0) triggering
 *     hakios_quiet_bright_pure() == true during T+0..10 s, starving Oryon Prime CPUs 5/6 at 31-34%
 *     while Perf CPUs 0..2 ran 55-62% busy launching init/rc/launchd/SpringBoard/backboardd/hotd.
 *   - While boot_boost is armed (!panel_dark, cleared by dcpu governor once boot settles or <=30 s,
 *     with an autonomous 35 s monotonic self-expiry fallback if dadacpu=0), high-priority boot
 *     threads (pri >= 37) get immediate Wave-3/5/6 Prime placement; panel_dark==true and post-boot
 *     quiet bright reading stay 100% untouched.
 */
#define HAKIOS_BOOT_BOOST_FALLBACK_NS_W29   35000000000ULL  /* 35 s autonomous safety self-expiry */

static inline bool
hakios_boot_boost_active_pure_w29(uint32_t boost_flag, uint64_t now, uint64_t deadline)
{
	if (boost_flag == 0u) {
		return false;
	}
	return (deadline == 0ULL) || (now < deadline);
}
/* W29_BOOT_BOOST_PURE_END */

/* W32_GPU_BURST_LEASE_PURE_START */
/*
 * Wave-32 non-touch active Ring-1 GPU-burst Prime scheduler lease (host-testable, lock-free, FP_ARITH=0):
 *   - Adapted from upstream UniXNU-sheng#177 (250 ms GPU render lease) onto NX789J's lock-free
 *     single-pset Oryon 5P+2Prime selector (0 sched_prim.c / struct thread ABI changes, 0 new boot-args,
 *     0 periodic timers).
 *   - hakios_dada_gpu.c invokes hakios_dada_cpu_gpu_burst_hint() ONLY on heavy bright-screen Ring-1
 *     bursts (>=12..15 ms compute/3D bursts or Ring-1 multi-IB count>=4; NEVER Ring-0 120 Hz UI,
 *     reading, video, or dark standby).
 *   - Unlocks Prime CPUs 5/6 for high-QoS render threads (pri>=37/46) for 250 ms when no finger touch
 *     occurred in the last 1.5 s, auto-expiring cleanly after 250 ms and immediately cleared on
 *     panel_dark or severe thermal pressure (>=3 / batt L3).
 */
#define HAKIOS_GPU_BURST_LEASE_NS_W32       250000000ULL    /* 250 ms self-expiring GPU render lease */

static inline bool
hakios_gpu_burst_active_pure_w32(uint64_t now, uint64_t last_burst, uint64_t window_ticks)
{
	return last_burst != 0ULL && window_ticks != 0ULL && now >= last_burst && (now - last_burst) < window_ticks;
}
/* W32_GPU_BURST_LEASE_PURE_END */

/* W46_COMPUTE_UPMIGRATE_PURE_START */
/*
 * Wave-46 WALT-inspired non-touch sustained-compute Prime lease & running-thread upmigration
 * (host-testable, lock-free, FP_ARITH=0):
 *   - Armed ONLY by hakios_dada_cpu.c after >=40 ms continuous bright-screen CPU saturation
 *     (perf_busy >= 85% or prime_busy >= 80%); self-expires in 300 ms and clears immediately on
 *     panel_dark (zero impact on dark standby or brief <=20 ms bright-idle timer blips).
 *   - While compute_burst is active (!panel_dark, mode != 0):
 *       1. Unlocks Prime CPUs 5/6 for standard foreground compute threads (pri 31..79, including
 *          BASEPRI_DEFAULT=31 Geekbench/scientific workers) without promoting background (pri<=20)
 *          or kernel housekeeping (pri 80..96).
 *       2. Allows AST_QUANTUM Perf->Prime upmigration of an already-running unbound thread onto
 *          an idle recommended Prime core via sched_prim.c avoid_processor/AST_REBALANCE.
 */
#define HAKIOS_COMPUTE_BURST_LEASE_NS_W46   300000000ULL    /* 300 ms self-expiring compute lease */

static inline bool
hakios_compute_burst_active_pure_w46(uint64_t now, uint64_t last_burst, uint64_t window_ticks)
{
	return last_burst != 0ULL && window_ticks != 0ULL && now >= last_burst && (now - last_burst) < window_ticks;
}

static inline bool
hakios_should_override_idle_hint_w46(int hint_cpu, uint64_t idle_map, uint64_t prime_mask,
    int pri, int mode, bool panel_dark, bool touch_active, bool compute_burst)
{
	if (!panel_dark && mode != 0 && (compute_burst || mode == 2) && prime_mask != 0ULL && idle_map != 0ULL &&
	    hint_cpu >= 0 && hint_cpu < 64 && pri >= 31 && pri < 80) {
		bool hint_is_prime = ((prime_mask >> (unsigned)hint_cpu) & 1ULL) != 0ULL;
		if (!hint_is_prime && (idle_map & prime_mask) != 0ULL) {
			return true;
		}
	}
	return hakios_should_override_idle_hint_v54(hint_cpu, idle_map, prime_mask, pri, mode,
	    panel_dark, touch_active || compute_burst);
}

static inline int
hakios_pick_idle_cpu_w46(uint64_t idle_map, uint64_t prime_mask, int pri, int mode, int *rr_cursor,
    bool panel_dark, bool touch_active, bool compute_burst)
{
	if (!panel_dark && mode != 0 && compute_burst && prime_mask != 0ULL && idle_map != 0ULL &&
	    pri >= 31 && pri < 80) {
		uint64_t prime_idle = idle_map & prime_mask;
		if (prime_idle != 0ULL) {
			int prev = rr_cursor != NULL ? *rr_cursor : -1;
			int chosen = hakios_lsb_next64(prime_idle, prev);
			if (rr_cursor != NULL && chosen >= 0) {
				*rr_cursor = chosen;
			}
			return chosen;
		}
	}
	return hakios_pick_idle_cpu_v54(idle_map, prime_mask, pri, mode, rr_cursor,
	    panel_dark, touch_active || compute_burst);
}

static inline bool
hakios_should_migrate_perf_to_prime_w46(int cur_cpu, uint64_t idle_map, uint64_t prime_mask,
    int pri, int mode, bool panel_dark, bool compute_burst)
{
	if (panel_dark || mode == 0 || prime_mask == 0ULL || idle_map == 0ULL ||
	    cur_cpu < 0 || cur_cpu >= 64) {
		return false;
	}
	if (mode != 2 && !compute_burst) {
		return false;
	}
	if (pri < 31 || pri >= 80) {
		return false;
	}
	if (((prime_mask >> (unsigned)cur_cpu) & 1ULL) != 0ULL) {
		return false;   /* already on Prime: never bounce */
	}
	return (idle_map & prime_mask) != 0ULL;
}

static bool
hakios_should_override_idle_hint_old(int hint_cpu, uint64_t idle_map, int pri)
{
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	uint64_t pmask = hakios_prime_cpu_mask();
	bool touch = (mode == 1 && !dark) ? hakios_touch_active_now() : false;
	if (mode == 1 && !dark && !touch && hakios_boot_boost_active_now_w29()) {
		touch = true;
	}
	if (mode == 1 && !dark && !touch && hakios_gpu_burst_active_now_w32()) {
		touch = true;
	}
	bool cburst = (mode != 0 && !dark) ? hakios_compute_burst_active_now_w46() : false;
	bool qlight = (mode == 1 && !dark && !touch && !cburst) &&
	    (os_atomic_load(&hakios_sched_quiet_light, relaxed) != 0u);
	bool ov = hakios_should_override_idle_hint_w46(hint_cpu, idle_map, pmask, pri, mode, dark, touch, cburst);

	if (!ov && hakios_v56_should_drain_prime_hint(hint_cpu, idle_map, pmask, pri, mode, dark, touch, qlight)) {
		ov = true;
	}
	if (!ov && hakios_w23_should_guard_prime_lowpri_hint(hint_cpu, idle_map, pmask, pri, mode, dark, touch, qlight)) {
		ov = true;
		os_atomic_inc(&hakios_sched_prime_guard, relaxed);
	}
	if (ov) {
		os_atomic_inc(&hakios_sched_hint_migr, relaxed);
	} else if (mode == 1 && !dark && !touch && !cburst &&
	    hakios_should_override_idle_hint_pure_ex(hint_cpu, idle_map, pmask, pri, mode, dark)) {
		os_atomic_inc(&hakios_sched_quiet_keep, relaxed);
	}
	return ov;
}

static bool
hakios_should_override_idle_hint_new(int hint_cpu, uint64_t idle_map, int pri)
{
	if (idle_map == 0ULL || (unsigned)hint_cpu >= 64u || pri >= 97) return false;
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	uint64_t pmask = hakios_prime_cpu_mask();
	if (mode == 0 || pmask == 0ULL) return false;
	if ((pmask & (1ULL << (unsigned)hint_cpu)) == 0ULL &&
	    (dark || pri < 31 || pri >= 80 || (idle_map & pmask) == 0ULL)) return false;
	bool cburst = (mode != 0 && !dark) ? hakios_compute_burst_active_now_w46() : false;
	bool touch = (mode == 1 && !dark && !cburst) ? hakios_touch_active_now() : false;
	if (mode == 1 && !dark && !cburst && !touch && hakios_boot_boost_active_now_w29()) {
		touch = true;
	}
	if (mode == 1 && !dark && !cburst && !touch && hakios_gpu_burst_active_now_w32()) {
		touch = true;
	}
	bool qlight = (mode == 1 && !dark && !touch && !cburst) &&
	    (os_atomic_load(&hakios_sched_quiet_light, relaxed) != 0u);
	bool ov = hakios_should_override_idle_hint_w46(hint_cpu, idle_map, pmask, pri, mode, dark, touch, cburst);

	if (!ov && hakios_v56_should_drain_prime_hint(hint_cpu, idle_map, pmask, pri, mode, dark, touch, qlight)) {
		ov = true;
	}
	if (!ov && hakios_w23_should_guard_prime_lowpri_hint(hint_cpu, idle_map, pmask, pri, mode, dark, touch, qlight)) {
		ov = true;
		os_atomic_inc(&hakios_sched_prime_guard, relaxed);
	}
	if (ov) {
		os_atomic_inc(&hakios_sched_hint_migr, relaxed);
	} else if (mode == 1 && !dark && !touch && !cburst &&
	    hakios_should_override_idle_hint_pure_ex(hint_cpu, idle_map, pmask, pri, mode, dark)) {
		os_atomic_inc(&hakios_sched_quiet_keep, relaxed);
	}
	return ov;
}

static int
hakios_pick_idle_cpu_old(uint64_t idle_map, int pri, int *rr_cursor)
{
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	uint64_t pmask = hakios_prime_cpu_mask();
	bool touch = (mode == 1 && !dark) ? hakios_touch_active_now() : false;
	if (mode == 1 && !dark && !touch && hakios_boot_boost_active_now_w29()) {
		touch = true;
	}
	if (mode == 1 && !dark && !touch && hakios_gpu_burst_active_now_w32()) {
		touch = true;
	}
	bool cburst = (mode != 0 && !dark) ? hakios_compute_burst_active_now_w46() : false;
	bool qlight = (mode == 1 && !dark && !touch && !cburst) &&
	    (os_atomic_load(&hakios_sched_quiet_light, relaxed) != 0u);
	int chosen = hakios_pick_idle_cpu_w46(idle_map, pmask, pri, mode, rr_cursor, dark, touch, cburst);

	chosen = hakios_v56_filter_quiet_prime_spill(chosen, pmask, pri, mode, dark, touch, qlight);
	if (chosen >= 0 && mode != 0 && pmask != 0ULL) {
		if (((pmask >> (unsigned)chosen) & 1ULL) != 0ULL) {
			os_atomic_inc(&hakios_sched_to_prime, relaxed);
		} else {
			os_atomic_inc(&hakios_sched_to_perf, relaxed);
			if (mode == 1 && !dark && !touch && !cburst && (idle_map & pmask) != 0ULL &&
			    hakios_prime_tier_for_pri(pri, mode) > 0) {
				os_atomic_inc(&hakios_sched_quiet_perf, relaxed);
			}
		}
	}
	return chosen;
}

static int
hakios_pick_idle_cpu_new(uint64_t idle_map, int pri, int *rr_cursor)
{
	if (idle_map == 0ULL) return -1;
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	uint64_t pmask = hakios_prime_cpu_mask();
	if (mode == 0 || pmask == 0ULL) return hakios_lsb_first64(idle_map);
	if ((idle_map & pmask) == 0ULL) {
		os_atomic_inc(&hakios_sched_to_perf, relaxed);
		return hakios_lsb_first64(idle_map);
	}
	bool cburst = (mode != 0 && !dark) ? hakios_compute_burst_active_now_w46() : false;
	bool touch = (mode == 1 && !dark && !cburst) ? hakios_touch_active_now() : false;
	if (mode == 1 && !dark && !cburst && !touch && hakios_boot_boost_active_now_w29()) {
		touch = true;
	}
	if (mode == 1 && !dark && !cburst && !touch && hakios_gpu_burst_active_now_w32()) {
		touch = true;
	}
	bool qlight = (mode == 1 && !dark && !touch && !cburst) &&
	    (os_atomic_load(&hakios_sched_quiet_light, relaxed) != 0u);
	int chosen = hakios_pick_idle_cpu_w46(idle_map, pmask, pri, mode, rr_cursor, dark, touch, cburst);

	chosen = hakios_v56_filter_quiet_prime_spill(chosen, pmask, pri, mode, dark, touch, qlight);
	if (chosen >= 0 && mode != 0 && pmask != 0ULL) {
		if (((pmask >> (unsigned)chosen) & 1ULL) != 0ULL) {
			os_atomic_inc(&hakios_sched_to_prime, relaxed);
		} else {
			os_atomic_inc(&hakios_sched_to_perf, relaxed);
			if (mode == 1 && !dark && !touch && !cburst && (idle_map & pmask) != 0ULL &&
			    hakios_prime_tier_for_pri(pri, mode) > 0) {
				os_atomic_inc(&hakios_sched_quiet_perf, relaxed);
			}
		}
	}
	return chosen;
}

static bool
hakios_should_migrate_perf_to_prime_old(int cur_cpu, uint64_t idle_map, int pri, bool count_mig)
{
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	uint64_t pmask = hakios_prime_cpu_mask();
	bool cburst = (!dark && mode != 0) ? hakios_compute_burst_active_now_w46() : false;
	bool mig = hakios_should_migrate_perf_to_prime_w46(cur_cpu, idle_map, pmask, pri, mode, dark, cburst);
	if (mig && count_mig) {
		os_atomic_inc(&hakios_sched_compute_mig, relaxed);
	}
	return mig;
}

static bool
hakios_should_migrate_perf_to_prime_new(int cur_cpu, uint64_t idle_map, int pri, bool count_mig)
{
	/* These W46 rejections do not require a topology query or a clock read. */
	if (idle_map == 0ULL || (unsigned)cur_cpu >= 64u || pri < 31 || pri >= 80) return false;
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	if (mode == 0 || dark) return false;
	uint64_t pmask = hakios_prime_cpu_mask();
	if (!(pmask & idle_map) || ((pmask >> (unsigned)cur_cpu) & 1ULL)) return false;
	bool cburst = mode != 2 && hakios_compute_burst_active_now_w46();
	bool mig = hakios_should_migrate_perf_to_prime_w46(cur_cpu, idle_map, pmask, pri, mode, dark, cburst);
	if (mig && count_mig) {
		os_atomic_inc(&hakios_sched_compute_mig, relaxed);
	}
	return mig;
}

static uint32_t 
opp_ceiling95(const uint32_t *khz, uint32_t top, uint64_t target, bool sorted)
{
	if (sorted && target >= khz[top]) return top;
	uint32_t n = 0;
	while (n < top && khz[n] < target) n++;
	return n;
}

static uint32_t 
dada_cpu_effective_boost_khz(int profile, uint32_t base_boost_khz, uint32_t domain)
{
	if (base_boost_khz == 0u) {
		return 0u;
	}
	if (profile == 2) {
		uint32_t target = (domain == 1u) ? 3513600u : 3072000u;
		return MAX(base_boost_khz, target);
	}
	if (profile == 1) {
		uint32_t target = (domain == 1u) ? 2841600u : 2572800u;
		return MAX(base_boost_khz, target);
	}
	return base_boost_khz;
}

static uint32_t 
dada_cpu_touch_boost_khz_v28(int eff_mode, int profile, uint32_t base_boost_khz,
    uint32_t domain, uint32_t touch_stage)
{
	if (base_boost_khz == 0u || touch_stage == 0u) {
		return 0u;
	}
	uint32_t legacy = dada_cpu_effective_boost_khz(profile, base_boost_khz, domain);
	if (eff_mode <= 0) {
		return legacy;
	}
	uint32_t target;
	if (eff_mode >= 2) {
		if (touch_stage == 1u) {
			target = (domain == 1u) ? 1958400u : 1555200u;
		} else {
			target = (domain == 1u) ? 1363200u : 960000u;
		}
	} else if (profile == 2) {
		if (touch_stage == 1u) {
			target = legacy;
		} else {
			target = (domain == 1u) ? 2841600u : 2400000u;
		}
	} else {
		if (touch_stage == 1u) {
			target = (domain == 1u) ? 2246400u : 1785600u;
		} else {
			target = (domain == 1u) ? 1689600u : 1152000u;
		}
	}
	return MIN(target, legacy);
}
static struct{uint32_t top_sustained,khz[64];}dom[2];static bool opp_sorted95[2];
static unsigned opp_old(uint32_t d,uint32_t profile,uint32_t eff_mode,uint32_t boost_khz,uint32_t touch_stage,uint64_t want_khz,uint32_t eff,uint32_t lvl){
 uint32_t g_cpu_profile=profile,eff_cap[2]={eff,eff},level[2]={lvl,lvl};bool boosted=touch_stage!=0,cpu_below_boost=false;
			uint32_t want = 0;
			uint32_t bwant = 0;
			uint32_t s1_bwant = 0;
			uint32_t dom_top = MAX(dom[d].top_sustained, eff_cap[d]);

			while (want < dom_top && dom[d].khz[want] < want_khz) {
				want++;
			}
			if (boost_khz != 0) {
				uint32_t s1_khz = dada_cpu_touch_boost_khz_v28(eff_mode, g_cpu_profile, boost_khz, d, 1u);
				uint32_t eff_boost = dada_cpu_touch_boost_khz_v28(eff_mode, g_cpu_profile, boost_khz, d, touch_stage);

				while (s1_bwant < dom[d].top_sustained && dom[d].khz[s1_bwant] < s1_khz) {
					s1_bwant++;
				}
				while (bwant < dom[d].top_sustained && dom[d].khz[bwant] < eff_boost) {
					bwant++;
				}
				if (boosted) {
					want = MAX(want, bwant);
				}
			}
			if (boost_khz != 0 && level[d] < MIN(s1_bwant, eff_cap[d])) {
				cpu_below_boost = true;
			}

 return want*2+cpu_below_boost;
}
static unsigned opp_new(uint32_t d,uint32_t profile,uint32_t eff_mode,uint32_t boost_khz,uint32_t touch_stage,uint64_t want_khz,uint32_t eff,uint32_t lvl){
 uint32_t g_cpu_profile=profile,eff_cap[2]={eff,eff},level[2]={lvl,lvl};bool boosted=touch_stage!=0,cpu_below_boost=false;
			uint32_t top95 = dom[d].top_sustained;
			bool sorted95 = opp_sorted95[d];
			uint32_t want = opp_ceiling95(dom[d].khz, MAX(top95, eff_cap[d]), want_khz, sorted95);
			uint32_t s1_khz = 0;
			if (boost_khz != 0) {
				s1_khz = dada_cpu_touch_boost_khz_v28(eff_mode, g_cpu_profile, boost_khz, d, 1u);
				if (boosted) {
					uint32_t eff_boost = dada_cpu_touch_boost_khz_v28(eff_mode, g_cpu_profile, boost_khz, d, touch_stage);
					uint32_t bwant = opp_ceiling95(dom[d].khz, top95, eff_boost, sorted95);
					want = MAX(want, bwant);
				}
			}
			if (boost_khz != 0 && level[d] < eff_cap[d] && level[d] < top95 &&
			    (sorted95 ? dom[d].khz[level[d]] < s1_khz :
			    level[d] < opp_ceiling95(dom[d].khz, top95, s1_khz, false))) {
				cpu_below_boost = true;
			}

 return want*2+cpu_below_boost;
}

struct recount_processor{uint64_t rpr_idle_time_mach,rpr_state_last_abs_time;};
struct proc{struct recount_processor pr_recount;};
static struct proc p0;
typedef struct proc *processor_t;
#define PROCESSOR_NULL NULL
static processor_t cpu_to_processor(int cpu){return cpu?&p0:NULL;}
static uint64_t stamp;
static uint64_t mach_absolute_time(void){return stamp;}
static uint64_t 
hakios_cpu_idle_mach(int cpu)
{
	processor_t p = cpu_to_processor(cpu);

	if (p == PROCESSOR_NULL) {
		return 0;
	}
	/* Mirror the idle half of kern/recount.c without rolling up unused active usage. */
	struct recount_processor *pr = &p->pr_recount;
	uint64_t idle_time = pr->rpr_idle_time_mach;
	uint64_t idle_stamp = os_atomic_load_wide(&pr->rpr_state_last_abs_time,
	    relaxed);
	bool idle = (idle_stamp & (1ULL << 63)) == (1ULL << 63);
	if (idle) {
		// Since processors can idle for some time without an update, make sure
		// the idle time is up-to-date with respect to the caller.
		idle_time += mach_absolute_time() - (idle_stamp & ~(1ULL << 63));
	}
	return idle_time;
}
static unsigned seed=314159;
static unsigned rng(void){seed=seed*1664525u+1013904223u;return seed;}
int main(void){
 unsigned long long n=0;
 int primes[]={0,96,192,1,3,64,48};int ids[]={-1,0,2,4,5,6,7,63,64};
 int ps[]={-1,0,4,20,21,30,31,32,36,37,45,46,47,79,80,85,86,92,93,96,97,127};
 for(unsigned mi=0;mi<7;mi++)for(int mode=0;mode<3;mode++)for(unsigned state=0;state<32;state++){
 mask=primes[mi];hakios_prime_bias_mode=mode;hakios_sched_panel_dark=state&1;hakios_sched_quiet_light=(state>>1)&1;burst_state=(state>>2)&1;touch_state=state>>3;
 for(unsigned p=0;p<sizeof(ps)/sizeof(*ps);p++)for(unsigned m=0;m<128;m++){
 int pri=ps[p],prev=(int)((m+p)%9)-1,prev2=prev;
 int a=hakios_pick_idle_cpu_old(m,pri,&prev),b=hakios_pick_idle_cpu_new(m,pri,&prev2);
 assert(a==b&&prev==prev2);n++;
 for(int j=0;j<9;j++){int hint=ids[j];
 assert(hakios_should_override_idle_hint_old(hint,m,pri)==hakios_should_override_idle_hint_new(hint,m,pri));
 assert(hakios_should_migrate_perf_to_prime_old(hint,m,pri,true)==hakios_should_migrate_perf_to_prime_new(hint,m,pri,true));n+=2;}
 }}
 printf("PASS %llu scheduler decisions and cursor comparisons\n",n);
 for(unsigned j=0;j<2000000;j++){
 unsigned d=rng()>>31,top=(rng()>>16)%64;dom[d].top_sustained=top;
 for(unsigned i=0;i<64;i++)dom[d].khz[i]=(300000+i*65000);
 if(j%4==1)dom[d].khz[3]=dom[d].khz[2];if(j%4==2)dom[d].khz[2]=6000000;
 opp_sorted95[d]=(j%4==0||j%4==3);
 uint64_t want=(j%11==0)?UINT64_MAX:(j%3==0?dom[d].khz[top]:rng()%5500000);
 unsigned cap=(rng()>>16)%64,lvl=(rng()>>16)%64,mode=(rng()>>16)%3,profile=(rng()>>16)%3,b=rng()%4200000,t=(rng()>>16)%3;
 if(j%17==0)b=0;
 assert(opp_old(d,profile,mode,b,t,want,cap,lvl)==opp_new(d,profile,mode,b,t,want,cap,lvl));
 stamp=rng();uint64_t z=rng(),tm=rng(),is_idle=(j&1);
 p0.pr_recount=(struct recount_processor){z,tm|(is_idle<<63)};
 assert(hakios_cpu_idle_mach(1)==z+(is_idle?stamp-tm:0));
 assert(hakios_cpu_idle_mach(0)==0);
 }
 puts("PASS 2000000 OPP/boost and 2000000 idle counter inputs");
}
