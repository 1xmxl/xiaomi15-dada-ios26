from pathlib import Path as P
import struct as st, zlib, gzip, hashlib,json
h=lambda b:hashlib.sha256(b).hexdigest()
orig=P('F:/dada-v74-work/xnuloader-dada-usb.img').read_bytes()
assert h(orig)=='3c76283852887f3728ed9e16de0cc9f9682392feb227fe9e3054b00c186503fc'
def split(img):
 assert img[:8]==b'ANDROID!' and st.unpack_from('<I',img,40)[0]==4
 n,r=st.unpack_from('<II',img,8)
 z=zlib.decompressobj(31);fw=z.decompress(img[4096:4096+n]);dt=z.unused_data
 assert z.eof and st.unpack_from('>II',dt)==(0xd00dfeed,len(dt))
 assert st.unpack_from('<Q',fw,16)[0]==len(fw)
 rest=img[4096+((n+4095)&~4095):]
 assert rest[:r]==b'dummy' and not any(rest[r:])
 return fw,dt,rest
def unpack(q):
 assert q[:4]==b'XNUP' and st.unpack_from('<I',q,4)[0]==len(q)-8
 i=8;out={}
 while i<len(q):
  key,n,pad=st.unpack_from('<16sII',q,i);i+=24
  k=key.rstrip(b'\0').decode()
  if not k:
   assert n==pad==0 and i==len(q)
   return out
  assert k not in out and pad==0 and i+n<=len(q)
  out[k]=q[i:i+n];i+=(n+15)&~15
 raise ValueError()
def xnup(items):
 data=b''.join(st.pack('<16sII',key.encode(),len(val),0)+val+bytes(-len(val)%16) for key,val in items.items())+bytes(24)
 return st.pack('<4sI',b'XNUP',len(data))+data
fw,dt,rest=split(orig)
at=fw.index(b'XNUP');assert at==0x3000b0
old=unpack(fw[at:]);assert list(old)==['loader.efi','usb'] and old['usb']==b'1\0' and old['loader.efi']==P('orig.efi').read_bytes()
assert xnup(old)==fw[at:]
meta=json.loads(P('verified92.json').read_bytes())
payload=P('internal/port92-internal-unreleased.bin').read_bytes()
parts=unpack(payload)
assert h(payload)==meta['sha256'] and parts['cmdline']==meta['cmd'].encode()+b'\0' and h(parts['kernel'])==meta['kernel'] and h(parts['ramdisk'])==meta['ramdisk']
assert len(payload)<0x10000000-0x100000 and 'core0_idle=2' in meta['cmd'].split()
results={}
for mode,ef in [('usb','dada92.efi'),('ram','ram92.efi')]:
 e=P(ef).read_bytes()
 i=st.unpack_from('<I',e,60)[0]
 assert e[i:i+4]==b'PE\0\0' and st.unpack_from('<H',e,i+4)[0]==0xaa64
 assert st.unpack_from('<H',e,i+24+68)[0]==10 and st.unpack_from('<Q',e,i+24+24)[0]==0xA1000000
 assert (b'dada92: RAM handoff' in e)==(mode=='ram')
 for tok in [b'hakios,psci-osi',b'hakios,core0-idle',b'core0_idle=',b'oem run',b'ufs_shared_pa=',b'dada']: assert tok in e,tok
 body=bytearray(fw[:at])+xnup(dict(old,**{'loader.efi':e}))
 st.pack_into('<Q',body,16,len(body))
 assert len(body)%16==0 and body[:16]==fw[:16] and body[24:at]==fw[24:at]
 k=gzip.compress(body,compresslevel=9,mtime=0)+dt
 hdr=bytearray(orig[:4096]);st.pack_into('<I',hdr,8,len(k))
 fn=P('internal')/('dada92-'+mode+'.img')
 fn.write_bytes(hdr+k+bytes(-len(k)%4096)+rest)
 img=fn.read_bytes();body2,dt2,rest2=split(img)
 assert dt2==dt and body==body2 and rest==rest2 and unpack(body2[at:])['loader.efi']==e
 results[mode]={'img':str(fn),'sha256':h(img),'efi':h(e),'size':len(img)}
print(results)
P('pair92.json').write_text(json.dumps(dict(images=results,dtb=h(dt),source=h(orig),payload=h(payload),device_tested=False,release_ready=False),indent=2))

