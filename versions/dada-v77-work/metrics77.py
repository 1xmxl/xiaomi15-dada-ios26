from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

from collections import Counter,defaultdict
def pars(f):
 for row in (w/f).read_text().splitlines():
  nm,*vals=row.split('\t')
  yield Path(nm).parent.name,Path(nm).name,dict((x.split('=')[0],int(x.split('=')[1])) for x in vals)
base={n:x for _,n,x in pars('ir77.tsv')}
meta={x['file']:x for x in json.loads((w/'corpus77.json').read_text()) if 'file' in x}
groups=defaultdict(list)
for st,n,x in pars('loops77.tsv'):groups[st].append((n,base[n],x))
def stats(rows):
 for k in ['Instruction Count','Max Waves Per Core','STP Count','LDP Count','Loops','COV Count']:
  lo=sum(b[k]<a[k] for n,a,b in rows);hi=sum(b[k]>a[k] for n,a,b in rows)
  print(k,lo,hi,sum(a[k] for n,a,b in rows),sum(b[k] for n,a,b in rows))
if __name__=='__main__':
 for st,rows in groups.items():print(st);stats(rows)
 for n,a,b in sorted(groups['auto77'],key=lambda r:r[2]['Instruction Count']-r[1]['Instruction Count'])[:7]:
  print(n,meta[n]['name'][:31],[(a[k],b[k]) for k in ['Instruction Count','Max Waves Per Core','STP Count','Loops']])
