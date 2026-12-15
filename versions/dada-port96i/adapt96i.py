from pathlib import Path as P
import json,shutil,re
h=P('../dada-port96h')
name='hakios_nx789j_modem.c'
P('orig').mkdir(exist_ok=True)
shutil.copyfile(h/name,P('orig')/name)
for f in ['test.py','board.py','test_rx.py','test_guard.c','HakiosBaseband.cpp','hakios_dada_wifi.c']:shutil.copyfile(h/f,f)
s=(h/name).read_text()
def one(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
one('mpss_m1_vote_proxy(attempt == 0U && !ipa_en)','mpss_m1_vote_proxy(attempt == 0U)')
one('struct mpss_m1_ctx {',P('probe.inc').read_text()+'\nstruct mpss_m1_ctx {\n\tstruct d96i_probe d96i;')
one('static void\nmpss_m1_qrtr_handle(',P('poll.inc').read_text()+'\nstatic void\nmpss_m1_qrtr_handle(')
one('ctx->bb_tx_activity = true;\n\treturn qrtr_send_try(ctx, QRTR_PKT_DATA, local_port, dst_node, dst_port, sdu, len);','''ctx->bb_tx_activity = true;
	int rc = qrtr_send_try(ctx, QRTR_PKT_DATA, local_port, dst_node, dst_port, sdu, len);
	if (!rc) ctx->d96i.tx++;
	return rc;''')
one('\t\t\tmpss_m1_bb_passive_tap_rx(ctx,','\t\t\tctx->d96i.rx++;\n\t\t\tmpss_m1_bb_passive_tap_rx(ctx,')
one('''		const uint8_t *tlvs = body + 7U;
		if (h.dst_port == QRTR_LOCAL_PORT_DMS && flags == QMI_FLAG_RESP) {''','''		const uint8_t *tlvs = body + 7U;
		if (h.dst_port >= D96I_BASE && h.dst_port < D96I_BASE + 3U) {
			unsigned i = h.dst_port - D96I_BASE;
			if (h.dst_node == QRTR_NODE_APPS && tlv_len == h.size - 7U &&
			    d96i_match(&ctx->d96i, i, h.src_node, h.src_port, flags, txn, msg_id))
				d96i_reply(&ctx->d96i, i, tlvs, tlv_len);
			return;
		}
		if (h.dst_port == QRTR_LOCAL_PORT_DMS && flags == QMI_FLAG_RESP) {''')
one('\t\tt_sess_start = t_sess;', '\t\tt_sess_start = t_sess;\n\t\t\tmemset(&ctx->d96i, 0, sizeof(ctx->d96i));')
one('\t\t\t\t/* P0-2 Tier 1: zero-EFS','''				if (!keep && !ssr_max && ctx->bb_bridge_active && ctx->efs_ready &&
				    glp->open && !glp->broken && now >= t_sess)
					d96i_poll(ctx, now - t_sess);

				/* P0-2 Tier 1: zero-EFS''')
one('\t\t\t\t\tsay("mpss-m1:   bounded run complete',r'''					say("D96i end rounds=%u pending=%x tx=%u rx=%u bridge=%d\n",
					    ctx->d96i.round, ctx->d96i.pending, ctx->d96i.tx, ctx->d96i.rx,
					    (int)ctx->bb_ready_gate.published);
					say("mpss-m1:   bounded run complete''')
P(name).write_text(s,newline='\n')
b=(h/'build96h.py').read_text().replace('96h','96i').replace('96g','96h').replace('e44a59947e85d16486b64bf691d147693e1e8e0eaf3a435654a63cd9a857c2fb',json.loads((h/'verified96h.json').read_bytes())['kernel'])
P('build96i.py').write_text(b,newline='\n')
s=(h/'pack96h.py').read_text().replace('96h','96i').replace("b'D96i directory'","all(tag in k for tag in [b'D96h directory',b'D96i path',b'D96i sim',b'D96i net',b'D96i mode',b'D96i end'])").replace('bb_ipa=0','bb_ipa=1')
P('pack96i.py').write_text(s)
s=(h/'check96h.py').read_text().replace('96h','96i').replace('96g','96h').replace('current-session-h','current-session-i').replace('current-session-g','current-session-h').replace("cmd=before\n","cmd=before.replace('bb_ipa=0','bb_ipa=1')\n").replace(" assert meta['radio_enabled']",''' assert 'PASS status' in P('probe.log').read_text()
 assert meta['radio_enabled']''')
P('check96i.py').write_text(s)
s=(h/'collect96h.py').read_text().replace('96h','96i').replace('session-h','session-i')
P('collect96i.py').write_text(s)
