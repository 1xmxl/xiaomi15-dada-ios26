from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v79-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v79-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

exec((w/'emu79.py').read_text().split('rows={};rng=')[0])
def collect(e):
 u=e.u
 def trace(u,mode,addr,size,value,stream):
  if addr<STACK-0x4000:stream.append((mode,addr,size))
 events=[]
 h=u.hook_add(U.UC_HOOK_MEM_READ|U.UC_HOOK_MEM_WRITE,trace,events)
 def run(name,a,b,n):
  events.clear();e.run(name,a,b,n)
  return events.copy()
 return run
tests=[collect(e) for e in eng]
count=0
for op in names:
 for n in [*range(1,513),1023,1024,4095,4096,16384]:
  for x,y in [(0,0),(1,15),(15,1),(7,3)]:
   a,b=A+x,B+y
   seq=[fn(op,a,b,n) for fn in tests]
   assert seq[0]==seq[1],(op,n,x,y)
   r=a;t=b
   for kind,addr,size in seq[0]:
    if kind==U.UC_MEM_READ:assert addr==r;r+=size
    else:assert kind==U.UC_MEM_WRITE and addr==t;t+=size
   assert r==a+n and t==b+n
   count+=1
print('Identical ordered memory access events on linked copies, width/address/length checked, cases',count)
