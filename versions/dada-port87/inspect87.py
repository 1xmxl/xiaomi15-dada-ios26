import hashlib,struct,plistlib,json
from pathlib import Path as P
def macho(p):
 b=P(p).read_bytes()
 u=lambda off:struct.unpack_from('<I',b,off)[0]
 assert u(0)==0xfeedfacf and u(4)==0x100000c
 off=32;deps=[];syms=set();pages=0
 for i in range(u(16)):
  c,size=struct.unpack_from('<II',b,off)
  if c in [12,0x80000018,0x8000001f,0x80000023]:
   deps.append(b[off+u(off+8):off+size].split(b'\0')[0].decode())
  if c==2:
   so,n,strings,sz=struct.unpack_from('<4I',b,off+8)
   for j in range(so,so+16*n,16):
    ix,tp=struct.unpack_from('<IB',b,j)
    if tp&1 and tp&14==14:syms.add(b[strings+ix:b.index(0,strings+ix)].decode(errors='replace'))
  if c==29:
   sig=u(off+8);be=lambda i:struct.unpack_from('>I',b,i)[0]
   assert be(sig)==0xfade0cc0
   for i in range(be(sig+8)):
    cd=sig+be(sig+16+8*i)
    if be(cd)!=0xfade0c02:continue
    if b[cd+37]!=2:continue
    hashoff=cd+be(cd+16);n=be(cd+28);lim=be(cd+32);ps=1<<b[cd+39]
    assert lim==sig and n==(lim+ps-1)//ps
    for j in range(n):
     assert hashlib.sha256(b[ps*j:min(ps*(j+1),lim)]).digest()==b[hashoff+j*32:hashoff+(j+1)*32]
    pages+=n
  off+=size
 assert pages>0
 return dict(sha256=hashlib.sha256(b).hexdigest(),pages=pages,deps=deps,exports=len(syms),subtype=u(8)),syms
out={}
for f in ('RedwoodMetal','libvulkan_freedreno.dylib','redwood-metal-primer'):
 a,s=macho(f)
 if f=='RedwoodMetal':assert '_redwood_metal_prime_worker_run' in s
 if P('tmp',f).exists():
  b,t=macho(P('tmp',f));a['missing_exports']=sorted(t-s);a['extra_deps']=sorted(set(a['deps'])-set(b['deps']))
  print(f,a['pages'],a['exports'],len(t-s),a['missing_exports'][:6],a['extra_deps'])
 else:print(f,a['pages'],a['deps'])
 out[f]=a
P('components87.json').write_text(json.dumps(out,indent=2))
