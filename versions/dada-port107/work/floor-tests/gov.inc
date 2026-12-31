/* Only the governor may raise a single-queue clock request. */
			if (!panel_dark && !cam_live && eff_mode == 1 && g_cpu_profile == 1 &&
			    !eff_blvl_gpu && touch_since_ns < 400000000ull && gpu_speeds > 1u) {
				extern uint64_t dada_motion_tick;
				extern uint32_t hakios_dada_gpu_scroll_floor(uint64_t, uint64_t, int32_t);
				uint64_t m = __atomic_load_n(&dada_motion_tick, __ATOMIC_ACQUIRE);
				if (m && m <= now) {
					uint64_t now_ns = 0, motion_ns = 0;
					absolutetime_to_nanoseconds(now, &now_ns);
					absolutetime_to_nanoseconds(m, &motion_ns);
					uint32_t floor_idx = hakios_dada_gpu_scroll_floor(now_ns, motion_ns, hakios_dada_cpu_soc_temp_dc());
					want = MAX(want, MIN(floor_idx, eff_gpu_cap));
				}
			}
			