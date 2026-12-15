from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v79-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v79-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

import collections,hashlib
sys.path[:0]=[str(b77/'pydeps'),str(old/'v73/pydeps')]
import capstone as C
path=w/'dada-v79-kernel'
b=path.read_bytes();pos=32;sy={int(t[0],16):t[2] for t in [l.split() for l in (w/'dada-v79-kernel.nm').read_text().splitlines()] if t[2] in ('_copyin','_copyout')}
md=C.Cs(C.CS_ARCH_ARM64,C.CS_MODE_LITTLE_ENDIAN)
counts=collections.Counter();fixed=collections.Counter();rows=[]
for i in range(struct.unpack_from('<I',b,16)[0]):
 cmd,size=struct.unpack_from('<II',b,pos)
 if cmd==25:
  for j in range(struct.unpack_from('<I',b,pos+64)[0]):
   name,seg,addr,n,o=struct.unpack_from('<16s16sQQI',b,pos+72+j*80)
   if seg.rstrip(b'\0')!=b'__TEXT_EXEC':continue
   for off in range(o,o+n-3,4):
    if b[off+3]&0x7c!=0x14:continue
    word=struct.unpack_from('<I',b,off)[0];pc=addr+off-o
    target=pc+(((word&0x3ffffff)^0x2000000)-0x2000000)*4
    if target not in sy:continue
    key=sy[target];counts[key]+=1
    for k in range(1,9):
     q=off-4*k
     if q<o:break
     ins=next(md.disasm(b[q:q+4],pc-4*k),None)
     if not ins or ins.mnemonic.startswith(('b','cb','tb','ret','eret')):break
     if re.search(r'\b[wx]2\b',ins.op_str):
      v=re.fullmatch(r'[wx]2, #(0x[0-9a-f]+|[0-9]+)',ins.op_str)
      if v and ins.mnemonic=='mov':
       length=int(v[1],0)
       if length:fixed[key,length]+=1;rows.append((hex(pc),key,length,k))
      break
 pos+=size
r=json.loads((w/'copyio.json').read_text())['rows']
s={}
for op in sy.values():
 index=r['__b'+op[1:]]
 before=after=samples=better=0
 for (k,n),m in fixed.items():
  if k!=op or str(n) not in index:continue
  a,z=index[str(n)];before+=a*m;after+=z*m;samples+=m;better+=m*(a>z)
 s[op]=dict(direct=counts[op],matched=samples,shorter=better,before=before,after=after)
 print(op,s[op],sorted([(n,m) for (k,n),m in fixed.items() if k==op],key=lambda x:-x[1])[:8])
 assert after<=before and samples
(w/'sites79.json').write_text(json.dumps({'scope':'static direct call sites only; local immediate heuristic, no runtime frequency','sha256':hashlib.sha256(b).hexdigest(),'summary':s,'rows':rows},indent=2))
