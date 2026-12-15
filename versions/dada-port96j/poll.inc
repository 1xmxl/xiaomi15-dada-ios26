static void
d96i_poll(struct mpss_m1_ctx *ctx, uint64_t ms)
{
	static const uint32_t times[] = { 5000, 20000, 50000 };
	struct d96i_probe *d = &ctx->d96i;
	if (d->round >= 3U || ms < times[d->round]) return;
	struct mpss_qmi_sess *q = &ctx->qmi;
	struct mpss_m2_nas_state *n = &ctx->m2.nas;
	d->peer[0] = q->dms_found && !q->dms_node ? q->dms_port : 0U;
	d->peer[1] = q->uim_found && !q->uim_node ? q->uim_port : 0U;
	d->peer[2] = n->found && !n->node ? n->port : 0U;
	d->round++;
	uint32_t old = d->pending;
	d->pending = 0U;
	for (unsigned i = 0; i < 3U; i++) {
		uint8_t pkt[7];
		if (d->peer[i] && !m1_send_qmi(m1_cb_qmi_tx, ctx, D96I_BASE + i, 0U,
		    d->peer[i], QMI_FLAG_REQ, (uint16_t)d->round, d96i_get[i], pkt, sizeof(pkt))) {
			d->pending |= 1U << i;
		}
	}
	say("D96i path round=%u sent=%x missed=%x hw=%d ipa=%d dpm=%d bridge=%d tx=%u rx=%u\n",
	    d->round, d->pending, old, (int)ctx->ipa_hw_started, (int)mpss_m4_ipa_is_data_ready(ctx),
	    (int)ctx->dpm_opened, (int)ctx->bb_ready_gate.published, d->tx, d->rx);
}
