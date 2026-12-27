/* Included by the QMUX bridge. Only IMSA on the primary SIM writes this
 * snapshot. Keep the RAT and its services in a single atomic word. */
static uint32_t g_dada_ims_pref;

uint8_t dada_ims_radio_mode(void);
uint8_t
dada_ims_radio_mode(void)
{
	if (__atomic_load_n(&g_bb_radio_obs.reg_state[0], __ATOMIC_ACQUIRE) != 1 ||
	    __atomic_load_n(&g_bb_radio_obs.srv_status[0], __ATOMIC_ACQUIRE) != 2) return 0;
	switch (__atomic_load_n(&g_bb_radio_obs.rat_code[0], __ATOMIC_ACQUIRE)) {
	case QMUX_RAT_NR5G_SA: return QMUX_NAS_SYS_MODE_NR5G;
	case QMUX_RAT_NR5G_NSA:
	case QMUX_RAT_LTE: return QMUX_NAS_SYS_MODE_LTE;
	default: return 0;
	}
}

void dada_ims_store_pref(uint8_t rat, uint8_t mask);
void
dada_ims_store_pref(uint8_t rat, uint8_t mask)
{
	__atomic_store_n(&g_dada_ims_pref, ((uint32_t)rat << 8) | mask, __ATOMIC_RELEASE);
}

static uint32_t
dada_ims_pref_response(uint8_t cid, uint16_t txn, uint8_t *out, uint32_t room)
{
	uint8_t rat = dada_ims_radio_mode();
	/* CommCenter queries 0x73 before the first serving system report.
	 * Omit the optional preference until a RAT is known. The first real
	 * IMSA service update follows through NAS 0x74. */
	if (!rat) {
		return qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, txn, QMUX_NAS_MSG_GET_IMSP,
		    HAKIOS_BB_SVC_NAS, cid, HAKIOS_BB_QMI_ERR_NONE, NULL, 0, out, room);
	}
	uint32_t current = __atomic_load_n(&g_dada_ims_pref, __ATOMIC_ACQUIRE);
	uint8_t pref[9] = { rat, (current >> 8) == rat ? (uint8_t)current : 0 };
	uint8_t tlv[12];
	uint32_t len = qmi_tlv_put(tlv, sizeof(tlv), 0x10, pref, sizeof(pref));
	return qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, txn, QMUX_NAS_MSG_GET_IMSP,
	    HAKIOS_BB_SVC_NAS, cid, HAKIOS_BB_QMI_ERR_NONE, tlv, len, out, room);
}

uint32_t dada_ims_pref_frame(uint8_t cid, uint8_t rat, uint8_t mask, uint8_t *out, uint32_t room);
uint32_t
dada_ims_pref_frame(uint8_t cid, uint8_t rat, uint8_t mask, uint8_t *out, uint32_t room)
{
	uint8_t pref[9] = { rat, mask };
	uint8_t tlv[12];
	uint32_t len = qmi_tlv_put(tlv, sizeof(tlv), 1U, pref, sizeof(pref));
	return qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_IND, 0U, QMUX_NAS_MSG_IMSP_IND,
	    HAKIOS_BB_SVC_NAS, cid, 0U, tlv, len, out, room);
}

static uint32_t g_dada_host_epoch;
uint32_t dada_ims_host_epoch(void);
uint32_t
dada_ims_host_epoch(void)
{
	return __atomic_load_n(&g_dada_host_epoch, __ATOMIC_ACQUIRE);
}

/* Build a fresh LTE System Info indication from a primary NAS 0x004d
 * response. 0x10..0x23 are shared. Tags 0x24..0x45 shift by one in the
 * indication. Only copy fields whose indication layout is known. */
uint32_t dada_ims_lte_frame(const uint8_t *, uint16_t, uint8_t, uint8_t *, uint32_t);
uint32_t
dada_ims_lte_frame(const uint8_t *tlvs, uint16_t len, uint8_t mask, uint8_t *out, uint32_t room)
{
	const uint32_t header = HAKIOS_BB_QMUX_HDR_LEN + HAKIOS_BB_QMI_SDU_HDR_LEN;
	if (!tlvs || !out || room < header || !qmi_tlv_stream_valid(tlvs, len) ||
	    dada_ims_radio_mode() != QMUX_NAS_SYS_MODE_LTE) return 0;
	uint16_t n;
	const uint8_t *lte = qmi_tlv_find(tlvs, len, 0x14, &n);
	if (!lte || n < 1 || lte[0] != 2) return 0;
	const uint8_t *info = qmi_tlv_find(tlvs, len, 0x19, &n);
	if (!info || n < 2 || !info[0] || (info[1] != 2 && info[1] != 3)) return 0;
	const uint8_t *nr = qmi_tlv_find(tlvs, len, 0x4a, &n);
	if (nr && n && nr[0] == 2) return 0;
	uint32_t pos = header;
	for (uint32_t at = 0; at < len; at += 3U + n) {
		uint8_t tag = tlvs[at];
		n = bb_rd16(tlvs + at + 1);
		if (tag < 0x10 || tag > 0x45 || tag == 0x29 || tag == 0x2a) continue;
		if (tag >= 0x24) tag++;
		uint32_t written = qmi_tlv_put(out + pos, room - pos, tag, tlvs + at + 3, n);
		if (!written) return 0;
		pos += written;
	}
	if (room - pos < 11U || pos + 11U > HAKIOS_BB_FRAME_MAX) return 0;
	uint8_t domain[4] = { mask & 1U, 0, 0, 0 };
	pos += qmi_tlv_put(out + pos, room - pos, 0x2a, domain, 1);
	pos += qmi_tlv_put(out + pos, room - pos, 0x2b, domain, sizeof(domain));
#ifdef DADA_IMS_HOST_DOMAIN
	qmux_nas_patch_ps_domain_tlvs(HAKIOS_BB_QMI_FLAG_IND, QMUX_NAS_MSG_SYS_IND,
	    out + header, pos - header);
#endif
	qmux_write_hdr(out, pos - HAKIOS_BB_QMUX_HDR_LEN, HAKIOS_BB_SVC_NAS, 0);
	uint8_t *sdu = out + HAKIOS_BB_QMUX_HDR_LEN;
	sdu[0] = HAKIOS_BB_QMI_FLAG_IND;
	bb_wr16(sdu + 1, 0);
	bb_wr16(sdu + 3, QMUX_NAS_MSG_SYS_IND);
	bb_wr16(sdu + 5, (uint16_t)(pos - header));
	return pos;
}
