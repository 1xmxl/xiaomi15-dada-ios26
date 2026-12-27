"""Wave 27: cellular data session (WDS auto-dial + en1 virtual Ethernet + IPA mux 1 bridge).

Pieces:
  apply_qmux(source)   -- hakios_bb_qmux.c: export lockless radio-ready read (sub0 reg/srv/dms).
  apply_modem(source)  -- hakios_nx789j_modem.c: auto-start M4 WDS session when registered,
                          WDS 0x00AF bind-subscription(1), named-APN START_NETWORK TLVs,
                          APN retry on refusal, notify en1 session on UP/down, reset on SSR.
  apply_net(source)    -- redwood_net.c: en1 Ethernet ifnet (QMAP mux 1) with in-kernel ARP/DHCP,
                          modelled on ios-hyper cell.c, adapted to this kernel's ifnet KPI.
  apply_ipa(source)    -- hakios_ipa_v55.c: deliver multi-segment mux packets to rx_cb too.
"""

CELL_EN1_MARKER = b'cell: en1 attached for IPA mux'


# ---------------------------------------------------------------------------------------------
# hakios_bb_qmux.c
# ---------------------------------------------------------------------------------------------

QMUX_OLD = (
    '\t.dms_op_mode = -1,\n'
    '\t.wms_last_ftype = 0xFFU,\n'
    '\t.wms_last_fcause = 0xFFU,\n'
    '\t.wms_last_fmt = 0xFFU,\n'
    '};\n'
)

QMUX_NEW = QMUX_OLD + (
    '\n'
    '/* Wave 27: lockless read of sub0 radio readiness for M4 cellular auto-dial. */\n'
    'bool\n'
    'hakios_bb_qmux_radio_ready_read(uint32_t *reg_state, uint32_t *srv_status, int32_t *dms_op)\n'
    '{\n'
    '\tif (reg_state != NULL) {\n'
    '\t\t*reg_state = __atomic_load_n(&g_bb_radio_obs.reg_state[0], __ATOMIC_ACQUIRE);\n'
    '\t}\n'
    '\tif (srv_status != NULL) {\n'
    '\t\t*srv_status = __atomic_load_n(&g_bb_radio_obs.srv_status[0], __ATOMIC_ACQUIRE);\n'
    '\t}\n'
    '\tif (dms_op != NULL) {\n'
    '\t\t*dms_op = __atomic_load_n(&g_bb_radio_obs.dms_op_mode, __ATOMIC_ACQUIRE);\n'
    '\t}\n'
    '\treturn true;\n'
    '}\n'
)


def apply_qmux(source, replace_once):
    return replace_once(source, QMUX_OLD, QMUX_NEW)


# ---------------------------------------------------------------------------------------------
# hakios_nx789j_modem.c
# ---------------------------------------------------------------------------------------------

MODEM_AOP_OLD = (
    '\t\taop_on = hakios_aop_send("{class: image, res: load_state, name: modem, val: on}");\n'
    '\t\tif (!aop_on || attempt > 0U) {\n'
    '\t\t\tsay("mpss-m1:   boot #%u: AOP load_state=on=%s\\n", attempt, aop_on ? "OK" : "FAIL");\n'
    '\t\t}\n'
)
MODEM_AOP_NEW = (
    '\t\t/* Wave 28: force AOP modem off -> on cycle and let AOP settle before PAS auth */\n'
    '\t\t{\n'
    '\t\t\tbool aop_pre_off = hakios_aop_send("{class: image, res: load_state, name: modem, val: off}");\n'
    '\t\t\tsay("mpss-m1:   boot #%u: AOP pre load_state=off=%s\\n", attempt, aop_pre_off ? "OK" : "FAIL");\n'
    '\t\t\tsleep_ms(attempt == 0U ? 200 : 400);\n'
    '\t\t}\n'
    '\t\taop_on = hakios_aop_send("{class: image, res: load_state, name: modem, val: on}");\n'
    '\t\tsay("mpss-m1:   boot #%u: AOP load_state=on=%s\\n", attempt, aop_on ? "OK" : "FAIL");\n'
    '\t\tif (aop_on) {\n'
    '\t\t\tsleep_ms(300);\n'
    '\t\t}\n'
)

MODEM_DECL_OLD = '#include <machine/machine_routines.h>\n'
MODEM_DECL_NEW = (
    '#include <machine/machine_routines.h>\n'
    '\n'
    '/* Wave 27: cellular data session (en1 + auto-dial helpers). */\n'
    'extern bool hakios_bb_qmux_radio_ready_read(uint32_t *reg_state, uint32_t *srv_status, int32_t *dms_op);\n'
    'extern void redwood_cell_attach(void);\n'
    'extern void redwood_cell_session(bool up, uint32_t address, uint32_t mask, uint32_t gateway,\n'
    '    uint32_t dns1, uint32_t dns2, uint32_t mtu);\n'
'extern void redwood_cell_stats(void);\n'
)

MODEM_BINDSUB_OLD = '#define QMI_WDS_BIND_MUX_DATA_PORT     0x00A2U\n'
MODEM_BINDSUB_NEW = (
    '#define QMI_WDS_BIND_MUX_DATA_PORT     0x00A2U\n'
    '#define QMI_WDS_BIND_SUBSCRIPTION      0x00AFU\n'
)

MODEM_ENUM_OLD = '\tMPSS_SMOKE_STOPPING,\n\tMPSS_SMOKE_ERR,\n};\n'
MODEM_ENUM_NEW = (
    '\tMPSS_SMOKE_STOPPING,\n'
    '\tMPSS_SMOKE_ERR,\n'
    '\tMPSS_SMOKE_BINDSUB_SENT,\n'
    '\tMPSS_SMOKE_START_RETRY,\n'
    '};\n'
)

MODEM_NAME_OLD = '\tcase MPSS_SMOKE_ERR:          return "err";\n\tdefault:                      return "unknown";\n'
MODEM_NAME_NEW = (
    '\tcase MPSS_SMOKE_ERR:          return "err";\n'
    '\tcase MPSS_SMOKE_BINDSUB_SENT: return "bindsub_sent";\n'
    '\tcase MPSS_SMOKE_START_RETRY:  return "start_retry";\n'
    '\tdefault:                      return "unknown";\n'
)

MODEM_CTX_OLD = (
    '\tuint32_t                 smoke_wda_req_agg;\n'
    '\tbool                     smoke_wda_fallback;\n'
    '\tbool                     smoke_pdp_owned;\n'
)
MODEM_CTX_NEW = (
    '\tuint32_t                 smoke_wda_req_agg;\n'
    '\tbool                     smoke_wda_fallback;\n'
    '\tbool                     smoke_pdp_owned;\n'
    '\tuint32_t                 smoke_apn_idx;\n'
    '\tuint32_t                 smoke_start_retries;\n'
'\tuint64_t                 smoke_down_ms;\n'
)

# Encoders inserted before mpss_m4_wds_encode_stop_net.
MODEM_ENC_OLD = (
    'static bool\n'
    'mpss_m4_wds_encode_stop_net(uint32_t pkt_handle, uint8_t *out, uint32_t cap, uint32_t *len_out)\n'
)
MODEM_ENC_NEW = (
    '/* Wave 27: WDS Bind Subscription (0x00AF), primary subscription = 1. */\n'
    'static bool\n'
    'mpss_m4_wds_encode_bind_subscription(uint8_t *out, uint32_t cap, uint32_t *len_out)\n'
    '{\n'
    '\tuint32_t pos = 7U;\n'
    '\tuint8_t sub[4];\n'
    '\n'
    '\tif (out == NULL || len_out == NULL || cap < 16U) {\n'
    '\t\treturn false;\n'
    '\t}\n'
    '\tm4_wr_le32(sub, 1U);\n'
    '\tif (!m1_tlv_put(out, cap, &pos, 0x01U, sub, 4U)) {\n'
    '\t\treturn false;\n'
    '\t}\n'
    '\t*len_out = pos;\n'
    '\treturn true;\n'
    '}\n'
    '\n'
    '/* Wave 27: WDS Start Network Interface with optional named APN + HyperOS TLVs. */\n'
    'static bool\n'
    'mpss_m4_wds_encode_start_net_apn(uint8_t ip_fam, const char *apn, bool named,\n'
    '    uint8_t *out, uint32_t cap, uint32_t *len_out)\n'
    '{\n'
    '\tuint32_t pos = 7U;\n'
    '\tuint8_t one = 0U;\n'
    '\n'
    '\tif (out == NULL || len_out == NULL || cap < 32U) {\n'
    '\t\treturn false;\n'
    '\t}\n'
    '\tif (!m1_tlv_put(out, cap, &pos, 0x19U, &ip_fam, 1U)) {\n'
    '\t\treturn false;\n'
    '\t}\n'
    '\tif (named && apn != NULL && apn[0] != \'\\0\') {\n'
    '\t\tsize_t n = strlen(apn);\n'
    '\t\tif (n > 64U || pos + 3U + n + 24U > cap) {\n'
    '\t\t\treturn false;\n'
    '\t\t}\n'
    '\t\tif (!m1_tlv_put(out, cap, &pos, 0x14U, (const uint8_t *)apn, (uint32_t)n)) {\n'
    '\t\t\treturn false;\n'
    '\t\t}\n'
    '\t\tone = 0U;\n'
    '\t\tif (!m1_tlv_put(out, cap, &pos, 0x16U, &one, 1U)) {\n'
    '\t\t\treturn false;\n'
    '\t\t}\n'
    '\t\tone = 1U;\n'
    '\t\tif (!m1_tlv_put(out, cap, &pos, 0x35U, &one, 1U) ||\n'
    '\t\t    !m1_tlv_put(out, cap, &pos, 0x39U, &one, 1U) ||\n'
    '\t\t    !m1_tlv_put(out, cap, &pos, 0x3cU, &one, 1U)) {\n'
    '\t\t\treturn false;\n'
    '\t\t}\n'
    '\t}\n'
    '\t*len_out = pos;\n'
    '\treturn true;\n'
    '}\n'
    '\n'
    'static bool\n'
    'mpss_m4_wds_encode_stop_net(uint32_t pkt_handle, uint8_t *out, uint32_t cap, uint32_t *len_out)\n'
)

