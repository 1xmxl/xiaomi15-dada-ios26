from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

from metal_inspect import read,compiler,md,cstr
from hashlib import sha256
uid=bytes.fromhex('aa2b0e5956c43753929a38f5d591468a')
header=read(compiler,16384);pos=32;uuid=None
for _ in range(struct.unpack_from('<I',header,16)[0]):
 kind,size=struct.unpack_from('<II',header,pos)
 if kind==27:uuid=header[pos+8:pos+24]
 pos+=size
assert uuid==uid
jump=[0x261ffb058+x for x in struct.unpack('<18i',read(0x261f5e3f8,72))]
assert jump[14:16]==[0x261ffb810,0x261ffb1c8]
assert read(0x1862da76e,4)==b'AIRC' and read(0x1862e7d87,4)==b'AIRS'
assert cstr(0x262023cfa)=='MTLSpecializeFunctionToArchive'
checks={0x261ff01dc:'add x4, x20, #0x58',0x261ff01ec:'bl #0x261fea300',0x261ff0228:'ldr w28, [x20, #0xa0]',0x261ff022c:'ldr w27, [x20, #0xc]',0x261ff0234:'ldr w22, [x20, #8]',0x261ff02e4:'bl #0x261feb050',0x261feb0e0:'bl #0x261feaf08',0x261feafa4:'ldrh w19, [x21, x28]',0x261feafa8:'ldrb w24, [x21, x8]',0x261feafd0:'cmp x2, #0x11',0x261fec700:'mov w21, #3',0x261fec740:'mov x8, #0x6800000000',0x261fec758:'stp w22, w27, [x0, #0x28]',0x261ff03fc:'bl #0x261fec64c'}
for addr,expect in checks.items():
 i,=list(md.disasm(read(addr,4),addr));assert i.mnemonic+' '+i.op_str==expect
blocks=[(0x1860f3a54,0x94),(0x1860f3434,0x620),(0x186213e9c,0x310),(0x261fef070,0x100),(0x261ff82ac-64,0x8c),(0x261ffb810,0x60),(0x261ffb1c8,0x80),(0x261ff0038,0x560),(0x261fea300,0x200),(0x261feaf08,0x140),(0x261feb050,0xf0),(0x261fec64c,0x200)]
(w/'compiler77.json').write_text(json.dumps(dict(uuid=uid.hex(),cached_iOS='26.5',dispatch=jump[14:16],checks={hex(a):i for a,i in checks.items()},blocks={hex(a):[n,sha256(read(a,n)).hexdigest()] for a,n in blocks},old_stack_unslid=[hex(a-0x9220000) for a in (0x26b2182ac,0x26b20f0cc,0x26b21b82c,0x26b224560)]),indent=2))
print('compiler UUID, AIRC/AIRS tags, 14/15 dispatch, specialization and response instruction markers OK')
