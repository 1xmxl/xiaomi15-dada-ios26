from pathlib import Path as P
import difflib
base=P('../dada-port93')
s=o=(base/'hakios_dada_cpu.c').read_text()
def rep(a,b):
 global s
 assert s.count(a)==1,(a,s.count(a))
 s=s.replace(a,b)
def block(a,b,new):
 i=s.index(a);rep(s[i:s.index(b,i)],new)
rep('static uint32_t domains;','static uint32_t domains;\n'+P('policy96.inc').read_text()+r'''
static int32_t d96_read(uint32_t d)
{
	uint32_t reply[4], n = 0;
	int rc = scmi(SCMI_PERF, 8, &d, 1, reply, 4, &n);
	return d96_decode(&keys96[d], dom[d].levels, rc, reply, n);
}
''')
rep('if (r || n < 2) {\n\t\tsay("SCMI performance','if (r || n < 2 || out[0]) {\n\t\tsay("SCMI performance')
rep('domains = (!r && n >= 2) ?', 'domains = (!r && n >= 2 && !out[0]) ?')
rep('if (!r && n >= 9) {',r'''if (r || n < 5 || out[0]) {
			say("D96 domain %u attributes unavailable\n", d);
			return;
		}
		bool indexed = entry == 5 && (out[1] & (1u << 25));
		if (n >= 9) {''')
block('\t\t\tif (r || n < 2 || out[0] != 0) {\n\t\t\t\tbreak;\n\t\t\t}\n\t\t\tuint32_t got =','\t\tdom[d].top_sustained = 0;',r'''			if (r || n < 2 || out[0]) { say("D96 table read failed d=%u\n",d); return; }
			uint32_t got = out[1] & 0xfff, left = out[1] >> 16;
			if (!got || got > (n-2u)/entry || index+got+left > 64u) {
				say("D96 bad table size d=%u\n",d); return;
			}
			for (uint32_t i=0; i<got; i++) {
				if (!d96_add(dom[d].khz, &keys96[d], index+i, &out[2+i*entry], entry, indexed)) {
					say("D96 invalid level d=%u\n",d); return;
				}
			}
			index += got;
			if (!left) break;
		}
		dom[d].levels = index;
		uint32_t remaps = 0;
		for (uint32_t i=0;i<index;i++) remaps += keys96[d].key[i] != i;
		say("D96 SCMI d=%u indexed=%u remapped=%u\n",d,(unsigned)indexed,remaps);
''')
rep('r = scmi(SCMI_PERF, 8, in, 1, out, 64, &n);\n\t\tdom[d].now = (!r && n > 1) ? out[1] : ~0u;', 'dom[d].now = (uint32_t)d96_read(d);')
block('\t\tin[1] = dom[d].top_sustained;', '\t\tsay("domain %u asked',r'''		in[1] = keys96[d].key[dom[d].top_sustained];
		r = scmi(SCMI_PERF, 7, in, 2, out, 8, &n);
		if (!n) out[0] = ~0u;
		int32_t actual96 = d96_read(d);
		if (actual96 >= 0) dom[d].now = (uint32_t)actual96;
		else if (!r && !out[0]) dom[d].now = dom[d].top_sustained;
''')
rep('r, (int)out[0], (int)out[5]);','r, (int)out[0], actual96);')
rep('uint32_t in[2] = { d, level }, out[4], n = 0;', '''if (d >= domains || level >= dom[d].levels) return false;
	uint32_t in[2] = { d, keys96[d].key[level] }, out[4], n = 0;''')
