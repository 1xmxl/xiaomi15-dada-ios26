from metal_inspect import *
import functools
@functools.lru_cache(None)
def section(name):
 a,n=next((a,n) for s,a,n in sects(metal) if s==name)
 return a,read(a,n)
def methods(pattern):
 a,b=section('__objc_methlist')
 # This cache uses its shared selector pool. Match offsets only within this
 # Metal image's method type and executable sections.
 pool=0x180000000+q(0x1fa261610+48)
 assert pool==0x1fa27fea0,hex(pool)
 for i in range(8,len(b)-11,4):
  n,t,p=struct.unpack_from('<iii',b,i)
  imp,typ=a+i+8+p,a+i+4+t
  if not (0x1860da000<imp<0x1862aaf64 and 0x18636de6c<typ<0x186385ce0 and 0<n<0x322a836):continue
  name=cstr(pool+n)
  if re.search(pattern,name,re.I):print(hex(imp),name,cstr(typ))
def stubs(pattern):
 a,b=section('__objc_stubs')
 for j in range(a,a+len(b),32):
  s=sel(j)
  if s and re.search(pattern,s,re.I):print(hex(j),s)
def callers(goal,p=metal):
 a,n=next((a,n) for s,a,n in sects(p) if s=='__text')
 data=read(a,n)
 for i in range(0,n-3,4):
  if data[i+3] in (0x94,0x95,0x96,0x97,0x14,0x15,0x16,0x17) and struct.unpack_from('<I',data,i)[0]&0x3ffffff==((goal-a-i)>>2)&0x3ffffff:print(hex(a+i))
if __name__=='__main__':
 methods('newConstantScriptForFunction|newIndexedConstantArray|newNamedConstantArray')
 stubs('constantScript|specializedfunctionhash|script.*function')
