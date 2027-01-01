/* Adapted from nx789j-hakios-ios26 f8cc663, MiniIOMobileFramebuffer Wave 58.
 * Fast consecutive presents are motion. A lone clock tick is not. */
static inline bool
dada_active_present(uint64_t gap_ns, uint64_t touch_age_ns, uint32_t *streak)
{
	if (touch_age_ns < 2000000000ULL) {
		*streak = 4u;
	} else if (gap_ns > 220000000ULL) {
		*streak = 0u;
	} else if (*streak < 4u) {
		++*streak;
	}
	return *streak >= 4u;
}
