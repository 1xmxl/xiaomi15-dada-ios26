"""Decode one boot only. Never merge different boots by sequence number."""
from pathlib import Path as P
import json,re,sys
def parse(text,scheduled=False):
 seen={};bad=set();truncated=0;duplicates=0
 for line in text.splitlines():
  marker=re.search(r'D94([WHTCSB]) ',line)
  if not marker:continue
  k=marker[1];a=line[marker.end():].split()
  if not a or a[-1]!='.' or len(a)-1!=dict(B=8,W=14,H=19,T=10,C=13,S=6)[k]:
   truncated+=1;continue
  try:v=[int(t,16 if (k=='H' and i>=2) or (k=='W' and i in (3,13)) else 10) for i,t in enumerate(a[:-1])]
  except ValueError:truncated+=1;continue
  n=v.pop(0);key=k if k in 'WTB' else k+str(v.pop(0))
  row=seen.setdefault(n,{})
  if key in row:
   if v!=row[key]:bad.add(n)
   else:duplicates+=1
  row[key]=v
 out=[];skipped=[];prev=None
 for n,r in sorted(seen.items()):
  if n in bad or not {'B','W','T','H0','H1','C0','C1'}<=r.keys() or (scheduled and not {'S0','S1'}<=r.keys()):
   skipped.append(n);continue
  uptime,span,mask,split,batt,multi,low,mid,peak,pairs,fail,early,prime=r['W']
  if not (10000<=span<10500 and 0<=low+mid+peak<=span and 0<=multi<=span and all(sum(r['H'+d])==span and min(r['H'+d])>=0 and 0<=r['C'+d][1]<=span and all(0<=x<=r['C'+d][1] for x in r['C'+d][2:6]) for d in '01') and all(0<=x<=r['C1'][1] for x in r['T'][2:])):
   skipped.append(n);continue
  gap=prev is None or prev[0]+1!=n or uptime-prev[1] not in (9,10,11)
  row=dict(seq=n,governor_s=uptime,span_ms=span,online=hex(mask),prime_mask=hex(prime),split=split,battery_dc=batt,multi_ms=multi,ddr_high_cpu_ms=[low,mid,peak],pairs_total=pairs,fail_total=fail,short_wakes=early,discontinuous=gap)
  if not gap:row.update(ddr_pairs_delta=(pairs-prev[2])%2**32,ddr_fail_delta=(fail-prev[3])%2**32)
  profile,bias,compute,*counters=r['B']
  row.update(profile=profile,prime_bias=bias,compute_ms=compute,decisions_total=counters)
  if not gap:row['decisions_delta']=[(x-y)%2**64 for x,y in zip(counters,prev[4])]
  prev=n,uptime,pairs,fail,counters
  row['prime_high_ms']=dict(zip('parallel cap junction battery allowed_L15 selected_L15 missing_sensor'.split(),r['T'][2:]))
  for d,name in enumerate(['perf','prime']):
   g=str(d);a=r['C'+g]
   sub=dict(zip('peak_dc busy_ms thermal_pin_ms battery_cap_ms soft_ms below_cap_ms unmatched starts reached delay_sum_ms top'.split(),a))
   sub.update(first_reduced_cap_ms=r['T'][d],level_ms=r['H'+g],pin_busy_pct=round(100*a[2]/a[1],2) if a[1] else None,mean_reached_ms=round(a[9]/a[8],2) if a[8] else None)
   if 'S'+g in r:
    mig,dispatch,wait,bg=r['S'+g]
    sub.update(migrations_in=mig,dispatch=dispatch,wait_us=wait,mean_wait_us=round(wait/dispatch,2) if dispatch else None,bg_cpu_us=bg)
   row[name]=sub
  out.append(row)
 return dict(windows=out,invalid_or_incomplete=skipped,conflicts=sorted(bad),duplicates=duplicates,truncated=truncated)
if __name__=='__main__':
 p=P(sys.argv[1]);files=sorted(p.glob('*.log')) if p.is_dir() else [p]
 result=parse('\n'.join(f.read_text(encoding='utf-8',errors='replace') for f in files),'--sched' in sys.argv)
 print(json.dumps(result,indent=2))
 if not result['windows']:sys.exit(1)

