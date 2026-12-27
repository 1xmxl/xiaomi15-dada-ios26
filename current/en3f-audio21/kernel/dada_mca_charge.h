/* Dada single-cell buck charger. Policy adapted from Fcaing/hakios-pkr110-ios26
 * annibale_battery.c (523fd89f), using MiCode kernel_devicetree dada-v-oss
 * qcom/{dada-charger-common,mca}.dtsi (233bd52e). All requests are issued
 * by the existing serialized Xiaomi MCA worker. Units are mA, mV and 0.01 C. */
#define MCA_ICHG        0x2005u
#define MCA_ITERM       0x2006u
#define MCA_VTERM       0x2007u

enum dada_charger_state {
	DADA_INHIBIT, DADA_TRICKLE, DADA_PRECHARGE, DADA_FULLON,
	DADA_TAPER, DADA_TERMINATED, DADA_PAUSED, DADA_DISABLED
};

enum dada_usb_supply {
	DADA_UNKNOWN, DADA_SDP, DADA_CDP, DADA_DCP, DADA_FLOAT, DADA_HVDCP2,
	DADA_HVDCP3, DADA_HVDCP3B, DADA_HVDCP35, DADA_TYPE_C, DADA_PD,
	DADA_PD_VERIFY, DADA_PPS, DADA_RESERVED, DADA_ACA, DADA_OCP, DADA_USB_TYPES
};

struct dada_input {
	uint32_t icl_ma, ichg_ma;
};

static const struct dada_input dada_inputs[DADA_USB_TYPES] = {
	[DADA_UNKNOWN] = { 100, 100 }, [DADA_SDP] = { 500, 500 },
	[DADA_CDP] = { 900, 900 }, [DADA_DCP] = { 1500, 2000 },
	[DADA_FLOAT] = { 1000, 1000 }, [DADA_HVDCP2] = { 1200, 2000 },
	[DADA_HVDCP3] = { 1500, 2000 }, [DADA_HVDCP3B] = { 1500, 2000 },
	[DADA_HVDCP35] = { 1500, 2000 }, [DADA_TYPE_C] = { 500, 500 },
	[DADA_PD] = { 1600, 3000 }, [DADA_PD_VERIFY] = { 1600, 3000 },
	[DADA_PPS] = { 1600, 3000 }, [DADA_RESERVED] = { 100, 100 },
	[DADA_ACA] = { 500, 500 }, [DADA_OCP] = { 1000, 1000 }
};

struct dada_band {
	int low_c, high_c, low_hys, high_hys;
	uint32_t ma, staged_ma, fv_mv, iterm_ma;
};

/* Use the lower global float voltage for both regional pack variants.
 * Keep the low and high stop bands when the controller cannot qualify
 * subzero charging. Enter a more restrictive band without delay. */
static const struct dada_band dada_bands[] = {
	{ -100,  0, 0, 2,    0,    0, 4480, 259 },
	{    0,  5, 1, 2, 1036,  777, 4480, 259 },
	{    5, 10, 1, 2, 1554, 1036, 4480, 259 },
	{   10, 15, 2, 2, 4000, 4000, 4480, 259 },
	{   15, 48, 2, 0, 4000, 4000, 4480, 259 },
	{   48, 55, 2, 2, 2590, 2590, 4060, 259 },
	{   55,100, 2, 0,    0,    0, 4060, 230 }
};

struct dada_limits {
	uint32_t icl_ma, ichg_ma, fv_mv, iterm_ma;
};

struct dada_supply {
	int band;
	bool staged, hot_stop, ovp, applied, paused_by_us, pending_stop, startup_done;
	uint32_t type, pdo_ma, refresh, failures;
	uint32_t applied_ma, unplugged_ma;
	struct dada_limits last;
};