block('/* the hottest valid sensor of controller c','static const uint64_t tsens_tm','')
block('static int32_t\nhottest_of(unsigned c','static bool\nset_level',r'''/* One physical read per sensor on the full pass. Refresh Prime separately
 * during short turbo intervals. No stale low value can permit acceleration. */
static bool d96_covered[2];
static int32_t d96_scan(unsigned c, uint64_t ms, int32_t *global)
{
	int32_t best = INT32_MIN;
	uint32_t mask = 0, seen = 0;
	if (!tsens_va[c]) tsens_va[c] = ml_io_map(tsens_tm[c], 0x1000);
	for (uint32_t s = global ? 0 : 1; tsens_va[c] && s < tsens_count[c]; s++) {
		uint32_t v = rd(tsens_va[c] + 0xa0 + 4*s);
		int32_t t = (int32_t)(v << 20) >> 20;
		if (c < 2 && s) {
			if (d96_measure(&seen96[c][s], ms, v, &t, &heat96[c])) mask |= 1u << s;
			if (t != INT32_MIN) seen |= 1u << s;
		} else if (!(v & (1u<<21)) || t >= 1500 || t <= -2000) continue;
		if (global && t > *global) { *global = t; hot_where = 100*c+s; }
		if (s && (c != 2 || s <= 8) && t > best) best = t;
	}
	if (c < 2) {
		struct d96_heat *h = &heat96[c];
		d96_covered[c] = mask && mask == seen && !(h->last_mask & ~mask);
		h->last_mask |= mask;
	}
	return best;
}

''')
rep('int32_t batt_dc = -2730;', 'int32_t batt_dc = -2730;\n\tuint32_t adapt96 = 1;\n\t(void)PE_parse_boot_argn("dada_adapt", &adapt96, sizeof(adapt96));')
rep('cfg_gen_seen = gen;','cfg_gen_seen = gen;\n\t\t\t\theat96[0].initialized = heat96[1].initialized = false;')
rep('temp = hottest();', '''uint64_t ns96;
				absolutetime_to_nanoseconds(now, &ns96);
				temp = INT32_MIN;
				int32_t groups96[4];
				for (unsigned c = 0; c < 4; c++)
					groups96[c] = d96_scan(c, ns96/NSEC_PER_MSEC, &temp);''')
rep('!therm_split ? temp : d == 0 ? hottest_of(0, 1, 14) : d == 1 ? hottest_of(1, 1, 6) : temp','therm_split && d < 2 ? groups96[d] : temp')
rep('cap[d] = dada_cpu_thermal_step_cap_w52(', 'uint32_t normal96 = dada_cpu_thermal_step_cap_w52(')
rep('any_too_hot_eff, cap[d], dom[d].top_sustained);', '''any_too_hot_eff, cap[d], dom[d].top_sustained);
					if (d < 2 && therm_split) {
						struct d96_heat *h = &heat96[d];
						uint32_t ref = normal96;
						if (h->initialized && h->shadow != cap[d])
							ref = dada_cpu_thermal_step_cap_w52(nx789j, true, g_cpu_profile, fan_duty_now,
							    d, t, temp, pcfg.cpu_hot_dc, pcfg.cpu_cool_dc, pcfg.cpu_too_hot_dc,
							    any_too_hot_eff, h->shadow, dom[d].top_sustained);
						bool allow = adapt96 && nx789j && g_cpu_profile == 2 && fan_duty_now == 0 &&
						    g_batt_therm_en && !batt_therm_lvl && batt_dc > 0 && batt_dc < 395 &&
						    !dark_sleep && sleep_ms <= WINDOW_MS && !any_too_hot_explicit &&
						    pcfg.cpu_hot_dc == 950 && pcfg.cpu_cool_dc == 870 && pcfg.cpu_too_hot_dc == 1020;
						cap[d] = d96_adjust(h, cap[d], normal96, ref, dom[d].top_sustained,
						    t, temp, d96_covered[d], allow, d == 0);
						if (t == INT32_MIN) cap[d] = MIN(cap[d],dom[d].top_sustained/2u);
					} else cap[d] = normal96;''')
