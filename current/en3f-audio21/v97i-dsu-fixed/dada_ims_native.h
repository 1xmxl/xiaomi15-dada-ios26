/* Included in the Dada MPSS translation unit after the M4 and QMI helpers.
 * DCM and RTP exchange control messages only. The modem owns SIP and media.
 * Wire layouts follow ios-hyper drivers/board/mpss.c (IMS and IMSA).
 * All per-boot state below is advanced by the single MPSS worker. */
static uint16_t
native_ims_txn(struct dada_ims_state *s)
{
	if (++s->next_txn == 0) ++s->next_txn;
	return s->next_txn;
}

static void
native_ims_reset(struct mpss_m1_ctx *ctx, bool enabled)
{
	struct dada_ims_state *s = &ctx->native_ims;
	uint16_t seed = s->next_txn + 64U;
	memset(s, 0, sizeof(*s));
	s->enabled = enabled;
	s->next_txn = seed;
	dada_ims_store_pref(0, 0);
	mpss_imsa_status_init(&s->status);
}

static int
native_ims_request(struct mpss_m1_ctx *ctx, struct dada_ims_request *req,
    uint32_t local, uint32_t peer, uint16_t message, uint8_t *pkt, uint32_t len)
{
	uint16_t txn = native_ims_txn(&ctx->native_ims);
	int rc = m1_send_qmi(m1_cb_qmi_tx, ctx, local, 0U, peer, QMI_FLAG_REQ,
	    txn, message, pkt, len);
	if (rc == 0) {
		req->message = message;
		req->txn = txn;
		req->deadline = now_ms() + (local == DADA_IMS_WDS_PORT ? 15000U : 4000U);
	} else {
		say("D98 IMS tx local=%x msg=%x rc=%d\n", local, message, rc);
	}
	return rc;
}

static bool
native_ims_match(struct dada_ims_request *req, uint16_t txn, uint16_t msg)
{
	if (!req->message || req->message != msg || req->txn != txn) return false;
	req->message = 0;
	return true;
}

static void
native_ims_preference(struct dada_ims_state *s, uint8_t mask)
{
	uint8_t rat = dada_ims_radio_mode();
	if (!rat) mask = 0;
	if (!mask) rat = s->published_rat;
	s->handover_deadline = 0;
	dada_ims_store_pref(rat, mask);
	if (rat == 0 || (mask == s->published_mask && rat == s->published_rat)) return;
	uint32_t clients = dada_ims_publish(rat, mask);
	if (clients != 0 || !mask) {
		s->published_mask = mask;
		s->published_rat = rat;
		s->selection.refresh = rat == QMI_NAS_RAT_LTE;
	}
	say("D98 IMS NAS mode=%u service_mask=%u clients=%u\n", rat, mask, clients);
}

/* A change of serving RAT alone does not mean IMS has deregistered. Ask
 * IMSA for a fresh registration/service pair before publishing on the new
 * RAT. Bound the wait to the two 4 s QMI timeouts. */
static void
native_ims_check_handover(struct dada_ims_state *s, uint64_t now)
{
	if (!s->published_mask) return;
	uint8_t rat = dada_ims_radio_mode();
	if (rat == s->published_rat) s->handover_deadline = 0;
	if (!rat || now >= s->status_ms + 30000U ||
	    (s->handover_deadline && now >= s->handover_deadline)) {
		native_ims_preference(s, 0);
		s->poll_ms = 0;
	} else if (rat != s->published_rat && !s->handover_deadline) {
		s->handover_deadline = now + 8000U;
		/* A late reply for the old RAT must not complete this poll. */
		s->imsa.message = 0;
		s->poll_ms = 0;
		say("D105 IMS handover %u->%u refresh\n", s->published_rat, rat);
	}
}

