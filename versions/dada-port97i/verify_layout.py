from pathlib import Path as P
import sys,re,json,hashlib
from ram97f import sha,target,key,manifest,validate
from check97i import check
w=P.cwd()
def take(b,tag):
 assert b.startswith(tag)
 b=b[len(tag):]
 if b[0]==129:
  n=b[1];assert n>=128;b=b[2:]
 else:
  n=b[0];assert n<128;b=b[1:]
 assert len(b)>=n
 return b[:n],b[n:]
def unwrap(b,tag):
 v,r=take(b,tag)
 assert not r
 return v
def named(b,name):
 assert b[0]==255
 n=0;i=1
 while True:
  v=b[i];i+=1;n=(n<<7)|(v&127)
  if v<128:break
 assert n==int.from_bytes(name.encode(),'big')
 seq,b=take(b,b[:i])
 k,p=take(unwrap(seq,b'\x30'),b'\x16')
 assert k==name.encode()
 return p,b
def parse(blob):
 b=unwrap(blob,b'\x30')
 a,b=take(b,b'\x16');assert a==b'IM4M'
 a,b=take(b,b'\2');assert a==b'\0'
 a,b=take(b,b'\x31');assert b==b'\x04\0\x30\0'
 for entry in ('MANB','MANP'):
  a,end=named(a,entry);assert not end
  a=unwrap(a,b'\x31')
 for name,value in [('BORD',6),('CEPO',0),('CHIP',0x8015),('ECID',0x52445730001),('SDOM',1)]:
  data,a=named(a,name)
  assert value==int.from_bytes(unwrap(data,b'\x02'),'big',signed=True)
 assert not a
def verify():
 v=check()
 before=json.loads((w.parent/'dada-port97e/verified97e.json').read_bytes())
 meta=json.loads((w.parent/'dada-port96k/verified96k.json').read_bytes())
 sys.path.insert(0,'F:/dada-port96d')
 from inspect_cc import ctx
 def read(p,entry):
  f=p/'internal'/entry['file']
  assert sha(f.read_bytes())==entry['sha256']
  r=ctx['unpack'](f)['ramdisk']
  assert sha(r)==entry['ramdisk']
  return ctx['read_inventory'](r,w/'tmp'/(entry['file']+'.apfs'))[0]
 prev=read(w.parent/'dada-port97e',before['payloads']['bridge-a'])
 assert len(prev)==881 and not any(p.lower().endswith('/apticket.der') for p in prev)
 for name,e in v['payloads'].items():
  orig=before['payloads'][name]
  if name.startswith('bridge-'):
   orig=dict(orig,cmd=orig['cmd'].replace(' dadagpu_mhz=1100','').replace(' bb=1 ', ' bb=1 bb_uim_prov=1 '))
  assert re.sub(r'epoch=\d+','',e['cmd'])==re.sub(r'epoch=\d+','',orig['cmd'])
  if not name.startswith('bridge-'):
   assert e['ramdisk']==orig['ramdisk']
   continue
  inv=read(w,e)
  assert len(inv)==885 and all(inv[k]==v for k,v in prev.items())
  assert set(inv)-set(prev)=={target,*('/'+key+'/'+p for p in ['System','System/Library','System/Library/Caches'])}
  assert inv[target][:3]==(0o100444,0,0)
  blob=inv[target][3];parse(blob)
  assert blob==manifest()
  for corrupt in (blob[:-1],b'',blob+b'\0',blob.replace(b'IM4M',b'BAD!'),blob.replace(bytes.fromhex('008015'),bytes.fromhex('008150'))):
   try:parse(corrupt)
   except (AssertionError,IndexError):continue
   raise AssertionError('bad input accepted')
  validate(inv,meta)
  seq=inv[meta['firmware_path']+'/sequencer_ram.elf'][3]
  assert len(seq)>=4096
  (w/'tmp/seq.bin').write_bytes(seq[:4096])
  print('PASS',name,'all original nodes unchanged, unsigned identity fields, 5 negative controls, 27 firmware hashes, image chunk present')
 print('PASS 5 boot argument profiles, non-bridge ramdisks identical')
if __name__=='__main__':verify()

