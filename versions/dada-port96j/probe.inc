/* Status snapshots only, on dedicated endpoints. No changes to CommCenter
 * state, client subscriptions, SIM configuration, or operating mode. */
#define D96I_BASE 0x4040U
struct d96i_probe {
	uint32_t round, pending, peer[3], tx, rx;
};
static const uint16_t d96i_get[3] = {
	QMI_DMS_GET_OP_MODE, QMI_UIM_GET_CARD_STATUS, QMI_NAS_GET_SERVING_SYSTEM
};

static bool
d96i_match(struct d96i_probe *d, unsigned i, uint32_t node, uint32_t peer,
    uint8_t flags, uint16_t txn, uint16_t msg)
{
	if (i >= 3U || !d->round || node || !peer || peer != d->peer[i] ||
	    !(d->pending & (1U << i)) || txn != d->round ||
	    flags != QMI_FLAG_RESP || msg != d96i_get[i]) return false;
	d->pending &= ~(1U << i);
	return true;
}

static void
d96i_reply(struct d96i_probe *d, unsigned i, const uint8_t *t, uint32_t n)
{
	if (i == 0U) {
		struct mpss_m1_dms_op_info m = { 0 };
		if (mpss_m1_dms_parse_op_mode(t, n, &m)) {
			say("D96i mode round=%u op=%d restricted=%d\n", d->round, m.op_mode,
			    m.has_hw_restricted ? (int)m.hw_restricted : -1);
			return;
		}
	} else if (i == 1U) {
		struct mpss_m2_uim_card_status c = { 0 };
		if (mpss_m2_uim_parse_card_status(t, n, false, &c) && c.valid) {
			say("D96i sim round=%u slots=%u card0=%d usim0=%d primary=%d\n",
			    d->round, (unsigned)c.num_cards, c.num_cards ? (int)c.slot0_card_state : -1,
			    c.slot0_first_usim.present ? (int)c.slot0_first_usim.app_state : -1,
			    c.gw_pri_app.present ? (int)c.gw_pri_app.app_state : -1);
			return;
		}
	} else if (i == 2U) {
		struct mpss_m2_nas_state net = { 0 };
		if (mpss_m2_nas_parse_serving(t, n, false, &net) && net.serving_ok) {
			say("D96i net round=%u reg=%u cs=%u ps=%u rat=%u\n", d->round,
			    (unsigned)net.reg_state, (unsigned)net.cs_attach,
			    (unsigned)net.ps_attach, (unsigned)net.serving_rat);
			return;
		}
	}
	say("D96i invalid round=%u query=%u\n", d->round, i);
}
