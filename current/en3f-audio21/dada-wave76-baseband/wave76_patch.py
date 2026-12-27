from hashlib import sha256
from pathlib import Path


QMUX_SOURCE = Path('bsd/dev/hakios_bb_qmux.c')
QMUX_SOURCE_SHA256 = 'b009a239146232e915bd076451686198b2befa4b8ac3e3f4c338b205d39e264d'
KERNEL_MARKER = b'HakiosBaseband: Wave76 NAS33'


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f'Expected exactly one QMUX source anchor: {before!r}')
    return source.replace(before, after, 1)


def patch_source(source):
    source = replace_once(
        source,
        '#include <sys/hakios_bb_bridge.h>\n',
        '''#include <sys/hakios_bb_bridge.h>
#include "dada_wave76_nas.h"

static const char k_dada_wave76_nas_marker[] __attribute__((used)) =
    "HakiosBaseband: Wave76 NAS33";
''',
    )
    source = replace_once(
        source,
        '''\tuint8_t  native_00e4_seen; /* 1 once MPSS sent native NAS 0x00E4 IND since last 0x00A1 Start */
\tuint32_t ind_reg_mask[4];  /* 128-bit OR-union of enabled standard 1B TLV flags (<0x80) in NAS 0x0003 */
};''',
        '''\tuint8_t  native_00e4_seen; /* 1 once MPSS sent native NAS 0x00E4 IND since last 0x00A1 Start */
\tuint8_t  wave76_mode_valid;
\tuint8_t  wave76_nr_valid;
\tint32_t  wave76_mode_pref;
\tint32_t  wave76_nr_sent;
\tuint32_t wave76_rat_tx;
\tuint32_t ind_reg_mask[4];  /* 128-bit OR-union of enabled standard 1B TLV flags (<0x80) in NAS 0x0003 */
};''',
    )
    source = replace_once(
        source,
        '''\tconst uint8_t *tlvs = sdu + HAKIOS_BB_QMI_SDU_HDR_LEN;
\tif (!qmi_tlv_stream_valid(tlvs, tlv_len)) {
\t\tqmux_note_drop(q, QMUX_DROP_HOST_BAD_SDU, service, msg_id);
\t\treturn r;
\t}

\tr.service = service;''',
        '''\tconst uint8_t *tlvs = sdu + HAKIOS_BB_QMI_SDU_HDR_LEN;
\tif (!qmi_tlv_stream_valid(tlvs, tlv_len)) {
\t\tqmux_note_drop(q, QMUX_DROP_HOST_BAD_SDU, service, msg_id);
\t\treturn r;
\t}
\tint nas_apple_enable_nr = -1;
\tif (service == HAKIOS_BB_SVC_NAS && msg_id == 0x0033U) {
\t\tnas_apple_enable_nr = dada_w76_nas_apple_enable_nr(sdu, sdu_len);
\t}

\tr.service = service;''',
    )
    source = replace_once(
        source,
        '\t\tif (p == tlv_len) pol = APPLE_MSG_REPLY_OK;\n',
        '\t\tif (p == tlv_len && nas_apple_enable_nr < 0) pol = APPLE_MSG_REPLY_OK;\n',
    )
    source = replace_once(
        source,
        '''\t\t\tst->nas_pool[sub].last_sys_mode = 0U;
\t\t\tst->nas_pool[sub].native_00e4_seen = 0U;
\t\t\tmemset(st->nas_pool[sub].ind_reg_mask, 0, sizeof(st->nas_pool[sub].ind_reg_mask));''',
        '''\t\t\tst->nas_pool[sub].last_sys_mode = 0U;
\t\t\tst->nas_pool[sub].native_00e4_seen = 0U;
\t\t\tst->nas_pool[sub].wave76_mode_valid = 0U;
\t\t\tst->nas_pool[sub].wave76_nr_valid = 0U;
\t\t\tst->nas_pool[sub].wave76_rat_tx = 0U;
\t\t\tmemset(st->nas_pool[sub].ind_reg_mask, 0, sizeof(st->nas_pool[sub].ind_reg_mask));''',
    )
    source = replace_once(
        source,
        '''\tif (wms_0020_req) {
\t\tqmux_radio_observe_wms_tx(wms_0020_missing_tlv13, wms_0020_fmt);
\t}''',
        '''\tif (service == HAKIOS_BB_SVC_NAS && msg_id == 0x0033U && nas_st != NULL) {
\t\tstruct qmux_nas_pool_port *pool = &nas_st->nas_pool[nas_sub];
\t\tint32_t mode = -1, nr_requested = -1, nr_sent = -1;
\t\tuint32_t translated = dada_w76_nas_select_5g_sa_ex(modem_sdu, clean_len, modem_room,
\t\t    pool->wave76_mode_valid != 0U ? pool->wave76_mode_pref : -1,
\t\t    pool->wave76_nr_valid != 0U ? pool->wave76_nr_sent : -1,
\t\t    nas_apple_enable_nr, &mode, &nr_requested, &nr_sent);
\t\tif (translated == 0U) {
\t\t\tuint32_t l0 = qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, txn, msg_id,
\t\t\t    service, cid, HAKIOS_BB_QMI_ERR_MALFORMED, NULL, 0U, host_buf0, host_room);
\t\t\tif (l0 == 0U) {
\t\t\t\tqmux_note_drop(q, QMUX_DROP_HOST_BUF, service, msg_id);
\t\t\t\treturn r;
\t\t\t}
\t\t\tq->svc_rx[bkt]++;
\t\t\tq->svc_err[bkt]++;
\t\t\tr.action = HAKIOS_BB_ACT_TO_HOST;
\t\t\tr.host_count = 1U;
\t\t\tr.host_len[0] = l0;
\t\t\tr.host_ch[0] = (uint8_t)qmux_ch;
\t\t\tr.evt_has_err = 1U;
\t\t\tr.evt_local_err = 1U;
\t\t\tr.evt_msg_id = msg_id;
\t\t\tr.evt_qmi_err = HAKIOS_BB_QMI_ERR_MALFORMED;
\t\t\treturn r;
\t\t}
\t\tclean_len = translated;
\t\tif (mode >= 0) {
\t\t\tpool->wave76_mode_pref = mode;
\t\t\tpool->wave76_mode_valid = 1U;
\t\t}
\t\tif (nr_requested >= 0 || nr_requested == -2 || nr_requested == -3) {
\t\t\tpool->wave76_nr_sent = nr_sent;
\t\t\tpool->wave76_nr_valid = 1U;
\t\t}
\t\tpool->wave76_rat_tx++;
\t}
\tif (wms_0020_req) {
\t\tqmux_radio_observe_wms_tx(wms_0020_missing_tlv13, wms_0020_fmt);
\t}''',
    )
    return source


def verify_input(path):
    digest = sha256(path.read_bytes()).hexdigest()
    if digest != QMUX_SOURCE_SHA256:
        raise ValueError(f'Unexpected {path}: {digest}')

