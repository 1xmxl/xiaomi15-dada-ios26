from pathlib import Path as P
import struct,json,hashlib
fw=P('G:/15系统/ios26-dada/firmware/dada-daily-reference')
def files(p):
 b=p.read_bytes()
 bs,cs,r,n,k=struct.unpack_from('<HBHBH',b,11);fs=struct.unpack_from('<H',b,22)[0]
 root=bs*(r+n*fs);base=root+k*32
 def chain(i):
  visited=set()
  while 2<=i<0xfff8:
   assert i not in visited;visited.add(i)
   off=base+(i-2)*bs*cs;yield b[off:off+bs*cs]
   i=struct.unpack_from('<H',b,r*bs+2*i)[0]
 def walk(data,path=''):
  name=''
  for off in range(0,len(data),32):
   a=data[off:off+32]
   if not a or not a[0]:break
   if a[0] in (229,46):name='';continue
   if a[11]==15:
    name=(a[1:11]+a[14:26]+a[28:32]).decode('utf-16-le',errors='ignore').split('\0')[0]+name;continue
   i,l=struct.unpack_from('<HI',a,26)
   key=path+(name or a[:8].decode().strip()+'.'+a[8:11].decode().strip()).lower();name=''
   if a[11]&16:yield from walk(b''.join(chain(i)),key+'/')
   else:yield key,b''.join(chain(i))[:l]
 return dict(walk(b[root:base]))
if __name__=='__main__':
 for p in fw.glob('modem*.img'):
  f=files(p);print(p.name,len(f),list(f)[:5])
  print([(k,len(v)) for k,v in f.items() if k.endswith(('.mdt','.elf','.mbn'))][:32])
  P(p.stem+'.json').write_text(json.dumps({k:len(v) for k,v in f.items()},indent=1))
