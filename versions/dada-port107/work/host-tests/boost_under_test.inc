uint32_t s1_khz = dada_cpu_touch_boost_khz_v28(eff_mode, g_cpu_profile, boost_khz, d, 1u);
				uint32_t eff_boost = dada_cpu_touch_boost_khz_v28(eff_mode, g_cpu_profile, boost_khz, d, touch_stage);
				if (g_cpu_profile == 1 && eff_mode == 1 && !panel_dark && !cam_live) {
					/* Arm against the same floor the first MOVE will request.
					 * Keep the lower tap floor until a real movement arrives. */
					uint32_t floor_khz = MIN(d == 1u ? 2841600u : 2400000u,
					    dada_cpu_effective_boost_khz(1, boost_khz, d));
					s1_khz = MAX(s1_khz, floor_khz);
					if (touch_stage == 1u && touch_since_ns < 120000000ull) {
						extern uint64_t dada_motion_tick;
						uint64_t motion = __atomic_load_n(&dada_motion_tick, __ATOMIC_ACQUIRE);
						uint64_t age = 0;
						if (motion) {
							absolutetime_to_nanoseconds(now < motion ? 0 : now - motion, &age);
							if (age < 120000000ull) eff_boost = MAX(eff_boost, floor_khz);
						}
					}
				}

				
