from pathlib import Path as P
import json,shutil,difflib
b=P('../dada-port97h')
P('orig').mkdir(exist_ok=True)
def begin(name,root=b):
 global f,s,src
 f=P(name)
 shutil.copyfile(root/f,P('orig')/f)
 src=s=(root/f).read_text()
def edit(a,r):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,r)
def finish():
 f.write_text(s,newline='\n')
 P(f.name+'.patch').write_text(''.join(difflib.unified_diff(src.splitlines(True),s.splitlines(True),'a/'+f.name,'b/'+f.name)),newline='\n')
begin('hakios_bb_qmux.c')
i=s.index('\t\tuint16_t vl = 0U;',s.index('if (pol == APPLE_MSG_UIM_006E)'))
j=s.index('\t\tq->svc_rx[bkt]++;',i)
s=s[:i]+'''		/* 23G90 handleConfigureSubscription_sync serialises independent
		 * PrimarySlot (0x10) and SecondarySlot (0x11) one-byte values.
		 * Never infer slot one from an empty or secondary-only map. */
		uint8_t primary = 0U, secondary = 0U;
		bool invalid = sdu_len != HAKIOS_BB_QMI_SDU_HDR_LEN + (uint32_t)tlv_len;
		for (uint32_t p = 0; p < tlv_len;) {
			uint8_t type = tlvs[p];
			uint32_t n = bb_rd16(tlvs + p + 1U);
			if (n != 1U || (type != 0x10U && type != 0x11U)) { invalid = true; break; }
			uint8_t *slot = (type == 0x10U) ? &primary : &secondary;
			uint8_t value = tlvs[p+3U];
			if (*slot || value < 1U || value > 3U) { invalid = true; break; }
			*slot = value;
			p += 4U;
		}
		bool valid = !invalid && primary != secondary;
		uint8_t sess_type = !valid ? 0xffU : (primary ? 0U : 2U);
		uint8_t uim_slot = !valid ? 0xffU : (primary ? primary : secondary);
		uint32_t l0 = qmux_build_sdu_frame(HAKIOS_BB_QMI_FLAG_RESP, txn, msg_id,
		    service, cid, valid ? HAKIOS_BB_QMI_ERR_NONE : HAKIOS_BB_QMI_ERR_MISSING_ARG,
		    NULL, 0U, host_buf0, host_room);
		if (l0 == 0U) {
			q->dropped++;
			return r;
		}
		if (valid) {
			q->uim_map_seen = 1U;
			q->uim_map_session = sess_type;
			q->uim_map_slot = uim_slot;
			q->uim_006e_mapped++;
		} else q->svc_err[bkt]++;
		/* Deliver invalidations too, never a fabricated primary target. */
		r.uim_prov_fired = 1U;
		r.uim_prov_slot = uim_slot;
		r.uim_prov_session = sess_type;
		if (q->uim_prov_cb != NULL)
			q->uim_prov_cb(q->uim_prov_ctx, uim_slot, sess_type);
'''+s[j:]
finish()
begin('hakios_nx789j_modem.c',P('../dada-port97c'))
edit('struct d96i_probe d96i;', '''struct d96i_probe d96i;
	struct {
		uint32_t enabled, pending, queried, invalid, other, primary, skipped, peer, dms;
		uint64_t expires, deadline;
		bool authorised;
	} d97i;''')
edit('static volatile uint32_t mpss_bb_uim_prov_req = 0U;', '''static volatile uint32_t mpss_bb_uim_prov_req = 0U;''')
edit('__atomic_store_n(&mpss_bb_uim_prov_req, 1U, __ATOMIC_RELEASE);', '''/* OR preserves a conflicting primary map received in the same drain. */
	uint32_t flags = (session_type == 0xffU || slot == 0xffU) ? 4U :
	    (session_type != QMI_UIM_SESS_TYPE_GW_PRI ? (slot == 1U ? 2U : 8U) : (slot == 1U ? 1U : 2U));
	(void)__atomic_fetch_or(&mpss_bb_uim_prov_req, flags, __ATOMIC_RELEASE);''')
