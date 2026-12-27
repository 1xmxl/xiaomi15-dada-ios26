/* Private primary NAS client. On repeated NR UNPREFERRED_RAT, give IMS a
 * single LTE registration window. Both writes are power-cycle scoped. */
static bool
native_ims_nas_send(struct mpss_m1_ctx *ctx, uint16_t msg, uint16_t mode)
{
	struct dada_ims_selection *sel = &ctx->native_ims.selection;
	uint8_t pkt[24], primary = 0, temporary = 0;
	uint32_t pos = 7;
	if (msg == DADA_NAS_BIND) {
		m1_tlv_put(pkt, sizeof(pkt), &pos, 1, &primary, 1);
	} else if (msg == DADA_NAS_SET_MODE) {
		uint8_t bits[] = { (uint8_t)mode, (uint8_t)(mode >> 8) };
		m1_tlv_put(pkt, sizeof(pkt), &pos, 0x11, bits, sizeof(bits));
		m1_tlv_put(pkt, sizeof(pkt), &pos, 0x17, &temporary, 1);
	}
	int rc = native_ims_request(ctx, &sel->request, DADA_IMS_NAS_PORT,
	    sel->peer, msg, pkt, pos);
	say("D99 NAS tx=%x mode=%x restore=%u rc=%d\n", msg, mode, sel->restoring, rc);
	return rc == 0;
}

static void
native_ims_selection_rx(struct mpss_m1_ctx *ctx, uint16_t txn, uint16_t msg,
    const uint8_t *tlvs, uint16_t len)
{
	struct dada_ims_state *s = &ctx->native_ims;
	struct dada_ims_selection *sel = &s->selection;
	if (!native_ims_match(&sel->request, txn, msg)) return;
	uint16_t result = 1, error = 0;
	bool ok = m2_validate_tlv_stream(tlvs, len, true, &result, &error);
	say("D99 NAS rx=%x ok=%u err=%u\n", msg, ok, error);
	if (msg == DADA_NAS_BIND) {
		sel->bound = ok || error == QMI_IMS_ERR_NO_EFFECT;
		if (!sel->bound) {
			sel->refresh = false;
			sel->tried = true;
		}
		return;
	}
	if (msg == QMI_NAS_GET_SYS_INFO) {
		if (ok && dada_ims_radio_mode() == QMI_NAS_RAT_LTE) {
			uint32_t count = dada_ims_publish_lte(tlvs, len, s->published_mask);
			say("D99 NAS LTE snapshot mask=%u clients=%u\n", s->published_mask, count);
		}
		return;
	}
	if (msg == DADA_NAS_SET_MODE) {
		if (sel->restoring && (ok || error == QMI_IMS_ERR_NO_EFFECT)) {
			sel->temporary = false;
			say("D99 NAS restored mode=%x\n", sel->saved);
		}
		return;
	}
	const uint8_t *bits;
	uint16_t n;
	if (!ok || !m1_tlv_find(tlvs, len, 0x11, &bits, &n) || n != 2) return;
	uint16_t current = m2_le16(bits);
	say("D99 NAS read mode=%x\n", current);
	if (sel->host_epoch != dada_ims_host_epoch()) {
		sel->temporary = false;
		return;
	}
	if (sel->restoring) {
		/* A different preference belongs to the user or modem policy. */
		if (current != (sel->saved & ~DADA_MODE_NR)) {
			sel->temporary = false;
			return;
		}
		(void)native_ims_nas_send(ctx, DADA_NAS_SET_MODE, sel->saved);
		return;
	}
	if (!(current & DADA_MODE_LTE) || !(current & DADA_MODE_NR) ||
	    dada_ims_radio_mode() != QMI_NAS_RAT_NR5G || !mpss_cell_auto_ready(ctx) ||
	    s->handle || s->wds.message || s->published_mask || s->wanted) return;
	sel->saved = current;
	sel->temporary = native_ims_nas_send(ctx, DADA_NAS_SET_MODE, current & ~DADA_MODE_NR);
	sel->restore_ms = now_ms() + 45000U;
}

static void
native_ims_selection_step(struct mpss_m1_ctx *ctx, uint64_t now)
{
	struct dada_ims_state *s = &ctx->native_ims;
	struct dada_ims_selection *sel = &s->selection;
	uint32_t peer = ctx->m2.nas.found && !ctx->m2.nas.node ? ctx->m2.nas.port : 0;
	if (sel->peer != peer) {
		sel->peer = peer;
		sel->bound = false;
		sel->request.message = 0;
	}
	if (!peer || !ctx->gl.open || ctx->gl.broken) return;
	if (sel->request.message) {
		if (now < sel->request.deadline) return;
		say("D99 NAS timeout msg=%x\n", sel->request.message);
		if (sel->request.message == DADA_NAS_BIND) {
			sel->tried = true;
			sel->refresh = false;
		}
		sel->request.message = 0;
	}
	if (sel->temporary && sel->host_epoch != dada_ims_host_epoch()) {
		sel->temporary = false;
		say("D99 NAS user changed mode\n");
	}
	if (sel->temporary && !sel->restoring && (s->published_mask & 1U) &&
	    sel->restore_ms > now + 5000U) sel->restore_ms = now + 5000U;
	bool restore = sel->temporary && now >= sel->restore_ms;
	bool fallback = !sel->tried && sel->refusals >= 2 && !s->wanted && !s->handle &&
	    !s->wds.message && !s->published_mask && dada_ims_radio_mode() == QMI_NAS_RAT_NR5G &&
	    mpss_cell_auto_ready(ctx);
	if (!restore && !fallback && !sel->refresh) return;
	if (!sel->bound) {
		if (!native_ims_nas_send(ctx, DADA_NAS_BIND, 0)) {
			sel->tried = true;
			sel->refresh = false;
			sel->restore_ms = now + 5000U;
		}
	} else if (sel->refresh && !restore) {
		sel->refresh = false;
		if (dada_ims_radio_mode() == QMI_NAS_RAT_LTE)
			(void)native_ims_nas_send(ctx, QMI_NAS_GET_SYS_INFO, 0);
	} else {
		sel->tried = true;
		sel->restoring = restore;
		if (restore) sel->restore_ms = now + 5000U;
		else sel->host_epoch = dada_ims_host_epoch();
		(void)native_ims_nas_send(ctx, DADA_NAS_GET_MODE, 0);
	}
}
