from pathlib import Path as P
import json,hashlib,subprocess as sp,collections
m=json.loads(P('joined.json').read_bytes());known=json.loads(P('flags93.json').read_bytes())
work=P.cwd();out=work/'recipe_check';out.mkdir(exist_ok=True)
v=work.parent/'xnu-v64';q=v/'obj/DEVELOPMENT_ARM64_BCM2837'
def recipe(name):
 return json.loads((q/(name+'.json')).read_text().strip().rstrip(','))
def trial(r,f,source,extras):
 a=list(r['arguments']);a[0]='/usr/bin/clang-21'
 a[a.index(r['file'])]=str(source)
 o=out/f.name
 a[a.index('-o')+1]=str(o)
 for opt in ['-MF','-MJ']:
  if opt in a:a[a.index(opt)+1]=str(o)+opt
 a[1:1]=extras
 p=sp.run(a,cwd=r['directory'],capture_output=True)
 if p.returncode:print(f.name,p.stderr[:105])
 return p.returncode==0 and o.read_bytes()==f.read_bytes(),a
records={}
for name,sha in m.items():
 f=P(name)
 if f.name in known or name.endswith('-kernel'):continue
 assert hashlib.sha256(f.read_bytes()).hexdigest()==sha
 row={'sha256':sha}
 if f.parent.name=='dada-port85':
  base=f.stem.removeprefix('port85-');cpp=f.suffix=='.cpo'
  src=f.parent/(base+('.cpp' if cpp else '.c'))
  assert src.read_bytes()==(f.parent/'p82'/src.name).read_bytes()
  target='iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo' if cpp else 'bsd/DEVELOPMENT/hakios_dada_dpu.o'
  r=recipe(target);inc=f.parent/'rm/patches/xnu-12377/added/bsd'
  ok,a=trial(r,f,src,['-iquote',str(f.parent),'-iquote',str(v/'src'/('iokit/Kernel' if cpp else 'bsd/dev')),'-I',str(inc),'-I',str(inc/'dev')])
  row.update(status='reproduced' if ok else 'recipe_only',template=target,argv=a)
 elif f.parent.name=='hfs_objs':
  r=recipe('bsd/DEVELOPMENT/vfs_conf.o')
  src=P('/mnt/dada-gpt-ios26-20261206/merge-dec07/v41/hfs')/(f.stem+'.c')
  a=[x for x in r['arguments'] if x!='-Werror' and not x.startswith('-Werror=')]
  a[a.index(r['file'])]=str(src);a[a.index('-o')+1]=str(f)
  for opt in ['-MF','-MJ']:
   if opt in a:a[a.index(opt)+1]=str(f)+opt[1:]
  a[1:1]=['-I'+str(src.parent),'-I'+str(v/'src/bsd'),'-I'+str(v/'src/osfmk'),'-DHFS=1','-Wno-error']
  row.update(status='hfs_recipe_only',argv=a,source_present=src.exists())
 elif f.name=='v64_dev_stubs.o':
  for target in ['bsd/DEVELOPMENT/vfs_conf.o','osfmk/DEVELOPMENT/thread.o','osfmk/DEVELOPMENT/zalloc.o']:
   ok,a=trial(recipe(target),f,f.with_suffix('.c'),[])
   if ok:break
  row.update(status='equivalent_recipe' if ok else 'stubs_unknown')
  if ok:row.update(argv=a,template=target)
 else:
  assert f.name=='ios26-ath12k-sta-ps.o'
  row.update(status='wifi_partial',recipe=(f.parent/'recover31.sh').read_text())
 records[f.name]=row
assert len(records)==46
print(collections.Counter(v['status'] for v in records.values()))
print('HFS', [x for x in records['BTree.o']['argv'] if x.startswith(('-O','+'))])
P('recovered93.json').write_text(json.dumps(records,indent=1))