static int
native_ims_indicate(struct mpss_m1_ctx *ctx, bool up)
{
	struct dada_ims_state *s = &ctx->native_ims;
	uint8_t pkt[96], handle = DADA_IMS_HANDLE;
	uint32_t pos = 7;
	if (s->client == 0) return ENOTCONN;
	m1_tlv_put_result(pkt, sizeof(pkt), &pos, 0, up ? 0 : 0x0dU);
	m1_tlv_put(pkt, sizeof(pkt), &pos, 1, &handle, 1);
	m1_tlv_put_u32(pkt, sizeof(pkt), &pos, 0x10, s->sequence);
	if (up) {
		uint8_t value[45] = { 1 };
		static const char hex[] = "0123456789abcdef";
		unsigned n = 5;
		for (unsigned i = 0; i < 16; i++) {
			if (i != 0 && i % 2 == 0) value[n++] = ':';
			value[n++] = hex[s->address[i] >> 4];
			value[n++] = hex[s->address[i] & 15];
		}
		value[4] = (uint8_t)(n - 5);
		m1_tlv_put(pkt, sizeof(pkt), &pos, 0x11, value, (uint16_t)n);
	}
	m1_tlv_put_u32(pkt, sizeof(pkt), &pos, 0x12, 1);
	int rc = m1_send_qmi(m1_cb_qmi_tx, ctx, DADA_IMS_DCM_PORT, 0, s->client,
	    QMI_FLAG_IND, ++s->indication, 0x20, pkt, pos);
	say("D98 IMS PDN mux=2 up=%u notify_rc=%d\n", up, rc);
	return rc;
}

static void
native_ims_stop_handle(struct mpss_m1_ctx *ctx, uint32_t handle)
{
	struct dada_ims_state *s = &ctx->native_ims;
	uint8_t pkt[16];
	uint32_t len;
	if (!handle || handle == UINT32_MAX || !ctx->wds_found || s->wds_peer != ctx->wds_port ||
	    !ctx->gl.open || ctx->gl.broken) return;
	if (mpss_m4_wds_encode_stop_net(handle, pkt, sizeof(pkt), &len)) {
		int rc = m1_send_qmi(m1_cb_qmi_tx, ctx, DADA_IMS_WDS_PORT, 0, s->wds_peer,
		    QMI_FLAG_REQ, native_ims_txn(s), QMI_WDS_STOP_NETWORK, pkt, len);
		say("D98 IMS PDN stop rc=%d\n", rc);
	}
}

static void
native_ims_close(struct mpss_m1_ctx *ctx, bool stop, bool notify)
{
	struct dada_ims_state *s = &ctx->native_ims;
	if (s->nd_active) {
		dada_ims_nd_end();
		s->nd_active = false;
		if (ctx->ipa_hw_started) m1_ipa_sync_pdp_state(ctx);
	}
	if (stop) native_ims_stop_handle(ctx, s->handle);
	if (notify && s->wanted) (void)native_ims_indicate(ctx, false);
	native_ims_preference(s, 0);
	/* Preserve an outstanding START transaction so that a late success is
	 * released by handle. Never send a wildcard STOP on a shared modem. */
	if (s->wds.message == QMI_WDS_START_NETWORK) {
		s->cancelled = true;
		s->wds.deadline = now_ms() + 15000U;
	} else {
		s->wds.message = 0;
	}
	s->handle = 0;
	s->wanted = false;
	s->up = false;
	s->client = 0;
	s->filter_txn = 0;
	s->status_ms = 0;
	s->imsa.message = 0;
	s->poll_ms = now_ms() + 1000U;
}

static bool
native_ims_apn(const uint8_t *p, uint16_t len)
{
	return len == 3 && (p[0] | 0x20) == 'i' && (p[1] | 0x20) == 'm' && (p[2] | 0x20) == 's';
}

