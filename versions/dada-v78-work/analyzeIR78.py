from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

def load_tsv(f):
 rows={}
 for line in f.read_text().splitlines():
  name,*b=line.split('\t')
  rows[Path(name).name]={k:int(v) for k,v in (x.split('=') for x in b)}
 return rows
ref=json.loads((w/'ref78.json').read_text())
rows=load_tsv(w/'ir-base.tsv')
assert len(rows)==307
incorrect=[k for k in rows if rows[k]!=ref[k]]
assert not incorrect
print('mismatches with pre-outage 8x8',len(incorrect),incorrect[:2])
keys=['Instruction Count','Max Waves Per Core','Registers used','STP Count','LDP Count','Estimated cycles stalled on SS','Estimated cycles stalled on SY','NOPs Count']
def summarize(obj):
 return {k:sum(row[k] for row in obj.values()) for k in keys}
stats={'base':summarize(rows)}
for label in ['sy4','sy6','sy12','dedup','early']:
 dest=load_tsv(w/f'ir-{label}.tsv');assert dest.keys()==rows.keys()
 alt=stats[label]=summarize(dest)
 alt['cases_higher']={k:sum(r[k]<dest[t][k] for t,r in rows.items()) for k in keys}
 alt['cases_lower']={k:sum(r[k]>dest[t][k] for t,r in rows.items()) for k in keys}
 for kind,a in [('spill',[t for t,r in rows.items() if r['STP Count'] or r['LDP Count']]),('others',[t for t,r in rows.items() if not r['STP Count'] and not r['LDP Count']])]:
  alt[kind]={'n':len(a),'new':summarize({t:dest[t] for t in a}),'old':summarize({t:rows[t] for t in a})}
 print(label, {k:alt[k]-stats['base'][k] for k in keys},'occupancy down',alt['cases_lower']['Max Waves Per Core'],'more instructions',alt['cases_higher']['Instruction Count'])
print(stats['base'])
(w/'ir-results.json').write_text(json.dumps(stats,indent=2))