# Auto-dial helpers + START sender, inserted before mpss_m4_smoke_handle_wds_rx.
MODEM_AUTO_OLD = (
    'static void\n'
    'mpss_m4_smoke_handle_wds_rx(struct mpss_m1_ctx *ctx, uint8_t flags,\n'
)
MODEM_AUTO_NEW = (
    '/* ---- Wave 27: automatic cellular data session (0x00AF + 0x0020 + APN retry) ---- */\n'
    '#define MPSS_CELL_APN_MAX 6U\n'
    'static const char *const k_mpss_cell_apns[MPSS_CELL_APN_MAX] = {\n'
    '\t"cbnet", "cmnet", "3gnet", "ctnet", "cmiot", "internet"\n'
    '};\n'
    '\n'
    'static bool\n'
    'mpss_cell_auto_enabled(void)\n'
    '{\n'
    '\tstatic int cached = -1;\n'
    '\tif (cached < 0) {\n'
    '\t\tuint32_t v = 1U;\n'
    '\t\tif (!PE_parse_boot_argn("dada_cell_auto", &v, sizeof(v))) {\n'
    '\t\t\tv = 1U;\n'
    '\t\t}\n'
    '\t\tcached = (v != 0U) ? 1 : 0;\n'
    '\t}\n'
    '\treturn cached != 0;\n'
    '}\n'
    '\n'
    '/* idx 0 = default profile (not named); 1..N = APN list; NULL = no more candidates. */\n'
    'static const char *\n'
    'mpss_cell_apn_for(uint32_t idx, bool *named)\n'
    '{\n'
    '\tstatic char override_apn[40];\n'
    '\n'
    '\tif (named != NULL) {\n'
    '\t\t*named = false;\n'
    '\t}\n'
    '\tif (override_apn[0] == \'\\0\') {\n'
    '\t\t(void)PE_parse_boot_argn("dada_apn", override_apn, sizeof(override_apn));\n'
    '\t}\n'
    '\tif (override_apn[0] != \'\\0\') {\n'
    '\t\tif (idx == 0U) {\n'
    '\t\t\tif (named != NULL) {\n'
    '\t\t\t\t*named = true;\n'
    '\t\t\t}\n'
    '\t\t\treturn override_apn;\n'
    '\t\t}\n'
    '\t\treturn NULL;\n'
    '\t}\n'
    '\tif (idx == 0U) {\n'
    '\t\treturn NULL;\n'
    '\t}\n'
    '\tif (named != NULL) {\n'
    '\t\t*named = true;\n'
    '\t}\n'
    '\treturn k_mpss_cell_apns[(idx - 1U) % MPSS_CELL_APN_MAX];\n'
    '}\n'
    '\n'
    'static bool\n'
    'mpss_cell_auto_ready(struct mpss_m1_ctx *ctx)\n'
    '{\n'
    '\tuint32_t reg = 0U, srv = 0U;\n'
    '\tint32_t dms = -1;\n'
    '\n'
    '\tif (ctx == NULL || !ctx->gl.open || ctx->gl.broken || !ctx->bb_bridge_active ||\n'
    '\t    !ctx->bb_ready_gate.published || !ctx->ipa_hw_started) {\n'
    '\t\treturn false;\n'
    '\t}\n'
    '\tif (!mpss_m4_ipa_is_data_ready(ctx) || !ctx->dpm_opened ||\n'
    '\t    !ctx->wda_found || !ctx->wds_found) {\n'
    '\t\treturn false;\n'
    '\t}\n'
    '\thakios_bb_qmux_radio_ready_read(&reg, &srv, &dms);\n'
    '\tif (reg == 1U && srv == 2U && dms == (int32_t)QMI_DMS_OP_ONLINE) {\n'
    '\t\treturn true;\n'
    '\t}\n'
    '\tif (ctx->m2.nas.serving_ok && (ctx->m2.nas.ps_attach == 1U || ctx->m2.nas.reg_state == 1U)) {\n'
    '\t\treturn true;\n'
    '\t}\n'
    '\treturn false;\n'
    '}\n'
    '\n'
    'static void\n'
    'mpss_m4_smoke_send_start(struct mpss_m1_ctx *ctx, uint64_t now)\n'
    '{\n'
    '\tuint8_t pkt[160];\n'
    '\tuint32_t plen = 0U;\n'
    '\tbool named = false;\n'
    '\tconst char *apn = mpss_cell_apn_for(ctx->smoke_apn_idx, &named);\n'
    '\n'
    '\tif (!mpss_m4_wds_encode_start_net_apn(4U, apn, named, pkt, (uint32_t)sizeof(pkt), &plen)) {\n'
    '\t\tmpss_m4_smoke_fail(ctx, -EINVAL, "start_encode");\n'
    '\t\treturn;\n'
    '\t}\n'
    '\tuint16_t txn = dada_cellular_next_txn(ctx);\n'
    '\tint rc = m1_send_qmi(m1_cb_qmi_tx, ctx, QRTR_LOCAL_PORT_WDS, ctx->wds_node, ctx->wds_port,\n'
    '\t    QMI_FLAG_REQ, txn, QMI_WDS_START_NETWORK, pkt, plen);\n'
    '\tif (rc != 0) {\n'
    '\t\tmpss_m4_smoke_fail(ctx, -rc, "start_tx");\n'
    '\t\treturn;\n'
    '\t}\n'
    '\tctx->smoke.state = MPSS_SMOKE_START_SENT;\n'
    '\tctx->smoke_state_ms = now;\n'
    '\tsay("mpss-ipa:  smoke TX WDS_START_NETWORK_INTERFACE (IPv4 %s idx=%u apn=%s)\\n",\n'
    '\t    named ? "named" : "default-profile", ctx->smoke_apn_idx,\n'
    '\t    (named && apn != NULL) ? apn : "-");\n'
    '\tmpss_m4_smoke_sync_stats(ctx);\n'
    '}\n'
    '\n'
    'static void\n'
    'mpss_m4_smoke_handle_wds_rx(struct mpss_m1_ctx *ctx, uint8_t flags,\n'
)

# BIND_MUX rsp -> send 0x00AF before SET_IP_FAMILY.
MODEM_BIND_OLD = (
    '\t\tif (!mpss_m4_wds_encode_set_ip_family(4U, pkt, (uint32_t)sizeof(pkt), &plen)) {\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -EINVAL, "ipfam_encode");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tint rc = m1_send_qmi(m1_cb_qmi_tx, ctx, QRTR_LOCAL_PORT_WDS, ctx->wds_node, ctx->wds_port,\n'
    '\t\t    QMI_FLAG_REQ, dada_cellular_next_txn(ctx), QMI_WDS_SET_IP_FAMILY, pkt, plen);\n'
    '\t\tif (rc != 0) {\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -rc, "ipfam_tx");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tctx->smoke.state = MPSS_SMOKE_IPFAM_SENT;\n'
    '\t\tctx->smoke_state_ms = now;\n'
    '\t\tmpss_m4_smoke_sync_stats(ctx);\n'
    '\t\treturn;\n'
    '\t}\n'
)
MODEM_BIND_NEW = (
    '\t\tif (!mpss_m4_wds_encode_bind_subscription(pkt, (uint32_t)sizeof(pkt), &plen)) {\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -EINVAL, "bindsub_encode");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\t{\n'
    '\t\t\tint brc = m1_send_qmi(m1_cb_qmi_tx, ctx, QRTR_LOCAL_PORT_WDS, ctx->wds_node,\n'
    '\t\t\t    ctx->wds_port, QMI_FLAG_REQ, dada_cellular_next_txn(ctx),\n'
    '\t\t\t    QMI_WDS_BIND_SUBSCRIPTION, pkt, plen);\n'
    '\t\t\tif (brc != 0) {\n'
    '\t\t\t\tmpss_m4_smoke_fail(ctx, -brc, "bindsub_tx");\n'
    '\t\t\t\treturn;\n'
    '\t\t\t}\n'
    '\t\t}\n'
    '\t\tctx->smoke.state = MPSS_SMOKE_BINDSUB_SENT;\n'
    '\t\tctx->smoke_state_ms = now;\n'
    '\t\tsay("mpss-ipa:  smoke TX WDS_BIND_SUBSCRIPTION (primary=1)\\n");\n'
    '\t\tmpss_m4_smoke_sync_stats(ctx);\n'
    '\t\treturn;\n'
    '\t}\n'
    '\n'
    '\tif (msg_id == QMI_WDS_BIND_SUBSCRIPTION && ctx->smoke.state == MPSS_SMOKE_BINDSUB_SENT) {\n'
    '\t\tbool ok = m2_validate_tlv_stream(tlvs, tlv_len, true, &res, &err);\n'
    '\t\tsay("mpss-ipa:  smoke RX WDS_BIND_SUBSCRIPTION rsp: ok=%u res=%u err=%u\\n",\n'
    '\t\t    ok ? 1U : 0U, (unsigned)res, (unsigned)err);\n'
    '\t\tif (!ok) {\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, (int32_t)(err != 0U ? err : res), "bindsub_rsp");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tif (!mpss_m4_wds_encode_set_ip_family(4U, pkt, (uint32_t)sizeof(pkt), &plen)) {\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -EINVAL, "ipfam_encode");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tint rc = m1_send_qmi(m1_cb_qmi_tx, ctx, QRTR_LOCAL_PORT_WDS, ctx->wds_node, ctx->wds_port,\n'
    '\t\t    QMI_FLAG_REQ, dada_cellular_next_txn(ctx), QMI_WDS_SET_IP_FAMILY, pkt, plen);\n'
    '\t\tif (rc != 0) {\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -rc, "ipfam_tx");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tctx->smoke.state = MPSS_SMOKE_IPFAM_SENT;\n'
    '\t\tctx->smoke_state_ms = now;\n'
    '\t\tmpss_m4_smoke_sync_stats(ctx);\n'
    '\t\treturn;\n'
    '\t}\n'
)

