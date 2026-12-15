from pathlib import Path as P
r=P('../dada-port94')
p=(r/'pack94.py').read_text(encoding='utf-8')
p=p.replace("tag=sys.argv[1]","tag='perf95'").replace(" assert tag in ('main','sched')","").replace('dada-port94','dada-port95')
p=p[:p.index("  args.append('dada_diag")] + """  assert not any(x in k for x in (b'dada_diag',b'D94W ',b'D94S ',b'_d94_dispatch_read'))
  assert all(x in k for x in (b'_hakios_pick_idle_cpu',b'_hakios_should_migrate_perf_to_prime'))
  assert (z/'emu95.log').read_text().count('PASS 3696')==1
  assert (z/'proof95.log').read_text().count('PASS 35954688')==2
""" +p[p.index('  import plistlib'):]
p=p.replace("'port94-'+tag+'-internal-unreleased.bin'","'port95-internal-unreleased.bin'").replace("'verified94-'+tag+'.json'","'verified95.json'")
P('pack95.py').write_text(p,encoding='utf-8')
s=(r/'audit94.py').read_text(encoding='utf-8')
s=s[:s.index("s=P('gcc.samples")].replace('from parse94 import parse','').replace("P('baseline.log')","P('../dada-port94/baseline.log')").replace("['main','sched']","['perf95']").replace("'verified94-'+tag+'.json'","'verified95.json'").replace("'internal/port94-'+tag+'-internal-unreleased.bin'","'internal/port95-internal-unreleased.bin'").replace("+['dada_diag=1']","").replace("P(tag,P(i).name)","P(P(i).name)").replace("(['hakios_dada_cpu.o'] if tag=='main' else ['hakios_dada_cpu.o','sched_prim.o'])","['hakios_cpu_idle.o','hakios_dada_cpu.o']").replace('rebuild.log','build95.log').replace('dada-port94/','dada-port95/').replace("../dada-port95/baseline.log","../dada-port94/baseline.log")
s+="""
assert 'dada_diag' not in a['cmd'] and 'dadacpu_log' not in a['cmd']
assert h(P('wave53idle.c').read_bytes())==h(P('../dada-port85/idle85.c').read_bytes())
assert j('head.json')['sha']==j('fork-head.json')['sha']=='2399474bf91ca7bde0b535b628e609440dfd3cf6'
assert j('wave53.json')['sha']=='9a25e80ad971fe2eae1fff17c30054b4aefd1945'
assert 'D94S' not in P('hakios_dada_cpu.c').read_text(encoding='utf8')
emu=P('emu95.log').read_text().splitlines()
assert len(emu)==22 and all(int(l.split()[8])>int(l.split()[9]) for l in emu[:-1])
print('PASS 21 emulation groups, kernel, headers, payload and no diagnostic flags')
"""
P('audit95.py').write_text(s,encoding='utf-8')

