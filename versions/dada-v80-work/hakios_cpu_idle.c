/*
 * For the dada CPU governor (bsd/dev/hakios_dada_cpu.c), which cannot see a processor from BSD: how long each CPU
 * has been idle, from the scheduler's own bookkeeping (recount: every idle entry and exit is stamped), and which
 * cluster a CPU is in (MPIDR Aff2: dada's two prime cores are cluster 1, the rest cluster 0).
 *
 * Wave-3: single-pset Oryon 6+2 heterogeneous Prime-aware idle CPU selection (zero multi-pset lock risk;
 * runtime-toggleable via sysctl hw.nx789j_prime_bias: 0=off, 1=smart balanced, 2=gaming).
 */
#include <kern/processor.h>
#include <kern/recount.h>
#include <mach/mach_time.h>
#include <machine/machine_routines.h>
#include <os/atomic_private.h>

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
	if ((unsigned)hint >= 64u || !idle || !prime || !mode) return hint;
	if ((prime >> (unsigned)hint) & 1u) {
		/* On a lit display only low-priority and 80..85 housekeeping
		 * tasks can displace an otherwise valid Prime hint. */
		if (dark ? pri >= 97 : ((mode != 1 && mode != 2) ||
		    (pri > 20 && (unsigned)pri - 80u >= 6u))) return hint;
		uint64_t perf = idle & ~prime;
		return perf ? __builtin_ctzll(perf) : hint;
	}
	if (dark || pri >= 80 ||
	    !(mode == 2 ? pri >= 31 : mode == 1 && pri >= 37)) return hint;
	uint64_t available = idle & prime;
	if (!available) return hint;
	int chosen = hakios_lsb_next64(available, cursor ? *cursor : -1);
	if (cursor) *cursor = chosen;
	return chosen;
}

/* ---- End pure Oryon Prime-aware idle CPU selection --------------------------------------------- */

/* All-Prime topologies normalize to zero, so all ones is reserved for
 * the pre-topology state. One acquire load suffices on the scheduler path. */
static uint64_t hakios_prime_mask_cached = ~0ULL;
static int      hakios_prime_bias_mode = 2;     /* v39: 2=gaming/performance (pri>=31 to 4.32 GHz Prime cores) */
static uint32_t hakios_sched_panel_dark;        /* 1 while OLED panel is off (v22 P1-6) */
/* Keep each source CPU's scheduler counters on a separate cache line. */
static struct __attribute__((aligned(128))) {
	uint64_t to_prime;
	uint64_t to_perf;
	uint64_t hint_migr;
	/* The combined path accounts for both a pick and an override.
	 * Use one increment and fold it into both totals at sample time. */
	uint64_t override_to_prime;
	uint64_t override_to_perf;
} hakios_sched_stats[MAX_CPUS];

uint64_t hakios_prime_cpu_mask(void);
static __attribute__((noinline, cold)) uint64_t
hakios_init_prime_mask(void)
{
	const ml_topology_info_t *topology = ml_get_topology_info();
	if (topology == NULL || topology->num_cpus == 0u) {
		return 0ULL;
	}
	uint64_t pmask = 0ULL, emask = 0ULL;
	unsigned n = topology->num_cpus < 64u ? topology->num_cpus : 64u;
	for (unsigned i = 0; i < n; i++) {
		if (((topology->cpus[i].phys_id >> 16) & 0xffu) != 0u) {
			pmask |= 1ULL << i;
		} else {
			emask |= 1ULL << i;
		}
	}
	/* Only enable heterogeneous biasing when BOTH Perf (Aff2==0) and Prime (Aff2!=0) clusters exist. */
	if (emask == 0ULL) {
		pmask = 0ULL;
	}
	os_atomic_store(&hakios_prime_mask_cached, pmask, release);
	return pmask;
}

uint64_t
hakios_prime_cpu_mask(void)
{
	const uint64_t mask = os_atomic_load(&hakios_prime_mask_cached, acquire);
	if (__builtin_expect(mask == ~0ULL, 0)) return hakios_init_prime_mask();
	return mask;
}

int hakios_prime_bias_get(void);
int
hakios_prime_bias_get(void)
{
	return os_atomic_load(&hakios_prime_bias_mode, relaxed);
}

void hakios_prime_bias_set(int mode);
void
hakios_prime_bias_set(int mode)
{
	if (mode < 0 || mode > 2) {
		return;
	}
	os_atomic_store(&hakios_prime_bias_mode, mode, release);
}

void hakios_prime_sched_stats(uint64_t *to_prime, uint64_t *to_perf, uint64_t *hint_migr);
void
hakios_prime_sched_stats(uint64_t *to_prime, uint64_t *to_perf, uint64_t *hint_migr)
{
	uint64_t prime = 0, perf = 0, migrations = 0;

	for (unsigned cpu = 0; cpu < MAX_CPUS; cpu++) {
		prime += os_atomic_load(&hakios_sched_stats[cpu].to_prime, relaxed);
		perf += os_atomic_load(&hakios_sched_stats[cpu].to_perf, relaxed);
		const uint64_t up = os_atomic_load(&hakios_sched_stats[cpu].override_to_prime, relaxed);
		const uint64_t down = os_atomic_load(&hakios_sched_stats[cpu].override_to_perf, relaxed);
		prime += up;
		perf += down;
		migrations += up + down + os_atomic_load(&hakios_sched_stats[cpu].hint_migr, relaxed);
	}
	if (to_prime != NULL) {
		*to_prime = prime;
	}
	if (to_perf != NULL) {
		*to_perf = perf;
	}
	if (hint_migr != NULL) {
		*hint_migr = migrations;
	}
}

