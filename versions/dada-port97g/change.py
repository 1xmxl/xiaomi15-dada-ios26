from pathlib import Path as P
import json,difflib,shutil
base=P('../dada-port97f')
old=json.loads(P('../dada-port97e/verified97e.json').read_bytes())['kernel']
new=json.loads((base/'verified97f.json').read_bytes())['kernel']
P("build97g.py").write_text((base/'build97f.py').read_text().replace("97f","97g").replace("97e","97f").replace(old,new),newline='\n')
f=P("HakiosBaseband.cpp")
P("orig").mkdir(exist_ok=True)
shutil.copyfile(base/f,P("orig")/f)
src=s=(base/f).read_text()
def edit(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
edit('bool                          d97e_registered;', '''bool                          d97e_registered;
	bool                          d97g_wait_qmux, d97g_matched;
	uint32_t                      d97g_early, d97g_bad_svc, d97g_physical, d97g_route;
	uint32_t                      d97g_assigned, d97g_forwarded;''')
edit('rt->fake_boot = (fake_boot != 0U);','''rt->fake_boot = (fake_boot != 0U);
	rt->d97g_wait_qmux = !rt->fake_boot && mpss_probe == 5U;''')
m='/* ---- Host channel write dispatcher'
edit(m,m)
marker='static IOReturn\nbb_host_write_dispatch'
edit(marker,'''/* Only the diagnostic bridge has a long gap between IOKit and MPSS.
 * Keep PBL, SAHARA, the DT node and non-radio services available at boot. */
static bool
d97g_deferred(bool wait, uint32_t idx)
{
	return wait && (idx == HAKIOS_BB_CH_QMUX1 || idx == HAKIOS_BB_CH_QMUX2);
}

static uint32_t
d97g_bit(uint32_t service)
{
	switch (service) {
	case HAKIOS_BB_SVC_DMS: return 1U;
	case HAKIOS_BB_SVC_NAS: return 2U;
	case HAKIOS_BB_SVC_UIM: return 4U;
	case HAKIOS_BB_SVC_WDS: return 8U;
	case HAKIOS_BB_SVC_WDA: return 16U;
	default: return 0U;
	}
}

/* Inspect only the bridge's own control responses. No payloads are logged. */
static void
d97g_result_locked(hakios_bb_runtime *rt, const struct hakios_bb_qmux_result &r,
    const uint8_t *response)
{
	if (!rt->d97g_wait_qmux) return;
	if (r.action == HAKIOS_BB_ACT_TO_MODEM) {
		rt->d97g_route++;
		rt->d97g_forwarded |= d97g_bit(r.service);
		return;
	}
	if (r.action != HAKIOS_BB_ACT_TO_HOST || r.host_count == 0U ||
	    r.host_len[0] < 19U || response[4] != HAKIOS_BB_SVC_CTL ||
	    response[8] != HAKIOS_BB_CTL_GET_CLIENT_ID || response[9] != 0U ||
	    response[12] != 2U || response[13] != 4U || response[14] != 0U) return;
	if (response[15] != 0U) {
		if (response[17] == HAKIOS_BB_QMI_ERR_BAD_SVC && response[18] == 0U)
			rt->d97g_bad_svc++;
	} else if (r.cid != 0U && !hakios_bb_is_local_service(r.service)) {
		rt->d97g_physical++;
		rt->d97g_assigned |= d97g_bit(r.service);
	}
}

'''+marker)
edit('if (ch_idx != HAKIOS_BB_CH_SAHARA || g_bb->fake_boot)\n\t\tsvc->registerService();','''if (!d97g_deferred(g_bb->d97g_wait_qmux, ch_idx) &&
	    (ch_idx != HAKIOS_BB_CH_SAHARA || g_bb->fake_boot))
		svc->registerService();''')
edit('g_bb->ch[ch_idx].frames_in++;\n\t\tstruct hakios_bb_qmux_result r', '''/* Guard direct users of an attached but unmatched interface as well. */
		if (g_bb->d97g_wait_qmux && (!g_bb->modem_ready || !g_bb->d97g_matched)) {
			g_bb->d97g_early++;
			IOLockUnlock(g_bb->lock);
			IOFreeData(stage, sizeof(*stage));
			return kIOReturnNotReady;
		}
		g_bb->ch[ch_idx].frames_in++;
		struct hakios_bb_qmux_result r''')
edit('if (host_ctl_sync && r.action', '''d97g_result_locked(g_bb, r, stage->host[0]);
		if (host_ctl_sync && r.action''')
edit('g_bb->modem_ready = ready;', '''g_bb->modem_ready = ready;
	/* Claim both matches under lock. IOKit may re-enter us on registration.
	 * MPSS invokes this after transport binding and stable QMI/IPA/DPM. */
	AppleBasebandPCIInterface *first = nullptr, *second = nullptr;
	if (ready && g_bb->d97g_wait_qmux && !g_bb->d97g_matched &&
	    g_bb->published && g_bb->tx_fn && g_bb->transport_ctx &&
	    g_bb->svc_ifaces[HAKIOS_BB_CH_QMUX1] && g_bb->svc_ifaces[HAKIOS_BB_CH_QMUX2]) {
		g_bb->d97g_matched = true;
		first = g_bb->svc_ifaces[HAKIOS_BB_CH_QMUX1];
		second = g_bb->svc_ifaces[HAKIOS_BB_CH_QMUX2];
	}''')
edit('bb_publish_bootstage(next_stage, true);\n\tif (svc_bb != nullptr) {','''if (first && second) {
		first->registerService();
		second->registerService();
	}
	bb_publish_bootstage(next_stage, true);
	if (svc_bb != nullptr) {''')
edit('unsigned requests = g_bb->d97f_requests, left = g_bb->d97f_remaining;', '''unsigned match = g_bb->d97g_matched, blocked = g_bb->d97g_early;
	unsigned bad = g_bb->d97g_bad_svc, remote = g_bb->d97g_physical, route = g_bb->d97g_route;
	unsigned assigned = g_bb->d97g_assigned, forwarded = g_bb->d97g_forwarded;
	unsigned requests = g_bb->d97f_requests, left = g_bb->d97f_remaining;''')
edit('snprintf(line, sizeof(line), "D97f exchange',r'''snprintf(line, sizeof(line), "D97g qmux phase=%u matched=%u blocked=%u bad_svc=%u remote=%u route=%u assigned=%u forwarded=%u\n",
	    phase, match, blocked, bad, remote, route, assigned, forwarded);
	loader_log_line(line);
	snprintf(line, sizeof(line), "D97f exchange''')
f.write_text(s,newline='\n')
P(f.name+'.patch').write_text(''.join(difflib.unified_diff(src.splitlines(True),s.splitlines(True),'a/'+f.name,'b/'+f.name)),newline='\n')

