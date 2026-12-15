from symbols import *
import re
def sects(p):
 h=read(p,32768);o=32
 for j in range(struct.unpack_from('<I',h,16)[0]):
  cmd,size=struct.unpack_from('<II',h,o)
  if cmd==25:
   for k in range(struct.unpack_from('<I',h,o+64)[0]):
    name,seg,a,n=struct.unpack_from('<16s16sQQ',h,o+72+k*80)
    yield name.strip(b'\0').decode(),a,n
  o+=size
metal=0x1860da000
compiler=0x261f5d000
def cstr(a):return read(a,256).split(b'\0')[0].decode('utf8','replace')
def q(a):return struct.unpack('<Q',read(a,8))[0]
def ptr(a):return (q(a)&0xffffffff)+0x180000000
def vals(p,pat,secs=('__cstring','__objc_methname')):
 for s,a,n in sects(p):
  if s not in secs:continue
  b=read(a,n)
  for m in re.finditer(rb'[ -~]{4,}',b):
   if re.search(pat,m[0],re.I): print(hex(a+m.start()),m[0][:150].decode())
def sel(a):
 d=list(md.disasm(read(a,8),a))
 if len(d)==2 and d[0].mnemonic=='adrp' and d[0].op_str.startswith('x1,') and d[1].mnemonic=='ldr':
  addr=int(d[0].op_str.split('#')[1],0)+ (int(d[1].op_str.split('#')[1][:-1],0) if '#' in d[1].op_str else 0)
  return cstr(ptr(addr))
def calls(a,n):
 for i in md.disasm(read(a,n),a):
  if i.mnemonic=='bl':
   b=int(i.op_str[1:],0)
   name=sel(b)
   if name:print(hex(i.address),name)
def xref(p,goal):
 a,n=next((a,n) for s,a,n in sects(p) if s=='__text')
 b=read(a,n)
 for off in range(0,len(b)-8,4):
  ins=struct.unpack_from('<I',b,off)[0]
  if ins&0x9f000000!=0x90000000:continue
  v=((ins>>29)&3)|(((ins>>5)&0x7ffff)<<2)
  if v>=1<<20:v-=1<<21
  if ((a+off)&~4095)+(v<<12)!=goal&~4095:continue
  for x in range(4,24,4):
   if off+x+4>len(b):break
   i=struct.unpack_from('<I',b,off+x)[0]
   if i>>5&31!=ins&31:continue
   if i&0xffc00000==0x91000000 and ((i>>10)&4095)==goal&4095:print(hex(a+off),hex(a+off+x));break
if __name__=='__main__':
 vals(compiler,rb'speciali[sz]|function.?constant|stit[cC]h|airScript')
 calls(0x1861c5500,0x850)