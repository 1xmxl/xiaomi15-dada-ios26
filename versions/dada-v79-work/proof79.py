from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v79-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v79-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

import hashlib,tarfile,statistics,zipfile,shutil
def read(n):return json.loads((w/n).read_text(encoding='utf8'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
checks=read('audit79.json');ir=read('selection79.json');exp=read('independent.json')
assert (w/'ir79-review.sha256').read_text().split()[0]==sha(w/'ir79-review.tar.gz')
with tarfile.open(w/'ir79-review.tar.gz','r:gz') as tf:
 def parse(name):
  lines=tf.extractfile('ir79-check/'+name).read().decode().replace('/mnt/ios26-build/ir3-v78/','').splitlines()
  return {r[0]:{k:int(v) for k,v in [p.split('=') for p in r[1:]]} for r in [x.split('\t') for x in lines]}
 for tag,x in [*list(ir.items())[:-1],('fresh',exp)]:
  a=parse(tag+'-base.tsv');b=parse(tag+'-chosen.tsv')
  assert len(a)==len(b)==x['n'] and a.keys()==b.keys()
  assert sorted(x['changed'])==sorted(k for k in a if a[k]!=b[k])
  for field in ('Instruction Count','STP Count','LDP Count','Code size','Estimated cycles stalled on SY','Estimated cycles stalled on SS'):
   sums=[sum(t[field] for t in data.values()) for data in [a,b]]
   assert all(a[k][field]>=b[k][field] for k in a)
   if tag=='fresh':assert sums==exp['totals'][field]
   else:assert sums[1]-sums[0]==x['delta'][field]
  if tag=='full':assert sum(t['Instruction Count'] for t in a.values())==1472030
  assert all(a[k]['Max Waves Per Core']<=b[k]['Max Waves Per Core'] for k in a)
assert read('sites79.json')['sha256']==checks['kernel']
assert checks['kernel']==sha(w/'dada-v79-kernel') and checks['metal']==sha(w/'RedwoodMetal')
assert '4136' in (w/'footprint.log').read_text()
assert read('mem-results.json')['comparisons']==34323
assert (w/'time.log').read_text().count('1152 OK')==1
assert read('mem-results.json')['new']==checks['kernel']
assert '300 bridge/class exports retained, 3953 code pages' in (w/'link.log').read_text()
stats=read('gpu-windows79.json')['summary']
assert stats['gpu_waits']==3925 and stats['sync_waits']==0
p=read('display-windows79.json')
assert len(p['frame'])==94 and sum(row['frames'] for row in p['frame'])==4761
assert sum(row['stale'] for row in p['frame'])==0 and p['scan'][-1]['same_at_ack']==746
assert sha(w/'internal/v79-internal-unreleased.bin')==checks['image']
checks.update(dict(heuristic=read('sites79.json')['summary'],ordered_access_comparisons=4136,inherited_memory=34323,inherited_traps=1152,shader_experiment=dict(in_image=False,validation=exp,existing=ir['full'],host_ns={k:statistics.median(v) for k,v in ir['compile_ns'].items()},review_hash=sha(w/'ir79-review.tar.gz')),windows=stats,phone_validated=False))
(out/'audit79.json').write_text(json.dumps(checks,indent=2))
print('IR3 archives and statistics verified. All inherited tests match v79, no phone validation.')
