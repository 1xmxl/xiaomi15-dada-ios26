from pathlib import Path as P
p=P('diag94.inc')
s=p.read_text()
if 'd94_sched_hook' not in s:
 s=s.replace('static uint32_t d94_turbo','static uint32_t d94_compute;\nstatic uint32_t d94_turbo').replace('d94_span = d94_low','d94_compute = 0;\n\td94_span = d94_low').replace('int32_t soc, int fan)','int32_t soc, int fan, bool burst, int profile)').replace('d94_span += ms;', 'd94_span += ms;\n\tif (burst) d94_compute += ms;')
 pos=s.index('say("D94T')
 s=s[:pos]+r'''/* d94_sched_hook reads existing counters once per output window. */
	extern int hakios_prime_bias_get(void) __attribute__((weak));
	extern void hakios_prime_sched_stats(uint64_t *,uint64_t *,uint64_t *) __attribute__((weak));
	extern void hakios_prime_sched_stats_w46(uint64_t *,uint32_t *) __attribute__((weak));
	uint64_t to_p = 0, to_e = 0, hints = 0, moves = 0;
	if (hakios_prime_sched_stats) hakios_prime_sched_stats(&to_p, &to_e, &hints);
	if (hakios_prime_sched_stats_w46) hakios_prime_sched_stats_w46(&moves, NULL);
	int bias = hakios_prime_bias_get ? hakios_prime_bias_get() : -1;
	say("D94B %u %d %d %u %llu %llu %llu %llu .\n",seq,profile,bias,d94_compute,
	    (unsigned long long)to_p,(unsigned long long)to_e,(unsigned long long)hints,(unsigned long long)moves);
	'''+s[pos:]
 p.write_text(s)
 p=P('build94.py');p.write_text(p.read_text().replace('temp, fan_duty_now);','temp, fan_duty_now, compute_burst, g_cpu_profile);'))
 p=P('test94.py');p.write_text(p.read_text().replace('#include "diag94.inc"', '''#include "diag94.inc"
int hakios_prime_bias_get(void){return 1;}
void hakios_prime_sched_stats(uint64_t *p,uint64_t *q,uint64_t *r){*p=20;*q=10;*r=3;}
void hakios_prime_sched_stats_w46(uint64_t *m,uint32_t *b){*m=5;}''').replace('lines<=16','lines<=18').replace('lines==1600','lines==1800').replace('96,0,1038,0);','96,0,1038,0,1,2);'))
 p=P('parse94.py');p.write_text(p.read_text().replace('WHTCS','WHTCSB').replace('dict(W=14','dict(B=8,W=14').replace("k in 'WT'","k in 'WTB'").replace("{'W','T','H0'", "{'B','W','T','H0'").replace('prev=n,uptime,pairs,fail',"""profile,bias,compute,*counters=r['B']
  row.update(profile=profile,prime_bias=bias,compute_ms=compute,decisions_total=counters)
  if not gap:row['decisions_delta']=[(x-y)%2**64 for x,y in zip(counters,prev[4])]
  prev=n,uptime,pairs,fail,counters""").replace("f.read_text(errors='replace')","f.read_text(encoding='utf-8',errors='replace')"))
 for file in ['audit94.py','replay94.py']:
  p=P(file);p.write_text(p.read_text().replace("['duplicates']==16","['duplicates']==18"))
 p=P('pack94.py');p.write_text(p.read_text(encoding='utf-8').replace("b'D94T ',b'D94C '","b'D94T ',b'D94C ',b'D94B '"),encoding='utf-8')

