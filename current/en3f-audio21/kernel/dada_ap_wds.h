/* CommCenter dual-stack activation, following Annibale's 23G90 WDS behavior.
 * Included by hakios_bb_qmux.c, while the bridge owns the QMUX lock. */
#ifdef KERNEL
extern void loader_log_line(const char *line);
#endif

/* ios-hyper mpss.c: supply the extra StartNetwork fields only for a named
 * APN. Default profiles and explicit carrier values must survive verbatim. */
static bool
dada_wds_named_apn(uint8_t *out, uint32_t room, uint32_t *used)
{
	const uint8_t *tlvs = out + HAKIOS_BB_QMI_SDU_HDR_LEN;
	uint32_t length = *used - HAKIOS_BB_QMI_SDU_HDR_LEN;
	uint16_t n = 0U;
	if (qmi_tlv_find(tlvs, length, 0x14U, &n) == NULL || n == 0U) return true;
	static const uint8_t fields[][2] = {{0x16, 0}, {0x35, 1}, {0x39, 1}, {0x3c, 1}};
	for (unsigned i = 0; i < sizeof(fields) / sizeof(fields[0]); ++i) {
		if (qmi_tlv_find(tlvs, length, fields[i][0], &n) != NULL) continue;
		uint32_t bytes = qmi_tlv_put(out + *used, room - *used, fields[i][0], &fields[i][1], 1U);
		if (bytes == 0U) return false;
		*used += bytes;
	}
	return true;
}

static bool dada_wds_format_ready;

/* 23G90 sends UpdateVoLTEDataCallType and ANBR on the live IMS WDS
 * client. Preserve its channel and transaction, including the modem's
 * actual error if the optional operation is unsupported. */
static bool
dada_wds_voice_control(uint16_t msg)
{
	return msg == 0x00b1U || msg == 0x00e5U;
}

static bool
dada_wds_forward_voice(struct hakios_bb_qmux *q, uint32_t slot, uint16_t msg,
    const uint8_t *tlvs, uint16_t len)
{
	if (!dada_wds_voice_control(msg) || q->clients[slot].release_pending) return false;
	const struct qmux_wds_state *st = qmux_wds_state_of(q, false, false);
	if (!st) return false;
	const struct qmux_wds_client_track *w = &st->wds[slot];
	if (w->mux_id != 2U || !w->up || w->bind_pending || w->stop_pending) return false;
	/* The caller validated the entire TLV stream. Match the two layouts
	 * observed on the IMS client, allowing either order for the ANBR pair. */
	uint16_t size = 0;
	if (msg == 0x00b1U) {
		return len == 7U && qmi_tlv_find(tlvs, len, 1U, &size) && size == 4U;
	}
	return len == 11U && qmi_tlv_find(tlvs, len, 0x10U, &size) && size == 1U &&
	    qmi_tlv_find(tlvs, len, 0x15U, &size) && size == 4U;
}

void
dada_wds_set_ready(bool ready)
{
	__atomic_store_n(&dada_wds_format_ready, ready, __ATOMIC_RELEASE);
}

static bool
dada_wds_bind_busy(struct hakios_bb_qmux *q, uint32_t slot, uint16_t msg, uint16_t txn)
{
	if ((msg == QMUX_WDS_MSG_BIND_MUX || msg == QMUX_WDS_MSG_START_NET) &&
	    !__atomic_load_n(&dada_wds_format_ready, __ATOMIC_ACQUIRE)) return true;
	struct qmux_wds_state *st = qmux_wds_state_of(q, false, false);
	if (!st) return false;
	const struct qmux_wds_client_track *w = &st->wds[slot];
	if (msg == DADA_WDS_BIND_SUBSCRIPTION) {
		return w->host_af_pending || (w->sub.txn != 0U && txn == w->sub.txn);
	}
	return w->bind_pending && (msg == QMUX_WDS_MSG_BIND_MUX || msg == QMUX_WDS_MSG_START_NET);
}

/* The caller holds the transport lock. Keep the original bind transaction
 * pending until its client has bound to PRIMARY on the same QRTR port. */
