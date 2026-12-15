from base95 import *
import difflib
old=root/'dada-port94'
def change(s,a,b,n=1):
 assert s.count(a)==n,(a[:80],s.count(a))
 return s.replace(a,b)
def diff(name,a,b):
 P(name+'.patch').write_text(''.join(difflib.unified_diff(a.splitlines(True),b.splitlines(True),'a/'+name,'b/'+name)))
def idle_cc(d,code):
 cc.__globals__['WORK']=d;d.mkdir(exist_ok=True)
 return P(cc(('osfmk/DEVELOPMENT/hakios_cpu_idle.o','osfmk/arm64/hakios_cpu_idle.c',code,[]))[1])
assert len(files)==1146 and all(h(f)==manifest[str(f)] for f in files)
assert h(base/'joined93-kernel')==manifest[str(base/'joined93-kernel')]=='0a61fefaae07ce1dff6677272b608828537d0ce4788a6c7df841002659cdb3db'
io=(old/'hakios_cpu_idle.c').read_text()
co=(base/'hakios_dada_cpu.c').read_text()
assert io.startswith(P('wave53idle.c').read_text())
r=(src/'osfmk/kern/recount.c').read_text()
def func(s,n):
 a=s.index('\n'+n+'(');return s[a:s.index('\n}',a)+2]
for f in ('dada_cpu_thermal_step_cap_w52','dada_cpu_target_khz_w52','dada_cpu_down_hyst_w52','dada_cpu_prime_sc_turbo_cap_w52','dada_cpu_level_for_max_khz','dada_ddr_target_ib_w47'):
 assert func(co,f)==func(P('wave53cpu.c').read_text(),f),f
for f in [idle_cc(w/'control',io),cpu('dada-port95/control',co)]:
 assert h(f)==manifest[str(next(i for i in files if i.name==f.name))],f
 print('PASS baseline object',f.name,h(f))
# W46 uses touch || compute_burst. Quiet decisions and their counters already require !cburst.
start=io.index('\tbool touch = (mode == 1 && !dark)')
end=io.index('\tbool qlight =',start)
before=io[start:end]
touch,burst=before.split('\tbool cburst = ')
after='\tbool cburst = '+burst+touch.replace('mode == 1 && !dark','mode == 1 && !dark && !cburst')
i=change(io,before,after,2)
i=change(i,'\tint mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);\n\tbool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;\n\tuint64_t pmask = hakios_prime_cpu_mask();\n\tbool cburst = (!dark && mode != 0) ? hakios_compute_burst_active_now_w46() : false;', '''	/* These W46 rejections do not require a topology query or a clock read. */
	if (idle_map == 0ULL || (unsigned)cur_cpu >= 64u || pri < 31 || pri >= 80) return false;
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	if (mode == 0 || dark) return false;
	uint64_t pmask = hakios_prime_cpu_mask();
	if (!(pmask & idle_map) || ((pmask >> (unsigned)cur_cpu) & 1ULL)) return false;
	bool cburst = mode != 2 && hakios_compute_burst_active_now_w46();''')
# No W46 or quiet override is possible with no eligible destination.
for sig,check in [
 ('hakios_should_override_idle_hint(int hint_cpu, uint64_t idle_map, int pri)',
  'if (idle_map == 0ULL || (unsigned)hint_cpu >= 64u || pri >= 97) return false;'),
 ('hakios_pick_idle_cpu(uint64_t idle_map, int pri, int *rr_cursor)',
  'if (idle_map == 0ULL) return -1;')]:
 k='\n'+sig+'\n{\n'
 i=change(i,k,k+'\t'+check+'\n')
# Empty or expired hint leases are advisory, never override CPU availability.
a=i.index('\nhakios_should_override_idle_hint(int hint_cpu, uint64_t idle_map, int pri)\n{')
b=i.index('\n	bool cburst',a)
i=i[:b]+'''
	if (mode == 0 || pmask == 0ULL) return false;
	if ((pmask & (1ULL << (unsigned)hint_cpu)) == 0ULL &&
	    (dark || pri < 31 || pri >= 80 || (idle_map & pmask) == 0ULL)) return false;'''+i[b:]
# With no Prime candidate, all policies return the least significant CPU, including in dark mode.
a=i.index('\nhakios_pick_idle_cpu(uint64_t idle_map, int pri, int *rr_cursor)\n{')
b=i.index('\n	bool cburst',a)
i=i[:b]+"""
	if (mode == 0 || pmask == 0ULL) return hakios_lsb_first64(idle_map);
	if ((idle_map & pmask) == 0ULL) {
		os_atomic_inc(&hakios_sched_to_perf, relaxed);
		return hakios_lsb_first64(idle_map);
	}"""+i[b:]
