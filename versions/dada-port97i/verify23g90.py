"""Read-only ABI checks on local system volume. No payload extraction or patching."""
import sys,hashlib,json
from pathlib import Path as P
sys.path.insert(0,'F:/dada-v75-work')
from symbols import read,md,disk,f
try:
 def check(pc,op,args):
  x,=md.disasm(read(pc,4),pc)
  assert (x.mnemonic,x.op_str)==(op,args), (hex(pc),x.mnemonic,x.op_str)
 def typename(addr):
  p=0x180000000+(int.from_bytes(read(addr+8,8),'little')&0xffffffff)
  return read(p,132).split(bytes(1))[0].decode()
 check(0x23e2691d4,'mov','w1, #0x6e')
 for name,tid,pc,reg,store,call,addr in [('PrimarySlot',16,0x23e269288,'w22',0x23e2692f0,0x23e26ba78,0x284de3ad8),('SecondarySlot',17,0x23e2693ac,'w9',0x23e2693f4,0x23e26bb50,0x284de3b28)]:
  assert 'uim3tlv'+str(len(name))+name in typename(addr)
  check(pc,'mov',reg+', '+hex(tid).replace('0x','#0x'))
  check(store,'strb','w9, [x8]')
  check(call,'bl','#0x23e18827c')
  print('PASS',name,'TLV',hex(tid))
 check(0x23e188284,'strb','w9, [x8], #1')
 check(0x23e2695cc,'mov','w1, #0x4e')
 assert 'DefaultDataSubscription' in typename(0x284de3a38)
 assert 'DefaultDataSwitchType' in typename(0x284de3a88)
 print('PASS one-byte slot serialization and separate DSD subscription switch')
 print('function hash',hashlib.sha256(read(0x23e269140,0x3f0)).hexdigest())
finally:
 f.close();disk.close()