static void
native_ims_dcm(struct mpss_m1_ctx *ctx, uint32_t peer, uint16_t txn, uint16_t message,
    const uint8_t *tlvs, uint16_t len)
{
	struct dada_ims_state *s = &ctx->native_ims;
	const uint8_t *info = NULL, *seq = NULL;
	uint16_t info_len = 0, seq_len = 0, error = 0;
	uint8_t pkt[40], handle = DADA_IMS_HANDLE;
	uint32_t pos = 7;
	bool start = message == 0x20, release = message == 0x21;
	m1_tlv_find(tlvs, len, 1, &info, &info_len);
	if (start) {
		if (!info || info_len < 4 || info[0] != 3 || !native_ims_apn(info + 1, 3) ||
		    !m1_tlv_find(tlvs, len, 0x10, &seq, &seq_len) || seq_len != 4) error = 0x10;
		else if (s->cancelled || (s->wanted && s->client != peer)) error = 0x17;
	} else if (release) {
		if (s->client != peer || !info || info_len != 1 || info[0] != handle) error = 9;
	} else if (message != 0x23 && message != 0x2e && message != 0x34) {
		error = QMI_IMS_ERR_NOT_SUPPORTED;
	}
	m1_tlv_put_result(pkt, sizeof(pkt), &pos, error ? 1 : 0, error);
	if (!error && start) {
		m1_tlv_put(pkt, sizeof(pkt), &pos, 0x10, &handle, 1);
		m1_tlv_put(pkt, sizeof(pkt), &pos, 0x11, seq, 4);
		m1_tlv_put_u32(pkt, sizeof(pkt), &pos, 0x12, 1);
	} else if (!error && release) {
		uint8_t released = 0xfa;
		m1_tlv_put(pkt, sizeof(pkt), &pos, 0x10, &released, 1);
		m1_tlv_put_u32(pkt, sizeof(pkt), &pos, 0x11, 1);
	}
	int rc = m1_send_qmi(m1_cb_qmi_tx, ctx, DADA_IMS_DCM_PORT, 0, peer,
	    QMI_FLAG_RESP, txn, message, pkt, pos);
	say("D98 IMS DCM msg=%x err=%u rc=%d\n", message, error, rc);
	if (rc || error) return;
	if (start) {
		s->client = peer;
		s->sequence = m4_le32(seq);
		s->wanted = true;
		s->wait_ms = now_ms() + 45000U;
		if (s->up) (void)native_ims_indicate(ctx, true);
	} else if (release) {
		native_ims_close(ctx, true, true);
	}
}

static void
native_ims_rtp(struct mpss_m1_ctx *ctx, uint32_t peer, uint16_t txn, uint16_t message,
    const uint8_t *tlvs, uint16_t len)
{
	uint8_t pkt[32], status = 0;
	const uint8_t *token = NULL;
	uint16_t n;
	uint32_t pos = 7;
	bool valid = message == 0x20 && m1_tlv_find(tlvs, len, 1, &token, &n) && n == 4;
	m1_tlv_put_result(pkt, sizeof(pkt), &pos, valid ? 0 : 1, valid ? 0 : QMI_IMS_ERR_NOT_SUPPORTED);
	int rc = m1_send_qmi(m1_cb_qmi_tx, ctx, DADA_IMS_RTP_PORT, 0, peer,
	    QMI_FLAG_RESP, txn, message, pkt, pos);
	if (!rc && valid) {
		pos = 7;
		m1_tlv_put_u32(pkt, sizeof(pkt), &pos, 1, 0);
		m1_tlv_put(pkt, sizeof(pkt), &pos, 0x10, &status, 1);
		m1_tlv_put(pkt, sizeof(pkt), &pos, 0x11, token, 4);
		rc = m1_send_qmi(m1_cb_qmi_tx, ctx, DADA_IMS_RTP_PORT, 0, peer,
		    QMI_FLAG_IND, ++ctx->native_ims.indication, message, pkt, pos);
	}
	say("D98 IMS RTP msg=%x init=%u rc=%d\n", message, valid, rc);
}

/* WDS uses its own port, transaction and packet handle. Never take the
 * general internet PDN as a fallback for the modem's IMS request. */
