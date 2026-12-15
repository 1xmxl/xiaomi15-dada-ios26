#include <cassert>
#include <cstdio>
#include <cstdint>
#include <cstddef>
#include <initializer_list>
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
		return (mode == 2) ? (pri >= 31) : (pri >= 37);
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

/* When an idle hint is overridden, the opposite tier is guaranteed to
 * have a candidate.  Do not classify the priority or read the policy twice. */
static inline int
hakios_resolve_pure(int hint, uint64_t idle, uint64_t prime, int pri,
    int mode, bool dark, int *cursor)
{
	if (!hakios_should_override_idle_hint_pure_ex(hint, idle, prime, pri, mode, dark))
		return hint;
	if (prime & (1ULL << hint))
		return hakios_lsb_first64(idle & ~prime);
	const int chosen = hakios_lsb_next64(idle & prime, cursor ? *cursor : -1);
	if (cursor && chosen >= 0) *cursor = chosen;
	return chosen;
}


int main(){
 uint64_t tests=0,over=0;
 for(uint64_t pmask: {0,96,3,64,32,127})
 for(int dark=0;dark<=1;++dark) for(int mode=0;mode<=2;++mode)
 for(int pri=0;pri<128;++pri) for(uint64_t idle=0;idle<128;++idle)
 for(int hint=0;hint<7;++hint) for(int cursor=-1;cursor<7;++cursor) {
  int a=cursor,b=cursor;
  bool change=hakios_should_override_idle_hint_pure_ex(hint,idle,pmask,pri,mode,dark);
  int old=change?hakios_pick_idle_cpu_pure_ex(idle,pmask,pri,mode,&a,dark):hint;
  int next=hakios_resolve_pure(hint,idle,pmask,pri,mode,dark,&b);
  assert(next==old && a==b && (next!=hint)==change);
  over+=change;++tests;
 }
 printf("scheduler SAME %lu cases, %lu overrides; cpu, cursor, migration counters\n",tests,over);
}
