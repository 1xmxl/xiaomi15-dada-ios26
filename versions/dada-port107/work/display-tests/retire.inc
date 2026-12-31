static bool
await_scanout_flush(uint32_t limit_us)
{
	if (!__atomic_load_n(&sc.pending, __ATOMIC_ACQUIRE)) {
		return true;
	}
	if (!flush_taken(limit_us)) {
		sc.waits_long++;
		if (sc.waits_long <= 4 || sc.waits_long % 64 == 0) {
			say("waiting for a scanout flip timed out (%llu); buffers still held\n", sc.waits_long);
			(void)hakios_dada_mdss_diag_recover("flush_timeout");
		}
		return false;
	}
	dada_drop_display_except(sc.after_latch);
	__atomic_store_n(&sc.pending, false, __ATOMIC_RELEASE);
	if (sc.sample_latch) {
		uint64_t now, elapsed;
		absolutetime_to_nanoseconds(mach_absolute_time(), &now);
		absolutetime_to_nanoseconds(mach_absolute_time() - sc.programmed_at, &elapsed);
		say("latch: flip=%llu observed_us=%llu age_us=%llu frame=%u line=%u\n", sc.shows,
		    now / 1000, elapsed / 1000, dpu(INTF(sc.intf) + INTF_FRAME_COUNT), dpu(INTF(sc.intf) + INTF_LINE_COUNT));
		sc.sample_latch = false;
	}
	return true;
}