static unsigned
dada_charge_band(int temp, int previous)
{
	unsigned band = 0;
	while (band + 1U < sizeof(dada_bands) / sizeof(dada_bands[0]) &&
	    temp >= dada_bands[band].high_c * 100) ++band;
	if (previous < 0 || (unsigned)previous == band) return band;
	const struct dada_band *old = &dada_bands[previous];
	if (previous < 4 && band > (unsigned)previous && temp < (old->high_c + old->high_hys) * 100)
		return (unsigned)previous;
	if (previous > 4 && band < (unsigned)previous && temp >= (old->low_c - old->low_hys) * 100)
		return (unsigned)previous;
	return band;
}

static bool
dada_is_pd(uint32_t type)
{
	return type == DADA_PD || type == DADA_PD_VERIFY || type == DADA_PPS;
}

/* The fuel gauge measures the cell. MCA and the gauge can warm up at
 * different rates. Enforce the lower-current zone of the two sensors,
 * keeping the hot float voltage whenever the warmer sensor requires it. */
static bool
dada_charge_temperature(int32_t mca, int32_t gauge, int32_t *temperature)
{
	int32_t cold = mca < gauge ? mca : gauge;
	int32_t hot = mca > gauge ? mca : gauge;
	*temperature = hot >= 4800 || cold >= 1500 ? hot : cold;
	return cold > 0 && hot < 5500 && !(cold < 1500 && hot >= 4800);
}

static struct dada_limits
dada_limits_for(struct dada_supply *s, int temp, uint32_t mv, uint32_t type, uint32_t pdo_ma)
{
	unsigned band = dada_charge_band(temp, s->band);
	const struct dada_band *b = &dada_bands[band];
	struct dada_input in = dada_inputs[type < DADA_USB_TYPES ? type : DADA_UNKNOWN];
	if (dada_is_pd(type)) {
		uint32_t available = pdo_ma && pdo_ma <= 5000U ? pdo_ma : 500U;
		if (in.icl_ma > available) in.icl_ma = available;
	}
	if (s->band != (int)band || mv > 4200U) s->staged = mv > 4200U;
	else if (mv < 4150U) s->staged = false;
	s->band = (int)band;
	if (b->fv_mv > 4200U || mv < b->fv_mv - 150U) s->hot_stop = false;
	else if (mv >= b->fv_mv - 20U) s->hot_stop = true;
	if (mv >= 4480U) s->ovp = true;
	else if (mv <= 4430U) s->ovp = false;
	uint32_t charge_ma = s->staged ? b->staged_ma : b->ma;
	if (charge_ma > in.ichg_ma) charge_ma = in.ichg_ma;
	if (s->ovp || s->hot_stop || mv >= b->fv_mv || mv < 3000U ||
	    type == DADA_UNKNOWN || type >= DADA_USB_TYPES || type == DADA_RESERVED) charge_ma = 0;
	return (struct dada_limits){ in.icl_ma, charge_ma, b->fv_mv, b->iterm_ma };
}

static bool
dada_mca_set(uint32_t property, uint32_t value)
{
	/* The wire buffer is zero filled. The enable property is one byte. */
	if (dada_mca_request(MCA_WRITE, property, &value)) return true;
	tell("D116 MCA write failed prop=%x\n", property);
	return false;
}

static void
dada_stop_charge(struct dada_supply *s)
{
	uint32_t enabled = 1;
	s->applied = false;
	s->pending_stop = !dada_mca_set(MCA_CHG_ENABLE, 0U) ||
	    !mca_get(MCA_CHG_ENABLE, &enabled) || enabled != 0U;
	s->paused_by_us = !s->pending_stop;
	tell("D116 MCA stop confirmed=%u\n", (unsigned)s->paused_by_us);
}

static bool
dada_same_supply(const struct dada_supply *s)
{
	uint32_t bus = 0, current = 0, suspended = 1, pdo_ma = 0;
	/* A PD renegotiation can change the current without a change of type. */
	if (dada_is_pd(s->type) && s->pdo_ma &&
	    (!mca_get(MCA_PDOS, &pdo_ma) || pdo_ma != s->pdo_ma)) return false;
	return mca_get(MCA_INPUT_SUSPEND, &suspended) && !suspended &&
	    mca_get(MCA_USB_REAL_TYPE, &current) && current == s->type &&
	    mca_get(MCA_USB_VBUS, &bus) && bus >= 4400000U && bus <= 5500000U;
}

