bool use_w73 = nx789j && __atomic_load_n(&g_game_pace_w73, __ATOMIC_ACQUIRE) != 0;
		bool frame_pacing = use_w73 && eff_mode == 1 && g_cpu_profile == 1 && !cam_live && !panel_dark &&
		    g_gpu_therm_v78 && gpu_speeds > 11u && gpu_low <= 11u && gpu_mhz[11] == 900u && hakios_fb_presented != NULL;
		uint32_t gp_cap_cpu = (frame_pacing && gpu_sustained) ? gp_w73_st.cap_idx : 0u;
				if (frame_pacing && gpu_sustained && eff_gpu_cap > gpu_low) {
				if (dada_game_pace_fast_release_w73(&gp_w73_st, gburst_active, gpu_busy, gpu_ema)) {
					__atomic_add_fetch(&g_stat_gp_releases_w73, 1ull, __ATOMIC_RELAXED);
					gp_frame_start = 0ull;
				} else if (!short_sample) {
					uint64_t wait_t = 0ull, slow_t = 0ull, el_ns = 0ull;
					uint64_t f_now = hakios_fb_presented(&wait_t, &slow_t);
					bool reset = (gp_frame_start == 0ull);
					if (!reset) absolutetime_to_nanoseconds(now - gp_frame_start, &el_ns);
					uint64_t win_ms = (gp_w73_st.cap_idx != 0u) ? 125u : 500u;
					if (reset || el_ns >= win_ms * NSEC_PER_MSEC) {
						if (!reset && el_ns > 0ull) {
							uint64_t w_ns = 0ull;
							uint64_t df = (f_now >= gp_frames_start) ? (f_now - gp_frames_start) : 0ull;
							uint64_t dw = (wait_t >= gp_wait_start) ? (wait_t - gp_wait_start) : 0ull;
							bool rel = false;
							absolutetime_to_nanoseconds(dw, &w_ns);
							(void)dada_game_pace_update_w73(&gp_w73_st, true, gburst_active,
							    slow_t != gp_slow_start, el_ns / NSEC_PER_USEC, df,
							    w_ns / NSEC_PER_USEC, gpu_ema, gpu_busy, gpu_low, eff_gpu_cap, &rel);
							if (rel) __atomic_add_fetch(&g_stat_gp_releases_w73, 1ull, __ATOMIC_RELAXED);
						}
						gp_frame_start = now; gp_frames_start = f_now; gp_wait_start = wait_t; gp_slow_start = slow_t;
					}
				}
				if (gp_w73_st.cap_idx != 0u) {
					eff_gpu_cap = MIN(eff_gpu_cap, MAX(gpu_low, gp_w73_st.cap_idx));
				}
			} else {
				gp_w73_st.cap_idx = 0u; gp_w73_st.spare_us = 0u; gp_w73_st.fps_band = 0u; gp_frame_start = 0ull;
			}
			g_stat_gp_cap_idx_w73 = gp_w73_st.cap_idx;
			g_stat_gp_cap_mhz_w73 = (gp_w73_st.cap_idx != 0u && gp_w73_st.cap_idx < gpu_speeds) ? gpu_mhz[gp_w73_st.cap_idx] : 0u;
			g_stat_gp_band_w73 = gp_w73_st.fps_band;
			bool gpu_relimit = hakios_dada_gpu_set_thermal_cap(eff_gpu_cap);
			