rep('therm_split ? hottest_of(2, 1, 8) : temp','therm_split ? groups96[2] : temp')
rep('int32_t pt = hottest_of(1, 1, 6);','uint64_t ns96;\n\t\t\t\tabsolutetime_to_nanoseconds(now, &ns96);\n\t\t\t\tint32_t pt = d96_scan(1, ns96/NSEC_PER_MSEC, NULL);')
rep('dada_cpu_prime_sc_turbo_cap_w52(g_prime_turbo_en != 0,','dada_cpu_prime_sc_turbo_cap_w52(g_prime_turbo_en != 0 && d96_covered[1],')
rep('if (d == 1u) {\n\t\t\t\tint32_t prime_t','if (d == 1u && d96_covered[1]) {\n\t\t\t\tint32_t prime_t')
rep('if (stat_ns >= eff_span_ns) {',r'''if (stat_ns >= eff_span_ns) {
					if (domains == 2 && !panel_dark) {
						uint32_t d = gov_log_emits & 1u;
						struct d96_heat *h = &heat96[d];
						int32_t got = d96_read(d);
						say("D96 d=%u sel=%u fw=%d cap=%u base=%u hold=%u rise=%u miss=%u reuse=%u exp=%u\n",
						    d,level[d],got,cap[d],h->shadow,h->held,h->recovered,h->missing,h->reused,h->expired);
					}''')
rep('if (sample_ms >= 2000u)', 'if (sample_ms >= 2000u && gov_log)')
rep('if (!short_sample && !panel_dark) {\n\t\t\tsample_ms += window_ms;', 'if (gov_log && !short_sample && !panel_dark) {\n\t\t\tsample_ms += window_ms;')
rep('uint32_t wake_grace_ticks = 0u, gov_log_emits = 0u;',"""uint32_t wake_grace_ticks = 0u, gov_log_emits = 0u;
	uint32_t high96[2] = {0}, span96 = 0, errors96[2] = {0};""")
rep('last_max_cpu_busy = max_cpu_busy;',"""if (domains == 2) {
				span96 += window_ms;
				for (uint32_t d=0; d<2; d++)
					if (level[d]+1u == dom[d].levels) high96[d] += window_ms;
			}
			last_max_cpu_busy = max_cpu_busy;""")
rep('int32_t got = d96_read(d);',r"""int32_t got = -2;
						if (errors96[d] < 2 && temp >= 0 && temp < 1070) {
							got = d96_read(d);
							errors96[d] += got < 0;
						}
						say("D96 ms=%u top=%u,%u batt=%d\n",span96,high96[0],high96[1],batt_dc);
						span96 = high96[0] = high96[1] = 0;""")
rep('if (domains == 2 && !panel_dark) {','if (domains == 2) {')
rep('if (errors96[d] < 2 && temp', 'if (!panel_dark && errors96[d] < 2 && temp')
rep('if (sample_ms >= 2000u && gov_log)', 'if (sample_ms >= 2000u)')
rep('if (d == 1u && d96_covered[1]) {','if (d == 1u && d96_covered[1] && dom_temp[1] >= 0) {')
rep('g_prime_turbo_en != 0 && d96_covered[1],','g_prime_turbo_en != 0,')
rep('if (pt > -2000 && pt < 1500) {','if (pt >= 0 && pt < 1500) {')
rep('mask && mask == seen && !(h->last_mask & ~mask)', 'mask && mask == seen && !(h->last_mask & ~mask) && best >= 0')
rep('if (t == INT32_MIN) cap[d] = MIN(cap[d],dom[d].top_sustained/2u);',"""if (t == INT32_MIN) {
							cap[d] = MIN(cap[d],dom[d].top_sustained/2u);
							h->shadow = MIN(h->shadow,cap[d]);
						}""")
P('hakios_dada_cpu.c').write_text(s)
P('hakios_dada_cpu.c.patch').write_text(''.join(difflib.unified_diff(o.splitlines(True),s.splitlines(True),'a/hakios_dada_cpu.c','b/hakios_dada_cpu.c')))

