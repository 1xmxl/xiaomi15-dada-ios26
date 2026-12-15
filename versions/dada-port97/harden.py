from pathlib import Path as P
p=P('modem97.py')
s=p.read_text()
s=s[:s.index('P(f).write_text(s)')]+r"""rep('q->hello_sent = false;\n\t\t\tif (ctx->bb_bridge_active) {','''q->hello_sent = false;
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
"""
p.write_text(s)
p=P('generate.py')
s=p.read_text().replace("rep(sub,'')","rep(sub,'''			/* Keep the original late submission check before GPU idle entry. */\n			if (hakios_dada_gpu_total_submits) {\n				submits_now = hakios_dada_gpu_total_submits();\n				gpu_new_submit = (submits_now != gpu_submits_was);\n			}''')")
p.write_text(s)

