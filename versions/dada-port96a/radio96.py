from pathlib import Path as P
import difflib,shutil
shutil.copytree('include','newinc',dirs_exist_ok=True)
def read(f):
 global src,s,path
 path=P(f);src=s=path.read_text() if path.parent!=P('.') else (P('orig')/f).read_text()
def sub(a,b):
 global s
 assert s.count(a)==1,(path,a,s.count(a))
 s=s.replace(a,b)
def save():
 path.write_text(s)
 P(path.name+'.patch').write_text(''.join(difflib.unified_diff(src.splitlines(True),s.splitlines(True),'a/'+path.name,'b/'+path.name)))
read('newinc/sys/hakios_bb_efs.h')
sub('int      hakios_bb_efs_load(void);','int      hakios_bb_efs_load(void);\nint      hakios_bb_efs_check_layout(void);')
save()
read('hakios_bb_efs.c')
# On dada accept relocated known types only after primary and backup agree.
sub('static int\nefs_parse_lun5_gpt',r'''static bool
d96_secondary(uint8_t *scratch, uint64_t backup, uint64_t last,
    uint32_t blocks, uint32_t count, uint32_t crc, const uint8_t *guid,
    uint64_t first, const uint8_t *entries)
{
	if (backup <= blocks || backup - blocks <= last ||
	    efs_read_lun5(backup * EFS_SECTOR_BYTES, scratch, EFS_SECTOR_BYTES)) return false;
	uint32_t n = efs_le32(scratch+12);
	if (memcmp(scratch,"EFI PART",8) || efs_le32(scratch+8)!=0x10000u ||
	    n<92 || n>EFS_SECTOR_BYTES || efs_le32(scratch+20) ||
	    efs_le32(scratch+16)!=efs_gpt_crc32(scratch,n,true) ||
	    efs_le64(scratch+24)!=backup || efs_le64(scratch+32)!=1 ||
	    efs_le64(scratch+40)!=first || efs_le64(scratch+48)!=last ||
	    memcmp(scratch+56,guid,16) || efs_le64(scratch+72)!=backup-blocks ||
	    efs_le32(scratch+80)!=count || efs_le32(scratch+84)!=128 ||
	    efs_le32(scratch+88)!=crc) return false;
	for (uint32_t i=0;i<blocks;i++) {
		size_t nbytes = (size_t)count * 128u - i * EFS_SECTOR_BYTES;
		if (nbytes > EFS_SECTOR_BYTES) nbytes = EFS_SECTOR_BYTES;
		if (efs_read_lun5((backup-blocks+i)*EFS_SECTOR_BYTES,scratch,EFS_SECTOR_BYTES) ||
		    memcmp(scratch,entries+i*EFS_SECTOR_BYTES,nbytes)) return false;
	}
	return true;
}

static int
efs_parse_lun5_gpt''')
sub('EFS_FREE(hdr, EFS_SECTOR_BYTES);\n\thdr = NULL;', '''uint8_t guid96[16];
	memcpy(guid96,hdr+56,16);
	EFS_FREE(hdr, EFS_SECTOR_BYTES);
	hdr = NULL;
	if (!efs_gpt_entry_used(guid96)) return EINVAL;''')
sub('for (uint32_t i = 0; i < entry_count; i++) {',r'''hdr = (uint8_t *)EFS_ALLOC(EFS_SECTOR_BYTES);
	if (!hdr) { EFS_FREE(entries,entries_bytes); return ENOMEM; }
	bool mirror = d96_secondary(hdr,backup_lba,last_usable,entry_blocks,entry_count,
	    entries_crc,guid96,first_usable,entries);
	EFS_FREE(hdr,EFS_SECTOR_BYTES);
	if (!mirror) { EFS_FREE(entries,entries_bytes); return EINVAL; }

	for (uint32_t i = 0; i < entry_count; i++) {''')
