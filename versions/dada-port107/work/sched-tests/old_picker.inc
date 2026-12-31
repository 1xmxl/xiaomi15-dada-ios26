	if (hakios_fast_pri != 0 && thread->sched_pri < BASEPRI_RTQUEUES) {
		uint64_t fast = hakios_fast_cores();

		if (fast != 0) {
			const bool high = (uint32_t)thread->sched_pri >= hakios_fast_pri;
			const uint64_t kind = high ? fast : hakios_other_mask;
			int first = lsb_first(kind);
			processor_set_t want_pset = (first >= 0 && processor_array[first] != PROCESSOR_NULL) ?
			    processor_array[first]->processor_set : PROCESSOR_SET_NULL;

			if (want_pset != PROCESSOR_SET_NULL && (want_pset == pset || high ||
			    (os_atomic_load(&want_pset->cpu_state_map[PROCESSOR_IDLE], relaxed) &
			    os_atomic_load(&want_pset->recommended_bitmask, relaxed) & kind) != 0)) {
				uint64_t idle;
				int cpuid;

				if (want_pset != pset) {
					pset = change_locked_pset(pset, want_pset);
				}
				idle = pset->cpu_state_map[PROCESSOR_IDLE] & pset->recommended_bitmask &
				    ~pset->pending_AST_URGENT_cpu_mask & kind;
				if (idle != 0) {
					if (processor != PROCESSOR_NULL && processor->processor_set == pset && bit_test(idle, processor->cpu_id)) {
						return processor;
					}
					cpuid = lsb_first(idle);
					if (cpuid >= 0 && processor_array[cpuid] != PROCESSOR_NULL) {
						return processor_array[cpuid];
					}
				}
				if (high) {
					uint64_t busy_map = pset->cpu_state_map[PROCESSOR_RUNNING] & pset->recommended_bitmask &
					    ~pset->pending_AST_URGENT_cpu_mask & kind;
					processor_t victim = PROCESSOR_NULL;
					int victim_pri = (int)hakios_fast_pri;

					while (busy_map != 0) {
						int c = lsb_first(busy_map);
						busy_map &= ~(1ull << c);
						processor_t p = processor_array[c];
						if (p != PROCESSOR_NULL && p->processor_set == pset && p->current_pri < victim_pri) {
							victim_pri = p->current_pri;
							victim = p;
						}
					}
					if (victim != PROCESSOR_NULL) {
						return victim;
					}
				}
				if (pset != starting_pset) {
					pset = change_locked_pset(pset, starting_pset);
				}
			}
		}
	}
