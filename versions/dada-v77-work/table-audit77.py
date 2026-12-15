from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

import hashlib
checks={}
for key,base in [('observed76',v),('observed77',w)]:
 a=base/'gpu-rt';b=w/'tmp'/key
 def files(d):return {p.relative_to(d) for p in d.rglob('*') if p.is_file() and (p.suffix=='.rs' or p.name in ('Cargo.toml','Cargo.lock')) and 'target' not in p.parts}
 paths=files(a)
 assert paths==files(b)
 different=[s for s in paths if (b/s).read_bytes()!=(a/s).read_bytes()]
 assert different==[Path('crates/metal2vulkan/src/tests/golden_hashes.rs')]
 t=different[0]
 s=(a/t).read_text();ext=(b/t).read_text()
 assert ext.startswith(s) and ext[len(s):].strip().startswith('#[test]\nfn compare_actual_outputs_offline()')
 checks[key]=dict(sources_and_manifests=len(paths),added_test_only=str(t),original_test_file_hash=hashlib.sha256((a/t).read_bytes()).hexdigest())
def parse(q):
 lines=q.read_text().splitlines()
 rows={tuple(row.split('\t')[:3]):row.split('\t')[3:] for row in lines[23:]}
 assert len(rows)==len(lines)-23 and all(len(c)==15 for c in rows.values())
 return lines[6],lines[7:23],rows
def hashed(q):return bool(re.fullmatch('[0-9a-f]{16}',q))
oldver,profiles,ref=parse(w/'gpu-rt/crates/metal2vulkan/tests/golden_hashes.tsv')
assert oldver=='semantics\t2300'
x,p1,m=parse(w/'observed76.tsv');y,p2,n=parse(w/'observed77.tsv')
assert p1==p2==profiles and m==n and n.keys()<=ref.keys()
changes=[(x,y) for k in n for x,y in zip(ref[k],n[k]) if x!=y]
assert len(changes)==17667 and all(hashed(x) and hashed(y) for x,y in changes)
checks.update(output_hashes=sum(hashed(x) for r in n.values() for x in r), refusal_class_cells=sum(not hashed(x) for r in n.values() for x in r),changed_from_2300=len(changes),changed_from_2303=0,stored_rows_unchecked=len(ref)-len(n))
for k in [76,77]:
 q=(w/f'observed{k}.log').read_text()
 skips=set(re.findall(r'SKIPPED (.+?): metal-as needs macOS',q))
 assert len(skips)==579
 if k==76:oldskips=skips
 else:assert oldskips==skips
checks['skipped_inputs']=len(skips)
print(checks)
(w/'table-audit77.json').write_text(json.dumps(checks,indent=2)+'\n')