# Reuse the exact idle portion of this XNU version. No extra public kernel ABI.
rec=func(r,'recount_processor_usage')
tail=rec[rec.index('\tuint64_t idle_time ='):rec.index('\t*idle_time_out')]
assert '#define RCT_PR_IDLING (0x1ULL << 63)' in r and 'return state_stamp & ~(RCT_PR_IDLING);' in func(r,'_state_time')
tail=tail.replace('RCT_PR_IDLING','(1ULL << 63)').replace('_state_time(idle_stamp)','(idle_stamp & ~(1ULL << 63))')
i=change(i,'\tstruct recount_usage usage;\n\tuint64_t idle = 0;\n','')
i=change(i,'\trecount_processor_usage(&p->pr_recount, &usage, &idle);\n\treturn idle;', '''	/* Mirror the idle half of kern/recount.c without rolling up unused active usage. */
	struct recount_processor *pr = &p->pr_recount;
'''+tail+'\treturn idle_time;')
# Tables are immutable after discovery. Keep original search for nonmonotonic tables.
c=change(co,'static uint32_t domains;', '''static uint32_t domains;
static bool opp_sorted95[4];
static inline uint32_t
opp_ceiling95(const uint32_t *khz, uint32_t top, uint64_t target, bool sorted)
{
	if (sorted && target > khz[top]) return top;
	uint32_t n = 0;
	while (n < top && khz[n] < target) n++;
	return n;
}''')
c=change(c,'\t\tdom[d].levels = MIN(index, 64u);','''		dom[d].levels = MIN(index, 64u);
		opp_sorted95[d] = dom[d].levels != 0;
		for (uint32_t j = 1; j < dom[d].levels; j++)
			if (dom[d].khz[j-1] >= dom[d].khz[j]) opp_sorted95[d] = false;''')
c=change(c,'if (sorted && target > khz[top])','if (sorted && target >= khz[top])')
a=c.index('\t\t\tuint32_t want = 0;',c.index('\t\t\tuint64_t want_khz = dada_cpu_target_khz_v72'))
b=c.index('\t\t\tif (eff_cap[d] < pre_dark_cap',a)
c=c[:a]+'''			uint32_t top95 = dom[d].top_sustained;
			bool sorted95 = opp_sorted95[d];
			uint32_t want = opp_ceiling95(dom[d].khz, MAX(top95, eff_cap[d]), want_khz, sorted95);
			uint32_t s1_khz = 0;
			if (boost_khz != 0) {
				s1_khz = dada_cpu_touch_boost_khz_v28(eff_mode, g_cpu_profile, boost_khz, d, 1u);
				if (boosted) {
					uint32_t eff_boost = dada_cpu_touch_boost_khz_v28(eff_mode, g_cpu_profile, boost_khz, d, touch_stage);
					uint32_t bwant = opp_ceiling95(dom[d].khz, top95, eff_boost, sorted95);
					want = MAX(want, bwant);
				}
			}
'''+c[b:]
c=change(c,'if (boost_khz != 0 && level[d] < MIN(s1_bwant, eff_cap[d])) {','''/* For increasing OPP tables, level < lower_bound(target) iff khz[level] < target. */
			if (boost_khz != 0 && level[d] < eff_cap[d] && level[d] < top95 &&
			    (sorted95 ? dom[d].khz[level[d]] < s1_khz :
			    level[d] < opp_ceiling95(dom[d].khz, top95, s1_khz, false))) {''')
knee='\t\t\t\tuint32_t knee_lvl = dada_cpu_level_for_max_khz(dom[d].khz, dom[d].levels,\n\t\t\t\t    dom[d].top_sustained, knee_khz);\n'
c=change(c,knee,'',2)
c=change(c,'\t\t\twant = MIN(want, eff_cap[d]);\n\t\t\tif (d == 1u) {','''			want = MIN(want, eff_cap[d]);
			uint32_t knee_lvl = dada_cpu_level_for_max_khz(dom[d].khz, dom[d].levels,
			    top95, knee_khz);
			if (d == 1u) {''')
c=change(c,'if (!short_sample && !panel_dark) {\n\t\t\tsample_ms += window_ms;', 'if (gov_log && !short_sample && !panel_dark) {\n\t\t\tsample_ms += window_ms;')
# Only report a validated GET. Don't infer a sustained clock from an immediate response.
c=change(c,'if (scmi(SCMI_PERF, 8, in, 1, out + 4, 4, &n) == 0 && n > 1 && out[4] == 0u && out[5] < dom[d].levels) {','''int32_t readback95 = -1;
		if (scmi(SCMI_PERF, 8, in, 1, out + 4, 4, &n) == 0 && n > 1 && out[4] == 0u && out[5] < dom[d].levels) {
			readback95 = (int32_t)out[5];''')
c=change(c,'r, (int)out[0], (int)out[5]);','r, (int)out[0], (int)readback95);')
for f in ('dada_cpu_thermal_step_cap_w52','dada_cpu_prime_sc_turbo_cap_w52','dada_cpu_target_khz_v72','dada_compute_burst_update_v72','dada_ddr_target_ib_w54','set_level','hottest','hottest_of'):
 assert func(co,f)==func(c,f)
for f in ('hakios_pick_idle_cpu_w46','hakios_should_override_idle_hint_w46','hakios_should_migrate_perf_to_prime_w46'):
 assert func(io,f)==func(i,f)
diff('hakios_cpu_idle.c',io,i);diff('hakios_dada_cpu.c',co,c)
idle=idle_cc(w,i);cp=cpu('dada-port95',c)
def undef(f):return set(sp.check_output(['llvm-nm','-u',f],text=True).splitlines())
for f in [idle,cp]:
 prior=next(p for p in files if p.name==f.name)
 assert not undef(f)-undef(prior)
 print(f.name,'removed',undef(prior)-undef(f))
new={f.name:f for f in [cp,idle]}
seq=[new.get(f.name,f) for f in files]
assert len(set(seq)-set(files))==2
a=link('perf95',seq)
assert link('perf95',seq)==a
print('PASS two links, unchanged decision helpers')