void hakios_cpu_idle_set_panel_dark(bool dark);
void
hakios_cpu_idle_set_panel_dark(bool dark)
{
	uint32_t val = dark ? 1u : 0u;
	if (os_atomic_load(&hakios_sched_panel_dark, relaxed) != val) {
		os_atomic_store(&hakios_sched_panel_dark, val, release);
	}
}

bool hakios_cpu_idle_panel_dark_get(void);
bool
hakios_cpu_idle_panel_dark_get(void)
{
	return os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
}

/* A CPU-bound foreground thread can use the same Prime preference on quantum expiry. */
bool hakios_should_promote_running_thread(int cpu, uint64_t idle_map, int pri);
bool
hakios_should_promote_running_thread(int cpu, uint64_t idle_map, int pri)
{
	/* Only an idle Prime can be the destination here. */
	if ((unsigned)cpu >= 64u || !idle_map) return false;
	const uint64_t prime = hakios_prime_cpu_mask();
	if (!(idle_map & prime) || (prime & (1ULL << cpu))) return false;
	const int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	return hakios_prime_tier_for_pri(pri, mode) > 0 &&
	    !os_atomic_load(&hakios_sched_panel_dark, relaxed);
}

int hakios_resolve_idle_hint(int, uint64_t, int, int *);
int
hakios_resolve_idle_hint(int hint, uint64_t idle, int pri, int *cursor)
{
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	uint64_t prime = hakios_prime_cpu_mask();
	int chosen = hakios_resolve_pure(hint, idle, prime, pri, mode, dark, cursor);
	if (chosen != hint) {
		unsigned cpu = current_processor()->cpu_id;
		if ((prime >> (unsigned)hint) & 1u)
			os_atomic_inc(&hakios_sched_stats[cpu].override_to_perf, relaxed);
		else
			os_atomic_inc(&hakios_sched_stats[cpu].override_to_prime, relaxed);
	}
	return chosen;
}

bool hakios_should_override_idle_hint(int hint_cpu, uint64_t idle_map, int pri);
bool
hakios_should_override_idle_hint(int hint_cpu, uint64_t idle_map, int pri)
{
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	uint64_t pmask = hakios_prime_cpu_mask();
	bool ov = hakios_should_override_idle_hint_pure_ex(hint_cpu, idle_map, pmask, pri, mode, dark);

	if (ov) {
		unsigned cpu = current_processor()->cpu_id;
		os_atomic_inc(&hakios_sched_stats[cpu].hint_migr, relaxed);
	}
	return ov;
}

int hakios_pick_idle_cpu(uint64_t idle_map, int pri, int *rr_cursor);
int
hakios_pick_idle_cpu(uint64_t idle_map, int pri, int *rr_cursor)
{
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	uint64_t pmask = hakios_prime_cpu_mask();
	int chosen = hakios_pick_idle_cpu_pure_ex(idle_map, pmask, pri, mode, rr_cursor, dark);

	if (chosen >= 0 && mode != 0 && pmask != 0ULL) {
		unsigned cpu = current_processor()->cpu_id;
		if (((pmask >> (unsigned)chosen) & 1ULL) != 0ULL) {
			os_atomic_inc(&hakios_sched_stats[cpu].to_prime, relaxed);
		} else {
			os_atomic_inc(&hakios_sched_stats[cpu].to_perf, relaxed);
		}
	}
	return chosen;
}

uint64_t hakios_cpu_idle_at(int cpu, uint64_t now);
uint64_t
hakios_cpu_idle_at(int cpu, uint64_t now)
{
	processor_t p = cpu_to_processor(cpu);
	if (p == PROCESSOR_NULL) {
		return 0;
	}

	/* Match recount_processor_usage's idle calculation without summing active tracks. */
	const uint64_t idling = 1ULL << 63; /* RCT_PR_IDLING in recount.c */
	struct recount_processor *recount = &p->pr_recount;
	/* A sibling can switch out of idle during sampling. Retry a changed
	 * timestamp once. A new idle period can start after this window. */
	uint64_t stamp = os_atomic_load_wide(&recount->rpr_state_last_abs_time, acquire);
	uint64_t idle = os_atomic_load(&recount->rpr_idle_time_mach, relaxed);
	uint64_t check = os_atomic_load_wide(&recount->rpr_state_last_abs_time, acquire);
	if (__improbable(check != stamp)) {
		stamp = check;
		idle = os_atomic_load(&recount->rpr_idle_time_mach, relaxed);
	}
	const uint64_t start = stamp & ~idling;
	if ((stamp & idling) && start < now) idle += now - start;
	return idle;
}

int hakios_cpu_cluster(int cpu);
int
hakios_cpu_cluster(int cpu)
{
	const ml_topology_info_t *topology = ml_get_topology_info();

	if (topology == NULL || cpu < 0 || (unsigned)cpu >= topology->num_cpus) {
		return -1;
	}
	return (int)((topology->cpus[cpu].phys_id >> 16) & 0xff);
}