marker='static void\nmpss_m2_uim_maybe_provision('
edit(marker,'''static bool mpss_m4_ipa_is_data_ready(const struct mpss_m1_ctx *ctx);

static void
d97i_cancel(struct mpss_m1_ctx *ctx)
{
	ctx->d97i.pending = 0U;
	ctx->d97i.authorised = false;
	ctx->d97i.expires = 0;
	ctx->d97i.peer = 0;
	ctx->d97i.dms = 0;
	(void)__atomic_exchange_n(&mpss_bb_uim_prov_req, 0U, __ATOMIC_ACQ_REL);
}

static bool
d97i_online(struct mpss_m1_ctx *ctx, uint64_t now)
{
	struct mpss_qmi_sess *q = &ctx->qmi;
	return ctx->d97i.enabled && ctx->probe_mode == 5U && !ctx->m2_enabled &&
	    ctx->bb_bridge_active && ctx->bb_ready_gate.published &&
	    ctx->m2.uim.prov_enabled && !ctx->m2_prov_attempted_ever &&
	    !ctx->m2.uim.prov_attempted && !ctx->m2.dms_lpm_sent &&
	    ctx->gl.open && !ctx->gl.broken && now < ctx->d97i.deadline &&
	    !__atomic_load_n(&mpss_m1_stop_req, __ATOMIC_ACQUIRE) &&
	    q->dms_found && q->uim_found && !q->uim_node && !q->dms_node &&
	    q->dms_port && q->uim_port && q->dms_op_mode == 0 &&
	    !ctx->dms_hw_restricted && ctx->dpm_opened &&
	    ctx->efs_ready && hakios_bb_efs_ready() && mpss_m4_ipa_is_data_ready(ctx);
}

/* On the MPSS worker only. One fresh read per explicit map, at most
 * three reads. The existing activation path is still once per boot. */
static void
d97i_step(struct mpss_m1_ctx *ctx, uint64_t now, uint32_t flags)
{
	if (!ctx->d97i.enabled || ctx->m2_prov_attempted_ever) return;
	if (flags & 4U) ctx->d97i.invalid++;
	if (flags & 10U) ctx->d97i.other++;
	if (flags & 1U) ctx->d97i.primary++;
	if ((flags & 6U) || now >= ctx->d97i.deadline) {
		d97i_cancel(ctx);
		return;
	}
	if (ctx->d97i.pending && now >= ctx->d97i.expires) {
		ctx->d97i.skipped++;
		ctx->d97i.pending = 0;
	}
	if ((flags & 1U) && !ctx->d97i.pending && ctx->d97i.queried < 3U) {
		ctx->d97i.pending = 1U;
		ctx->d97i.expires = now + 5000U;
	}
	if (ctx->d97i.pending != 1U || !d97i_online(ctx, now)) return;
	ctx->d97i.peer = ctx->qmi.uim_port;
	ctx->d97i.dms = ctx->qmi.dms_port;
	uint16_t txn = (uint16_t)(0x2110U + ++ctx->d97i.queried);
	ctx->d97i.pending = txn;
	ctx->d97i.expires = now + 2000U;
	uint8_t pkt[7];
	int rc = m1_send_qmi(m1_cb_qmi_tx, ctx, QRTR_LOCAL_PORT_UIM, 0U, ctx->d97i.peer,
	    QMI_FLAG_REQ, txn, QMI_UIM_GET_CARD_STATUS, pkt, sizeof(pkt));
	if (rc) { ctx->d97i.pending = 0U; ctx->d97i.skipped++; }
	say("D97i fresh read=%u rc=%d\\n", ctx->d97i.queried, rc);
}

static void
d97i_status(struct mpss_m1_ctx *ctx, unsigned phase)
{
	struct mpss_m2_uim_state *u = &ctx->m2.uim;
	say("D97i status phase=%u enabled=%u primary=%u other=%u invalid=%u reads=%u skipped=%u attempted=%u response=%u result=%d error=%d gate=%u\\n",
	    phase, ctx->d97i.enabled, ctx->d97i.primary, ctx->d97i.other, ctx->d97i.invalid,
	    ctx->d97i.queried, ctx->d97i.skipped, (unsigned)u->prov_attempted,
	    (unsigned)u->prov_resp_rx, u->prov_res, u->prov_err, (unsigned)u->last_prov_decision);
}

'''+marker)
edit('dec = mpss_m2_uim_eval_prov(u);','''if (ctx->bb_bridge_active && (!ctx->d97i.authorised || !d97i_online(ctx, now_ms()) ||
	    (__atomic_load_n(&mpss_bb_uim_prov_req, __ATOMIC_ACQUIRE) & 6U))) return;
	dec = mpss_m2_uim_eval_prov(u);''')
