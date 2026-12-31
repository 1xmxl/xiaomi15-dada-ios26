static inline uint32_t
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
static inline uint32_t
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