static bool
dada_wds_bind_response(struct hakios_bb_qmux *q, uint32_t slot,
    const struct hakios_bb_qmi_server *srv, const uint8_t **data, uint32_t *length,
    uint8_t reply[14])
{
	const uint8_t *sdu = *data;
	uint16_t msg = bb_rd16(sdu + 3U);
	if (msg != QMUX_WDS_MSG_BIND_MUX && msg != DADA_WDS_BIND_SUBSCRIPTION) return true;
	struct qmux_wds_state *st = qmux_wds_state_of(q, false, false);
	if (st == NULL) return false;
	struct qmux_wds_client_track *w = &st->wds[slot];
	struct dada_wds_subscription *sub = &w->sub;
	uint16_t txn = bb_rd16(sdu + 1U);
	if (msg == DADA_WDS_BIND_SUBSCRIPTION && w->host_af_pending && txn == w->host_af_txn) {
		w->host_af_pending = false;
		return true;
	}
	if (!w->bind_pending || q->clients[slot].release_pending) return false;
	uint16_t len = bb_rd16(sdu + 5U), size = 0U;
	const uint8_t *tlvs = sdu + HAKIOS_BB_QMI_SDU_HDR_LEN;
	const uint8_t *v = qmi_tlv_find(tlvs, len, 2U, &size);
	bool valid = *length == HAKIOS_BB_QMI_SDU_HDR_LEN + len && qmi_tlv_stream_valid(tlvs, len) &&
	    v != NULL && size == 4U && bb_rd16(v) <= 1U;
	if (valid) {
		uint32_t offset = (uint32_t)(v - tlvs) + size;
		valid = qmi_tlv_find(tlvs + offset, len - offset, 2U, &size) == NULL;
	}
	uint16_t error = HAKIOS_BB_QMI_ERR_MALFORMED;
	if (valid) {
		error = bb_rd16(v + 2U);
		if (bb_rd16(v) != 0U && !error) error = HAKIOS_BB_QMI_ERR_MALFORMED;
	}
	if (msg == QMUX_WDS_MSG_BIND_MUX) {
		if (w->bind_txn != txn || sub->txn != 0U) return false;
		if (valid && bb_rd16(v) != 0U) return true;
		if (!error) {
			do {
				sub->txn = (uint16_t)(0x8000U | ++st->wds_next_txn);
			} while (w->host_af_pending && sub->txn == w->host_af_txn);
			sub->generation = q->generation[slot];
			sub->node = srv->node;
			sub->port = srv->port;
			return false;
		}
	} else if (!sub->inflight || sub->txn != txn || sub->generation != q->generation[slot] ||
	    sub->node != srv->node || sub->port != srv->port) {
		return false;
	}
#ifdef KERNEL
	char line[96];
	snprintf(line, sizeof(line), "D108 WDS sub cid=%u mux=%u err=%u\n",
	    q->clients[slot].cid, w->pending_mux_id, error);
	loader_log_line(line);
#endif
	memset(sub, 0, sizeof(*sub));
	reply[0] = HAKIOS_BB_QMI_FLAG_RESP;
	bb_wr16(reply + 1U, w->bind_txn);
	bb_wr16(reply + 3U, QMUX_WDS_MSG_BIND_MUX);
	bb_wr16(reply + 5U, 7U);
	reply[7] = 2U;
	bb_wr16(reply + 8U, 4U);
	bb_wr16(reply + 10U, error != 0U);
	bb_wr16(reply + 12U, error);
	*data = reply;
	*length = 14U;
	return true;
}

static void
dada_wds_bind_failed(struct hakios_bb_qmux *q, struct qmux_wds_client_track *w,
    struct dada_wds_tx *tx)
{
	const struct hakios_bb_qmi_client *c = &q->clients[tx->slot];
	tx->channel = c->channel;
	tx->reply_len = qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, w->bind_txn,
	    QMUX_WDS_MSG_BIND_MUX, HAKIOS_BB_SVC_WDS, c->cid, 0x0046U, NULL, 0U,
	    tx->reply, sizeof(tx->reply));
	q->wds_00a2_err++;
	w->bind_pending = 0U;
	memset(&w->sub, 0, sizeof(w->sub));
}

