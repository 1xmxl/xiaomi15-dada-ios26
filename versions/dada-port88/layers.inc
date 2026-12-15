enum fb_layer_action {
	FB_LAYER_RETAIN = 0,
	FB_LAYER_UPDATE = 1,
	FB_LAYER_CLEAR  = 2,
};

struct fb_layer_geom {
	uint32_t sid;
	int32_t  src[4];
	int32_t  dst[4];
};

static inline enum fb_layer_action
fb_layer_state_decide(uint32_t set_mask, uint32_t cleared_mask, uint32_t sid, unsigned layer)
{
	if (layer >= SWAP_LAYERS) {
		return FB_LAYER_CLEAR;
	}
	uint32_t bit = 1u << layer;
	if ((cleared_mask & bit) != 0u || ((set_mask & bit) != 0u && sid == 0u)) {
		return FB_LAYER_CLEAR;
	}
	if (sid != 0u) {
		return FB_LAYER_UPDATE;
	}
	return FB_LAYER_RETAIN;
}

static inline void
fb_resolve_swap_layers(uint32_t set_mask, uint32_t cleared_mask,
    const struct fb_layer_geom in_layers[SWAP_LAYERS],
    struct fb_layer_geom committed[SWAP_LAYERS],
    struct fb_layer_geom out_layers[SWAP_LAYERS],
    uint32_t * out_updated_mask, uint32_t * out_retained_mask, uint32_t * out_cleared_mask)
{
	uint32_t updated = 0u, retained = 0u, cleared = 0u;

	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		enum fb_layer_action act = fb_layer_state_decide(set_mask, cleared_mask, in_layers[layer].sid, layer);
		uint32_t bit = 1u << layer;

		if (act == FB_LAYER_CLEAR) {
			bzero(&committed[layer], sizeof(committed[layer]));
			bzero(&out_layers[layer], sizeof(out_layers[layer]));
			cleared |= bit;
		} else if (act == FB_LAYER_UPDATE) {
			committed[layer] = in_layers[layer];
			out_layers[layer] = in_layers[layer];
			updated |= bit;
		} else {
			out_layers[layer] = committed[layer];
			if (committed[layer].sid != 0u) {
				retained |= bit;
			}
		}
	}
	if (out_updated_mask != NULL) {
		*out_updated_mask = updated;
	}
	if (out_retained_mask != NULL) {
		*out_retained_mask = retained;
	}
	if (out_cleared_mask != NULL) {
		*out_cleared_mask = cleared;
	}
}

static inline bool
fb_should_wait_stale_w33(uint32_t updated_mask, unsigned layer)
{
	return layer < SWAP_LAYERS && ((updated_mask & (1u << layer)) != 0u);
}
struct fb_client_handoff_plan {
	bool clear_committed;
	bool advance_latched;
	bool kick_vsync_full_rate;
};

static inline struct fb_client_handoff_plan
fb_handoff_on_claim_w35(uint32_t prev_owner_gen, bool panel_off)
{
	struct fb_client_handoff_plan p;

	/*
	 * When a respawned backboardd claims swap/VSync ownership while a prior client existed
	 * (often hundreds of ms BEFORE the dead backboardd finishes clientClose()), immediately
	 * purge dead committed layers, advance stale unlatched swap IDs, and refresh VSync grace
	 * so the new display server starts cleanly at full panel Hz.
	 */
	p.clear_committed = (prev_owner_gen != 0u);
	p.advance_latched = (prev_owner_gen != 0u);
	p.kick_vsync_full_rate = !panel_off;
	return p;
}

static inline struct fb_client_handoff_plan
fb_handoff_on_close_w35(bool used_swap_or_vsync, uint32_t client_gen,
    uint32_t owner_gen, uint32_t remaining_clients)
{
	struct fb_client_handoff_plan p;

	/*
	 * Never leave an unlatched swap ID when a display server client dies.
	 * Clear committed layers ONLY if no newer swap client has already taken over
	 * (or zero clients remain), preventing a late-closing dead backboardd from wiping
	 * the respawned backboardd's active committed layer table.
	 */
	p.clear_committed = (remaining_clients == 0u) ||
	    (used_swap_or_vsync && client_gen != 0u && client_gen == owner_gen);
	p.advance_latched = used_swap_or_vsync || (remaining_clients == 0u);
	p.kick_vsync_full_rate = false;
	return p;
}
/* ---- End pure v58-w35 overlapping backboardd crash-respawn handoff helpers --------------------------- */

