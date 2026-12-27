/* Annibale's DPM -> GET -> [SET -> verify] for the Dada MPSS worker.
 * DPM is already opened by mpss_m4_dpm_step. All WDA traffic here uses a
 * private local port, independent of system and fallback WDS clients. */
#define DADA_WDA_PORT 0x4033U
#define DADA_WDA_TIMEOUT_MS 2000U
#define DADA_WDA_RETRY_MS 5000U

static void
dada_wda_reset(struct mpss_m1_ctx *ctx)
{
	dada_wds_set_ready(false);
	memset(&ctx->ap_format, 0, sizeof(ctx->ap_format));
}

static void
dada_wda_retry(struct dada_format *fmt, uint64_t now)
{
	fmt->phase = DADA_FORMAT_GET;
	fmt->pending = false;
	fmt->deadline = now + DADA_WDA_RETRY_MS;
}

static void
dada_wda_step(struct mpss_m1_ctx *ctx, uint64_t now)
{
	struct dada_format *fmt = &ctx->ap_format;
	if (!ctx->bb_bridge_active || !ctx->gl.open || ctx->gl.broken || !ctx->dpm_opened ||
	    !ctx->wda_found || !ctx->wda_port || !mpss_m4_ipa_is_data_ready(ctx)) {
		if (fmt->port) dada_wda_reset(ctx);
		return;
	}
	if (fmt->port != ctx->wda_port || fmt->node != ctx->wda_node) {
		dada_wda_reset(ctx);
		fmt->node = ctx->wda_node;
		fmt->port = ctx->wda_port;
	}
	if (fmt->phase == DADA_FORMAT_READY || now < fmt->deadline) return;
	if (fmt->pending) {
		say("D108 WDA timeout phase=%u\n", fmt->phase);
		dada_wda_retry(fmt, now);
		return;
	}
	uint8_t pkt[96];
	uint32_t len = 0;
	bool set = fmt->phase == DADA_FORMAT_SET;
	bool built = set ? mpss_m4_wda_encode_set_format(QMI_WDA_AGG_QMAP_V1, HAKIOS_IPA_RX_BUF_SIZE,
	    QMI_IPA_EP_EMBEDDED_M4, QMI_IPA_IFACE_DEFAULT_M4, pkt, sizeof(pkt), &len) :
	    mpss_m4_wda_encode_get_format(QMI_IPA_EP_EMBEDDED_M4, QMI_IPA_IFACE_DEFAULT_M4,
	    pkt, sizeof(pkt), &len);
	if (!built) {
		dada_wda_retry(fmt, now);
		return;
	}
	if (++ctx->ap_wda_txn == 0U) ++ctx->ap_wda_txn;
	int rc = m1_send_qmi(m1_cb_qmi_tx, ctx, DADA_WDA_PORT, fmt->node, fmt->port, QMI_FLAG_REQ,
	    ctx->ap_wda_txn, set ? QMI_WDA_SET_DATA_FORMAT : QMI_WDA_GET_DATA_FORMAT, pkt, len);
	if (rc) {
		dada_wda_retry(fmt, now);
		return;
	}
	fmt->deadline = now + DADA_WDA_TIMEOUT_MS;
	fmt->pending = true;
}

static void
dada_wda_receive(struct mpss_m1_ctx *ctx, uint32_t node, uint32_t port, uint16_t txn,
    uint16_t msg, const uint8_t *tlvs, uint32_t len, uint64_t now)
{
	struct dada_format *fmt = &ctx->ap_format;
	bool set = fmt->phase == DADA_FORMAT_SET;
	if (!fmt->pending || node != fmt->node || port != fmt->port || !ctx->wda_found ||
	    node != ctx->wda_node || port != ctx->wda_port || txn != ctx->ap_wda_txn ||
	    msg != (set ? QMI_WDA_SET_DATA_FORMAT : QMI_WDA_GET_DATA_FORMAT)) return;
	struct mpss_m4_wda_fmt wire;
	uint16_t result = 1U, err = 0U;
	bool ok = mpss_m4_wda_parse_format_rsp(tlvs, len, &result, &err, &wire);
	fmt->pending = false;
	fmt->deadline = 0U;
	if (set) {
		if (ok || (result == 1U && err == 0x1aU)) fmt->phase = DADA_FORMAT_VERIFY;
		else dada_wda_retry(fmt, now);
		return;
	}
	uint32_t qmap = 0U;
	/* Some releases only report LLP and the two protocol IDs. Dada's IPA
	 * supports QMAP v1/v4/v5, with a larger receive ring than Annibale. */
	if (ok && wire.dl_max_size == 0U) wire.dl_max_size = HAKIOS_IPA_RX_BUF_SIZE;
	bool usable = ok && mpss_m4_wda_fmt_usable(&wire, HAKIOS_IPA_RX_BUF_SIZE, &qmap);
	say("D108 WDA verify phase=%u ok=%u llp=%u ul=%u dl=%u err=%u\n",
	    fmt->phase, usable, wire.llp, wire.ul_agg, wire.dl_agg, err);
	if (usable && hakios_ipa_set_qmap_mode((enum hakios_qmap_mode)qmap, false, false) == 0) {
		ctx->last_wda_qmap_ver = qmap;
		fmt->phase = DADA_FORMAT_READY;
		dada_wds_set_ready(true);
	} else if (ok && !usable && fmt->phase == DADA_FORMAT_GET) {
		fmt->phase = DADA_FORMAT_SET;
	} else {
		dada_wda_retry(fmt, now);
	}
}
