/* ---- Pure VSync period helper (host-testable, FP_ARITH=0) -------------------------------------- */
static inline uint64_t
fb_vsync_period_ns(bool panel_off, uint32_t refresh_hz)
{
	if (panel_off) {
		return 2000000000ULL;   /* v23 P0-B: 0.5 Hz (2000 ms) dark keepalive; instant wake via hakios_fb_panel_wake() */
	}
	uint32_t hz = refresh_hz != 0u ? refresh_hz : 60u;
	return 1000000000ULL / (uint64_t)hz;
}
/* ---- End pure VSync period helper -------------------------------------------------------------- */

/* ---- Pure v54 VSync idle-cadence helper (host-testable, FP_ARITH=0) ---------------------------- */
#define FB_VSYNC_IDLE_GRACE_NS  2000000000ULL           /* full panel rate for 2 s after a swap or touch */
#define FB_VSYNC_IDLE_DEEP_NS   5000000000ULL           /* 60 Hz until 5 s, then fb_vsync_idle_hz */

static inline uint32_t
fb_vsync_idle_hz_clamp(uint32_t hz)
{
	if (hz == 0u) {
		return 0u;              /* off */
	}
	return hz < 20u ? 20u : (hz > 120u ? 120u : hz);
}

/*
 * The VSync period for a lit panel: base_ns (the panel rate) unless nothing was presented and nothing
 * touched for FB_VSYNC_IDLE_GRACE_NS; then never faster than 60 Hz, and after FB_VSYNC_IDLE_DEEP_NS never
 * faster than idle_hz. Never shorter than base_ns; idle_hz == 0 keeps base_ns always.
 */
static inline uint64_t
fb_vsync_idle_period_ns(uint64_t base_ns, uint64_t since_present_ns, uint64_t since_touch_ns, uint32_t idle_hz)
{
	uint64_t want;

	idle_hz = fb_vsync_idle_hz_clamp(idle_hz);
	if (idle_hz == 0u || base_ns == 0u) {
		return base_ns;
	}
	if (since_present_ns < FB_VSYNC_IDLE_GRACE_NS || since_touch_ns < FB_VSYNC_IDLE_GRACE_NS) {
		return base_ns;
	}
	if (since_present_ns < FB_VSYNC_IDLE_DEEP_NS) {
		want = 1000000000ULL / (idle_hz > 60u ? (uint64_t)idle_hz : 60ULL);
	} else {
		want = 1000000000ULL / (uint64_t)idle_hz;
	}
	return want > base_ns ? want : base_ns;
}
/* ---- End pure v54 VSync idle-cadence helper ---------------------------------------------------- */

/* ---- Pure v57 panel-wake VSync first-tick deadline helper (host-testable, FP_ARITH=0) ---------- */
#define FB_VSYNC_WAKE_LEAD_NS   1000000ULL              /* 1 ms fast first tick when >=1 period elapsed */

static inline uint64_t
fb_vsync_wake_deadline_ticks(uint64_t now, uint64_t last_sent, uint64_t period, uint64_t fast_lead)
{
	if (period == 0u) {
		return now;
	}
	if (fast_lead > period / 4u) {
		fast_lead = period / 4u;
	}
	if (last_sent == 0u) {
		return now + period;
	}
	uint64_t earliest = last_sent + period;
	if (now >= last_sent && (now - last_sent) >= period) {
		return now + fast_lead;
	}
	return earliest > now ? earliest : (now + fast_lead);
}
/* ---- End pure v57 panel-wake VSync first-tick deadline helper ---------------------------------- */

/* ---- Pure v58-w6 120Hz VSync critical-leeway selector (host-testable, FP_ARITH=0) -------------- */
/*
 * Eliminate XNU timer-coalescing jitter (1-10 ms slop) on active full-rate 120 Hz VSync ticks
 * while preserving default kernel timer coalescing during dark standby (0.5 Hz) and bright-idle
 * ProMotion step-down (60/30 Hz) so dark and static-screen C4 power savings stay 100% intact.
 */
static inline bool
fb_vsync_use_critical_leeway(bool panel_off, uint64_t period_ns, uint64_t base_ns)
{
	return !panel_off && base_ns > 0ULL && period_ns <= base_ns;
}
/* ---- End pure v58-w6 120Hz VSync critical-leeway selector -------------------------------------- */

/* ---- Pure v58-w14 dark 0.5Hz VSync background coalescing leeway (host-testable, FP_ARITH=0) ---- */
static inline uint64_t __attribute__((unused))
fb_vsync_dark_leeway_ns_w14(bool panel_off, uint64_t period_ns)
{
	/* Only coalesce dark OLED-off 0.5 Hz VSync (2000 ms); bright 120/60/30 Hz stay 100% untouched. */
	if (!panel_off || period_ns < 1000000000ULL) {
		return 0ULL;
	}
	return 250000000ULL;
}
/* ---- End pure v58-w14 dark 0.5Hz VSync background coalescing leeway ---------------------------- */

