/* Optional scheduler build only. Each CPU writes its own row at splsched. */
struct d94_cpu {
	uint64_t v[4];
} __attribute__((aligned(128)));
static struct d94_cpu d94_cpu_data[8];
static inline void
d94_charge(unsigned cpu, unsigned field, uint64_t value)
{
	if (cpu < 8u) {
		uint64_t *p = &d94_cpu_data[cpu].v[field];
		__atomic_store_n(p, __atomic_load_n(p, __ATOMIC_RELAXED) + value, __ATOMIC_RELAXED);
	}
}
void d94_dispatch_read(uint64_t *values, uint32_t mask);
void
d94_dispatch_read(uint64_t *values, uint32_t mask)
{
	for (unsigned c = 0; c < 8; c++) if (mask & (1u << c)) {
		for (unsigned i = 0; i < 4; i++)
			values[i] += __atomic_load_n(&d94_cpu_data[c].v[i], __ATOMIC_RELAXED);
	}
}