# SET_IP_FAMILY rsp -> send START through the APN-aware helper.
MODEM_START_SEND_OLD = (
    '\t\tif (!mpss_m4_wds_encode_start_net(4U, pkt, (uint32_t)sizeof(pkt), &plen)) {\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -EINVAL, "start_encode");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tint rc = m1_send_qmi(m1_cb_qmi_tx, ctx, QRTR_LOCAL_PORT_WDS, ctx->wds_node, ctx->wds_port,\n'
    '\t\t    QMI_FLAG_REQ, dada_cellular_next_txn(ctx), QMI_WDS_START_NETWORK, pkt, plen);\n'
    '\t\tif (rc != 0) {\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -rc, "start_tx");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tif (ctx->dada_cellular) {\n'
    '\t\t\tctx->dada_cellular_start_pending = true;\n'
    '\t\t}\n'
    '\t\tctx->smoke.state = MPSS_SMOKE_START_SENT;\n'
    '\t\tctx->smoke_state_ms = now;\n'
    '\t\tsay("mpss-ipa:  smoke TX WDS_START_NETWORK_INTERFACE (IPv4 default PDN)\\n");\n'
    '\t\tmpss_m4_smoke_sync_stats(ctx);\n'
    '\t\treturn;\n'
)
MODEM_START_SEND_NEW = (
    '\t\tmpss_m4_smoke_send_start(ctx, now);\n'
    '\t\treturn;\n'
)

# START rsp failure -> try next APN candidate.
MODEM_START_RSP_OLD = (
    '\t\tif (!ok) {\n'
    '\t\t\tif (ctx->dada_cellular) {\n'
    '\t\t\t\tuint16_t result = 0U, status = 0U;\n'
    '\t\t\t\t(void)m2_validate_tlv_stream(tlvs, tlv_len, true, &result, &status);\n'
    '\t\t\t\tif (result != 0U && status != 0U) {\n'
    '\t\t\t\t\tctx->dada_cellular_start_pending = false;\n'
    '\t\t\t\t}\n'
    '\t\t\t}\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, (int32_t)(err != 0U ? err : res), "start_rsp");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tif (ctx->dada_cellular && hdl == 0U) {\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -ENXIO, "dada_cellular_no_handle");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tctx->smoke.pkt_handle = hdl;\n'
)
MODEM_START_RSP_NEW = (
    '\t\tif (!ok) {\n'
    '\t\t\tuint32_t next_idx = ctx->smoke_apn_idx + 1U;\n'
    '\t\t\tbool next_named = false;\n'
    '\t\t\tconst char *next_apn = mpss_cell_apn_for(next_idx, &next_named);\n'
    '\t\t\tif (next_apn != NULL) {\n'
    '\t\t\t\tctx->smoke_apn_idx = next_idx;\n'
    '\t\t\t\tctx->smoke.state = MPSS_SMOKE_START_RETRY;\n'
    '\t\t\t\tctx->smoke_state_ms = now;\n'
    '\t\t\t\tsay("mpss-ipa:  smoke WDS_START refused (res=%u err=%u cer=%u) -> retry idx=%u\\n",\n'
    '\t\t\t\t    (unsigned)res, (unsigned)err, (unsigned)cer, next_idx);\n'
    '\t\t\t\tmpss_m4_smoke_sync_stats(ctx);\n'
    '\t\t\t\treturn;\n'
    '\t\t\t}\n'
    '\t\t\tif (ctx->dada_cellular) {\n'
    '\t\t\t\tuint16_t result = 0U, status = 0U;\n'
    '\t\t\t\t(void)m2_validate_tlv_stream(tlvs, tlv_len, true, &result, &status);\n'
    '\t\t\t\tif (result != 0U && status != 0U) {\n'
    '\t\t\t\t\tctx->dada_cellular_start_pending = false;\n'
    '\t\t\t\t}\n'
    '\t\t\t}\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, (int32_t)(err != 0U ? err : res), "start_rsp");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tif (ctx->dada_cellular && hdl == 0U) {\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -ENXIO, "dada_cellular_no_handle");\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t\tctx->smoke.pkt_handle = hdl;\n'
)

# GETSET rsp -> bring en1 up with the session settings.
MODEM_UP_OLD = (
    '\t\tctx->smoke_pdp_owned = true;\n'
    '\t\tm1_ipa_pdp_cb(NULL, 1U, 4U, true, mtu);\n'
    '\t\tm1_ipa_sync_pdp_state(ctx);\n'
    '\t\tmpss_m4_smoke_sync_stats(ctx);\n'
)
MODEM_UP_NEW = (
    '\t\tctx->smoke_pdp_owned = true;\n'
    '\t\tctx->smoke_down_ms = 0ULL;\n'
    '\t\tm1_ipa_pdp_cb(NULL, 1U, 4U, true, mtu);\n'
    '\t\tm1_ipa_sync_pdp_state(ctx);\n'
    '\t\tredwood_cell_attach();\n'
    '\t\tredwood_cell_session(true, ctx->smoke.v4_ip, ctx->smoke.v4_mask,\n'
    '\t\t    ctx->smoke.v4_gw, ctx->smoke.v4_dns1, ctx->smoke.v4_dns2, mtu);\n'
    '\t\tmpss_m4_smoke_sync_stats(ctx);\n'
)

# WDS disconnect indication -> take en1 down.
MODEM_DISC_OLD = (
    '\t\t\tif (ctx->smoke_pdp_owned) {\n'
    '\t\t\t\tctx->smoke_pdp_owned = false;\n'
    '\t\t\t\tm1_ipa_pdp_cb(NULL, 1U, 4U, false, 0U);\n'
    '\t\t\t\tm1_ipa_sync_pdp_state(ctx);\n'
    '\t\t\t}\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -ENETDOWN, "wds_disconnected");\n'
)
MODEM_DISC_NEW = (
    '\t\t\tif (ctx->smoke_pdp_owned) {\n'
    '\t\t\t\tctx->smoke_pdp_owned = false;\n'
    '\t\t\t\tm1_ipa_pdp_cb(NULL, 1U, 4U, false, 0U);\n'
    '\t\t\t\tm1_ipa_sync_pdp_state(ctx);\n'
    '\t\t\t}\n'
    '\t\t\tredwood_cell_session(false, 0U, 0U, 0U, 0U, 0U, 0U);\n'
    '\t\t\tmpss_m4_smoke_fail(ctx, -ENETDOWN, "wds_disconnected");\n'
)

# stop() -> take en1 down too.
MODEM_STOP_OLD = (
    '\tif (ctx->smoke_pdp_owned) {\n'
    '\t\tctx->smoke_pdp_owned = false;\n'
    '\t\tm1_ipa_pdp_cb(NULL, 1U, 4U, false, 0U);\n'
    '\t\tif (ctx->ipa_hw_started) {\n'
    '\t\t\tm1_ipa_sync_pdp_state(ctx);\n'
    '\t\t}\n'
    '\t}\n'
)
MODEM_STOP_NEW = (
    '\tif (ctx->smoke_pdp_owned) {\n'
    '\t\tctx->smoke_pdp_owned = false;\n'
    '\t\tm1_ipa_pdp_cb(NULL, 1U, 4U, false, 0U);\n'
    '\t\tif (ctx->ipa_hw_started) {\n'
    '\t\t\tm1_ipa_sync_pdp_state(ctx);\n'
    '\t\t}\n'
    '\t}\n'
    '\tredwood_cell_session(false, 0U, 0U, 0U, 0U, 0U, 0U);\n'
)

# step(): auto trigger when req == 0.
MODEM_STEP_OLD = (
    '\tuint32_t req = __atomic_load_n(&mpss_ipa_smoke_req, __ATOMIC_ACQUIRE);\n'
    '\n'
    '\tif (req == 0U) {\n'
    '\t\tif (ctx->smoke.state != MPSS_SMOKE_IDLE) {\n'
    '\t\t\tmpss_m4_smoke_stop(ctx, true, false);\n'
    '\t\t}\n'
    '\t\treturn;\n'
    '\t}\n'
)
MODEM_STEP_NEW = (
    '\tuint32_t req = __atomic_load_n(&mpss_ipa_smoke_req, __ATOMIC_ACQUIRE);\n'
    '\n'
    '\t{\n'
    '\t\tstatic uint64_t cell_stats_ms;\n'
    '\t\tif (now >= cell_stats_ms + 5000ULL) {\n'
    '\t\t\tcell_stats_ms = now;\n'
    '\t\t\tredwood_cell_stats();\n'
    '\t\t}\n'
    '\t}\n'
    '\tif (req == 0U) {\n'
    '\t\tif (ctx->smoke.state != MPSS_SMOKE_IDLE) {\n'
    '\t\t\tmpss_m4_smoke_stop(ctx, true, false);\n'
    '\t\t}\n'
    '\t\tif (mpss_cell_auto_enabled() && mpss_cell_auto_ready(ctx)) {\n'
    '\t\t\t__atomic_store_n(&mpss_ipa_smoke_req, 1U, __ATOMIC_RELEASE);\n'
    '\t\t\tsay("mpss-ipa:  smoke AUTO trigger (registered + IPA DATA_READY + DPM/WDA/WDS)\\n");\n'
    '\t\t\tmpss_m1_wake();\n'
    '\t\t\treq = 1U;\n'
    '\t\t} else {\n'
    '\t\t\treturn;\n'
    '\t\t}\n'
    '\t}\n'
)