bool
dada_wds_poll(struct hakios_bb_qmux *q, uint64_t now, struct dada_wds_tx *tx)
{
	struct qmux_wds_state *st = qmux_wds_state_of(q, false, false);
	tx->reply_len = 0U;
	if (!st) return false;
	for (uint32_t i = 0; i < HAKIOS_BB_NAS_POOL_SLOT_BASE; ++i) {
		struct qmux_wds_client_track *w = &st->wds[i];
		struct dada_wds_subscription *sub = &w->sub;
		if (!sub->txn || !q->clients[i].used || q->clients[i].release_pending ||
		    q->clients[i].service != HAKIOS_BB_SVC_WDS || sub->generation != q->generation[i]) continue;
		tx->slot = i;
		if (!sub->deadline) sub->deadline = now + DADA_WDS_BIND_TIMEOUT_MS;
		if (now >= sub->deadline || !hakios_bb_qmux_current96(q, i, sub->generation, sub->node, sub->port)) {
			dada_wds_bind_failed(q, w, tx);
			return false;
		}
		if (sub->inflight) continue;
		tx->generation = sub->generation;
		tx->node = sub->node;
		tx->port = sub->port;
		tx->txn = sub->txn;
		uint8_t *sdu = tx->request;
		sdu[0] = HAKIOS_BB_QMI_FLAG_REQ;
		bb_wr16(sdu + 1U, sub->txn);
		bb_wr16(sdu + 3U, DADA_WDS_BIND_SUBSCRIPTION);
		bb_wr16(sdu + 5U, 7U);
		sdu[7] = 1U;
		bb_wr16(sdu + 8U, 4U);
		bb_wr32(sdu + 10U, 1U);
		sub->inflight = true;
		return true;
	}
	return false;
}

bool
dada_wds_tx_failed(struct hakios_bb_qmux *q, struct dada_wds_tx *tx, bool retry)
{
	struct qmux_wds_state *st = qmux_wds_state_of(q, false, false);
	if (!st || tx->slot >= HAKIOS_BB_NAS_POOL_SLOT_BASE ||
	    q->generation[tx->slot] != tx->generation) return false;
	struct qmux_wds_client_track *w = &st->wds[tx->slot];
	if (!w->sub.inflight || w->sub.txn != tx->txn) return false;
	if (retry && w->sub.retries < DADA_WDS_BIND_RETRIES) {
		++w->sub.retries;
		w->sub.inflight = false;
		return true;
	}
	dada_wds_bind_failed(q, w, tx);
	return false;
}

static void
dada_wds_session_response(struct hakios_bb_qmux *q, struct qmux_wds_state *st,
    struct qmux_wds_client_track *w, uint16_t msg, uint16_t txn, uint16_t res,
    uint16_t err, const uint8_t *tlvs, uint16_t len)
{
	uint16_t size = 0;
#ifdef KERNEL
	if (dada_wds_voice_control(msg)) {
		char line[100];
		snprintf(line, sizeof(line), "D113 WDS voice rsp mux=%u msg=%x txn=%u res=%u err=%u\n",
		    w->mux_id, msg, txn, res, err);
		loader_log_line(line);
		return;
	}
#endif
	if (msg == QMUX_WDS_MSG_START_NET && w->start_pending && txn == w->start_txn) {
		w->start_pending = 0U;
		if (w->start_disconnected || (res && !(res == 1U && err == 0x1aU))) return;
		const uint8_t *handle = qmi_tlv_find(tlvs, len, 1U, &size);
		if (handle && size == 4U) w->packet_handle = bb_rd32(handle);
		if (w->start_ip_ver) w->ip_ver = w->start_ip_ver;
		w->up = 1U;
	} else if (msg == QMUX_WDS_MSG_STOP_NET && w->stop_pending && txn == w->stop_txn) {
		w->stop_pending = 0U;
		if (res) return;
		w->up = 0U;
		w->start_pending = 0U;
		w->runtime_pending = 0U;
		w->packet_handle = 0U;
		w->mtu = 0U;
	} else if (msg == QMUX_WDS_MSG_GET_CUR_SET && w->runtime_pending && txn == w->runtime_txn) {
		w->runtime_pending = 0U;
		if (res) return;
		const uint8_t *ip = qmi_tlv_find(tlvs, len, 0x25U, &size);
		static const uint8_t zero[16] = {0};
		bool v6 = ip && size == 17U && ip[16] <= 128U && memcmp(ip, zero, sizeof(zero)) != 0;
		ip = qmi_tlv_find(tlvs, len, 0x1eU, &size);
		bool v4 = ip && size == 4U && bb_rd32(ip) != 0U;
		const uint8_t *family = qmi_tlv_find(tlvs, len, 0x2bU, &size);
		if (family && size == 1U && (*family == 4U || *family == 6U)) w->ip_ver = *family;
		else if (v4 != v6) w->ip_ver = v6 ? 6U : 4U;
		if ((w->ip_ver == 4U && v4) || (w->ip_ver == 6U && v6)) w->up = 1U;
		const uint8_t *mtu = qmi_tlv_find(tlvs, len, 0x29U, &size);
		if (mtu && size == 4U) {
			uint32_t m = bb_rd32(mtu);
			if (m >= QMUX_WDS_MIN_MTU && m <= QMUX_WDS_MAX_MTU) {
				w->mtu = w->ip_ver == 6U && m < QMUX_WDS_MIN_IPV6_MTU ? QMUX_WDS_MIN_IPV6_MTU : m;
			}
		}
#ifdef KERNEL
		char line[112];
		snprintf(line, sizeof(line), "D108 WDS runtime mux=%u family=%u v4=%u v6=%u mtu=%u handle=%u\n",
		    w->mux_id, w->ip_ver, v4, v6, w->mtu, w->packet_handle != 0U);
		loader_log_line(line);
#endif
	} else {
		return;
	}
	qmux_wds_reconcile(q, st);
}

