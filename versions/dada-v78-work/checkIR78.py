from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

import statistics
exec((w/'analyzeIR78.py').read_text().split('ref=json')[0])
ref=json.loads((w/'ref78.json').read_text()); new=load_tsv(w/'ir-narrow.tsv')
assert new==load_tsv(w/'ir-full.tsv') and new.keys()==ref.keys() and len(new)==1967
different=[k for k in new if ref[k]!=new[k]]
assert len(different)==3
gated=load_tsv(w/'ir-gated.tsv')
assert len(gated)==307 and all(new[k]==v for k,v in gated.items())
summary={'cases':len(new),'changed':different,'details':{},'timing':{}}
for shape in ['8x4','8x8','16x8']:
 a,b,c=[load_tsv(w/f'cmp-{kind}-{shape}.tsv') for kind in ['base','alt','narrow']]
 assert len(a)==30 and a.keys()==b.keys() and b==c
 assert set(k for k in a if a[k]!=b[k])==set(different)
 details={}
 for name in different:
  x,y=a[name],b[name]
  assert x['Instruction Count']*95>=y['Instruction Count']*100
  assert not y['LDP Count'] and not y['STP Count']
  assert x['Max Waves Per Core']<=y['Max Waves Per Core']
  for k in ['Estimated cycles stalled on SS','Estimated cycles stalled on SY','Code size','Loops']:assert y[k]<=x[k]
  details[name]=[x,y]
 summary['details'][shape]=details
for stage in ['base','alt','narrow']:
 t=[int(x.split('\t')[1]) for x in (w/f'timing-{stage}.tsv').read_text().splitlines()]
 assert len(t)==90
 total=[round(sum(t[i:i+30])/1e6,2) for i in range(0,90,30)]
 summary['timing'][stage]={'batch_ms':total,'median_ms':statistics.median(total)}
print(different);print(summary['timing'])
(w/'gated-results.json').write_text(json.dumps(summary,indent=2))