edit('if (msg_id == QMI_UIM_EVENT_REG && flags == QMI_FLAG_RESP) {','''if (ctx->bb_bridge_active && msg_id == QMI_UIM_GET_CARD_STATUS &&
	    flags == QMI_FLAG_RESP && txn >= 0x2111U && txn <= 0x2113U) {
		if (ctx->d97i.pending != txn) return;
		ctx->d97i.pending = 0;
		uint64_t now = now_ms();
		uint16_t err = 0U;
		if (now >= ctx->d97i.expires || !d97i_online(ctx, now) ||
		    ctx->d97i.peer != src_port || ctx->d97i.dms != q->dms_port ||
		    !m2_validate_tlv_stream(tlvs, tlv_len, true, NULL, &err) || err ||
		    !mpss_m2_uim_parse_card_status(tlvs, tlv_len, false, &u->card) ||
		    !u->card.valid || !u->card.n_gw_roles || u->card.idx_gw_sec == 0U ||
		    u->card.slot0_num_apps != 1U) {
			memset(&u->card, 0, sizeof(u->card));
			ctx->d97i.skipped++;
			return;
		}
		u->status_rx_cnt++;
		ctx->d97i.authorised = true;
		mpss_m2_uim_maybe_provision(ctx);
		ctx->d97i.authorised = false;
		memset(u->card.slot0_first_usim.aid, 0, sizeof(u->card.slot0_first_usim.aid));
		memset(u->card.gw_pri_app.aid, 0, sizeof(u->card.gw_pri_app.aid));
		return;
	}
	if (msg_id == QMI_UIM_EVENT_REG && flags == QMI_FLAG_RESP) {''')
edit('if (!m2_validate_tlv_stream(tlvs, tlv_len, true, &res, &err) && !res) {\n\t\t\tsay("D97 malformed radio response dropped\\n");\n\t\t\treturn;\n\t\t}\n\t\tu->prov_resp_rx', '''if ((!m2_validate_tlv_stream(tlvs, tlv_len, true, &res, &err) && !res) || (!res && err)) {
			say("D97 malformed radio response dropped\\n");
			return;
		}
		u->prov_resp_rx''')
edit('if (m2_en && (dms_online || uim_prov) &&','''if (bb_bridge && uim_prov && (mode != 5U || m2_en || uim_prov != 1U ||
	    keep || ssr_max || timeout_s != 60U || !ipa_en)) {
		say("D97i invalid profile\\n");
		return;
	}
	if (m2_en && (dms_online || uim_prov) &&''')
edit('ctx->m2.uim.active = (m2_en || bb_bridge);','''ctx->d97i.enabled = bb_bridge && mode == 5U && uim_prov == 1U;
		ctx->m2.uim.active = (m2_en || bb_bridge);''')
