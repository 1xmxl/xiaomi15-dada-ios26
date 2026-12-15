from pathlib import Path as P
p=P("radio96.py")
s=p.read_text()
a=s.index("sub('if (ctx->bb_bridge_active && !ctx->bb_ready_gate.published)")
b=s.index("sub('kfree_data",a)
s=s[:a]+'''start=s.index('static bool\\nmpss_bb_ready_eval(')
end=s.index('\\n}',start)+2
s=s[:start]+P('gate96.inc').read_text().strip()+s[end:]
start=s.index('if (ctx->bb_bridge_active && !ctx->bb_ready_gate.published) {')
end=s.index('if (ctx->ssr_tr.total_restarts > 0U)',start)
s=s[:start]+r"""bool core_ok = qmip->dms_found && qmip->nas_found && qmip->uim_found &&
				    ctx->wds_found && ctx->wda_found;
				bool ipa_dpm_ok = ctx->bb_bridge_active && ctx->dpm_found && ctx->dpm_opened &&
				    mpss_m4_ipa_is_data_ready(ctx);
				bool published96 = ctx->bb_ready_gate.published;
				if (ctx->bb_bridge_active && !d96_gate_valid(&ctx->bb_ready_gate,core_ok,
				    ctx->efs_ready && hakios_bb_efs_ready(),ctx->ipa_enabled,ipa_dpm_ok)) {
					if (published96) hakios_bb_bridge_set_modem_ready(false);
				} else if (ctx->bb_bridge_active && !published96) {
					"""+s[end:]
start=s.index('if (!ssr_online_hold && mpss_bb_ready_eval')
end=s.index(' {',start)
s=s[:start]+'if (!ssr_online_hold && mpss_bb_ready_eval(&ctx->bb_ready_gate, now))'+s[end:]
sub('-> releasing modem_ready=1','-> awaiting stable services')
''' +s[b:]
s=s.replace('delay_for_interval(16000, NSEC_PER_MSEC);','''uint64_t deadline96;
		clock_interval_to_deadline(16000, NSEC_PER_MSEC, &deadline96);
		if (assert_wait_deadline((event_t)&mpss_probe_mode, THREAD_UNINT, deadline96) == THREAD_WAITING)
			(void)thread_block(THREAD_CONTINUE_NULL);''')
p.write_text(s)