# step(): ERR -> bounded auto retry.
MODEM_ERR_OLD = (
    '\tif (ctx->smoke.state == MPSS_SMOKE_UP || ctx->smoke.state == MPSS_SMOKE_ERR) {\n'
    '\t\treturn;\n'
    '\t}\n'
)
MODEM_ERR_NEW = (
    '\tif (ctx->smoke.state == MPSS_SMOKE_UP) {\n'
    '\t\tuint32_t wreg = 0U, wsrv = 0U;\n'
    '\t\tint32_t wdms = -1;\n'
    '\t\tbool pdp_down = false;\n'
    '\t\thakios_bb_qmux_radio_ready_read(&wreg, &wsrv, &wdms);\n'
    '\t\tif (now > ctx->smoke_state_ms + 5000ULL && (ctx->ipa_applied_v4 & 1U) == 0U) {\n'
    '\t\t\tpdp_down = true;\n'
    '\t\t}\n'
    '\t\tif (pdp_down || (wdms >= 0 && wdms != (int32_t)QMI_DMS_OP_ONLINE)) {\n'
    '\t\t\tif (ctx->smoke_down_ms == 0ULL) {\n'
    '\t\t\t\tctx->smoke_down_ms = now;\n'
    '\t\t\t\tsay("mpss-ipa:  smoke session lost (pdp_down=%u dms=%d) -> watch\\n",\n'
    '\t\t\t\t    pdp_down ? 1U : 0U, wdms);\n'
    '\t\t\t}\n'
    '\t\t\tif (mpss_m4_smoke_timed_out(now, ctx->smoke_down_ms, 3000ULL) &&\n'
    '\t\t\t    mpss_cell_auto_enabled()) {\n'
    '\t\t\t\tctx->smoke_down_ms = 0ULL;\n'
    '\t\t\t\tctx->smoke_start_retries = 0U;\n'
    '\t\t\t\tsay("mpss-ipa:  smoke RE-DIAL after session loss (dms=%d)\\n", wdms);\n'
    '\t\t\t\tmpss_m4_smoke_stop(ctx, true, true);\n'
    '\t\t\t\treturn;\n'
    '\t\t\t}\n'
    '\t\t} else {\n'
    '\t\t\tctx->smoke_down_ms = 0ULL;\n'
    '\t\t}\n'
    '\t}\n'
    '\tif (ctx->smoke.state == MPSS_SMOKE_UP || ctx->smoke.state == MPSS_SMOKE_ERR) {\n'
    '\t\tif (ctx->smoke.state == MPSS_SMOKE_ERR && mpss_cell_auto_enabled() &&\n'
    '\t\t    ctx->smoke_start_retries < 3U &&\n'
    '\t\t    mpss_m4_smoke_timed_out(now, ctx->smoke_state_ms, 15000ULL)) {\n'
    '\t\t\tctx->smoke_start_retries++;\n'
    '\t\t\tmemset(&ctx->smoke, 0, sizeof(ctx->smoke));\n'
    '\t\t\tctx->smoke.state = MPSS_SMOKE_IDLE;\n'
    '\t\t\tctx->smoke.dms_op = ctx->qmi.dms_op_mode;\n'
    '\t\t\tctx->smoke_state_ms = now;\n'
    '\t\t\tctx->smoke_apn_idx = 0U;\n'
    '\t\t\t__atomic_store_n(&mpss_ipa_smoke_req, 1U, __ATOMIC_RELEASE);\n'
    '\t\t\tsay("mpss-ipa:  smoke AUTO retry %u/3 after error\\n", ctx->smoke_start_retries);\n'
    '\t\t}\n'
    '\t\treturn;\n'
    '\t}\n'
)

# step(): IDLE init resets APN index.
MODEM_IDLE_OLD = (
    '\tif (ctx->smoke.state == MPSS_SMOKE_IDLE) {\n'
    '\t\tmemset(&ctx->smoke, 0, sizeof(ctx->smoke));\n'
    '\t\tctx->smoke.state = MPSS_SMOKE_WAIT_IPA;\n'
    '\t\tctx->smoke.dms_op = ctx->qmi.dms_op_mode;\n'
    '\t\tctx->smoke_state_ms = now;\n'
    '\t\tctx->smoke_net_poll_ms = 0ULL;\n'
    '\t\tctx->smoke_wda_req_agg = 0U;\n'
    '\t\tctx->smoke_wda_fallback = false;\n'
)
MODEM_IDLE_NEW = (
    '\tif (ctx->smoke.state == MPSS_SMOKE_IDLE) {\n'
    '\t\tmemset(&ctx->smoke, 0, sizeof(ctx->smoke));\n'
    '\t\tctx->smoke.state = MPSS_SMOKE_WAIT_IPA;\n'
    '\t\tctx->smoke.dms_op = ctx->qmi.dms_op_mode;\n'
    '\t\tctx->smoke_state_ms = now;\n'
    '\t\tctx->smoke_net_poll_ms = 0ULL;\n'
    '\t\tctx->smoke_wda_req_agg = 0U;\n'
    '\t\tctx->smoke_wda_fallback = false;\n'
    '\t\tctx->smoke_apn_idx = 0U;\n'
)

# step(): WAIT_NET uses lockless radio observation when the CommCenter bridge owns QMI.
MODEM_WAITNET_OLD = (
    '\tif (ctx->smoke.state == MPSS_SMOKE_WAIT_NET) {\n'
    '\t\tuint64_t elapsed = (now >= ctx->smoke_state_ms) ? (now - ctx->smoke_state_ms) : 0ULL;\n'
    '\t\tenum mpss_m4_net_action net_act = mpss_m4_smoke_net_eval(\n'
)
MODEM_WAITNET_NEW = (
    '\tif (ctx->smoke.state == MPSS_SMOKE_WAIT_NET) {\n'
    '\t\tuint64_t elapsed = (now >= ctx->smoke_state_ms) ? (now - ctx->smoke_state_ms) : 0ULL;\n'
    '\t\tif (ctx->bb_bridge_active) {\n'
    '\t\t\tuint32_t oreg = 0U, osrv = 0U;\n'
    '\t\t\tint32_t odms = -1;\n'
    '\t\t\thakios_bb_qmux_radio_ready_read(&oreg, &osrv, &odms);\n'
    '\t\t\tif (oreg == 1U && osrv == 2U && odms == (int32_t)QMI_DMS_OP_ONLINE) {\n'
    '\t\t\t\tsay("mpss-ipa:  smoke NET ready (radio obs reg=%u srv=%u dms=%d) -> WDA_GET\\n",\n'
    '\t\t\t\t    oreg, osrv, odms);\n'
    '\t\t\t\tmpss_m4_smoke_send_wda_get(ctx, now);\n'
    '\t\t\t\treturn;\n'
    '\t\t\t}\n'
    '\t\t}\n'
    '\t\tenum mpss_m4_net_action net_act = mpss_m4_smoke_net_eval(\n'
)

# step(): START_RETRY timer before the in-flight timeout guard.
MODEM_TAIL_OLD = (
    '\t/* In-flight WDA/WDS QMI transaction timeout guard (unsigned-underflow safe!) */\n'
    '\tif (mpss_m4_smoke_timed_out(now, ctx->smoke_state_ms, 15000ULL)) {\n'
    '\t\tmpss_m4_smoke_fail(ctx, -ETIMEDOUT, mpss_m4_smoke_state_name(ctx->smoke.state));\n'
    '\t}\n'
)
MODEM_TAIL_NEW = (
    '\tif (ctx->smoke.state == MPSS_SMOKE_START_RETRY) {\n'
    '\t\tif (mpss_m4_smoke_timed_out(now, ctx->smoke_state_ms, 3000ULL)) {\n'
    '\t\t\tmpss_m4_smoke_send_start(ctx, now);\n'
    '\t\t}\n'
    '\t\treturn;\n'
    '\t}\n'
    '\t/* In-flight WDA/WDS QMI transaction timeout guard (unsigned-underflow safe!) */\n'
    '\tif (mpss_m4_smoke_timed_out(now, ctx->smoke_state_ms, 15000ULL)) {\n'
    '\t\tmpss_m4_smoke_fail(ctx, -ETIMEDOUT, mpss_m4_smoke_state_name(ctx->smoke.state));\n'
    '\t}\n'
)

# SSR/reset path: reset smoke state so auto-dial can run again after a restart.
MODEM_RESET_OLD = (
    '\t\tmemset(&ctx->smoke_wda_get_fmt, 0, sizeof(ctx->smoke_wda_get_fmt));\n'
    '\t\tmemset(&ctx->bb_ready_gate, 0, sizeof(ctx->bb_ready_gate));\n'
)
MODEM_RESET_NEW = (
    '\t\tmemset(&ctx->smoke, 0, sizeof(ctx->smoke));\n'
    '\t\tctx->smoke.state = MPSS_SMOKE_IDLE;\n'
    '\t\tctx->smoke.dms_op = -1;\n'
    '\t\tctx->smoke_apn_idx = 0U;\n'
    '\t\tctx->smoke_state_ms = 0ULL;\n'
    '\t\tctx->smoke_pdp_owned = false;\n'
    '\t\tctx->smoke_txn = 0U;\n'
    '\t\tmemset(&ctx->smoke_wda_get_fmt, 0, sizeof(ctx->smoke_wda_get_fmt));\n'
    '\t\tmemset(&ctx->bb_ready_gate, 0, sizeof(ctx->bb_ready_gate));\n'
)