static void
dada_wds_start_response(struct hakios_bb_qmux_result *result,
    const struct qmux_wds_client_track *client, const uint8_t *sdu,
    uint8_t *second, uint32_t room)
{
	if (!client->start_pending || client->start_txn != bb_rd16(sdu + 1U)) {
		return;
	}
	/* Caller has checked the SDU, result TLV and the full TLV stream. */
	const uint8_t *tlvs = sdu + HAKIOS_BB_QMI_SDU_HDR_LEN;
	uint16_t length = bb_rd16(sdu + 5U);
	uint16_t size = 0;
	const uint8_t *verbose = qmi_tlv_find(tlvs, length, 0x11U, &size);
	bool have_reason = verbose != NULL && size == 4U;
	uint16_t type = have_reason ? bb_rd16(verbose) : 0U;
	uint16_t detail = have_reason ? bb_rd16(verbose + 2U) : 0U;
	uint8_t family = client->start_ip_ver;

	/* A failed family can hold the other one pending until 0x22 arrives.
	 * Never tear down a live context or repeat an earlier modem disconnect. */
	/* MPSS can reject the IMS family with POLICY_MISMATCH and no verbose
	 * cause, or CALL_FAILED with IPV4_DISALLOWED or UNPREFERRED_RAT. */
	bool ims_rejected = client->mux_id == 2U && (family == 4U || family == 6U) &&
	    ((result->evt_qmi_err == 79U && (!verbose || have_reason)) ||
	    (result->evt_qmi_err == 14U && type == 2U && (detail == 214U || (family == 4U && detail == 208U))));
	if (result->evt_has_err && result->evt_qmi_err != 0x1aU &&
	    (type == 6U || type == 1U || ims_rejected) && !client->up && !client->start_disconnected &&
	    second != NULL && result->host_count == 1U) {
		const uint8_t disconnected[] = { 1U, 0U };
		uint8_t status[24];
		uint32_t used = qmi_tlv_put(status, sizeof(status), 0x01U, disconnected, 2U);
		const uint8_t *reason = qmi_tlv_find(tlvs, length, 0x10U, &size);
		if (reason != NULL && size == 2U) {
			used += qmi_tlv_put(status + used, sizeof(status) - used, 0x10U, reason, 2U);
		}
		if (have_reason) {
			used += qmi_tlv_put(status + used, sizeof(status) - used, 0x11U, verbose, 4U);
		}
		if (family == 4U || family == 6U) {
			used += qmi_tlv_put(status + used, sizeof(status) - used, 0x12U, &family, 1U);
		}
		uint32_t bytes = qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_IND, 0U,
		    QMUX_WDS_MSG_PKT_STATUS, HAKIOS_BB_SVC_WDS, result->cid, 0U,
		    status, used, second, room);
		if (bytes != 0U) {
			result->host_len[1] = bytes;
			result->host_ch[1] = result->host_ch[0];
			result->host_count = 2U;
		}
	}
#ifdef KERNEL
	char line[144];
	snprintf(line, sizeof(line),
	    "D101 WDS start cid=%u mux=%u family=%u err=%u reason=%u/%u ind22=%u\n",
	    result->cid, client->mux_id, family, result->evt_qmi_err, type,
	    detail, result->host_count == 2U);
	loader_log_line(line);
#endif
}