static void
native_ims_wds_send(struct mpss_m1_ctx *ctx, uint16_t msg, bool use_profile)
{
	struct dada_ims_state *s = &ctx->native_ims;
	uint8_t pkt[64], profile[] = { 0, 3 }, no_cdma = 0xff, embedded = 1;
	uint32_t pos = 7;
	bool encoded = false;
	switch (msg) {
	case QMI_WDS_BIND_MUX_DATA_PORT:
		encoded = mpss_m4_wds_encode_bind_mux(QMI_IPA_EP_EMBEDDED_M4, QMI_IPA_IFACE_DEFAULT_M4,
		    2U, pkt, sizeof(pkt), &pos);
		break;
	case QMI_WDS_BIND_SUBSCRIPTION:
		encoded = m1_tlv_put_u32(pkt, sizeof(pkt), &pos, 1, 1);
		break;
	case QMI_WDS_SET_IP_FAMILY:
		encoded = mpss_m4_wds_encode_set_ip_family(6, pkt, sizeof(pkt), &pos);
		break;
	case DADA_IMS_PROFILE:
		encoded = m1_tlv_put(pkt, sizeof(pkt), &pos, 1, profile, 2);
		break;
	case QMI_WDS_START_NETWORK: {
		if (!mpss_cell_auto_ready(ctx) || (ctx->ipa_applied_v6 & 2U)) break;
		if (!mpss_m4_wds_encode_start_net(6, pkt, sizeof(pkt), &pos)) break;
		if (use_profile) {
			m1_tlv_put(pkt, sizeof(pkt), &pos, 0x31, profile + 1, 1);
		} else {
			m1_tlv_put(pkt, sizeof(pkt), &pos, 0x14, "ims", 3);
		}
		m1_tlv_put(pkt, sizeof(pkt), &pos, 0x32, &no_cdma, 1);
		encoded = m1_tlv_put(pkt, sizeof(pkt), &pos, 0x35, &embedded, 1);
		uint8_t rat = dada_ims_radio_mode();
		say("D98 IMS WDS start ipv6 profile3=%u rat=%u\n", use_profile, rat);
		break;
	}
	case QMI_WDS_GET_CUR_SETTINGS:
		encoded = mpss_m4_wds_encode_get_settings(0x0140a218U, pkt, sizeof(pkt), &pos);
		break;
	}
	if (!encoded || native_ims_request(ctx, &s->wds, DADA_IMS_WDS_PORT,
	    s->wds_peer, msg, pkt, pos)) {
		say("D98 IMS WDS could not issue msg=%x\n", msg);
		native_ims_close(ctx, true, true);
	}
}

static int
native_ims_address(struct mpss_m1_ctx *ctx, const uint8_t *tlvs, uint16_t len)
{
	struct dada_ims_state *s = &ctx->native_ims;
	const uint8_t *v;
	uint16_t n;
	if (m1_tlv_find(tlvs, len, 0x14, &v, &n) && n && !native_ims_apn(v, n)) return EINVAL;
	if (!m1_tlv_find(tlvs, len, 0x26, &v, &n) || n < 16 || (n > 16 && v[16] != 64) ||
	    v[0] == 0 || v[0] == 0xff || (v[0] == 0xfe && (v[1] & 0xc0) == 0x80)) return EADDRNOTAVAIL;
	/* The modem uses the WDS address itself. Give the AP a distinct IID on
	 * that /64 and run DAD for both the link-local and routable address. */
	memcpy(s->address, v, 16);
	s->address[8] ^= 2U;
	s->address[11] = 0xff;
	s->address[12] = 0xfe;
	s->mtu = HAKIOS_IPA_DEFAULT_MTU;
	if (m1_tlv_find(tlvs, len, 0x29, &v, &n) && n == 4) {
		uint32_t mtu = m4_le32(v);
		if (mtu >= 1280U && mtu <= HAKIOS_IPA_MAX_MTU) s->mtu = mtu;
	}
	if (ctx->ipa_applied_v6 & 2U) return EBUSY;
	s->nd_active = true;
	m1_ipa_sync_pdp_state(ctx);
	if (!(ctx->ipa_applied_v6 & 2U)) return ENETDOWN;
	s->claim_ms = now_ms() + 1000U;
	return dada_ims_nd_begin(s->address);
}

