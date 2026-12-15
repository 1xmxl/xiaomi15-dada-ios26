from pathlib import Path as P
p=P('build95.py')
s=p.read_text()
extra="""# No W46 or quiet override is possible with no eligible destination.
for sig,check in [
 ('hakios_should_override_idle_hint(int hint_cpu, uint64_t idle_map, int pri)',
  'if (idle_map == 0ULL || (unsigned)hint_cpu >= 64u || pri >= 97) return false;'),
 ('hakios_pick_idle_cpu(uint64_t idle_map, int pri, int *rr_cursor)',
  'if (idle_map == 0ULL) return -1;')]:
 k='\\\\n'+sig+'\\\\n{\\\\n'
 i=change(i,k,k+'\\\\t'+check+'\\\\n')
i=change(i,'\\\\n\\\\tuint64_t pmask = hakios_prime_cpu_mask();\\\\n\\\\tbool cburst = (mode != 0 && !dark)', ''' 
	uint64_t pmask = hakios_prime_cpu_mask();
	bool cburst = (mode != 0 && !dark)''',2)
# Empty or expired hint leases are advisory, never override CPU availability.
a=i.index('\\\\nhakios_should_override_idle_hint(int hint_cpu, uint64_t idle_map, int pri)\\\\n{')
b=i.index('\\\\n	bool cburst',a)
i=i[:b]+'''
	if (mode == 0 || pmask == 0ULL) return false;
	if ((pmask & (1ULL << (unsigned)hint_cpu)) == 0ULL &&
	    (dark || pri < 31 || pri >= 80 || (idle_map & pmask) == 0ULL)) return false;'''+i[b:]
"""
extra=extra[:extra.index("i=change(i,'\\\\n")] + extra[extra.index('# Empty'):] if "i=change(i,'\\\\n" in extra else extra
extra=extra.replace('\\\\n','\\n')
s=s.replace('# Reuse the exact idle',extra+'# Reuse the exact idle')
p.write_text(s)

