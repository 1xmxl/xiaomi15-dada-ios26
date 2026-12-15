/* Pixel InteractionHandler ends boosts when the display has drained. Here
 * observe the submission counter and the governor's completed load windows.
 * Re-evaluate the unmodified RedMagic stage on every wake, never latch a cap. */
struct d97_idle {
	uint32_t low_ms, still_ms;
};
static inline uint32_t
d97_stage(struct d97_idle *s, uint32_t stage, uint64_t age_ns, bool protected_work,
    uint32_t dt, uint32_t busiest, uint32_t sum, uint32_t gpu, uint32_t ema)
{
	if (protected_work || dt < 10u || dt > 60u || busiest >= 200u || sum >= 400u ||
	    gpu >= 40u || ema >= 100u || age_ns < 100000000ull) {
		s->low_ms = s->still_ms = 0;
		return stage;
	}
	s->low_ms = MIN(s->low_ms + dt, 1000u);
	s->still_ms = (!stage && busiest < 100u && sum < 180u && !gpu && !ema) ?
	    MIN(s->still_ms + dt, 1000u) : 0;
	if (!stage || s->low_ms < 60u || age_ns < 160000000ull) return stage;
	return age_ns < 300000000ull ? 2u : 0u;
}

/* Only merge adjacent non-thermal windows. Tick 0 stays a normal window.
 * 0,1+2,3+4 preserves both the fifth and twenty-fifth tick. */
static inline bool
d97_pair(uint32_t tick, uint32_t still_ms, int32_t soc, int32_t gpu, int32_t batt)
{
	return still_ms >= 200u && (tick % 5u == 1u || tick % 5u == 3u) &&
	    soc > 0 && soc < 700 && gpu > 0 && gpu < 650 && batt > 0 && batt < 390;
}
