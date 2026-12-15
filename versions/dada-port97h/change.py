from pathlib import Path as P
import json,shutil,difflib
b=P('../dada-port97g')
P('orig').mkdir(exist_ok=True)
def begin(name):
 global f,s,src
 f=P(name)
 shutil.copyfile(b/f,P('orig')/f)
 src=s=(b/f).read_text()
def edit(a,r):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,r)
def finish():
 f.write_text(s,newline='\n')
 P(f.name+'.patch').write_text(''.join(difflib.unified_diff(src.splitlines(True),s.splitlines(True),'a/'+f.name,'b/'+f.name)),newline='\n')
begin('hakios_bb_qmux.c')
edit('/* 0xe3..0xe4, 0xe7..0xed, MS (0x52), COEX (0x22): strictly NOT_SUPPORTED */\n\t\tresp_err = HAKIOS_BB_QMI_ERR_NOT_SUPPORTED;', '''/* K90 P13: only the five Apple coexistence hints are local no-ops. */
		bool coex = service == HAKIOS_BB_SVC_COEX &&
		    (msg_id == 0x4BU || msg_id == 0x4DU || msg_id == 0x4EU ||
		     msg_id == 0x55U || msg_id == 0x58U);
		resp_err = coex ? HAKIOS_BB_QMI_ERR_NONE : HAKIOS_BB_QMI_ERR_NOT_SUPPORTED;''')
edit('if (msg_id == 0x006EU) { /* MapProvisioningSessionToSlot', '''/* Keep the modem-selected subscriptions intact during the diagnostic. */
		if (msg_id == 0x0038U || msg_id == 0x0046U)
			return APPLE_MSG_REPLY_UNSUPP;
		if (msg_id == 0x006EU) { /* MapProvisioningSessionToSlot''')
edit('if (msg_id >= 0x5550U && msg_id <= 0x5553U)', '''if (msg_id == 0x004EU) return APPLE_MSG_REPLY_UNSUPP;
		if (msg_id >= 0x5550U && msg_id <= 0x5553U)''')
edit('if (msg_id == 0x00CDU) {', '''/* Keep the carrier attach profile. No APN is written to MPSS. */
		if (msg_id == 0x00C8U) return APPLE_MSG_REPLY_OK;
		if (msg_id == 0x00CDU) {''')
edit('if (service == HAKIOS_BB_SVC_NAS) {\n\t\tswitch (tlv_type)', '''if (service == HAKIOS_BB_SVC_NAS) {
		if (msg_id == 0x0033U && tlv_type >= 0xA0U) return true;
		switch (tlv_type)''')
edit('enum apple_msg_policy pol = classify_std_msg(service, msg_id);','''enum apple_msg_policy pol = classify_std_msg(service, msg_id);
	/* The TLV stream was fully validated above. Never forward an empty
	 * selection request when stripping only Apple-specific preferences. */
	if (service == HAKIOS_BB_SVC_NAS && msg_id == 0x0033U && tlv_len != 0U) {
		uint32_t p = 0U;
		while (p < tlv_len && tlvs[p] >= 0xA0U)
			p += 3U + (uint32_t)bb_rd16(tlvs + p + 1U);
		if (p == tlv_len) pol = APPLE_MSG_REPLY_OK;
	}''')
finish()
begin('HakiosBaseband.cpp')
edit('bool                          d97e_registered;', '''uint32_t                      d97h_policy[9];
	bool                          d97e_registered;''')
edit('bb_recent_qmi_push(&g_bb->recent_qmi, rdir,', '''/* Count selected messages only. No SIM identifiers, APNs or TLVs. */
			uint32_t *cnt = g_bb->d97h_policy;
			if (data[4] == HAKIOS_BB_SVC_UIM && rmsg == 0x38U) cnt[0]++;
			if (data[4] == HAKIOS_BB_SVC_UIM && rmsg == 0x46U) cnt[1]++;
			if (data[4] == HAKIOS_BB_SVC_DSD && rmsg == 0x4EU) cnt[2]++;
			if (data[4] == HAKIOS_BB_SVC_WDS && rmsg == 0xC8U) cnt[3]++;
			if (data[4] == HAKIOS_BB_SVC_COEX && !rerr) cnt[4]++;
			if (data[4] == HAKIOS_BB_SVC_NAS && rmsg == 0x33U) cnt[rdir ? 5 : 6]++;
			if (data[4] == HAKIOS_BB_SVC_DMS && rmsg == 0x2EU &&
			    r.evt_ms_kind == HAKIOS_BB_MS_DMS_SET_OP_MODE && r.evt_ms_a == 4U) cnt[7]++;
			if (data[4] == HAKIOS_BB_SVC_UIM && rmsg == 0x6EU) cnt[8]++;
			bb_recent_qmi_push(&g_bb->recent_qmi, rdir,''')
edit('unsigned match = g_bb->d97g_matched,', '''uint32_t policy[9];
	memcpy(policy, g_bb->d97h_policy, sizeof(policy));
	unsigned match = g_bb->d97g_matched,''')
edit('snprintf(line, sizeof(line), "D97g qmux',r'''snprintf(line, sizeof(line), "D97h policy phase=%u prov=%u slot=%u dds=%u attach=%u coex=%u nas_local=%u nas_route=%u reset=%u map=%u\n",
	    phase, policy[0], policy[1], policy[2], policy[3], policy[4], policy[5], policy[6], policy[7], policy[8]);
	loader_log_line(line);
	snprintf(line, sizeof(line), "D97g qmux''')
finish()
s=(b/'build97g.py').read_text().replace('97g','97h').replace('97f','97g').replace(json.loads(P('../dada-port97f/verified97f.json').read_bytes())['kernel'],json.loads((b/'verified97g.json').read_bytes())['kernel'])
edit(" built=P(cc((", """ if f.suffix=='.c':
  built=P(cc(('bsd/DEVELOPMENT/hakios_dada_dpu.o','bsd/dev/'+f.name,f.read_text(),['-I',str(hdr),'-I',str(hdr/'dev')]))[1])
  return built.replace(d/('port85-'+f.stem+built.suffix))
 built=P(cc((""")
s=s.replace("a.name.removeprefix('port85-')","a.name").replace("set(seq))==1","set(seq))==2").replace("1145 unchanged","1144 unchanged")
P('build97h.py').write_text(s,newline='\n')