def apply_modem(source, replace_once, *, mux=1):
    source = replace_once(source, MODEM_DECL_OLD, MODEM_DECL_NEW)
    source = replace_once(source, MODEM_AOP_OLD, MODEM_AOP_NEW)
    source = replace_once(source, MODEM_BINDSUB_OLD, MODEM_BINDSUB_NEW)
    source = replace_once(source, MODEM_ENUM_OLD, MODEM_ENUM_NEW)
    source = replace_once(source, MODEM_NAME_OLD, MODEM_NAME_NEW)
    source = replace_once(source, MODEM_CTX_OLD, MODEM_CTX_NEW)
    source = replace_once(source, MODEM_ENC_OLD, MODEM_ENC_NEW)
    source = replace_once(source, MODEM_AUTO_OLD, MODEM_AUTO_NEW)
    source = replace_once(source, MODEM_BIND_OLD, MODEM_BIND_NEW)
    source = replace_once(source, MODEM_START_SEND_OLD, MODEM_START_SEND_NEW)
    source = replace_once(source, MODEM_START_RSP_OLD, MODEM_START_RSP_NEW)
    # Use the same QMAP endpoint for WDS, the IPA ownership bit and en1.
    # CommCenter may independently disconnect or block its other interfaces.
    if mux != 1:
        source = replace_once(source, 'i == 0U && ctx->smoke_pdp_owned',
                              f'i == {mux - 1}U && ctx->smoke_pdp_owned')
        source = replace_once(source, '1U, pkt, (uint32_t)sizeof(pkt), &plen)) {\n'
                              '\t\tmpss_m4_smoke_fail(ctx, -EINVAL, "bind_encode");',
                              f'{mux}U, pkt, (uint32_t)sizeof(pkt), &plen)) {{\n'
                              '\t\tmpss_m4_smoke_fail(ctx, -EINVAL, "bind_encode");')
        source = replace_once(source, 'mux=1 qmap=v%u', f'mux={mux} qmap=v%u')
    for original, updated in ((MODEM_UP_OLD, MODEM_UP_NEW), (MODEM_DISC_OLD, MODEM_DISC_NEW),
                              (MODEM_STOP_OLD, MODEM_STOP_NEW)):
        updated = replace_once(updated, 'm1_ipa_pdp_cb(NULL, 1U,', f'm1_ipa_pdp_cb(NULL, {mux}U,')
        source = replace_once(source, original, updated)
    source = replace_once(source, MODEM_STEP_OLD, MODEM_STEP_NEW)
    link_check = replace_once(MODEM_ERR_NEW, 'ctx->ipa_applied_v4 & 1U',
                              f'ctx->ipa_applied_v4 & {1 << (mux - 1)}U')
    source = replace_once(source, MODEM_ERR_OLD, link_check)
    source = replace_once(source, MODEM_IDLE_OLD, MODEM_IDLE_NEW)
    source = replace_once(source, MODEM_WAITNET_OLD, MODEM_WAITNET_NEW)
    source = replace_once(source, MODEM_TAIL_OLD, MODEM_TAIL_NEW)
    source = replace_once(source, MODEM_RESET_OLD, MODEM_RESET_NEW)
    return source


# ---------------------------------------------------------------------------------------------
# redwood_net.c
# ---------------------------------------------------------------------------------------------

NET_INC_OLD = '#include <sys/redwood_sta.h>\n'
NET_INC_NEW = (
    '#include <sys/redwood_sta.h>\n'
    '#include <sys/hakios_ipa_v55.h>\n'
    '#include <net/route.h>\n'
    '#include <netinet/in_var.h>\n'
    'extern int rtrequest(int, struct sockaddr *, struct sockaddr *, struct sockaddr *, int, struct rtentry **);\n'
    'extern void rtfree(struct rtentry *);\n'
    'extern void redwood_cell_attach(void);\n'
)

NET_TAIL_OLD = (
    'void\n'
    'redwood_net_init(void)\n'
    '{\n'
    '\tPE_parse_boot_argn("net_trace", &net_trace, sizeof(net_trace));\n'
    '\tPE_parse_boot_argn("net_names", &net_names, sizeof(net_names));\n'
    '\tredwood_virtio_net_init();\n'
    '}\n'
)

