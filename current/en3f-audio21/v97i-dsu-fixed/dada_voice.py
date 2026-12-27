"""Wave 30 (en1r): VOICE QMI diagnostics (zero PII).

Patches hakios_bb_qmux.c:
  * D96v voice req msg=0x.... cid=.. tlv=tt:len,...   (host -> modem VOICE requests)
  * D96v voice rsp flags=0x. msg=0x.... res=0x. err=0x. cid=.. len=..  (modem -> host VOICE)

Diagnostics include call states and numeric end reasons. Remote identities
and dial strings are never copied into the log.
"""
from hashlib import sha256

VOICE_REQ_MARKER = b'D96v voice req msg=0x%04x'
VOICE_RSP_MARKER = b'D96v voice rsp flags=0x%x'


def apply_qmux(source, replace_once):
    # 1. helpers before hakios_bb_qmux_from_modem
    helper = (
        '#ifdef KERNEL\n'
        'extern void loader_log_line(const char *line);\n'
        'static void\n'
        'qmux_voice_diag_tx(uint8_t cid, uint16_t msg_id, const uint8_t *tlvs, uint16_t tlen)\n'
        '{\n'
        '\tchar b[220];\n'
        '\tint n = snprintf(b, sizeof(b), "D96v voice req msg=0x%04x cid=%u tlv=", (unsigned)msg_id, (unsigned)cid);\n'
        '\tuint32_t p = 0U;\n'
        '\twhile (p + 3U <= (uint32_t)tlen && n > 0 && n < (int)sizeof(b) - 16) {\n'
        '\t\tuint16_t l = bb_rd16(tlvs + p + 1U);\n'
        '\t\tn += snprintf(b + n, sizeof(b) - (size_t)n, "%02x:%u,", (unsigned)tlvs[p], (unsigned)l);\n'
        '\t\tp += 3U + (uint32_t)l;\n'
        '\t}\n'
        '\tif (n > 0) snprintf(b + n, sizeof(b) - (size_t)n, "\\n");\n'
        '\tloader_log_line(b);\n'
        '}\n'
        r'''static void
qmux_voice_states(const uint8_t *tlvs, uint16_t len)
{
	uint16_t size = 0, end_size = 0;
	const uint8_t *calls = qmi_tlv_find(tlvs, len, 0x01U, &size);
	const uint8_t *ends = qmi_tlv_find(tlvs, len, 0x14U, &end_size);
	if (!calls || size < 1 || size != 1U + 7U * calls[0]) return;
	if (!ends || end_size < 1 || end_size != 1U + 3U * ends[0]) ends = NULL;
	for (uint32_t i = 0; i < calls[0]; i++) {
		const uint8_t *call = calls + 1 + 7 * i;
		int reason = -1;
		for (uint32_t j = 0; ends && j < ends[0]; j++) {
			if (ends[1 + 3 * j] == call[0]) reason = bb_rd16(ends + 2 + 3 * j);
		}
		char line[112];
		snprintf(line, sizeof(line), "D96v call state=%u type=%u direction=%u mode=%u end=%d\n",
		    call[1], call[2], call[3], call[4], reason);
		loader_log_line(line);
	}
}
'''
        'static void\n'
        'qmux_voice_diag_rx(uint8_t cid, uint8_t flags, uint16_t msg_id, const uint8_t *tlvs,\n'
        '    uint16_t tlen, uint32_t slen)\n'
        '{\n'
        '\tchar b[160];\n'
        '\tif (flags == HAKIOS_BB_QMI_FLAG_IND && msg_id == 0x002eU && qmi_tlv_stream_valid(tlvs, tlen)) {\n'
        '\t\tqmux_voice_states(tlvs, tlen);\n'
        '\t}\n'
        '\tuint16_t res = 0xFFFFU, err = 0xFFFFU;\n'
        '\tif (flags == HAKIOS_BB_QMI_FLAG_RESP && qmi_tlv_stream_valid(tlvs, tlen)) {\n'
        '\t\tuint16_t rl = 0U;\n'
        '\t\tconst uint8_t *rv = qmi_tlv_find(tlvs, tlen, 0x02U, &rl);\n'
        '\t\tif (rv != NULL && rl >= 4U) { res = bb_rd16(rv); err = bb_rd16(rv + 2U); }\n'
        '\t}\n'
        '\tsnprintf(b, sizeof(b), "D96v voice rsp flags=0x%x msg=0x%04x res=0x%x err=0x%x cid=%u len=%u\\n",\n'
        '\t    (unsigned)flags, (unsigned)msg_id, (unsigned)res, (unsigned)err, (unsigned)cid, (unsigned)slen);\n'
        '\tloader_log_line(b);\n'
        '}\n'
        '#else\n'
        'static void qmux_voice_diag_tx(uint8_t cid, uint16_t msg_id, const uint8_t *tlvs, uint16_t tlen)\n'
        '{ (void)cid; (void)msg_id; (void)tlvs; (void)tlen; }\n'
        'static void qmux_voice_diag_rx(uint8_t cid, uint8_t flags, uint16_t msg_id, const uint8_t *tlvs,\n'
        '    uint16_t tlen, uint32_t slen)\n'
        '{ (void)cid; (void)flags; (void)msg_id; (void)tlvs; (void)tlen; (void)slen; }\n'
        '#endif\n'
        '\n'
    )
    anchor = '/* ---- Main host -> modem QMUX ingress ---- */\n'
    source = replace_once(source, anchor, helper + anchor)

    # 2. TX hook (host -> modem VOICE requests)
    old_tx = (
        '\tuint32_t bkt = hakios_bb_qmux_svc_bucket(service);\n'
        '\tq->svc_tx[bkt]++;\n'
    )
    new_tx = old_tx + (
        '\tif (service == HAKIOS_BB_SVC_VOICE) {\n'
        '\t\tqmux_voice_diag_tx(cid, msg_id, tlvs, tlv_len);\n'
        '\t}\n'
    )
    source = replace_once(source, old_tx, new_tx)

    # 3. RX hook (modem -> host VOICE responses / indications)
    old_rx = (
        '\tuint8_t wds_mux_snap = 0U;\n'
        '\tuint8_t wds_ip_snap = 0U;\n'
        '\tq->svc_rx[bkt]++;\n'
    )
    new_rx = old_rx + (
        '\tif (c->service == HAKIOS_BB_SVC_VOICE) {\n'
        '\t\tqmux_voice_diag_rx(c->cid, sdu_flags, sdu_msg, sdu_tlvs, sdu_tlen, sdu_len);\n'
        '\t}\n'
    )
    source = replace_once(source, old_rx, new_rx)

    return source