sub('/* Track ztecfg bounds ONLY',r'''/* A second name for any sector invalidates the entire map. */
		if (!efs_gpt_entry_used(e+16)) { EFS_FREE(entries,entries_bytes); return EINVAL; }
		for (uint32_t j=0; j<i; j++) {
			const uint8_t *old = entries + (size_t)j * EFS_GPT_ENTRY_BYTES;
			if (efs_gpt_entry_used(old) && (!memcmp(old+16,e+16,16) ||
			    !efs_ranges_disjoint(ef,el,efs_le64(old+32),efs_le64(old+40)))) {
				EFS_FREE(entries,entries_bytes); return EINVAL;
			}
		}
		for (unsigned p=0;p<(unsigned)HAKIOS_EFS_COUNT;p++) {
			bool named = efs_gpt_name_eq_ascii(e+56,g_efs_part_specs[p].name);
			bool typed = !memcmp(e,g_efs_part_specs[p].type_guid,16);
			if (named != typed) { EFS_FREE(entries,entries_bytes); return EINVAL; }
		}
		/* Track ztecfg bounds ONLY''')
a=s.index('/* Cross-check geometry against verified NX789J')
sub(s[a:s.index('bytes = sectors * EFS_SECTOR_BYTES;',a)],r'''/* Only use LBAs from this device. Keep known size and type checks. */
			if (sectors != g_efs_part_specs[p].expected_sectors) {
				EFS_LOG("D96 unsupported EFS length %s %llu\n",g_efs_part_specs[p].name,
				    (unsigned long long)sectors);
				EFS_FREE(entries,entries_bytes); return EINVAL;
			}
			''')
sub('/* ---- Public EFS Snapshot',r'''int
hakios_bb_efs_check_layout(void)
{
	struct efs_gpt_geom g;
	int err = efs_parse_lun5_gpt(&g);
	if (!err) {
		for (unsigned i=0;i<(unsigned)HAKIOS_EFS_COUNT;i++)
			EFS_LOG("D96 GPT %s first=%llu blocks=%llu\n",g_efs_part_specs[i].name,
			    (unsigned long long)g.first_lba[i],(unsigned long long)(g.size_bytes[i]/EFS_SECTOR_BYTES));
	}
	return err;
}

/* ---- Public EFS Snapshot''')
sub('return EFS_ATOMIC_LOAD_BOOL(&g_efs_ready);','return EFS_ATOMIC_LOAD_BOOL(&g_efs_ready) && !hakios_bb_efs_tamper_latched();')
s=s.replace("if (!EFS_ATOMIC_LOAD_BOOL(&g_efs_ready) || g_efs_parts[p].ram","if (!hakios_bb_efs_ready() || g_efs_parts[p].ram")
sub('out->ready = EFS_ATOMIC_LOAD_BOOL(&g_efs_ready)', 'out->ready = hakios_bb_efs_ready()')
sub('return 0; /* Idempotent: keep existing RAM shadow & boot SHA-256 intact */', 'return hakios_bb_efs_tamper_latched() ? EIO : 0;')
save()
read('newinc/sys/hakios_bb_bridge.h')
sub('struct hakios_bb_qmux {','''struct hakios_bb_qmux {
	/* D96: keep identity across slot reuse, including shared NAS ports. */
	uint64_t next_generation, generation[HAKIOS_BB_MAX_CLIENTS];''')
sub('uint32_t modem_len;', 'uint32_t owner_slot;\n\tuint64_t owner_generation;\n\tuint32_t modem_len;')
sub('void     hakios_bb_qmux_init(','''bool hakios_bb_qmux_current96(const struct hakios_bb_qmux *q, uint32_t slot,
    uint64_t generation, uint32_t node, uint32_t port);
void     hakios_bb_qmux_init(''')
save()
read('hakios_bb_qmux.c')
sub('q->clients[slot].used = 1U;', '''if (!++q->next_generation) ++q->next_generation;
			q->generation[slot] = q->next_generation;
			q->clients[slot].used = 1U;''')
