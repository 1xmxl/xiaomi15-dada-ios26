from pathlib import Path as P
f='hakios_nx789j_modem.c'
s=P('orig',f).read_text()
def rep(a,b):
 global s
 if a.startswith('if (h.dst_port == QRTR_LOCAL_PORT_DMS'):
  i=s.index(a,s.index('d96i_poll(struct'));s=s[:i]+s[i:].replace(a,b,1);return
 assert s.count(a)==1,(s.count(a),a)
 s=s.replace(a,b)
rep('if (usim->app_state != QMI_UIM_APP_ST_DETECTED) {','''if (c->pin_stop_flag || usim->upin_replaces > 1U ||
	    (usim->effective_pin != QMI_UIM_PIN_UNKNOWN &&
	     usim->effective_pin != QMI_UIM_PIN_DISABLED &&
	     usim->effective_pin != QMI_UIM_PIN_VERIFIED)) return M2_PROV_DENY_PIN_REQUIRED;
	if (usim->slot_idx || c->idx_gw_sec == usim->app_idx) return M2_PROV_DENY_SLOT_INVALID;
	if (usim->app_state != QMI_UIM_APP_ST_DETECTED) {''')
rep('if (!q->dms_found) {\n\t\treturn;\n\t}\n\tdec =','if (!q->dms_found || ctx->dms_hw_restricted || m2->dms_lpm_sent) {\n\t\treturn;\n\t}\n\tdec =')
rep('dec = mpss_m2_uim_eval_prov(u);','''/* Independent M2 owner only after a fresh online observation.
	 * M3 follows the existing explicit CommCenter request path. */
	if (ctx->m2_enabled && !ctx->bb_bridge_active &&
	    (!ctx->efs_ready || !hakios_bb_efs_ready() || ctx->qmi.dms_op_mode != 0 ||
	    ctx->dms_hw_restricted || ctx->m2.dms_lpm_sent)) return;
	dec = mpss_m2_uim_eval_prov(u);''')
rep('if (txn != u->prov_txn) {','if (!u->prov_attempted || !u->prov_txn || txn != u->prov_txn || u->prov_resp_rx) {')
for suffix in ['u->prov_resp_rx = true;','if (txn == 0x2200U) {']:
 rep('(void)m2_validate_tlv_stream(tlvs, tlv_len, true, &res, &err);\n\t\t'+suffix,'''if (!m2_validate_tlv_stream(tlvs, tlv_len, true, &res, &err) && !res) {
			say("D97 malformed radio response dropped\\n");
			return;
		}
		'''+suffix)
rep('ctx->m2.dms_online_resp_rx = true;', '''if (!ctx->m2.dms_online_attempted || ctx->m2.dms_online_resp_rx ||
			    ctx->m2.dms_lpm_sent) return;
			ctx->m2.dms_online_resp_rx = true;''')
rep('if (h.dst_port == QRTR_LOCAL_PORT_DMS && flags == QMI_FLAG_RESP) {','''if (h.dst_port == QRTR_LOCAL_PORT_DMS || h.dst_port == QRTR_LOCAL_PORT_UIM ||
		    h.dst_port == QRTR_LOCAL_PORT_NAS) {
			if (h.dst_node != QRTR_NODE_APPS || tlv_len != h.size-7U) return;
			if (h.dst_port == QRTR_LOCAL_PORT_DMS && (!q->dms_found ||
			    h.src_node != q->dms_node || h.src_port != q->dms_port)) return;
		}
		if (h.dst_port == QRTR_LOCAL_PORT_DMS && flags == QMI_FLAG_RESP) {''')
rep('if (ctx->bb_bridge_active && (svc==QMI_SVC_DMS', 'if ((ctx->bb_bridge_active || ctx->m2_enabled) && (svc==QMI_SVC_DMS')
rep('if (ctx->bb_bridge_active && !node) {','''if ((ctx->bb_bridge_active || ctx->m2_enabled) && !node) {
			/* Invalidate prior endpoint tokens even if a port number is reused. */
			if ((svc==QMI_SVC_DMS && q->dms_port==port) ||
			    (svc==QMI_SVC_UIM && q->uim_port==port) ||
			    (svc==QMI_SVC_NAS && ctx->m2.nas.port==port)) {
				ctx->d96i.pending = 0;
				if (!ctx->bb_bridge_active) {
					ctx->m2.uim.prov_enabled = false;
					ctx->m2.dms_online_enabled = false;
					ctx->m2.uim.prov_txn = 0;
					ctx->m2.uim.card.valid = false;
					say("D97 session lost, no further setup this boot\\n");
				}
			}''')
rep('if (!keep && !ssr_max && ctx->bb_bridge_active && ctx->efs_ready &&','if (!keep && !ssr_max && (ctx->bb_bridge_active || m2_en) && ctx->efs_ready &&')
rep('if (last != ctx->d96i.round) d96j_bridge_snapshot','if (ctx->bb_bridge_active && last != ctx->d96i.round) d96j_bridge_snapshot')
rep('ipa_en = (bb_ipa_arg != 0U);','''ipa_en = (bb_ipa_arg != 0U);
	if (m2_en && (dms_online || uim_prov) &&
	    (bb_bridge || keep || ssr_max || timeout_s != 60U || !ipa_en ||
	     dms_online != 1U || uim_prov != 1U)) {
		say("D97 conflicting or unbounded M2 owner, stopped\\n");
		return;
	}''')
rep('q->hello_sent = false;\n\t\t\tif (ctx->bb_bridge_active) {','''q->hello_sent = false;
			ctx->d96i.pending = 0;
			if (!ctx->bb_bridge_active && ctx->m2_enabled) {
				ctx->m2.uim.prov_enabled = false;
				ctx->m2.dms_online_enabled = false;
				ctx->m2.uim.prov_txn = 0;
				ctx->m2.uim.card.valid = false;
				q->dms_found = q->uim_found = q->nas_found = false;
				ctx->m2.nas.found = false;
				ctx->dpm_found = ctx->dpm_opened = false;
			}
			if (ctx->bb_bridge_active) {''')
rep('if (!mpss_m2_bb_should_yield_qmi(ctx->bb_bridge_active)) {','''if (!mpss_m2_bb_should_yield_qmi(ctx->bb_bridge_active) &&
				    (!dms_online || (ctx->dpm_opened && ctx->ipa_hw_started))) {''')
rep('if (!q->dms_found || ctx->dms_hw_restricted || m2->dms_lpm_sent)', 'if (!q->dms_found || !ctx->dpm_opened || ctx->dms_hw_restricted || m2->dms_lpm_sent)')
rep('!ctx->efs_ready || !hakios_bb_efs_ready() || ctx->qmi.dms_op_mode != 0', '!ctx->dpm_opened || !ctx->efs_ready || !hakios_bb_efs_ready() || ctx->qmi.dms_op_mode != 0')
rep('/* Best-effort LPM (<=1 s) before SSCTL when ONLINE was triggered this boot */','''/* Late responses during teardown cannot start a new session. */
			ctx->m2.uim.prov_enabled = false;
			ctx->m2.dms_online_enabled = false;
			/* Best-effort LPM (<=1 s) before SSCTL when ONLINE was triggered this boot */''')
P(f).write_text(s)
