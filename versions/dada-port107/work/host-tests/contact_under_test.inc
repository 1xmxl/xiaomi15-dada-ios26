bool stationary = down[i] && x == (touch_hold_en ? hold_state[i].x : last_x[i]) &&
			    y == (touch_hold_en ? hold_state[i].y : last_y[i]);
			dada_last_contact_ms = now_ms;
			if (!stationary) dada_last_move_ms = now_ms;
			uint32_t post_x = touch_hold_en ? touch_hold_report(&hold_state[i], !down[i], x, y, now_ms) : x;
			if (stationary) redwood_touch_post_stationary(i, post_x, y);
			else redwood_touch_post(down[i] ? REDWOOD_TOUCH_MOVE : REDWOOD_TOUCH_DOWN, i, post_x, y);
			last_x[i] = post_x;
			last_y[i] = y;
			