static void
native_ims_wds_receive(struct mpss_m1_ctx *ctx, uint8_t flags, uint16_t txn,
    uint16_t msg, const uint8_t *tlvs, uint16_t len)
{
	struct dada_ims_state *s = &ctx->native_ims;
	const uint8_t *v;
	uint16_t n, result, error;
	if (flags == QMI_FLAG_IND && msg == QMI_WDS_PKT_STATUS_IND) {
		if (s->handle && m1_tlv_find(tlvs, len, 1, &v, &n) && n && v[0] == 1) {
			say("D98 IMS WDS disconnected\n");
			native_ims_close(ctx, false, true);
		}
		return;
	}
	if (flags != QMI_FLAG_RESP || !native_ims_match(&s->wds, txn, msg)) return;
	bool ok = m2_validate_tlv_stream(tlvs, len, true, &result, &error);
	say("D98 IMS WDS msg=%x ok=%u err=%u\n", msg, ok, error);
	if (msg == QMI_WDS_START_NETWORK) {
		uint16_t reason = 0, category = 0, detail = 0;
		uint32_t handle = 0;
		bool parsed = mpss_m4_wds_parse_start_rsp_ex(tlvs, len, &result, &error,
		    &handle, &reason, &category, &detail);
		if (s->cancelled) {
			if (parsed && ok) native_ims_stop_handle(ctx, handle);
			s->cancelled = false;
			return;
		}
		if (!parsed || !ok || !handle || handle == UINT32_MAX) {
			if (result == 1 && error == 14 && category == 2 && detail == 214 &&
			    dada_ims_radio_mode() == QMI_NAS_RAT_NR5G) {
				if (s->selection.refusals < 2) s->selection.refusals++;
			} else {
				s->selection.refusals = 0;
			}
			say("D98 IMS WDS refused reason=%u verbose=%u/%u\n", reason, category, detail);
			native_ims_close(ctx, false, true);
			return;
		}
		s->selection.refusals = 0;
		s->handle = handle;
		native_ims_wds_send(ctx, QMI_WDS_GET_CUR_SETTINGS, false);
		return;
	}
	if (msg == DADA_IMS_PROFILE) {
		bool match = ok && m1_tlv_find(tlvs, len, 0x14, &v, &n) && native_ims_apn(v, n);
		native_ims_wds_send(ctx, QMI_WDS_START_NETWORK, match);
		return;
	}
	if (!ok && !(error == QMI_IMS_ERR_NO_EFFECT && msg != QMI_WDS_GET_CUR_SETTINGS)) {
		native_ims_close(ctx, true, true);
		return;
	}
	switch (msg) {
	case QMI_WDS_BIND_MUX_DATA_PORT:
		native_ims_wds_send(ctx, QMI_WDS_BIND_SUBSCRIPTION, false);
		break;
	case QMI_WDS_BIND_SUBSCRIPTION:
		native_ims_wds_send(ctx, QMI_WDS_SET_IP_FAMILY, false);
		break;
	case QMI_WDS_SET_IP_FAMILY:
		native_ims_wds_send(ctx, DADA_IMS_PROFILE, false);
		break;
	case QMI_WDS_GET_CUR_SETTINGS: {
		int rc = native_ims_address(ctx, tlvs, len);
		say("D98 IMS IPv6 ND start rc=%d mtu=%u\n", rc, s->mtu);
		if (rc) native_ims_close(ctx, true, true);
		break;
	}
	}
}

/* AP -> modem exception rules for neighbourhood traffic, encoded from the
 * six QMI IPA 0x37 rules described in ios-hyper's ipa_filter_android.h. */
static void
native_ims_filters(struct mpss_m1_ctx *ctx)
{
	if (!ctx->ipa_mpss_found) return;
	struct dada_ims_state *s = &ctx->native_ims;
	enum { rule_size = 173, count = 6, body = count * rule_size + 1 };
	uint8_t pkt[7 + 3 + body] = { 0 };
	pkt[7] = 0x10;
	pkt[8] = body & 0xff;
	pkt[9] = body >> 8;
	pkt[10] = count;
	for (uint32_t i = 0; i < count; i++) {
		uint8_t *r = pkt + 11 + i * rule_size;
		r[0] = i < 2 ? 1 : 2;
		if (i < 2) {
			r[4] = 0x20;
			r[21] = 1;
			r[22] = 16;
			m4_wr_le32(r + 23, i == 0 ? UINT32_MAX : 0xf0000000U);
			m4_wr_le32(r + 27, i == 0 ? UINT32_MAX : 0xe0000000U);
		} else if (i == 2) {
			r[4] = 2;
			r[5] = 0x80;
			r[8] = 1;
			r[9] = 6;
			r[153] = 1;
		} else {
			r[4] = 8;
			r[76] = 1;
			r[77] = 24;
			r[78] = 0xff;
			r[79] = i == 5 ? 0 : 0xc0;
			r[94] = i == 5 ? 0xff : 0xfe;
			if (i != 5) r[95] = i == 3 ? 0xc0 : 0x80;
		}
		r[154] = 3;
		r[158] = 1;
		r[159] = 12;
		r[163] = 1;
		r[164] = 0xff;
		r[172] = 1;
	}
	s->filter_txn = native_ims_txn(s);
	int rc = m1_send_qmi(m1_cb_qmi_tx, ctx, DADA_IMS_IPA_PORT, ctx->ipa_mpss_node,
	    ctx->ipa_mpss_port, QMI_FLAG_REQ, s->filter_txn, 0x37, pkt, sizeof(pkt));
	say("D98 IMS filters tx rc=%d\n", rc);
}

