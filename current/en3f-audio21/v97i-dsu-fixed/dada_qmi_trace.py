"""Wave 31 (en1s): compact QMI host<->modem transcript (zero PII).

Patches hakios_bb_qmux.c:
  * D96t qmi req svc=.. msg=0x.... cid=.. tlv=tt:len,...
  * D96t qmi rsp svc=.. msg=0x.... res=0x. err=0x.
NAS 0x0072 also reports the voice and SMS registration booleans per RAT.
For the generic trace, each unique
(service,msg_id) request is logged at most twice per boot, each unique
(service,msg_id,res,err) response at most twice.  VOICE is skipped here
(dada_voice.py logs it in full).
"""
from hashlib import sha256

TRACE_REQ_MARKER = b'D96t qmi req svc=%02x'
TRACE_RSP_MARKER = b'D96t qmi rsp svc=%02x'
IMS_STATUS_MARKER = b'D110 NAS status'


def apply_qmux(source, replace_once):
    helper = (
        '#ifdef KERNEL\n'
        'extern void loader_log_line(const char *line);\n'
        'struct qmux_tr_slot { uint32_t key; uint8_t cnt; };\n'
        'static struct qmux_tr_slot qmux_tr_req_tab[96];\n'
        'static struct qmux_tr_slot qmux_tr_rsp_tab[96];\n'
        'static bool\n'
        'qmux_tr_allow(struct qmux_tr_slot *tab, uint32_t key, uint8_t maxc)\n'
        '{\n'
        '\tfor (unsigned i = 0U; i < 96U; i++) {\n'
        '\t\tif (tab[i].key == key && tab[i].cnt != 0U) {\n'
        '\t\t\tif (tab[i].cnt >= maxc) return false;\n'
        '\t\t\ttab[i].cnt++;\n'
        '\t\t\treturn true;\n'
        '\t\t}\n'
        '\t\tif (tab[i].cnt == 0U) {\n'
        '\t\t\ttab[i].key = key;\n'
        '\t\t\ttab[i].cnt = 1U;\n'
        '\t\t\treturn true;\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn false;\n'
        '}\n'
        'static bool\n'
        'qmux_tr_want(uint8_t svc)\n'
        '{\n'
        '\treturn svc == HAKIOS_BB_SVC_WDS || svc == HAKIOS_BB_SVC_DMS ||\n'
        '\t    svc == HAKIOS_BB_SVC_NAS || svc == HAKIOS_BB_SVC_UIM ||\n'
        '\t    svc == HAKIOS_BB_SVC_DSD || svc == HAKIOS_BB_SVC_PDC ||\n'
        '\t    svc == 0x12U || svc == 0x1fU || svc == 0x21U;\n'
        '}\n'
        r'''/* NAS Update IMS Status, TLV 2: count + (LE32 call type, boolean).
 * Record AP reports before deduplication, including a retry after a loss.
 * An absent service is unknown (-1), not a negative registration. */
static void
qmux_tr_ims_status(uint8_t cid, const uint8_t *tlvs, uint16_t tlen)
{
	uint16_t rat_len = 0, size = 0;
	const uint8_t *rat = qmi_tlv_find(tlvs, tlen, 1U, &rat_len);
	const uint8_t *states = qmi_tlv_find(tlvs, tlen, 2U, &size);
	if (!rat || rat_len != 1U || !states || size < 1U || size != 1U + 5U * states[0]) return;
	int registered[2] = { -1, -1 };
	for (unsigned i = 0; i < states[0]; ++i) {
		const uint8_t *entry = states + 1U + i * 5U;
		uint32_t type = bb_rd32(entry);
		if (type > 1U) continue;
		if (entry[4] > 1U || registered[type] != -1) return;
		registered[type] = entry[4];
	}
	char line[96];
	snprintf(line, sizeof(line), "D110 NAS status cid=%u rat=%u voice=%d sms=%d\n",
	    cid, rat[0], registered[0], registered[1]);
	loader_log_line(line);
}
'''
        'static void\n'
        'qmux_tr_req(uint8_t svc, uint8_t cid, uint16_t msg_id, const uint8_t *tlvs, uint16_t tlen)\n'
        '{\n'
        '\tif (!qmux_tr_want(svc)) return;\n'
        '\tif (svc == HAKIOS_BB_SVC_NAS && msg_id == 0x0072U) qmux_tr_ims_status(cid, tlvs, tlen);\n'
        '\tuint32_t key = ((uint32_t)svc << 16) | (uint32_t)msg_id;\n'
        '\tif (!qmux_tr_allow(qmux_tr_req_tab, key, 2U)) return;\n'
        '\tchar b[220];\n'
        '\tint n = snprintf(b, sizeof(b), "D96t qmi req svc=%02x msg=0x%04x cid=%u tlv=",\n'
        '\t    (unsigned)svc, (unsigned)msg_id, (unsigned)cid);\n'
        '\tuint32_t p = 0U;\n'
        '\twhile (p + 3U <= (uint32_t)tlen && n > 0 && n < (int)sizeof(b) - 16) {\n'
        '\t\tuint16_t l = bb_rd16(tlvs + p + 1U);\n'
        '\t\tn += snprintf(b + n, sizeof(b) - (size_t)n, "%02x:%u,", (unsigned)tlvs[p], (unsigned)l);\n'
        '\t\tp += 3U + (uint32_t)l;\n'
        '\t}\n'
        '\tif (n > 0) snprintf(b + n, sizeof(b) - (size_t)n, "\\n");\n'
        '\tloader_log_line(b);\n'
        '}\n'
        'static void\n'
        'qmux_tr_rsp(uint8_t svc, uint16_t msg_id, uint16_t res, uint16_t err)\n'
        '{\n'
        '\tif (!qmux_tr_want(svc)) return;\n'
        '\t/* only log failures, plus WDS START/STOP/BIND results (0x0020/0x0021/0x00a2) */\n'
        '\tif (res == 0U && !(svc == HAKIOS_BB_SVC_WDS &&\n'
        '\t    (msg_id == 0x0020U || msg_id == 0x0021U || msg_id == 0x00a2U))) return;\n'
        '\tuint32_t key = ((uint32_t)svc << 24) | ((uint32_t)msg_id << 8) | (uint32_t)(err & 0xffU);\n'
        '\tif (!qmux_tr_allow(qmux_tr_rsp_tab, key, 2U)) return;\n'
        '\tchar b[128];\n'
        '\tsnprintf(b, sizeof(b), "D96t qmi rsp svc=%02x msg=0x%04x res=0x%x err=0x%x\\n",\n'
        '\t    (unsigned)svc, (unsigned)msg_id, (unsigned)res, (unsigned)err);\n'
        '\tloader_log_line(b);\n'
        '}\n'
        '#else\n'
        'static void qmux_tr_req(uint8_t svc, uint8_t cid, uint16_t msg_id, const uint8_t *tlvs, uint16_t tlen) { (void)svc; (void)cid; (void)msg_id; (void)tlvs; (void)tlen; }\n'
        'static void qmux_tr_rsp(uint8_t svc, uint16_t msg_id, uint16_t res, uint16_t err) { (void)svc; (void)msg_id; (void)res; (void)err; }\n'
        '#endif\n'
        '\n'
    )
    anchor = '/* ---- Main host -> modem QMUX ingress ---- */\n'
    source = replace_once(source, anchor, helper + anchor)

    # 1. host -> modem request trace
    old_tx = (
        '\tuint32_t bkt = hakios_bb_qmux_svc_bucket(service);\n'
        '\tq->svc_tx[bkt]++;\n'
    )
    new_tx = old_tx + (
        '\tqmux_tr_req(service, cid, msg_id, tlvs, tlv_len);\n'
    )
    source = replace_once(source, old_tx, new_tx)

    # 2. modem -> host generic response trace (WDS/UIM/DSD/... non-NAS)
    old_rx = (
        '\tif (sdu_flags == HAKIOS_BB_QMI_FLAG_RESP && qmi_tlv_stream_valid(sdu_tlvs, sdu_tlen)) {\n'
        '\t\tuint16_t rvl = 0U;\n'
        '\t\tconst uint8_t *rv = qmi_tlv_find(sdu_tlvs, sdu_tlen, 0x02U, &rvl);\n'
        '\t\tif (rv != NULL && rvl >= 4U) {\n'
        '\t\t\tuint16_t res = bb_rd16(rv);\n'
        '\t\t\tuint16_t err = bb_rd16(rv + 2U);\n'
        '\t\t\tif (res != 0U) {\n'
    )
    new_rx = (
        '\tif (sdu_flags == HAKIOS_BB_QMI_FLAG_RESP && qmi_tlv_stream_valid(sdu_tlvs, sdu_tlen)) {\n'
        '\t\tuint16_t rvl = 0U;\n'
        '\t\tconst uint8_t *rv = qmi_tlv_find(sdu_tlvs, sdu_tlen, 0x02U, &rvl);\n'
        '\t\tif (rv != NULL && rvl >= 4U) {\n'
        '\t\t\tuint16_t res = bb_rd16(rv);\n'
        '\t\t\tuint16_t err = bb_rd16(rv + 2U);\n'
        '\t\t\tqmux_tr_rsp(c->service, sdu_msg, res, err);\n'
        '\t\t\tif (res != 0U) {\n'
    )
    source = replace_once(source, old_rx, new_rx)

    # 3. NAS pool response trace
    old_nas = (
        '\t\tuint16_t sdu_tlen = bb_rd16(sdu + 5U);\n'
        '\t\tconst uint8_t *sdu_tlvs = sdu + HAKIOS_BB_QMI_SDU_HDR_LEN;\n'
        '\t\tbool tlvs_ok = qmi_tlv_stream_valid(sdu_tlvs, sdu_tlen);\n'
        '\n'
        '\t\tif (tlvs_ok) {\n'
        '\t\t\tqmux_nas_cache_sys_mode(pool, sdu_flags, sdu_msg, sdu_tlvs, sdu_tlen);\n'
    )
    new_nas = (
        '\t\tuint16_t sdu_tlen = bb_rd16(sdu + 5U);\n'
        '\t\tconst uint8_t *sdu_tlvs = sdu + HAKIOS_BB_QMI_SDU_HDR_LEN;\n'
        '\t\tbool tlvs_ok = qmi_tlv_stream_valid(sdu_tlvs, sdu_tlen);\n'
        '\t\tif (sdu_flags == HAKIOS_BB_QMI_FLAG_RESP && tlvs_ok) {\n'
        '\t\t\tuint16_t trl = 0U;\n'
        '\t\t\tconst uint8_t *trv = qmi_tlv_find(sdu_tlvs, sdu_tlen, 0x02U, &trl);\n'
        '\t\t\tif (trv != NULL && trl >= 4U) {\n'
        '\t\t\t\tqmux_tr_rsp(HAKIOS_BB_SVC_NAS, sdu_msg, bb_rd16(trv), bb_rd16(trv + 2U));\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\n'
        '\t\tif (tlvs_ok) {\n'
        '\t\t\tqmux_nas_cache_sys_mode(pool, sdu_flags, sdu_msg, sdu_tlvs, sdu_tlen);\n'
    )
    source = replace_once(source, old_nas, new_nas)

    return source