/* Several GLINK transactions can take place while paused. If the pack
 * crosses a limit or the charger inhibits charging, wait for a new sample. */
static bool
dada_can_resume(const struct dada_supply *s, const struct dada_limits *target)
{
	uint32_t mv = 0, temp = 0, state = DADA_INHIBIT;
	if (!mca_get(MCA_PACK_VBAT, &mv) || mv < 3000U || mv >= target->fv_mv ||
	    !mca_get(MCA_PACK_TBAT, &temp) || temp == 0U || temp >= 55U ||
	    !mca_get(MCA_CHG_STATUS, &state) || state != DADA_DISABLED) return false;
	struct dada_supply check = *s;
	struct dada_limits safe = dada_limits_for(&check, (int)temp * 100, mv, s->type, s->pdo_ma);
	return safe.ichg_ma >= target->ichg_ma && safe.fv_mv >= target->fv_mv && dada_same_supply(s);
}

/* Pause before changing float or termination settings. Every step must be
 * acknowledged. Re-check the supply before enabling, and never override
 * suspension or a firmware-initiated pause. */
static bool
dada_apply_limits(struct dada_supply *s, const struct dada_limits *next, uint32_t type)
{
	bool pause = !s->applied || s->last.fv_mv != next->fv_mv || s->last.iterm_ma != next->iterm_ma;
	if (pause) {
		dada_stop_charge(s);
		if (s->pending_stop) return false;
	}
	if (!dada_mca_set(MCA_VTERM, next->fv_mv) || !dada_mca_set(MCA_ITERM, next->iterm_ma) ||
	    !dada_mca_set(MCA_USB_INPUT_LIMIT, next->icl_ma) || !dada_mca_set(MCA_ICHG, next->ichg_ma) ||
	    (pause ? !dada_can_resume(s, next) : !dada_same_supply(s)) ||
	    (pause && !dada_mca_set(MCA_CHG_ENABLE, 1U))) {
		dada_stop_charge(s);
		return false;
	}
	uint32_t enabled = 0, actual = 0;
	if (!mca_get(MCA_CHG_ENABLE, &enabled) || enabled != 1U ||
	    !mca_get(MCA_USB_INPUT_LIMIT, &actual) || !actual || actual > next->icl_ma) {
		tell("D116 MCA readback failed enabled=%u actual_ma=%u\n", enabled, actual);
		dada_stop_charge(s);
		return false;
	}
	s->last = *next;
	s->applied_ma = actual;
	s->unplugged_ma = 0;
	s->applied = true;
	s->paused_by_us = false;
	s->refresh = 0;
	s->failures = 0;
	tell("D116 MCA applied type=%u band=%d target_ma=%u actual_ma=%u charge_ma=%u fv_mv=%u iterm_ma=%u\n",
	    type, s->band, next->icl_ma, actual, next->ichg_ma, next->fv_mv, next->iterm_ma);
	return true;
}

/* Returns true to sample again in one second. A change of charger, PD
 * capability or plug state invalidates the previous supply's limits. */