NET_TAIL_NEW = (
    'void\n'
    'redwood_net_init(void)\n'
    '{\n'
    '\tPE_parse_boot_argn("net_trace", &net_trace, sizeof(net_trace));\n'
    '\tPE_parse_boot_argn("net_names", &net_names, sizeof(net_names));\n'
    '\tredwood_virtio_net_init();\n'
    '\tredwood_cell_attach();\n'
    '}\n'
) + r'''
/* ---- Wave 27: en1, the modem's IPv4 data session (QMAP mux 1) as an Ethernet interface ----
 * Modelled on ios-hyper's cell.c: the interface looks like a USB Ethernet adapter to configd,
 * which runs DHCP on it. ARP for any address and DHCP are answered in the kernel from the WDS
 * session settings; routed IPv4 frames go to IPA mux 1 and come back as frames from "the router".
 */
#define CELL_UNIT               1
#define CELL_MUX                1
#define CELL_DHCP_DISCOVER      1
#define CELL_DHCP_OFFER         2
#define CELL_DHCP_REQUEST       3
#define CELL_DHCP_ACK           5
#define CELL_DHCP_NAK           6

extern void loader_log_putc(char c);

static int
cell_log(const char *fmt, ...)
{
	char line[320];
	va_list ap;
	int n;

	va_start(ap, fmt);
	n = vsnprintf(line, sizeof(line), fmt, ap);
	va_end(ap);
	for (const char *c = line; *c != '\0'; c++) {
		loader_log_putc(*c);
	}
	printf("%s", line);
	return n;
}

static const uint8_t cell_mac[6] = { 0x02, 0x68, 0x61, 0x6b, 0x69, 0x01 };
static const uint8_t cell_router_mac[6] = { 0x02, 0x68, 0x61, 0x6b, 0x69, 0xfe };
static LCK_MTX_DECLARE(cell_lock, &net_lck_grp);
static ifnet_t cell_ifp;
static bool cell_attached;
static bool cell_link_up;
static struct {
	bool     up;
	uint32_t address, mask, router, dns1, dns2, mtu;
} cell_session;
static struct {
	uint64_t arp, dhcp, to_modem, from_modem, dropped_out, dropped_in, not_ip4;
	uint64_t seen_arp, seen_dhcp, seen_ip;
	uint64_t ioctl_media, ioctl_sifflags, ioctl_sifaddr, ioctl_other;
} cell_count;

static inline uint32_t
cell_get32(const uint8_t *p)
{
	return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static inline void
cell_put32(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v;
}

static inline void
cell_put16(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v;
}

static uint16_t
cell_checksum(const uint8_t *data, size_t length)
{
	uint32_t sum = 0;

	for (size_t i = 0; i + 1 < length; i += 2) {
		sum += (uint32_t)data[i] << 8 | data[i + 1];
	}
	if (length & 1) {
		sum += (uint32_t)data[length - 1] << 8;
	}
	while (sum >> 16) {
		sum = (sum & 0xffff) + (sum >> 16);
	}
	return (uint16_t)~sum;
}

static uint32_t
cell_mask(uint32_t address)
{
	for (unsigned bits = 24; bits >= 8; bits--) {
		uint32_t mask = 0xffffffffu << (32 - bits), host = address & ~mask;

		if (host != 0 && host != ~mask) {
			return mask;
		}
	}
	return 0xffffff00u;
}

static void
cell_input_frame(const uint8_t *frame, size_t length)
{
	ifnet_t ifp = cell_ifp;
	unsigned int chunks = 1;
	mbuf_t packet = NULL;
	char *header;
	struct ifnet_stat_increment_param stats;

	if (ifp == NULL || length < ETHER_HDR_LEN || length > REDWOOD_NET_FRAME_MAX ||
	    mbuf_allocpacket(MBUF_DONTWAIT, length, &chunks, &packet) != 0) {
		cell_count.dropped_in++;
		return;
	}
	if (mbuf_copyback(packet, 0, length, frame, MBUF_DONTWAIT) != 0) {
		mbuf_freem(packet);
		cell_count.dropped_in++;
		return;
	}
	header = mbuf_data(packet);
	mbuf_pkthdr_setrcvif(packet, ifp);
	mbuf_pkthdr_setheader(packet, header);
	mbuf_pkthdr_adjustlen(packet, -ETHER_HDR_LEN);
	mbuf_setdata(packet, header + ETHER_HDR_LEN, length - ETHER_HDR_LEN);
	mbuf_setnextpkt(packet, NULL);
	bpf_tap_in(ifp, DLT_EN10MB, packet, header, ETHER_HDR_LEN);
	bzero(&stats, sizeof(stats));
	stats.packets_in = 1;
	stats.bytes_in = (uint32_t)length;
	ifnet_input(ifp, packet, &stats);
}

static bool
cell_arp_answer(const uint8_t *frame, size_t length, uint8_t *reply, size_t cap, size_t *reply_len)
{
	const uint8_t *arp = frame + ETHER_HDR_LEN;

	if (cap < 42U || length < 42U || cell_get32(arp) != 0x00010800 || arp[4] != 6 || arp[5] != 4 ||
	    arp[7] != 1 || cell_get32(arp + 24) == cell_session.address ||
	    (cell_get32(arp + 14) != cell_session.address && cell_get32(arp + 14) != 0)) {
		return false;
	}
	memcpy(reply, frame + 6, 6);
	memcpy(reply + 6, cell_router_mac, 6);
	cell_put16(reply + 12, 0x0806);
	cell_put32(reply + 14, 0x00010800);
	reply[18] = 6; reply[19] = 4;
	cell_put16(reply + 20, 2);
	memcpy(reply + 22, cell_router_mac, 6);
	memcpy(reply + 28, arp + 24, 4);
	memcpy(reply + 32, arp + 8, 10);
	*reply_len = 42U;
	cell_count.arp++;
	return true;
}

static bool
cell_dhcp_request(const uint8_t *frame, size_t length, const uint8_t **udp)
{
	const uint8_t *ip = frame + ETHER_HDR_LEN;
	uint32_t to;
	size_t ihl;

	if (length < ETHER_HDR_LEN + 20 + 8 + 240 || (ip[0] >> 4) != 4 || ip[9] != 17 ||
	    (ip[6] & 0x3f) != 0 || ip[7] != 0) {
		return false;
	}
	ihl = 4 * (ip[0] & 0xf);
	to = cell_get32(ip + 16);
	if (ihl < 20 || ETHER_HDR_LEN + ihl + 8 + 240 > length ||
	    (to != 0xffffffffu && to != cell_session.router)) {
		return false;
	}
	*udp = ip + ihl;
	return ((*udp)[0] << 8 | (*udp)[1]) == 68 && ((*udp)[2] << 8 | (*udp)[3]) == 67;
}

static bool
cell_dhcp_answer(const uint8_t *frame, size_t length, const uint8_t *udp,
    uint8_t *reply, size_t cap, size_t *reply_len)
{
	const uint8_t *request = udp + 8, *end = frame + length, *option;
	uint8_t *ip = reply + ETHER_HDR_LEN, *rudp = ip + 20, *bootp = rudp + 8, *o;
	uint32_t type = 0, wanted = 0, kind;
	size_t size;

	if (cap < ETHER_HDR_LEN + 20U + 8U + 300U) {
		return false;
	}
	if (request[0] != 1 || request[1] != 1 || request[2] != 6 || cell_get32(request + 236) != 0x63825363) {
		return false;
	}
	for (option = request + 240; option + 2 <= end && *option != 255;
	    option += option[0] == 0 ? 1 : 2 + option[1]) {
		if (option[0] == 0) {
			continue;
		}
		if (option + 2 + option[1] > end) {
			break;
		}
		if (option[0] == 53 && option[1] == 1) {
			type = option[2];
		} else if (option[0] == 50 && option[1] == 4) {
			wanted = cell_get32(option + 2);
		}
	}
	if (type != CELL_DHCP_DISCOVER && type != CELL_DHCP_REQUEST) {
		return false;
	}
	kind = type == CELL_DHCP_DISCOVER ? CELL_DHCP_OFFER :
	    (wanted != 0 && wanted != cell_session.address ? CELL_DHCP_NAK : CELL_DHCP_ACK);
	bzero(reply, cap);
	bootp[0] = 2; bootp[1] = 1; bootp[2] = 6;
	memcpy(bootp + 4, request + 4, 4);
	memcpy(bootp + 10, request + 10, 2);
	if (kind != CELL_DHCP_NAK) {
		cell_put32(bootp + 16, cell_session.address);
		cell_put32(bootp + 20, cell_session.router);
	}
	memcpy(bootp + 28, request + 28, 16);
	cell_put32(bootp + 236, 0x63825363);
	o = bootp + 240;
	*o++ = 53; *o++ = 1; *o++ = (uint8_t)kind;
	*o++ = 54; *o++ = 4; cell_put32(o, cell_session.router); o += 4;
	if (kind != CELL_DHCP_NAK) {
		*o++ = 51; *o++ = 4; cell_put32(o, 86400); o += 4;
		*o++ = 1; *o++ = 4; cell_put32(o, cell_session.mask); o += 4;
		*o++ = 3; *o++ = 4; cell_put32(o, cell_session.router); o += 4;
		if (cell_session.dns1 != 0 || cell_session.dns2 != 0) {
			*o++ = 6; *o++ = (uint8_t)(4 * ((cell_session.dns1 != 0) + (cell_session.dns2 != 0)));
			if (cell_session.dns1 != 0) { cell_put32(o, cell_session.dns1); o += 4; }
			if (cell_session.dns2 != 0) { cell_put32(o, cell_session.dns2); o += 4; }
		}
		if (cell_session.mtu >= 576 && cell_session.mtu <= 1500) {
			*o++ = 26; *o++ = 2; cell_put16(o, cell_session.mtu); o += 2;
		}
	}
	*o++ = 255;
	size = (size_t)(o - bootp);
	if (size < 300) {
		size = 300;
	}
	cell_put16(rudp, 67); cell_put16(rudp + 2, 68);
	cell_put16(rudp + 4, (uint32_t)(8 + size)); cell_put16(rudp + 6, 0);
	ip[0] = 0x45; ip[1] = 0;
	cell_put16(ip + 2, (uint32_t)(20 + 8 + size));
	cell_put16(ip + 4, 0); cell_put16(ip + 6, 0);
	ip[8] = 64; ip[9] = 17;
	cell_put32(ip + 12, cell_session.router);
	cell_put32(ip + 16, 0xffffffffu);
	cell_put16(ip + 10, cell_checksum(ip, 20));
	memcpy(reply, request + 28, 6);
	memcpy(reply + 6, cell_router_mac, 6);
	cell_put16(reply + 12, 0x0800);
	*reply_len = ETHER_HDR_LEN + 20U + 8U + size;
	cell_count.dhcp++;
	cell_log("cell: DHCP %s answered with %s: %u.%u.%u.%u/%u.%u.%u.%u, router %u.%u.%u.%u, DNS %u.%u.%u.%u %u.%u.%u.%u, MTU %u\n",
	    type == CELL_DHCP_DISCOVER ? "discover" : "request",
	    kind == CELL_DHCP_OFFER ? "an offer" : kind == CELL_DHCP_ACK ? "an acknowledgement" : "a refusal",
	    cell_session.address >> 24, (cell_session.address >> 16) & 0xff, (cell_session.address >> 8) & 0xff, cell_session.address & 0xff,
	    cell_session.mask >> 24, (cell_session.mask >> 16) & 0xff, (cell_session.mask >> 8) & 0xff, cell_session.mask & 0xff,
	    cell_session.router >> 24, (cell_session.router >> 16) & 0xff, (cell_session.router >> 8) & 0xff, cell_session.router & 0xff,
	    cell_session.dns1 >> 24, (cell_session.dns1 >> 16) & 0xff, (cell_session.dns1 >> 8) & 0xff, cell_session.dns1 & 0xff,
	    cell_session.dns2 >> 24, (cell_session.dns2 >> 16) & 0xff, (cell_session.dns2 >> 8) & 0xff, cell_session.dns2 & 0xff, cell_session.mtu);
	return true;
}

static bool
cell_routed(const uint8_t *frame, size_t length)
{
	uint32_t to;

	if (length < ETHER_HDR_LEN + 20 || memcmp(frame, cell_router_mac, 6) != 0) {
		return false;
	}
	to = cell_get32(frame + ETHER_HDR_LEN + 16);
	return (to >> 28) != 0xe && to != 0xffffffffu && to != (cell_session.address | ~cell_session.mask);
}

static errno_t
cell_output(ifnet_t ifp, mbuf_t packet)
{
	uint8_t frame[REDWOOD_NET_FRAME_MAX];
	uint8_t reply[512];
	size_t reply_len = 0;
	size_t length = mbuf_pkthdr_len(packet);
	const uint8_t *udp = NULL;
	uint32_t type;
	bool ok = false;

	if (length < ETHER_HDR_LEN || length > sizeof(frame) ||
	    mbuf_copydata(packet, 0, length, frame) != 0) {
		cell_count.dropped_out++;
		ifnet_stat_increment_out(ifp, 0, 0, 1);
		mbuf_freem(packet);
		return 0;
	}
	bpf_tap_out(ifp, DLT_EN10MB, packet, NULL, 0);
	type = (uint32_t)frame[12] << 8 | frame[13];
	if (type == 0x0806) {
		cell_count.seen_arp++;
	} else if (type == 0x0800) {
		cell_count.seen_ip++;
	}
	lck_mtx_lock(&cell_lock);
	if (type == 0x0806) {
		ok = cell_arp_answer(frame, length, reply, sizeof(reply), &reply_len);
		if (!ok) {
			cell_count.dropped_out++;
		}
	} else if (type == 0x0800 && cell_dhcp_request(frame, length, &udp)) {
		cell_count.seen_dhcp++;
		ok = cell_session.up && cell_dhcp_answer(frame, length, udp, reply, sizeof(reply), &reply_len);
		if (!ok) {
			cell_count.dropped_out++;
		}
	} else if (type == 0x0800) {
		ok = cell_session.up && cell_routed(frame, length) &&
		    hakios_ipa_data_send(CELL_MUX, frame + ETHER_HDR_LEN, length - ETHER_HDR_LEN) == 0;
		if (ok) {
			cell_count.to_modem++;
		} else {
			cell_count.dropped_out++;
		}
	} else {
		cell_count.not_ip4++;
		cell_count.dropped_out++;
	}
	lck_mtx_unlock(&cell_lock);
	if (ok) {
		ifnet_stat_increment_out(ifp, 1, (uint32_t)length, 0);
	} else {
		ifnet_stat_increment_out(ifp, 0, 0, 1);
	}
	if (reply_len > 0) {
		cell_input_frame(reply, reply_len);
	}
	mbuf_freem(packet);
	return 0;
}

/* A packet from the modem on mux 1: an Ethernet frame from "the router". */
static void
cell_rx_cb(__unused void *ctx, uint8_t mux_id, uint8_t ip_ver,
    const uint8_t *payload, size_t length, __unused bool csum_valid)
{
	uint8_t frame[REDWOOD_NET_FRAME_MAX];

	if (mux_id != CELL_MUX) {
		return;
	}
	if (ip_ver != 4U || length < 20U || length + ETHER_HDR_LEN > sizeof(frame)) {
		cell_count.dropped_in++;
		return;
	}
	{
		static uint32_t rx_log_n;
		if (rx_log_n < 8u) {
			const uint8_t *p = payload;
			unsigned proto = p[9];
			unsigned l4 = (unsigned)(p[0] & 0x0fu) * 4u;
			unsigned sp = 0u, dp = 0u;
			uint32_t seq = rx_log_n++;
			if ((proto == 6u || proto == 17u) && l4 >= 20u && length >= (size_t)l4 + 4u) {
				sp = ((unsigned)p[l4] << 8) | p[l4 + 1];
				dp = ((unsigned)p[l4 + 2] << 8) | p[l4 + 3];
			}
			cell_log("cell: rx #%u proto=%u %u.%u.%u.%u:%u -> %u.%u.%u.%u:%u len=%zu\n",
			    seq, proto,
			    p[12], p[13], p[14], p[15], sp,
			    p[16], p[17], p[18], p[19], dp, length);
		}
	}
	memcpy(frame, cell_mac, 6);
	memcpy(frame + 6, cell_router_mac, 6);
	cell_put16(frame + 12, 0x0800);
	memcpy(frame + ETHER_HDR_LEN, payload, length);
	cell_count.from_modem++;
	cell_input_frame(frame, ETHER_HDR_LEN + length);
}

static errno_t
cell_ioctl(ifnet_t ifp, u_long command, void *data)
{
	const int media[] = { IFM_ETHER | IFM_AUTO };
	struct ifreq *request = data;
	struct ifmediareq *media_request = data;
	user_addr_t list;
	errno_t error = 0;

	switch (command) {
	case SIOCSIFADDR:
		cell_count.ioctl_sifaddr++;
		cell_log("cell: ioctl SIOCSIFADDR data=%s link=%u\n", request != NULL ? "ifr" : "null", cell_link_up ? 1U : 0U);
		break;
	case SIOCSIFFLAGS: {
		bool is_up = (ifnet_flags(ifp) & IFF_UP) != 0;

		cell_count.ioctl_sifflags++;
		cell_log("cell: ioctl SIOCSIFFLAGS data=%s ifr=0x%x up=%u\n",
		    request != NULL ? "ifr" : "null",
		    request != NULL ? (unsigned)request->ifr_flags : 0U, is_up ? 1U : 0U);
		ifnet_set_flags(ifp, is_up ? IFF_RUNNING : 0, IFF_RUNNING);
		break;
	}
	case SIOCGIFMEDIA32:
	case SIOCGIFMEDIA64:
		cell_count.ioctl_media++;
		if (cell_count.ioctl_media <= 2ULL || (cell_count.ioctl_media % 20ULL) == 0ULL) {
			cell_log("cell: ioctl SIOCGIFMEDIA #%llu link=%u flags=0x%x\n",
			    cell_count.ioctl_media, cell_link_up ? 1U : 0U, (unsigned)ifnet_flags(ifp));
		}
		list = command == SIOCGIFMEDIA64 ? ((struct ifmediareq64 *)media_request)->ifmu_ulist :
		    CAST_USER_ADDR_T(((struct ifmediareq32 *)media_request)->ifmu_ulist);
		media_request->ifm_active = media_request->ifm_current = media[0];
		media_request->ifm_mask = 0;
		media_request->ifm_status = IFM_AVALID | (cell_link_up ? IFM_ACTIVE : 0);
		if (list != USER_ADDR_NULL && media_request->ifm_count > 0) {
			error = copyout(media, list, sizeof(media));
		}
		media_request->ifm_count = 1;
		break;
	case SIOCGIFDEVMTU:
		cell_count.ioctl_other++;
		if (request == NULL) {
			error = EINVAL;
			break;
		}
		request->ifr_devmtu.ifdm_current = ifnet_mtu(ifp);
		request->ifr_devmtu.ifdm_max = ETHERMTU;
		request->ifr_devmtu.ifdm_min = IF_MINMTU;
		break;
	case SIOCSIFMTU:
		cell_count.ioctl_other++;
		if (request == NULL) {
			error = EINVAL;
			break;
		}
		error = request->ifr_mtu > ETHERMTU || request->ifr_mtu < IF_MINMTU ? EINVAL : ifnet_set_mtu(ifp, request->ifr_mtu);
		break;
	case SIOCADDMULTI:
	case SIOCDELMULTI:
		break;
	default:
		cell_count.ioctl_other++;
		if (cell_count.ioctl_other <= 4ULL) {
			cell_log("cell: ioctl unknown 0x%lx\n", (unsigned long)command);
		}
		error = EOPNOTSUPP;
		break;
	}
	return error;
}

void
redwood_cell_stats(void)
{
	uint32_t flags;

	if (!cell_attached || cell_ifp == NULL) {
		return;
	}
	flags = ifnet_flags(cell_ifp);
	cell_log("cell: stats up=%u link=%u flags=0x%x upbit=%u runbit=%u arp=%llu dhcp=%llu to_modem=%llu from_modem=%llu drop_out=%llu drop_in=%llu not_ip4=%llu seen(arp=%llu dhcp=%llu ip=%llu) ioctl(media=%llu sifflags=%llu sifaddr=%llu other=%llu)\n",
	    cell_session.up ? 1U : 0U, cell_link_up ? 1U : 0U, (unsigned)flags,
	    (flags & IFF_UP) ? 1U : 0U, (flags & IFF_RUNNING) ? 1U : 0U,
	    cell_count.arp, cell_count.dhcp, cell_count.to_modem, cell_count.from_modem,
	    cell_count.dropped_out, cell_count.dropped_in, cell_count.not_ip4,
	    cell_count.seen_arp, cell_count.seen_dhcp, cell_count.seen_ip,
	    cell_count.ioctl_media, cell_count.ioctl_sifflags, cell_count.ioctl_sifaddr, cell_count.ioctl_other);
	if (cell_session.up) {
		extern void hakios_ipa55_cell_fix_bitmap(uint32_t *before_out, uint32_t *after_out);
		extern uint32_t hakios_ipa55_cell_read_bitmaps(uint32_t *out4);
		extern uint32_t hakios_ipa55_cell_read_words(uint32_t off, uint32_t *out, uint32_t n);
		extern size_t hakios_ipa_format_stats(char *buf, size_t cap);
		static bool cell_bitmap_fixed;
		static bool cell_tbl_logged;
		uint32_t bm[4] = { 0, 0, 0, 0 };

		/* hakios_ipa_init() memsets g_ipa (wiping the rx_cb set at boot attach) -- re-arm it */
		hakios_ipa_set_rx_cb(cell_rx_cb, NULL);
		if (!cell_bitmap_fixed) {
			uint32_t before = 0, after = 0;

			cell_bitmap_fixed = true;
			hakios_ipa55_cell_fix_bitmap(&before, &after);
			(void)hakios_ipa55_cell_read_bitmaps(bm);
			cell_log("cell: IPA filter bitmap kept %x -> %x (tables %x %x %x %x)\n",
			    before, after, bm[0], bm[1], bm[2], bm[3]);
		}
		if (!cell_tbl_logged) {
			uint32_t flt[12] = { 0 }, rt[12] = { 0 };

			cell_tbl_logged = true;
			(void)hakios_ipa55_cell_read_words(0x1308u, flt, 12u);
			(void)hakios_ipa55_cell_read_words(0x1528u, rt, 12u);
			cell_log("cell: ipa v4 flt %x %x %x %x %x %x %x %x %x %x %x %x\n",
			    flt[0], flt[1], flt[2], flt[3], flt[4], flt[5],
			    flt[6], flt[7], flt[8], flt[9], flt[10], flt[11]);
			cell_log("cell: ipa v4 rt %x %x %x %x %x %x %x %x %x %x %x %x\n",
			    rt[0], rt[1], rt[2], rt[3], rt[4], rt[5],
			    rt[6], rt[7], rt[8], rt[9], rt[10], rt[11]);
		}
		{
			uint32_t drp[8] = { 0 };

			(void)hakios_ipa55_cell_read_words(0x3910u, drp, 8u);
			cell_log("cell: ipa hw drop %x %x %x %x %x %x %x %x\n",
			    drp[0], drp[1], drp[2], drp[3], drp[4], drp[5], drp[6], drp[7]);
		}
		char ipabuf[768];
		size_t ipan = hakios_ipa_format_stats(ipabuf, sizeof(ipabuf));

		for (size_t off = 0; off < ipan; off += 240) {
			size_t chunk = (ipan - off) > 240 ? 240 : (ipan - off);
			cell_log("cell: ipa %.*s\n", (int)chunk, ipabuf + off);
		}
	}
}

void
redwood_cell_attach(void)
{
	cell_log("cell: attach called (already=%u)\n", cell_attached ? 1U : 0U);
	struct ifnet_init_eparams init = {
		.ver = IFNET_INIT_CURRENT_VERSION,
		.len = sizeof(init),
		.flags = IFNET_INIT_LEGACY | IFNET_INIT_NX_NOAUTO,
		.uniqueid = "hakios-cell-en1",
		.uniqueid_len = 15,
		.name = "en",
		.unit = CELL_UNIT,
		.family = IFNET_FAMILY_ETHERNET,
		.subfamily = IFNET_SUBFAMILY_ANY,
		.type = IFT_ETHER,
		.output = cell_output,
		.demux = ether_demux,
		.add_proto = ether_add_proto,
		.del_proto = ether_del_proto,
		.check_multi = ether_check_multi,
		.framer_extended = ether_frameout_extended,
		.ioctl = cell_ioctl,
		.broadcast_addr = etherbroadcastaddr,
		.broadcast_len = ETHER_ADDR_LEN,
	};
	ifnet_t ifp = NULL;
	errno_t error;

	if (cell_attached) {
		return;
	}
	error = ifnet_allocate_extended(&init, &ifp);
	if (error != 0) {
		cell_log("cell: en1 cannot be made: error %d\n", error);
		return;
	}
	ifnet_set_capabilities_enabled(ifp, 0, -1);
	ifnet_set_addrlen(ifp, ETHER_ADDR_LEN);
	ifnet_set_baudrate(ifp, 1000ULL * 1000 * 1000);
	ifnet_set_mtu(ifp, ETHERMTU);
	ifnet_set_flags(ifp, IFF_BROADCAST | IFF_MULTICAST | IFF_SIMPLEX, 0xffff);
	ifnet_set_hdrlen(ifp, ETHER_HDR_LEN);
	ifnet_set_offload(ifp, 0);
	error = ifnet_attach(ifp, NULL);
	if (error != 0) {
		cell_log("cell: en1 cannot be attached: error %d\n", error);
		ifnet_release(ifp);
		return;
	}
	ifnet_set_lladdr(ifp, cell_mac, ETHER_ADDR_LEN);
	bpfattach(ifp, DLT_EN10MB, ETHER_HDR_LEN);
	cell_ifp = ifp;
	cell_attached = true;
	hakios_ipa_set_rx_cb(cell_rx_cb, NULL);
	cell_log("cell: en1 attached for IPA mux %u\n", (unsigned)CELL_MUX);
	if (cell_session.up) {
		cell_link_up = true;
		net_link_event(ifp, KEV_DL_LINK_ON);
	}
}

void
redwood_cell_session(bool up, uint32_t address, uint32_t mask, uint32_t gateway,
    uint32_t dns1, uint32_t dns2, uint32_t mtu)
{
	bool was_up, now_up, changed;
	uint32_t router;

	if (mtu < 576U || mtu > 1500U) {
		mtu = 1500U;
	}
	lck_mtx_lock(&cell_lock);
	was_up = cell_session.up;
	mask = cell_mask(address);
	router = (address & mask) | 1U;
	if (router == address) {
		router = (address & mask) | 2U;
	}
	changed = cell_session.address != address || cell_session.dns1 != dns1 ||
	    cell_session.dns2 != dns2 || cell_session.mtu != mtu;
	cell_session.address = address;
	cell_session.mask = mask;
	cell_session.router = router;
	cell_session.dns1 = dns1;
	cell_session.dns2 = dns2;
	cell_session.mtu = mtu;
	cell_session.up = up && address != 0U;
	now_up = cell_session.up;
	lck_mtx_unlock(&cell_lock);
	cell_log("cell: session %s: %u.%u.%u.%u (modem mask %u.%u.%u.%u gw %u.%u.%u.%u; en1 /%u router %u.%u.%u.%u), DNS %u.%u.%u.%u %u.%u.%u.%u, MTU %u\n",
	    now_up ? "UP" : "down",
	    address >> 24, (address >> 16) & 0xff, (address >> 8) & 0xff, address & 0xff,
	    mask >> 24, (mask >> 16) & 0xff, (mask >> 8) & 0xff, mask & 0xff,
	    gateway >> 24, (gateway >> 16) & 0xff, (gateway >> 8) & 0xff, gateway & 0xff,
	    (unsigned)__builtin_popcount(mask),
	    router >> 24, (router >> 16) & 0xff, (router >> 8) & 0xff, router & 0xff,
	    dns1 >> 24, (dns1 >> 16) & 0xff, (dns1 >> 8) & 0xff, dns1 & 0xff,
	    dns2 >> 24, (dns2 >> 16) & 0xff, (dns2 >> 8) & 0xff, dns2 & 0xff, mtu);
	if (cell_attached && cell_ifp != NULL) {
		if (was_up && now_up && changed) {
			cell_link_up = false;
			net_link_event(cell_ifp, KEV_DL_LINK_OFF);
		}
		if (now_up != cell_link_up) {
			cell_link_up = now_up;
			net_link_event(cell_ifp, now_up ? KEV_DL_LINK_ON : KEV_DL_LINK_OFF);
			cell_log("cell: KEV_DL_LINK_%s sent (flags=0x%x)\n", now_up ? "ON" : "OFF", (unsigned)ifnet_flags(cell_ifp));
		}
	}
}
'''


