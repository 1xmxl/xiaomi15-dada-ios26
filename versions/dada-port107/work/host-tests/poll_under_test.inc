uint64_t age_ms = dada_last_contact_ms ? loop_ms - dada_last_contact_ms : UINT64_MAX;
		bool recent = !dark && age_ms < 2000u;
		uint32_t wait_us = d97_touch_wait(&idle, poll_us, active, dark);
		if (any_down) {
			/* A long press still needs keepalives but not 4000 empty polls per second. */
			wait_us = poll_us == 2000u && loop_ms - dada_last_move_ms >= 40u ? poll_us : 250u;
		} else if (recent && wait_us > poll_us) {
			wait_us = poll_us;
		}
		