static void
native_ims_poll_status(struct mpss_m1_ctx *ctx, uint16_t message)
{
	struct dada_ims_state *s = &ctx->native_ims;
	uint8_t pkt[24], one = 1;
	uint32_t len = 7;
	if (message == QMI_IMSA_BIND_SUB) {
		if (!mpss_ims_encode_imsa_bind(QMI_IMS_SUB_PRIMARY, pkt, sizeof(pkt), &len)) return;
	} else if (message == DADA_IMS_IND_REG) {
		m1_tlv_put(pkt, sizeof(pkt), &len, 0x10, &one, 1);
		m1_tlv_put(pkt, sizeof(pkt), &len, 0x11, &one, 1);
		m1_tlv_put(pkt, sizeof(pkt), &len, 0x18, &one, 1);
		s->indications_sent = true;
	}
	s->poll_ms = now_ms() + 3000U;
	(void)native_ims_request(ctx, &s->imsa, QRTR_LOCAL_PORT_IMSA, s->imsa_peer, message, pkt, len);
}

static void
native_ims_status(struct mpss_m1_ctx *ctx, uint8_t flags, uint16_t txn, uint16_t msg,
    const uint8_t *tlvs, uint16_t len)
{
	struct dada_ims_state *s = &ctx->native_ims;
	struct mpss_imsa_status *st = &s->status;
	if (flags == QMI_FLAG_IND) {
		if (msg == 0x23 || msg == 0x24 || msg == 0x26) {
			s->imsa.message = 0;
			s->poll_ms = 0;
			say("D98 IMSA changed msg=%x\n", msg);
		}
		return;
	}
	if (flags != QMI_FLAG_RESP || !native_ims_match(&s->imsa, txn, msg)) return;
	uint16_t result, error;
	bool ok = m2_validate_tlv_stream(tlvs, len, true, &result, &error);
	if (!ok && msg != DADA_IMS_IND_REG && !(msg == QMI_IMSA_BIND_SUB && error == QMI_IMS_ERR_NO_EFFECT)) {
		say("D98 IMSA msg=%x err=%u\n", msg, error);
		return;
	}
	if (msg == QMI_IMSA_BIND_SUB) {
		s->imsa_bound = true;
		native_ims_poll_status(ctx, DADA_IMS_IND_REG);
	} else if (msg == DADA_IMS_IND_REG) {
		native_ims_poll_status(ctx, QMI_IMSA_GET_REG_STATUS);
	} else if (msg == QMI_IMSA_GET_REG_STATUS) {
		if (!mpss_ims_parse_imsa_reg_rsp(tlvs, len, st) || !st->reg_valid) return;
		const uint8_t *v;
		uint16_t n;
		if (!m1_tlv_find(tlvs, len, 0x12, &v, &n) &&
		    m1_tlv_find(tlvs, len, 0x10, &v, &n) && n == 1) {
			/* Older IMSA answers use a boolean, not the 32-bit state enum. */
			st->reg_state = v[0] == 1 ? 2 : 0;
		}
		if (st->reg_state != 2) native_ims_preference(s, 0);
		native_ims_poll_status(ctx, QMI_IMSA_GET_SVC_STATUS);
	} else if (msg == QMI_IMSA_GET_SVC_STATUS) {
		if (!mpss_ims_parse_imsa_svc_rsp(tlvs, len, st) || !st->svc_valid) return;
		uint8_t mask = 0;
		if (st->reg_valid && st->reg_state == 2 && mpss_cell_auto_ready(ctx)) {
			if (st->voice_st == 2) mask |= 1;
			if (st->sms_st == 2) mask |= 2;
		}
		s->status_ms = now_ms();
		s->poll_ms = s->status_ms + (mask & 1 ? 15000U : 5000U);
		say("D98 IMSA reg=%d code=%u voice=%d sms=%d dcm=%u pdn=%u\n",
		    st->reg_state, st->reg_err_code, st->voice_st, st->sms_st, s->wanted, s->up);
		native_ims_preference(s, mask);
	}
}

