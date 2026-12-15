from pathlib import Path as P
from parse94 import parse
import re,hashlib,json,sys,csv
d=P(P('current-session.txt').read_text().strip())
logs=sorted(d.glob('*.log'))
chunks=[];seen={};sha={};temps=[]
for f in logs:
 raw=f.read_bytes();sha[f.name]=hashlib.sha256(raw).hexdigest()
 string=raw.decode('utf8','replace')
 for m in re.finditer(r'D94[WHTCSB] [0-9a-f -]+ \.',string):
  chunks.append(m[0]);seen.setdefault(int(m[0].split()[1]),f.name)
data=parse('\n'.join(chunks),True)
windows=data['windows']
print('logs',len(logs),'windows',len(windows),'gaps',data['invalid_or_incomplete'],'conflicts',data['conflicts'])
rows=[]
for w in windows:
 a=w['perf'];b=w['prime'];t=w['prime_high_ms']
 row=dict(seq=w['seq'],first_seen=seen[w['seq']],busy0=a['busy_ms'],busy1=b['busy_ms'],multi=w['multi_ms'],pin0=a['thermal_pin_ms'],pin1=b['thermal_pin_ms'],peak0=a['peak_dc']/10,peak1=b['peak_dc']/10,**t,ddr_hi=w['ddr_high_cpu_ms'][2],bg=a['bg_cpu_us']+b['bg_cpu_us'],prime_wait=b['mean_wait_us'],prime_mig=b['migrations_in'],temp_batt=w['battery_dc']/10,bias=w['prime_bias'],profile=w['profile'])
 rows.append(row)
 if len(sys.argv)==1:print(*list(row.values())[:10],t['allowed_L15'],t['selected_L15'],row['prime_wait'])
with (d/'windows94.csv').open('w',newline='') as f:
 writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
def group(lo,hi):
 g=[w for w in windows if lo<=w['seq']<=hi]
 assert len(g)==hi-lo+1
 def total(k):return sum(i[k] for i in g)
 def pct(a,b):return round(a*100/b,2) if b else None
 r=dict(span=total('span_ms'),multi=total('multi_ms'),compute=total('compute_ms'),peak_battery=max(i['battery_dc'] for i in g),fail=max(i['fail_total'] for i in g))
 for k in ['perf','prime']:
  s=lambda key:sum(i[k][key] for i in g)
  rs={key:s(key) for key in ('busy_ms','thermal_pin_ms','battery_cap_ms','soft_ms','below_cap_ms','unmatched','migrations_in','dispatch','wait_us','bg_cpu_us')}
  rs.update(pin_pct=pct(s('thermal_pin_ms'),s('busy_ms')),peak=max(i[k]['peak_dc'] for i in g)/10,mean_wait=round(s('wait_us')/max(s('dispatch'),1),2),bg_one_core_pct=pct(s('bg_cpu_us'),1000*r['span']))
  rs['hist']=[sum(i[k]['level_ms'][j] for i in g) for j in range(17)]
  r[k]=rs
 t={k:sum(i['prime_high_ms'][k] for i in g) for k in g[0]['prime_high_ms']}
 r['high']=t
 r['high_pct']={k:pct(v,r['prime']['busy_ms']) for k,v in t.items()}
 r['ddr']=[sum(i['ddr_high_cpu_ms'][j] for i in g) for j in range(3)]
 r['ddr_peak_pct']=pct(r['ddr'][2],sum(r['ddr']))
 return r
groups={a:group(*map(int,a.split('-'))) for a in sys.argv[1:]}
for k,r in groups.items():print(k,r)
(d/'analysis94.json').write_text(json.dumps(dict(log_sha256=sha,decoded=data,groups=groups),indent=2))
