import re,subprocess as sp,difflib
def ops(f,n):
 s=sp.check_output(['llvm-objdump','-d','--no-show-raw-insn','--disassemble-symbols='+n,f],text=True)
 rows=[i.split(':',1)[1].strip().split()[0] for i in s.splitlines() if re.match('^[a-f0-9]+:',i)]
 assert len(rows)>3,n
 return rows
for n in ['__ZN19IOMobileFramebuffer4showEPKhPP13MiniIOSurface','__ZN19IOMobileFramebuffer7scanoutEP13MiniIOSurfacePKiS3_','_hakios_dada_scanout_present_slot','_dada_gpu_submit','__ZN20RedwoodGPUUserClient6submitEP14msm_gem_submit']:
 a=ops('dada-v66-kernel',n);b=ops('display84-kernel',n)
 print(n,len(a),len(b),'same mnemonic sequence',a==b,'ratio',round(difflib.SequenceMatcher(None,a,b,autojunk=False).ratio(),4))
