from pathlib import Path as P
import csv,json,re,hashlib
d=P(P('current-session.txt').read_text(encoding='utf-8-sig').strip())

paths=sorted(d.glob('*.log'),key=lambda f:f.stat().st_mtime_ns)
final=(d/'live95.json').exists()
if final:
 j=json.loads((d/'live95.json').read_bytes())
 assert set(j['log_sha256'])=={p.name for p in paths}
signals={}
records={}
g=re.compile(r'dcpu: governor: cpu (\d+) kHz \(level (\d+)/(\d+), busiest (\d+)%\) prime (\d+) kHz \(level (\d+)/(\d+), busiest (\d+)%\); GPU (\d+) MHz \(cap (\d+) MHz, busiest (\d+)%\); hottest ([\d.]+) C \(sensor (\d+)\).*?each CPU busy % over (\d+) s: ((?:\d+ ){7})\| psci c4=(\d+)')

for path in paths:
 name=path.name
 raw=path.read_bytes()
 if final:assert hashlib.sha256(raw).hexdigest()==j['log_sha256'][name]
 s=raw.decode(errors='replace')
 for key in ['Successfully spawned SpringBoard','Successfully spawned Geekbench 5','[Geekbench 5]', 'online cpu mask 0x7f','profile 2, therm','D94 ','D93 p=', 'panic(cpu','dcpu: domain 0 asked','dcpu: domain 1 asked']:
  if key.lower() in s.lower(): signals.setdefault(key,name)
 for x in g.finditer(s):
  a=x.groups()
  if a[-1] in records:assert a==records[a[-1]][1]
  else: records[a[-1]]=(name,a)
rows=[]
for name,a in records.values():
 busy=[int(x) for x in a[14].split()]
 assert len(busy)==7
 rows.append([name,*a[:14],*busy,a[-1]])
print('matched',len(rows))
with (d/'cpu-windows95.csv').open('w',newline='') as f:
 w=csv.writer(f);w.writerow('first_seen_snapshot perf_khz perf_level perf_thermal_cap perf_peak_busy prime_khz prime_level prime_thermal_cap prime_peak_busy gpu_mhz gpu_cap gpu_peak_busy hottest_c sensor seconds c0 c1 c2 c3 c4 c5 c6 c4_count'.split());w.writerows(rows)

print(len(paths),signals)
for i,r in enumerate(rows,1):print(i,r[0][:6],r[2]+'/'+r[3],r[6]+'/'+r[7],r[12],*r[15:22])
if final:
 assert rows and 'online cpu mask 0x7f' in signals and '[Geekbench 5]' in signals
 (d/'signals95.json').write_text(json.dumps(signals,indent=2))
