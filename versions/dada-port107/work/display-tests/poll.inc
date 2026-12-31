static bool
flush_taken_legacy(uint32_t limit_us)
{
	for (uint32_t i = 0; i < 4; i++) {
		if ((dpu(CTL(sc.ctl) + CTL_FLUSH) & sc.flush) == 0) {
			return true;
		}
		delay(50);
	}
	for (uint32_t waited = 200; waited < limit_us; waited += 1000) {
		IOSleep(1);
		if ((dpu(CTL(sc.ctl) + CTL_FLUSH) & sc.flush) == 0) {
			return true;
		}
	}
	return (dpu(CTL(sc.ctl) + CTL_FLUSH) & sc.flush) == 0;
}

/* Adapted from nx789j f8cc6634, hakios_dada_dpu.c. Only the wait
 * cadence is shared. CTL ownership and recovery stay on Dada.
 * dpu_us=1000 keeps the previous one-millisecond sleep loop. */
static TUNABLE(uint32_t, scan_poll_us, "dpu_us", 200);

static inline uint32_t
dada_dpu_flush_poll_us(uint32_t waited_us, uint32_t base_us)
{
	if (!base_us || base_us >= 1000u || waited_us >= 12000u) return 1000u;
	uint32_t step = base_us < 50u ? 50u : base_us;
	if (waited_us < 4000u) return step;
	return step > 250u ? 500u : step * 2u;
}

static bool
flush_taken(uint32_t limit_us)
{
	if (!scan_poll_us || scan_poll_us >= 1000u) return flush_taken_legacy(limit_us);
	const uint64_t start = mach_absolute_time();
	uint64_t limit;
	nanoseconds_to_absolutetime((uint64_t)limit_us * NSEC_PER_USEC, &limit);
	for (;;) {
		if ((dpu(CTL(sc.ctl) + CTL_FLUSH) & sc.flush) == 0) return true;
		const uint64_t now = mach_absolute_time();
		const uint64_t elapsed = now - start;
		if (elapsed >= limit) {
			/* A preemption after the last read can cross the deadline. */
			return (dpu(CTL(sc.ctl) + CTL_FLUSH) & sc.flush) == 0;
		}
		uint64_t ns, ticks;
		absolutetime_to_nanoseconds(elapsed, &ns);
		const uint32_t us = (uint32_t)(ns / NSEC_PER_USEC);
		const uint32_t step = us < 200u ? 50u : dada_dpu_flush_poll_us(us, scan_poll_us);
		nanoseconds_to_absolutetime((uint64_t)step * NSEC_PER_USEC, &ticks);
		/* Use elapsed time, including timer coalescing and preemption. */
		clock_delay_until(now + (ticks < limit - elapsed ? ticks : limit - elapsed));
	}
}