sub('r.action = HAKIOS_BB_ACT_TO_MODEM;', '''r.owner_slot = (uint32_t)slot;
	r.owner_generation = q->generation[slot];
	r.action = HAKIOS_BB_ACT_TO_MODEM;''')
sub('/* ---- Main modem -> host QRTR ingress ---- */',r'''/* K90 queued-client lifetime check adapted to the existing pooled NAS transport.
 * The MPSS pump owns server events. Called under the same lock as QMUX dispatch. */
bool
hakios_bb_qmux_current96(const struct hakios_bb_qmux *q, uint32_t slot,
    uint64_t generation, uint32_t node, uint32_t port)
{
	if (!q || !generation || slot >= HAKIOS_BB_NAS_POOL_SLOT_BASE ||
	    !q->clients[slot].used || q->clients[slot].release_pending ||
	    q->generation[slot] != generation || node != 0 || !port) return false;
	for (uint32_t i=0; i<HAKIOS_BB_MAX_SERVERS; i++) {
		const struct hakios_bb_qmi_server *s = &q->servers[i];
		if (s->present && s->service == q->clients[slot].service &&
		    s->node == node && s->port == port) return true;
	}
	return false;
}

/* ---- Main modem -> host QRTR ingress ---- */''')
save()
read('HakiosBaseband.cpp')
sub('struct bb_tx_item {','struct bb_tx_item {\n\tuint64_t generation;\n\tuint32_t slot;')
sub('bb_queue_tx_owned_locked(uint32_t local_port,','bb_queue_tx_owned_locked(uint32_t slot, uint64_t generation, uint32_t local_port,')
sub('g_bb->txq[tail].local_port = local_port;', '''if (!hakios_bb_qmux_current96(&g_bb->qmux,slot,generation,dst_node,dst_port)) {
		g_bb->tx_dropped++; return false;
	}
	g_bb->txq[tail].generation = generation;
	g_bb->txq[tail].slot = slot;
	g_bb->txq[tail].local_port = local_port;''')
sub('bb_queue_tx_owned_locked(r.local_port,','bb_queue_tx_owned_locked(r.owner_slot, r.owner_generation, r.local_port,')
sub('if (tx_fn == nullptr) {\n\t\t\tIOFreeData(batch[i].data, batch[i].len);', '''IOLockLock(g_bb->lock);
		bool current96 = tx_fn && tx_fn == g_bb->tx_fn && tctx == g_bb->transport_ctx &&
		    hakios_bb_qmux_current96(&g_bb->qmux, batch[i].slot, batch[i].generation,
		        batch[i].dst_node,batch[i].dst_port);
		IOLockUnlock(g_bb->lock);
		if (!current96) {
			IOFreeData(batch[i].data, batch[i].len);''')
save()
read('hakios_nx789j_modem.c')
sub('/* Load M0 EFS read-only RAM shadow (if available; gracefully falls back to all-zero ephemeral RAM) */', '/* D96: a live bridge must never use an empty substitute for calibration. */')
a=s.index('if (!mpss_iomap_open(&smem_map',s.index('/* D96: a live bridge'))
s=s[:a]+r'''if (bb_bridge && (!efs_ready || hakios_bb_efs_verify() != 0 || !hakios_bb_efs_ready())) {
		say("D96 bridge stopped: no verified EFS RAM snapshot\n");
		mpss_m1_sync_stats(ctx,"efs_unverified",keep,ssr_max,0U,0U,t_m1_start,now_ms(),false,0U,false,-1,false,"");
		kfree_data(ctx,sizeof(*ctx));
		return;
	}

	'''+s[a:]
sub('if (bb_bridge) {\n\t\t(void)hakios_bb_bridge_start();',r'''if (bb_bridge) {
		if (!hakios_bb_bridge_start()) {
			say("D96 bridge publication failed\n");
			goto final_cleanup;
		}''')
