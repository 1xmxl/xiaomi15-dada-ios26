from pathlib import Path
import re,subprocess as sp
d=Path('direct')
d.mkdir(exist_ok=True)
for f in Path('iosbase').glob('*.spv.txt'):
 s=f.read_text()
 s=s.replace('OpCapability Float16','OpCapability Float16\n               OpCapability StorageBuffer16BitAccess')
 i=s.index('OpDecorate')
 s=s[:i]+'''OpDecorate %hblk Block
               OpMemberDecorate %hblk 0 Offset 0
               OpMemberDecorate %hblk 0 NonWritable
               '''+s[i:]
 i=s.index('\n',s.index('= OpTypeVector %half 4'))
 s=s[:i]+'''
  %hblk = OpTypeStruct %v4half
  %phblk = OpTypePointer PhysicalStorageBuffer %hblk
  %ph = OpTypePointer PhysicalStorageBuffer %v4half'''+s[i:]
 reg=r'(%\d+) = OpConvertUToPtr %_ptr_PhysicalStorageBuffer__struct_\d+ (%\d+)\s+(%\d+) = OpAccessChain %_ptr_PhysicalStorageBuffer_v2uint \1 %uint_0\s+(%\d+) = OpLoad %v2uint \3 Aligned 8\s+(%\d+) = OpCompositeExtract %uint \4 0\s+(%\d+) = OpCompositeExtract %uint \4 1\s+(%\d+) = OpCompositeConstruct %v2uint \5 \6\s+(%\d+) = OpBitcast %v4half \7'
 s,n=re.subn(reg,r'\1 = OpConvertUToPtr %phblk \2\n \3 = OpAccessChain %ph \1 %uint_0\n \8 = OpLoad %v4half \3 Aligned 8',s)
 out=d/f.name
 out.write_text(s)
 print(f,n,flush=True)
 sp.run(['spirv-as','--target-env','spv1.5',out,'-o',out.with_suffix('')],check=True)
 sp.run(['spirv-val','--target-env','vulkan1.3',out.with_suffix('')],check=True)