static void
native_ims_settings(struct mpss_m1_ctx *ctx, uint16_t txn, uint16_t msg,
    const uint8_t *tlvs, uint16_t len)
{
	struct dada_ims_state *s = &ctx->native_ims;
	if (!native_ims_match(&s->imss, txn, msg)) return;
	uint16_t result, error;
	bool ok = m2_validate_tlv_stream(tlvs, len, true, &result, &error);
	if (msg == QMI_IMSS_BIND_SUB) {
		s->settings_bound = ok || error == QMI_IMS_ERR_NO_EFFECT;
		if (s->settings_bound) s->settings_ms = 0;
	}
	if (msg == QMI_IMSS_GET_SVC_ENABLE && ok) {
		struct mpss_imss_svc_info info = { 0 };
		if (mpss_ims_parse_imss_get_rsp(tlvs, len, &info) && info.valid) {
			s->settings_read = true;
			say("D98 IMSS primary enabled=%d volte=%d\n", info.ims_en, info.volte);
		}
	}
	if (!ok) say("D98 IMSS msg=%x err=%u\n", msg, error);
}

#include "dada_ims_selection.h"

static bool
native_ims_receive(struct mpss_m1_ctx *ctx, uint32_t local, uint32_t peer,
    uint8_t flags, uint16_t txn, uint16_t msg, const uint8_t *tlvs, uint16_t len)
{
	struct dada_ims_state *s = &ctx->native_ims;
	if (local == DADA_IMS_NAS_PORT) {
		if (flags == QMI_FLAG_RESP && ctx->m2.nas.found && peer == ctx->m2.nas.port &&
		    peer == s->selection.peer) native_ims_selection_rx(ctx, txn, msg, tlvs, len);
		return true;
	}
	if (local != DADA_IMS_IPA_PORT && (local < QRTR_LOCAL_PORT_IMSS || local > DADA_IMS_WDS_PORT)) return false;
	if (local > QRTR_LOCAL_PORT_IMSA && local < DADA_IMS_DCM_PORT) return false;
	if (!m2_validate_tlv_stream(tlvs, len, false, NULL, NULL)) return true;
	switch (local) {
	case DADA_IMS_DCM_PORT:
		if (flags == QMI_FLAG_REQ) native_ims_dcm(ctx, peer, txn, msg, tlvs, len);
		break;
	case DADA_IMS_RTP_PORT:
		if (flags == QMI_FLAG_REQ) native_ims_rtp(ctx, peer, txn, msg, tlvs, len);
		break;
	case DADA_IMS_WDS_PORT:
		if (ctx->wds_found && peer == s->wds_peer && peer == ctx->wds_port)
			native_ims_wds_receive(ctx, flags, txn, msg, tlvs, len);
		break;
	case QRTR_LOCAL_PORT_IMSA:
		if (ctx->imsa_found && peer == s->imsa_peer && peer == ctx->imsa_port)
			native_ims_status(ctx, flags, txn, msg, tlvs, len);
		break;
	case QRTR_LOCAL_PORT_IMSS:
		if (ctx->imss_found && peer == s->imss_peer && peer == ctx->imss_port && flags == QMI_FLAG_RESP)
			native_ims_settings(ctx, txn, msg, tlvs, len);
		break;
	case DADA_IMS_IPA_PORT:
		if (ctx->ipa_mpss_found && peer == ctx->ipa_mpss_port && flags == QMI_FLAG_RESP &&
		    msg == 0x37 && s->filter_txn && txn == s->filter_txn) {
			uint16_t result, error;
			bool ok = m2_validate_tlv_stream(tlvs, len, true, &result, &error);
			say("D98 IMS filters ok=%u err=%u\n", ok, error);
			s->filter_txn = 0;
		}
		break;
	default: return false;
	}
	return true;
}

