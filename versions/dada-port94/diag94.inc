/* Single writer, governor only. No calls into performance controls. */
struct d94_bin {
	uint32_t ms[17], high, pin, batt, soft, slack, errors, ramps, reached, delay;
	int32_t peak;
};
static struct d94_bin d94_bins[2];
static uint32_t d94_span, d94_seq, d94_low, d94_mid, d94_top, d94_multi, d94_early;
static uint32_t d94_compute;
static uint32_t d94_turbo[7], d94_first[2];
static uint32_t d94_ramp[2], d94_flags[2];
#ifdef D94_SCHED
extern void d94_dispatch_read(uint64_t *values, uint32_t mask);
static void
d94_scheduler(uint32_t seq, uint32_t mask, bool report)
{
	static uint64_t prev[2][4];
	for (unsigned g = 0; g < 2; g++) {
		uint64_t v[4] = { 0 }, ns, bg;
		d94_dispatch_read(v, g ? mask : ~mask);
		for (unsigned i = 0; i < 4; i++) {
			uint64_t old = prev[g][i];
			prev[g][i] = v[i];
			v[i] -= old;
		}
		if (report) {
			absolutetime_to_nanoseconds(v[2], &ns);
			absolutetime_to_nanoseconds(v[3], &bg);
			say("D94S %u %u %llu %llu %llu %llu .\n", seq, g,
			    (unsigned long long)v[0], (unsigned long long)v[1],
			    (unsigned long long)(ns / 1000), (unsigned long long)(bg / 1000));
		}
	}
}
#endif
static void
d94_reset(void)
{
	memset(d94_turbo, 0, sizeof(d94_turbo));
	d94_first[0] = d94_first[1] = 0;
	memset(d94_bins, 0, sizeof(d94_bins));
	d94_bins[0].peak = d94_bins[1].peak = -2000;
	d94_compute = 0;
	d94_span = d94_low = d94_mid = d94_top = d94_multi = d94_early = 0;
}
static __attribute__((noinline)) void
d94_sample(uint32_t ms, uint32_t uptime, const uint32_t *levels,
    const uint32_t *caps, const uint32_t *effective, const uint32_t *busy,
    const uint32_t *sum, const int32_t *temps, int32_t battery, uint32_t ib,
    uint32_t pairs, uint32_t failed, uint32_t mask, uint32_t split, uint32_t prime,
    uint32_t blvl, int32_t soc, int fan, bool burst, int profile)
{
	d94_span += ms;
	if (burst) d94_compute += ms;
	/* Explain profile 2, default overrides, SM8750 L15. Conditions may overlap. */
	if (busy[1] >= 750u) {
		bool cooled = fan >= 40;
		int32_t t = (temps[1] > -2000 && temps[1] < 1500) ? temps[1] : soc;
		if (sum[1] > 1250u || sum[0] > 1500u) d94_turbo[0] += ms;
		if (caps[1] < dom[1].top_sustained) d94_turbo[1] += ms;
		if (t >= (cooled ? DADA_PRIME_TURBO_L15_FAN_DC_W52 : DADA_PRIME_TURBO_L15_PAS_DC_W52)
		    && t < 1500) d94_turbo[2] += ms;
		if (blvl || (battery >= (cooled ? DADA_PRIME_TURBO_BATT_FAN_W52 : DADA_PRIME_TURBO_BATT_PAS_W52)
		    && battery < 1500)) d94_turbo[3] += ms;
		if (effective[1] >= 15u) d94_turbo[4] += ms;
		if (levels[1] >= 15u) d94_turbo[5] += ms;
		if (t <= -2000 || t >= 1500 || battery <= -2000 || battery >= 1500) d94_turbo[6] += ms;
	}
	if (sum[0] + sum[1] >= 4000u) d94_multi += ms;
	if (busy[0] >= 750u || busy[1] >= 750u) {
		if (ib >= 0x3fffu) d94_top += ms;
		else if (ib >= 0x2000u) d94_mid += ms;
		else d94_low += ms;
	}
	for (unsigned d = 0; d < 2; d++) {
		struct d94_bin *b = &d94_bins[d];
		uint32_t lvl = levels[d], top = dom[d].top_sustained;
		if (caps[d] < top && !d94_first[d]) d94_first[d] = d94_span;
		b->ms[lvl < 16u ? lvl : 16u] += ms;
		if (temps[d] > b->peak && temps[d] < 1500) b->peak = temps[d];
		if (busy[d] < 750u) { d94_ramp[d] = 0; continue; }
		b->high += ms;
		if (caps[d] < top && effective[d] == caps[d] && lvl == caps[d]) b->pin += ms;
		if (d94_flags[d] & 1u) b->batt += ms;
		if (d94_flags[d] & 2u) b->soft += ms;
		if (lvl < effective[d]) b->slack += ms;
		if (d94_ramp[d] == 0) { b->ramps++; d94_ramp[d] = 1; }
		if (d94_ramp[d] != UINT32_MAX) {
			if (lvl >= top) {
				b->delay += d94_ramp[d] - 1u;
				b->reached++;
				d94_ramp[d] = UINT32_MAX;
			} else if (d94_ramp[d] < 60001u) d94_ramp[d] += ms;
			else d94_ramp[d] = UINT32_MAX;
		}
	}
	if (d94_span < 10000u) return;
	uint32_t seq = ++d94_seq;
	/* d94_sched_hook reads existing counters once per output window. */
	extern int hakios_prime_bias_get(void) __attribute__((weak));
	extern void hakios_prime_sched_stats(uint64_t *,uint64_t *,uint64_t *) __attribute__((weak));
	extern void hakios_prime_sched_stats_w46(uint64_t *,uint32_t *) __attribute__((weak));
	uint64_t to_p = 0, to_e = 0, hints = 0, moves = 0;
	if (hakios_prime_sched_stats) hakios_prime_sched_stats(&to_p, &to_e, &hints);
	if (hakios_prime_sched_stats_w46) hakios_prime_sched_stats_w46(&moves, NULL);
	int bias = hakios_prime_bias_get ? hakios_prime_bias_get() : -1;
	say("D94B %u %d %d %u %llu %llu %llu %llu .\n",seq,profile,bias,d94_compute,
	    (unsigned long long)to_p,(unsigned long long)to_e,(unsigned long long)hints,(unsigned long long)moves);
	say("D94T %u %u %u %u %u %u %u %u %u %u .\n", seq, d94_first[0], d94_first[1],
	    d94_turbo[0],d94_turbo[1],d94_turbo[2],d94_turbo[3],d94_turbo[4],d94_turbo[5],d94_turbo[6]);
	say("D94W %u %u %u %x %u %d %u %u %u %u %u %u %u %x .\n", seq, uptime,
	    d94_span, mask, split, battery, d94_multi, d94_low, d94_mid, d94_top,
	    pairs, failed, d94_early, prime);
	for (unsigned d = 0; d < 2; d++) {
		struct d94_bin *b = &d94_bins[d];
		uint32_t *a = b->ms;
		say("D94H %u %u %x %x %x %x %x %x %x %x %x %x %x %x %x %x %x %x %x .\n",
		    seq,d,a[0],a[1],a[2],a[3],a[4],a[5],a[6],a[7],a[8],a[9],a[10],a[11],a[12],a[13],a[14],a[15],a[16]);
		say("D94C %u %u %d %u %u %u %u %u %u %u %u %u %u .\n",seq,d,b->peak,
		    b->high,b->pin,b->batt,b->soft,b->slack,b->errors,b->ramps,b->reached,b->delay,dom[d].top_sustained);
	}
#ifdef D94_SCHED
	d94_scheduler(seq, prime, true);
#endif
	d94_reset();
}

