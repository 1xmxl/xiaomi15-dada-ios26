from pathlib import Path as P
p=P('build95.py')
s=p.read_text()
s=s.replace('# Reuse the exact idle',r'''# With no Prime candidate, all policies return the least significant CPU, including in dark mode.
a=i.index('\nhakios_pick_idle_cpu(uint64_t idle_map, int pri, int *rr_cursor)\n{')
b=i.index('\n	bool cburst',a)
i=i[:b]+"""
	if (mode == 0 || pmask == 0ULL) return hakios_lsb_first64(idle_map);
	if ((idle_map & pmask) == 0ULL) {
		os_atomic_inc(&hakios_sched_to_perf, relaxed);
		return hakios_lsb_first64(idle_map);
	}"""+i[b:]
# Reuse the exact idle''')
p.write_text(s)