static void
native_ims_step(struct mpss_m1_ctx *ctx, uint64_t now)
{
	struct dada_ims_state *s = &ctx->native_ims;
	if (s->imsa_peer != ctx->imsa_port || !ctx->imsa_found) {
		s->imsa_peer = ctx->imsa_found ? ctx->imsa_port : 0;
		s->imsa_bound = false;
		s->indications_sent = false;
		s->imsa.message = 0;
		s->poll_ms = 0;
		native_ims_preference(s, 0);
	}
	if (s->imss_peer != ctx->imss_port || !ctx->imss_found) {
		s->imss_peer = ctx->imss_found ? ctx->imss_port : 0;
		s->settings_bound = false;
		s->settings_read = false;
		s->imss.message = 0;
		s->settings_ms = 0;
	}
	if (s->imss_peer && !s->settings_read && now >= s->settings_ms &&
	    (!s->imss.message || now >= s->imss.deadline)) {
		uint8_t pkt[16];
		uint32_t len = 7;
		uint16_t msg = QMI_IMSS_GET_SVC_ENABLE;
		if (!s->settings_bound) {
			msg = QMI_IMSS_BIND_SUB;
			if (!mpss_ims_encode_imss_bind(QMI_IMS_SUB_PRIMARY, pkt, sizeof(pkt), &len)) return;
		}
		s->settings_ms = now + 5000U;
		(void)native_ims_request(ctx, &s->imss, QRTR_LOCAL_PORT_IMSS, s->imss_peer, msg, pkt, len);
	}
	native_ims_check_handover(s, now);
	if (s->imsa_peer && now >= s->poll_ms && (!s->imsa.message || now >= s->imsa.deadline)) {
		uint16_t msg = QMI_IMSA_GET_REG_STATUS;
		if (!s->imsa_bound) msg = QMI_IMSA_BIND_SUB;
		else if (!s->indications_sent) msg = DADA_IMS_IND_REG;
		native_ims_poll_status(ctx, msg);
	}
	native_ims_selection_step(ctx, now);
	if (s->wds.message && now >= s->wds.deadline) {
		say("D98 IMS WDS timeout msg=%x cancelled=%u\n", s->wds.message, s->cancelled);
		if (s->cancelled) {
			s->cancelled = false;
			s->wds.message = 0;
		} else {
			native_ims_close(ctx, true, true);
		}
		return;
	}
	if (!s->wanted) return;
	if (s->wds.message || s->handle) {
		if (!ctx->wds_found || ctx->wds_port != s->wds_peer || !ctx->ipa_hw_started || !ctx->dpm_opened) {
			native_ims_close(ctx, true, true);
			return;
		}
	} else {
		if (now >= s->wait_ms) {
			say("D98 IMS PDN timed out waiting for radio\n");
			native_ims_close(ctx, false, true);
		} else if (mpss_cell_auto_ready(ctx) && !(ctx->ipa_applied_v6 & 2U)) {
			s->wds_peer = ctx->wds_port;
			native_ims_wds_send(ctx, QMI_WDS_BIND_MUX_DATA_PORT, false);
		}
		return;
	}
	if (!s->nd_active) return;
	int rc = dada_ims_nd_poll();
	if (rc != 0) {
		say("D98 IMS ND failed rc=%d\n", rc);
		native_ims_close(ctx, true, true);
	} else if (!s->up && now >= s->claim_ms) {
		native_ims_filters(ctx);
		if (native_ims_indicate(ctx, true) != 0) {
			native_ims_close(ctx, true, true);
			return;
		}
		s->up = true;
		s->poll_ms = 0;
	}
}