edit('while (__atomic_load_n(&mpss_m1_stop_req, __ATOMIC_ACQUIRE) == 0U && !glp->broken) {','''if (ctx->d97i.enabled) ctx->d97i.deadline = bounded_deadline - 5000U;
			while (__atomic_load_n(&mpss_m1_stop_req, __ATOMIC_ACQUIRE) == 0U && !glp->broken) {''')
i=s.index('\t\t\t\t\tif (__atomic_exchange_n(&mpss_bb_uim_prov_req')
j=s.index('\n\t\t\t\t}\n\n\t\t\t\t/* GNSS',i)
s=s[:i]+'''					uint32_t map = __atomic_exchange_n(&mpss_bb_uim_prov_req, 0U, __ATOMIC_ACQ_REL);
					if (map || ctx->d97i.pending) {
						uint32_t reads = ctx->d97i.queried;
						d97i_step(ctx, now_ms(), map);
						if (reads != ctx->d97i.queried) did_work = true;
					}'''+s[j:]
edit('if (ctx->bb_bridge_active) d96j_bridge_snapshot(4U);','if (ctx->bb_bridge_active) { d97i_status(ctx, 4U); d96j_bridge_snapshot(4U); }')
edit('if (ctx->bb_bridge_active && last != ctx->d96i.round) d96j_bridge_snapshot(ctx->d96i.round);','''if (ctx->bb_bridge_active && last != ctx->d96i.round) {
						d97i_status(ctx, ctx->d96i.round);
						d96j_bridge_snapshot(ctx->d96i.round);
					}''')
edit('q->dms_op_mode = obs->dms_op_mode;', '''q->dms_op_mode = obs->dms_op_mode;
		if (q->dms_op_mode != 0) d97i_cancel(ctx);''')
edit('if (published96) hakios_bb_bridge_set_modem_ready(false);','if (published96) { d97i_cancel(ctx); hakios_bb_bridge_set_modem_ready(false); }')
assert s.count('ctx->d96i.pending = 0;')==2
s=s.replace('ctx->d96i.pending = 0;', 'ctx->d96i.pending = 0; if (ctx->bb_bridge_active) { d97i_cancel(ctx); ctx->m2.uim.prov_txn = 0; }')
edit('ctx->m2.uim.prov_enabled = false;\n\t\t\tctx->m2.dms_online_enabled = false;\n\t\t\t/* Best-effort LPM','''ctx->m2.uim.prov_enabled = false;
			if (ctx->bb_bridge_active) d97i_cancel(ctx);
			ctx->m2.dms_online_enabled = false;
			/* Best-effort LPM''')
edit('if (res == 0U) {\n\t\t\tqmi_send_empty_req(&ctx->gl, QRTR_LOCAL_PORT_UIM, q->uim_node, q->uim_port,\n\t\t\t    0x2101U, QMI_UIM_GET_CARD_STATUS);', """if (res == 0U && (!ctx->bb_bridge_active ||
		    (ctx->bb_ready_gate.published && ctx->m2.uim.prov_enabled &&
		     !__atomic_load_n(&mpss_m1_stop_req, __ATOMIC_ACQUIRE) &&
		     now_ms() < ctx->d97i.deadline))) {
			qmi_send_empty_req(&ctx->gl, QRTR_LOCAL_PORT_UIM, q->uim_node, q->uim_port,
			    0x2101U, QMI_UIM_GET_CARD_STATUS);""")
finish()
s=(b/'build97h.py').read_text().replace('97h','97i').replace('97g','97h').replace(json.loads(P('../dada-port97g/verified97g.json').read_bytes())['kernel'],json.loads((b/'verified97h.json').read_bytes())['kernel'])
s=s.replace("('port85-'+f.stem+built.suffix)","(('port85-' if f.stem=='hakios_bb_qmux' else '')+f.stem+built.suffix)")
P('build97i.py').write_text(s,newline='\n')