def apply_net(source, replace_once, *, mux=1):
    source = replace_once(source, NET_INC_OLD, NET_INC_NEW)
    tail = replace_once(NET_TAIL_NEW, '#define CELL_MUX                1',
                        f'#define CELL_MUX                {mux}')
    return replace_once(source, NET_TAIL_OLD, tail)


# ---------------------------------------------------------------------------------------------
# hakios_ipa_v55.c
# ---------------------------------------------------------------------------------------------

IPA_OLD = (
    '\t\t\tbpf_tap_in(ifp, DLT_RAW, m, NULL, 0);\n'
    '\t\t\tif (batch->rx_cb != NULL && mbuf_next(m) == NULL) {\n'
    '\t\t\t\tconst uint8_t *mp = (const uint8_t *)mbuf_data(m);\n'
    '\t\t\t\tsize_t ml = mbuf_pkthdr_len(m);\n'
    '\t\t\t\tuint8_t mv = (ml >= 1u) ? (uint8_t)(mp[0] >> 4) : 0u;\n'
    '\t\t\t\tbatch->rx_cb(batch->rx_ctx, (uint8_t)(i + 1u), mv, mp, ml, true);\n'
    '\t\t\t}\n'
)

IPA_NEW = (
    '\t\t\tbpf_tap_in(ifp, DLT_RAW, m, NULL, 0);\n'
    '\t\t\tif (batch->rx_cb != NULL) {\n'
    '\t\t\t\tsize_t ml = mbuf_pkthdr_len(m);\n'
    '\t\t\t\tif (mbuf_next(m) == NULL) {\n'
    '\t\t\t\t\tconst uint8_t *mp = (const uint8_t *)mbuf_data(m);\n'
    '\t\t\t\t\tuint8_t mv = (ml >= 1u) ? (uint8_t)(mp[0] >> 4) : 0u;\n'
    '\t\t\t\t\tbatch->rx_cb(batch->rx_ctx, (uint8_t)(i + 1u), mv, mp, ml, true);\n'
    '\t\t\t\t} else if (ml > 0u && ml <= 1600u) {\n'
    '\t\t\t\t\tuint8_t tmp[1600];\n'
    '\t\t\t\t\tif (mbuf_copydata(m, 0, ml, tmp) == 0) {\n'
    '\t\t\t\t\t\tuint8_t mv = (uint8_t)(tmp[0] >> 4);\n'
    '\t\t\t\t\t\tbatch->rx_cb(batch->rx_ctx, (uint8_t)(i + 1u), mv, tmp, ml, true);\n'
    '\t\t\t\t\t}\n'
    '\t\t\t\t}\n'
    '\t\t\t}\n'
)



