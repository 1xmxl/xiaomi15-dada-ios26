from pathlib import Path as P
import json,collections,subprocess as sp
m=json.loads(P('joined.json').read_text())
q=P('../xnu-v64/obj/DEVELOPMENT_ARM64_BCM2837')
g=collections.Counter()
z={}
for path in m:
 f=P(path)
 if f.name.endswith('-kernel'):continue
 if 'xnu-v64/obj/' in path: p=P(path+'.json')
 else:
  name=f.name.removeprefix('port85-')+'.json'
  opts=list(q.glob('*/DEVELOPMENT/'+name))
  if len(opts)!=1:continue
  p=opts[0]
 if not p.is_file(): continue
 r=json.loads(p.read_text().strip().rstrip(','))['arguments']
 key=' '.join(i for i in r if i.startswith(('-O','+','-mcpu','-march=')))
 g[key]+=1
 z[f.name]=[key,any(i.startswith('-fsanitize=') for i in r)]
print('base recipes',len(z),g,'instrumented',[i for i,v in z.items() if v[1]])
print('missing', [P(x).name for x in m if P(x).name not in z][:12])
P('flags93.json').write_text(json.dumps(z,indent=1))