static bool
dada_supply_update(struct dada_supply *s, uint32_t type, uint32_t bus_uv,
    int temp, uint32_t mv, bool gauge, uint32_t state, bool limit_valid, uint32_t limit_ma)
{
	if (s->pending_stop) {
		dada_stop_charge(s);
		return true;
	}
	if (s->failures >= 3U) return false;
	if (!gauge || !limit_valid || !limit_ma || state > DADA_DISABLED ||
	    bus_uv < 4400000U || bus_uv > 5500000U) {
		if (s->applied) dada_stop_charge(s);
		return s->pending_stop;
	}
	uint32_t pdo_ma = 0;
	if (dada_is_pd(type) && !mca_get(MCA_PDOS, &pdo_ma)) pdo_ma = 0;
	struct dada_limits next = dada_limits_for(s, temp, mv, type, pdo_ma);
	bool changed = type != s->type || pdo_ma != s->pdo_ma;
	s->type = type;
	s->pdo_ma = pdo_ma;
	/* During cable detection the PMIC can briefly return INHIBIT before
	 * reporting the new type. Preserve only a verified stop from unplug.
	 * A pause, termination or input suspension still wins unconditionally. */
	if (state == DADA_INHIBIT && !s->startup_done && s->unplugged_ma) {
		return changed;
	}
	if (state == DADA_INHIBIT || state == DADA_PAUSED || state == DADA_TERMINATED) {
		s->startup_done = true;
		s->applied = false;
		s->paused_by_us = false;
		return false;
	}
	if (!next.ichg_ma || changed) {
		if (s->applied || (!next.ichg_ma && state >= DADA_TRICKLE && state <= DADA_TAPER &&
		    (s->hot_stop || s->ovp || temp <= 0 || temp >= 5500))) dada_stop_charge(s);
		return changed || s->pending_stop;
	}
	uint32_t enabled = 0, suspended = 1;
	if (!mca_get(MCA_INPUT_SUSPEND, &suspended) || !mca_get(MCA_CHG_ENABLE, &enabled)) {
		tell("D116 MCA controls unavailable\n");
		if (s->applied) dada_stop_charge(s);
		return true;
	}
	/* On Dada, 0x2003 is the requested enable flag. At cold start it can
	 * already be 1 while 0x2001 still reports CHGR_DISABLED at 100 mA.
	 * Allow one initial profile after stable attach. A later firmware
	 * disable, suspension or pause must take precedence over a refresh. */
	/* A quick replug can preserve our acknowledged stop and previous ICL.
	 * Only reuse the stop, never the old source's current settings. */
	bool retained = !enabled && s->unplugged_ma != 0U && limit_ma == s->unplugged_ma;
	bool bootstrap = !s->startup_done && state == DADA_DISABLED && (limit_ma == 100U || retained);
	bool our_pause = s->paused_by_us && !enabled;
	if (suspended || enabled > 1U || ((state == DADA_DISABLED || !enabled) && !bootstrap && !our_pause)) {
		tell("D115 MCA held state=%u suspended=%u enabled=%u limit_ma=%u\n", state, suspended, enabled, limit_ma);
		s->startup_done = true;
		s->applied = false;
		s->paused_by_us = false;
		return false;
	}
	/* A replug to a second adapter of the same kind can leave the firmware
	 * in its 100 mA default while the cached policy still says 1.5 A. */
	bool same = s->applied && limit_ma == s->applied_ma && !memcmp(&s->last, &next, sizeof(next));
	if (same && ++s->refresh < 3U) return false;
	if (!dada_same_supply(s)) {
		if (s->applied) dada_stop_charge(s);
		return true;
	}
	if (bootstrap) tell("D120 MCA initial profile type=%u enabled=%u limit_ma=%u\n", type, enabled, limit_ma);
	s->startup_done = true;
	bool ok = dada_apply_limits(s, &next, type);
	if (!ok && ++s->failures == 3U) tell("D116 MCA paused until unplug after three failed profiles\n");
	return !ok || !same;
}

static void
dada_supply_lost(struct dada_supply *s, bool unplugged)
{
	if (s->applied || s->pending_stop) dada_stop_charge(s);
	if (unplugged && !s->pending_stop) {
		uint32_t retained = s->unplugged_ma;
		if (s->startup_done || s->applied_ma) {
			retained = s->paused_by_us && !s->failures ? s->applied_ma : 0U;
		}
		*s = (struct dada_supply){ .band = -1, .unplugged_ma = retained,
		    .ovp = s->ovp, .hot_stop = s->hot_stop };
	}
}

static int32_t
dada_report_status(bool external, uint32_t state, bool gauge, int32_t net_ma, bool full)
{
	if (!external) return 2;
	if (state == DADA_TERMINATED) return full ? 4 : 3;
	if (state == DADA_INHIBIT || state == DADA_PAUSED || state == DADA_DISABLED) return 3;
	/* A running buck can supply just the system load. Apply the same gauge
	 * threshold as the fallback path before publishing IsCharging to iOS. */
	return hakios_dada_battery_status(external, gauge, net_ma, full);
}
