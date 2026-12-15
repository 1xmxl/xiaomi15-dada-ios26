from pathlib import Path
from statistics import median
import json, re, struct
r=Path('results')
def collect(p):
 stats={}
 for l in p.read_text().splitlines():
  ident,*cols=l.split('\t')
  d={k:int(v) for k,v in (c.split('=') for c in cols)}
  stats[ident]=d
 return stats
out={}
for sz in ('8x4','8x8','16x8'):
 s=collect(r/(sz+'.tsv'))
 assert len(s)==36
 cases={}
 for f in sorted(Path('candidate').glob('*.spv')):
  tag=f.name
  old,new,proof=[s[d+'/'+tag] for d in ('iosbase','candidate','direct')]
  asm=lambda d:[l for l in (Path(d)/(tag+'.asm')).read_bytes().splitlines() if not l.startswith(b'; CL prog ')]
  if tag.startswith('conv5'):
   assert new==old and f.read_bytes()==(Path('iosbase')/tag).read_bytes()
   assert asm('candidate')==asm('iosbase')
  else:
   assert new==proof and new['Instruction Count']<old['Instruction Count']
   assert asm('candidate')==asm('direct')
  for key in ('STP Count','LDP Count','Registers used','Half-registers used','Max Waves Per Core','Loops','cat6 instructions'):
   assert new[key]==old[key],(tag,key,old[key],new[key])
  def brief(d):
   return [d[k] for k in keys]
  keys=['Instruction Count','NOPs Count','MOV Count','COV Count','Registers used','Max Waves Per Core','Estimated cycles stalled on SS','Estimated cycles stalled on SY','STP Count','LDP Count','cat6 instructions']
  cases[tag]=dict(old=brief(old),new=brief(new),ungated=brief(proof),instruction_reduction_pct=round(100-100*new[keys[0]]/old[keys[0]],2))
 out[sz]=cases
timings={}
for k in [1,3,13]:
 totals=[]
 for j in range(1,13):
  values=[]
  for name in ['iosbase','candidate']:
   pairs=[l.split('\t') for l in (r/f'compile-{j}-{name}.tsv').read_text().splitlines()]
   assert len(pairs)==8
   values.append(sum(int(n) for f,n in pairs if k==13 or f'conv{k}' in f)/1e6)
  totals.append(values)
 med=[round(median(x),3) for x in zip(*totals)]
 timings[k]=dict(median_ms=med,change_pct=round(100*med[1]/med[0]-100,2),faster_pairs=sum(b<a for a,b in totals),pairs_ms=totals)
 print(k,med,timings[k]['change_pct'],timings[k]['faster_pairs'])
for f,v in out['8x8'].items():print(f,v['instruction_reduction_pct'],v['old'][:2],v['new'][:2])
for lane in range(4):
 for value in range(65536):
  a=[0x8000,0x3c00,0x7e01,0x0001]
  a[lane]=value
  buf=struct.pack('<4H',*a)
  words=struct.unpack('<2I',buf)
  old=tuple((words[i//2]>>(16*(i%2)))&65535 for i in range(4))
  assert old==struct.unpack('<4H',buf)
report={'backend':'offline Linux x86_64 Mesa/IR3 targeting 0x44050001. No GPU execution.','columns':keys,'groups':out,'host_vkCreateComputePipelines':timings,'lane_cases':4*65536}
Path('backend76.json').write_text(json.dumps(report,indent=2))