sub('redwood_gps_on_qrtr_server(svc, inst, node, port);',r'''redwood_gps_on_qrtr_server(svc, inst, node, port);
		if (ctx->bb_bridge_active && (svc==QMI_SVC_DMS || svc==QMI_SVC_UIM || svc==QMI_SVC_NAS) &&
		    (node != 0 || !port)) break;''')
sub('uint32_t svc = ctrl.w[0], node = ctrl.w[2], port = ctrl.w[3];\n\t\tif (ctx->ipa_hw_started',r'''uint32_t svc = ctrl.w[0], node = ctrl.w[2], port = ctrl.w[3];
		if (ctx->bb_bridge_active && !node) {
			if (svc==QMI_SVC_DMS && q->dms_port==port) q->dms_found=false;
			if (svc==QMI_SVC_UIM && q->uim_port==port) q->uim_found=false;
			if (svc==QMI_SVC_NAS && ctx->m2.nas.port==port) {
				q->nas_found=false;
				ctx->m2.nas.found=false;
			}
		}
		if (ctx->ipa_hw_started''')
sub('q->hello_sent = false;\n\t\t}\n\t\tsay("mpss-m1:   QRTR BYE',r'''q->hello_sent = false;
			if (ctx->bb_bridge_active) {
				q->dms_found=q->uim_found=q->nas_found=false;
				ctx->m2.nas.found=ctx->wda_found=ctx->wds_found=false;
				ctx->dpm_opened=ctx->dpm_open_sent=ctx->dpm_found=false;
				if (ctx->bb_ready_gate.published) hakios_bb_bridge_set_modem_ready(false);
				memset(&ctx->bb_ready_gate,0,sizeof(ctx->bb_ready_gate));
				hakios_bb_bridge_ssr_notify();
			}
		}
		say("mpss-m1:   QRTR BYE''')
start=s.index('static bool\nmpss_bb_ready_eval(')
end=s.index('\n}',start)+2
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
sub('kfree_data(ctx,sizeof(*ctx));','hakios_fat16_fini(&ctx->fat);\n\t\tkfree_data(ctx,sizeof(*ctx));')
sub('if (!m1_rmtfs_match_path(path, &is_efs, &efs_part)) {','if (!m1_rmtfs_match_path(path, &is_efs, &efs_part) || (is_efs && !hakios_bb_efs_ready())) {')
sub('if (vf == NULL || r->bounce == NULL || r->bounce_sz == 0U ||','if (vf == NULL || (vf->use_efs && !hakios_bb_efs_ready()) || r->bounce == NULL || r->bounce_sz == 0U ||')
sub('if (vf->use_efs && hakios_bb_efs_ready()) {','if (vf->use_efs) {')
sub('if (direction != 0U && vf->use_efs && hakios_bb_efs_ready()) {','if (direction != 0U && vf->use_efs) {')
sub('uint32_t mode = mpss_probe_mode;',r"""uint32_t mode = mpss_probe_mode;
	if (mode == 0U) {
		/* Dada metadata-only worker. Never boot MPSS or load EFS payloads here. */
		uint64_t deadline96;
		clock_interval_to_deadline(16000, NSEC_PER_MSEC, &deadline96);
		if (assert_wait_deadline((event_t)&mpss_probe_mode, THREAD_UNINT, deadline96) == THREAD_WAITING)
			(void)thread_block(THREAD_CONTINUE_NULL);
		int layout = hakios_bb_efs_check_layout();
		say("D96 EFS metadata-only check rc=%d\n",layout);
		thread_terminate(current_thread());
		return;
	}""")
sub('if (!PE_parse_boot_argn("mpss_probe", &mode, sizeof(mode)) || mode == 0) {\n\t\treturn;',r"""if (!PE_parse_boot_argn("mpss_probe", &mode, sizeof(mode)) || mode == 0) {
		uint32_t check96 = 0;
		const char *dev96 = hakios_soc_device();
		if (!dev96 || strcmp(dev96,"dada") ||
		    !PE_parse_boot_argn("dada_gpt_check",&check96,sizeof(check96)) || check96 != 1u) return;
		mode = 0;""")
save()
