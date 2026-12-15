from pathlib import Path as P
import csv,json,re,hashlib
d=P(P('current-session.txt').read_text(encoding='utf-8-sig').strip())
j=json.loads((d/'live93.json').read_bytes())
assert len(j['log_sha256'])==45
records={}
g=re.compile(r'dcpu: governor: cpu (\d+) kHz \(level (\d+)/(\d+), busiest (\d+)%\) prime (\d+) kHz \(level (\d+)/(\d+), busiest (\d+)%\); GPU (\d+) MHz \(cap (\d+) MHz, busiest (\d+)%\); hottest ([\d.]+) C \(sensor (\d+)\).*?each CPU busy % over (\d+) s: ((?:\d+ ){7})\| psci c4=(\d+)')
for name,sha in sorted(j['log_sha256'].items()):
 raw=(d/name).read_bytes()
 assert hashlib.sha256(raw).hexdigest()==sha
 s=raw.decode(errors='replace')
 for x in g.finditer(s):
  a=x.groups()
  if a[-1] in records:assert a==records[a[-1]][1]
  else: records[a[-1]]=(name,a)
 if name=='120559-646467.log':seg=s
assert '7 CPUs (clusters 0 0 0 0 0 1 1 0)' in seg and 'profile=2 applied' not in seg
rows=[]
for name,a in records.values():
 busy=[int(x) for x in a[14].split()]
 assert len(busy)==7
 rows.append([name,*a[:14],*busy,a[-1]])
print('matched',len(rows))
with (d/'cpu-windows93.csv').open('w',newline='') as f:
 w=csv.writer(f);w.writerow('first_seen_snapshot perf_khz perf_level perf_thermal_cap perf_peak_busy prime_khz prime_level prime_thermal_cap prime_peak_busy gpu_mhz gpu_cap gpu_peak_busy hottest_c sensor seconds c0 c1 c2 c3 c4 c5 c6 c4_count'.split());w.writerows(rows)
ix=list(g.finditer(seg))
assert len(ix)==16
for a,b,label in [(5,9,'low concurrency'),(9,15,'parallel')]:
 group=ix[a:b]
 print(label,[(x[3],x[7],x[12]) for x in group])
 caps=[x for x in group if int(x[3])<15 and int(x[7])<13 and x[2]==x[3] and x[6]==x[7]]
 print('both pinned',len(caps))
 block=seg[ix[a-1].end():ix[b-1].end()]
 probes=[tuple(map(int,z)) for z in re.findall(r'D93 p=2 cpu=(\d+) prime=(\d+) gpu=\d+ cap=\d+ busy=\d+ bridge=\d+ ib=\w+ pairs=\d+ fail=(\d+)',block)]
 print(len(probes),'prime>=4089',sum(p>=4089600 for _,p,_ in probes),'peak',max(p for _,p,_ in probes),'failed',max(f for _,_,f in probes))
 print('core avgs',[round(sum(int(x[15].split()[i]) for x in group)/len(group),1) for i in range(7)])
