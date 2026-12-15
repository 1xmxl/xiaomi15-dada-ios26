"""Build a RAM-only compatibility manifest for the existing synthetic loader identity.
Contains no signature, certificates, activation record, radio identifiers or real hardware data.
Only used by the temporary bridge profile. No host or device provisioning."""
from pathlib import Path as P
import json,hashlib,sys,re,tempfile,runpy,concurrent.futures
w=P(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
def field(tag,value):
 n=len(value)
 assert 0<n<256 or n==0
 return tag+(bytes([n]) if n<128 else bytes([129,n]))+value
def number(n):
 return field(b'\x02',n.to_bytes(n.bit_length()//8+1,'big'))
def label(s):
 return field(b'\x16',s.encode('ascii'))
def named(s,v):
 n=int.from_bytes(s.encode('ascii'),'big')
 assert 1<<28<=n<1<<32
 tag=bytes([255]+[128|((n>>i)&127) for i in (28,21,14,7)]+[n&127])
 return field(tag,field(b'\x30',label(s)+v))
def manifest():
 src=(w.parent/'dada-port92/dada92.c').read_bytes()
 assert sha(src)=='c6c9c33d91686c1ef2bb2467c3528d875033cd73574b0c85c5fe30a9546ebec5'
 def prop(k):
  n,=re.findall(r'dt_prop_u(?:32|64)\(&w, "'+k+r'", (0x[0-9A-Fa-f]+)(?:ULL)?\);',src.decode())
  return int(n,16)
 props=dict(BORD=prop('board-id'),CEPO=0,CHIP=prop('chip-id'),ECID=prop('unique-chip-id'),SDOM=1)
 assert props==dict(BORD=6,CEPO=0,CHIP=0x8015,ECID=0x52445730001,SDOM=1)
 body=b''.join(named(k,number(v)) for k,v in props.items())
 root=named('MANB',field(b'\x31',named('MANP',field(b'\x31',body))))
 return field(b'\x30',label('IM4M')+number(0)+field(b'\x31',root)+b'\x04\x00\x30\x00')
key=(b'redwood'+bytes(41)).hex().upper()
target='/'+key+'/System/Library/Caches/apticket.der'
def validate(files,meta):
 for name,h in meta['files'].items():
  x=files[meta['firmware_path']+'/'+name]
  assert x[0]==0o100444 and sha(x[3])==h
 assert len(meta['files'])==27
def main():
 sys.path.insert(0,'F:/dada-port96d')
 from inspect_cc import ctx
 t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py')
 base=w.parent/'dada-port97e'
 meta=json.loads((w.parent/'dada-port96k/verified96k.json').read_bytes())
 v=json.loads((base/'verified97e.json').read_bytes())
 assert sha((base/'internal/dada92-usb.img').read_bytes())=='5993bb645712f9aa42b2f0bd4f319125a8d050f6a448e1932c9dd7d0cd89b656'
 b=v['payloads']['bridge-a']
 src=base/'internal'/b['file']
 assert sha(src.read_bytes())==b['sha256']
 ram=ctx['unpack'](src)['ramdisk']
 assert sha(ram)==b['ramdisk']==v['payloads']['bridge-b']['ramdisk']==meta['ramdisk']
 with tempfile.TemporaryDirectory(dir=w/'tmp') as tmp:
  d=P(tmp)
  f,rt,vol=ctx['read_inventory'](ram,d/'before.apfs')
  assert len(f)==881 and not any(n.lower().endswith('/apticket.der') for n in f)
  validate(f,meta)
  new=dict(f)
  for sub in ['System','System/Library','System/Library/Caches']:
   path='/'+key+'/'+sub
   assert not any(n.casefold()==path.casefold() for n in new)
   new[path]=(0o40755,0,0,None)
  data=manifest()
  new[target]=(0o100444,0,0,data)
  pool=concurrent.futures.ProcessPoolExecutor
  concurrent.futures.ProcessPoolExecutor=lambda:pool(max_workers=3)
  try:image=t['make_ram'](new,rt,vol,d).read_bytes()
  finally:concurrent.futures.ProcessPoolExecutor=pool
  readback,_,_=ctx['read_inventory'](image,d/'after.apfs')
  assert len(readback)==885 and readback==new
  validate(readback,meta)
  (w/'internal/bridge.apfs').write_bytes(image)
  (w/'layout.json').write_text(json.dumps(dict(old=sha(ram),ramdisk=sha(image),original=len(f),nodes=len(new),path=target,manifest=sha(data),signed=False),indent=2))
  print('PASS 881 original nodes unchanged, 3 directories and a read-only unsigned manifest, 27 original firmware files, readback',len(image))
if __name__=='__main__':main()

