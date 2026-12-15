from pathlib import Path as P
s=P('diag94.inc').read_text()
if 'd94_turbo' not in s:
 s=s.replace('static uint32_t d94_ramp','static uint32_t d94_turbo[7], d94_first[2];\nstatic uint32_t d94_ramp').replace('memset(d94_bins','memset(d94_turbo, 0, sizeof(d94_turbo));\n\td94_first[0] = d94_first[1] = 0;\n\tmemset(d94_bins')
 s=s.replace('uint32_t split, uint32_t prime)','uint32_t split, uint32_t prime,\n    uint32_t blvl, int32_t soc, int fan)').replace('d94_span += ms;', '''d94_span += ms;
	/* Explain profile 2, default overrides, SM8750 L15. Conditions may overlap. */
	if (busy[1] >= 750u) {
		bool cooled = fan >= 40;
		int32_t t = (temps[1] > -2000 && temps[1] < 1500) ? temps[1] : soc;
		if (sum[1] > 1250u || sum[0] > 1500u) d94_turbo[0] += ms;
		if (caps[1] < dom[1].top_sustained) d94_turbo[1] += ms;
		if (t >= (cooled ? DADA_PRIME_TURBO_L15_FAN_DC_W52 : DADA_PRIME_TURBO_L15_PAS_DC_W52)
		    && t < 1500) d94_turbo[2] += ms;
		if (blvl || (battery >= (cooled ? DADA_PRIME_TURBO_BATT_FAN_W52 : DADA_PRIME_TURBO_BATT_PAS_W52)
		    && battery < 1500)) d94_turbo[3] += ms;
		if (effective[1] >= 15u) d94_turbo[4] += ms;
		if (levels[1] >= 15u) d94_turbo[5] += ms;
		if (t <= -2000 || t >= 1500 || battery <= -2000 || battery >= 1500) d94_turbo[6] += ms;
	}''').replace('uint32_t lvl = levels[d], top = dom[d].top_sustained;', '''uint32_t lvl = levels[d], top = dom[d].top_sustained;
		if (caps[d] < top && !d94_first[d]) d94_first[d] = d94_span;''')
 s=s.replace('if (d94_span < 8000u)','if (d94_span < 10000u)').replace('say("D94W',r'''say("D94T %u %u %u %u %u %u %u %u %u %u .\n", seq, d94_first[0], d94_first[1],
	    d94_turbo[0],d94_turbo[1],d94_turbo[2],d94_turbo[3],d94_turbo[4],d94_turbo[5],d94_turbo[6]);
	say("D94W''')
 P('diag94.inc').write_text(s)
 p=P('build94.py')
 p.write_text(p.read_text().replace('cpu_online_mask, therm_split, prime_mask94);','cpu_online_mask, therm_split, prime_mask94,\n\t\t\t\t    g_batt_therm_en ? batt_therm_lvl : 0u, temp, fan_duty_now);'))