IPA_EXTRA_OLD = (
    '''void
hakios_ipa_set_rx_cb(hakios_ipa_rx_fn cb, void *ctx)
{
	ipa_rx_lock();
	g_ipa.rx_cb = cb;
	g_ipa.rx_ctx = ctx;
	ipa_rx_unlock();
}
'''
)

IPA_EXTRA_NEW = (
    '''void
hakios_ipa_set_rx_cb(hakios_ipa_rx_fn cb, void *ctx)
{
	ipa_rx_lock();
	g_ipa.rx_cb = cb;
	g_ipa.rx_ctx = ctx;
	ipa_rx_unlock();
}

/*
 * cell-en1i: the driver's own filter bitmap is 0x94FE (10 EPs: 1,2,3,4,5,6,7,10,12,15), which
 * is what the SRAM already holds after boot (en1h read 0x94FE and wrongly replaced it with
 * Android's 8-EP 0x94E6, clearing EP3/EP4).  Rewrite 0x94FE in all four filter tables and flush
 * the filter/route caches, so the tables always match the driver's 10-slot layout.
 */
void
hakios_ipa55_cell_fix_bitmap(uint32_t *before_out, uint32_t *after_out)
{
	static const uint16_t tables[4] = { 0x1288u, 0x1308u, 0x1388u, 0x1408u };
	const uint32_t mask = 0x94FEu;
	uint32_t b = g_ipa.sram_baddr;

	if (!g_ipa.initialized) {
		return;
	}
	if (before_out != NULL) {
		*before_out = ipa_rd32(HAKIOS_IPA_SPACE_SRAM, b + tables[0]);
	}
	for (unsigned i = 0; i < 4u; i++) {
		ipa_wr32(HAKIOS_IPA_SPACE_SRAM, b + tables[i], mask);
		ipa_wr32(HAKIOS_IPA_SPACE_SRAM, b + tables[i] + 4u, 0u);
	}
	__asm__ volatile ("dsb sy" ::: "memory");
	ipa_wr32(HAKIOS_IPA_SPACE_REG, HAKIOS_IPA_REG_FILT_ROUT_CACHE_FLUSH, (1u << 0) | (1u << 4));
	ipa_wr32(HAKIOS_IPA_SPACE_REG, HAKIOS_IPA_REG_FILT_ROUT_CACHE_FLUSH, 0u);
	if (after_out != NULL) {
		*after_out = ipa_rd32(HAKIOS_IPA_SPACE_SRAM, b + tables[0]);
	}
}

uint32_t
hakios_ipa55_cell_read_bitmaps(uint32_t *out4)
{
	static const uint16_t tables[4] = { 0x1288u, 0x1308u, 0x1388u, 0x1408u };
	uint32_t b = g_ipa.sram_baddr;

	if (!g_ipa.initialized || out4 == NULL) {
		return 0u;
	}
	for (unsigned i = 0; i < 4u; i++) {
		out4[i] = ipa_rd32(HAKIOS_IPA_SPACE_SRAM, b + tables[i]);
	}
	return 1u;
}

uint32_t
hakios_ipa55_cell_read_words(uint32_t off, uint32_t *out, uint32_t n)
{
	uint32_t b = g_ipa.sram_baddr;

	if (!g_ipa.initialized || out == NULL) {
		return 0u;
	}
	for (uint32_t i = 0; i < n; i++) {
		out[i] = ipa_rd32(HAKIOS_IPA_SPACE_SRAM, b + off + i * 4u);
	}
	return 1u;
}
'''
)


IPA_INIT_OLD = (
    '\tif (!g_ipa.initialized) {\n'
    '\t\tmemset(&g_ipa, 0, sizeof(g_ipa));\n'
    '\t\tg_ipa.qmap_mode = HAKIOS_QMAP_MODE_V5;\n'
)

IPA_INIT_NEW = (
    '\tif (!g_ipa.initialized) {\n'
    '\t\thakios_ipa_rx_fn cell_keep_cb = g_ipa.rx_cb;\n'
    '\t\tvoid *cell_keep_ctx = g_ipa.rx_ctx;\n'
    '\t\tmemset(&g_ipa, 0, sizeof(g_ipa));\n'
    '\t\tg_ipa.rx_cb = cell_keep_cb;\n'
    '\t\tg_ipa.rx_ctx = cell_keep_ctx;\n'
    '\t\tg_ipa.qmap_mode = HAKIOS_QMAP_MODE_V5;\n'
)


def apply_ipa(source, replace_once):
    source = replace_once(source, IPA_OLD, IPA_NEW)
    source = replace_once(source, IPA_INIT_OLD, IPA_INIT_NEW)
    return replace_once(source, IPA_EXTRA_OLD, IPA_EXTRA_NEW)
