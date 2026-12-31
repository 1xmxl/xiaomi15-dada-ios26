static inline uint32_t
nx_poll_us(uint32_t waited_us, uint32_t base_us)
{
	if (base_us == 0u || base_us >= 1000u) {
		return 1000u;
	}
	uint32_t step = base_us < 50u ? 50u : base_us;
	if (waited_us < 4000u) {
		return step;
	}
	if (waited_us < 12000u) {
		uint32_t mid = step * 2u;
		return mid > 500u ? 500u : mid;
	}
	return 1000u;
}

