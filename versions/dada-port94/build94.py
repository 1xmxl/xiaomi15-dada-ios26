from base94 import *
import difflib
def edit(s,a,b,n=1):
 assert s.count(a)==n,(a,s.count(a))
 return s.replace(a,b)
def patch(name,a,b):
 P(name+'.patch').write_text(''.join(difflib.unified_diff(a.splitlines(True),b.splitlines(True),'old/'+name,'new/'+name)))
assert len(files)==1146 and all(h(i)==manifest[str(i)] for i in files)
original=(base/'hakios_dada_cpu.c').read_text()
s=edit(original,'static void\ngovernor_thread(',P('diag94.inc').read_text()+'\nstatic void\ngovernor_thread(')
s=edit(s,'\tg_gov_running = true;', '''	uint32_t diag = 0, prime_mask94 = 0;
	PE_parse_boot_argn("dada_diag", &diag, sizeof(diag));
	bool active94 = false;
	if (domains != 2u || cpus > 8u) diag = 0;
	if (diag) {
		for (uint32_t c = 0; c < cpus; c++)
			if (cluster[c] == 1) prime_mask94 |= 1u << c;
	}
	g_gov_running = true;''')
s=edit(s,'\t\tuint32_t eff_cap[4] = { 0 };','''		uint32_t entry94[2] = { 0 }, ib94 = cur_ddr_ib;
		if (diag) {
			if (panel_dark || window_ms > 500u) {
				active94 = false;
			} else {
				if (!active94) {
					d94_reset();
					d94_ramp[0] = d94_ramp[1] = 0;
#ifdef D94_SCHED
					d94_scheduler(0, prime_mask94, false);
#endif
					active94 = true;
				}
				if (short_sample) d94_early++;
				entry94[0] = level[0];
				entry94[1] = level[1];
				d94_flags[0] = d94_flags[1] = 0;
			}
		}
		uint32_t eff_cap[4] = { 0 };''')
s=edit(s,'\t\t\t\t\teff_cap[d] = b_lvl;', '''					if (active94 && d < 2u) d94_flags[d] |= 1u;
					eff_cap[d] = b_lvl;''')
s=edit(s,'\t\t\t\t\twant = capped;', '''					if (active94 && d < 2u) d94_flags[d] |= 2u;
					want = capped;''')
s=edit(s,'\t\t\tif (boost_khz != 0 && level[d] < MIN(s1_bwant, eff_cap[d])) {','''			if (active94 && d < 2u && want != level[d]) d94_bins[d].errors++;
			if (boost_khz != 0 && level[d] < MIN(s1_bwant, eff_cap[d])) {''')
s=edit(s,'\t\tif (!short_sample && !panel_dark) {\n\t\t\tsample_ms += window_ms;', '''		if (diag) {
			if (active94 && !short_sample)
				d94_sample(window_ms, gov_uptime_s, entry94, cap, eff_cap, busy,
				    busy_sum, dom_temp, batt_dc, ib94, ddr_pairs, ddr_failed,
				    cpu_online_mask, therm_split, prime_mask94,
				    g_batt_therm_en ? batt_therm_lvl : 0u, temp, fan_duty_now, compute_burst, g_cpu_profile);
		} else if (!short_sample && !panel_dark) {
			sample_ms += window_ms;''')
patch('hakios_dada_cpu.c',original,s)
o=(root/'dada-port87/sched_prim.c').read_text()
q=edit(o,'bool sched_stats_active;', 'bool sched_stats_active;\n'+P('sched94.inc').read_text())
for pad in ('\t'*4,'\t'*2):
 q=edit(q,'\n'+pad+'thread->p_switch++;','\n'+pad+'thread->p_switch++;\n'+pad+'d94_charge(processor->cpu_id, 0, 1);')
q=edit(q,'\t\tassert(latency >= self->same_pri_latency);','''		assert(latency >= self->same_pri_latency);
		d94_charge(processor->cpu_id, 1, 1);
		d94_charge(processor->cpu_id, 2, latency);''')
q=edit(q,'\t\t\t\tif (consumed > 0) {','''				if (consumed > 0 && thread->th_sched_bucket == TH_BUCKET_SHARE_BG)
					d94_charge(processor->cpu_id, 3, (uint64_t)consumed);
				if (consumed > 0) {''')
patch('sched_prim.c',o,q)
for tag in ['main','sched']:
 d='dada-port94/'+tag
 changed=[cpu(d,('#define D94_SCHED 1\n' if tag=='sched' else '')+s)]
 if tag=='sched':changed.append(build(d,'sched_prim',q))
 objects={i.name:i for i in changed}
 seq=[objects.get(i.name,i) for i in files]
 assert len(set(seq)-set(files))==len(changed)
 a=link(tag,seq)
 assert link(tag,seq)==a
 print('PASS deterministic',tag,'changed',list(objects),flush=True)

