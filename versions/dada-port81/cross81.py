from pathlib import Path
import subprocess as sp, json, runpy, re, hashlib
w=Path.cwd()
v=runpy.run_path(str(w.parent/'build-v71-kernel.py'))
cc=v['compile_unit']
cc.__globals__['WORK']=w
def probe(name,obj,src,content,extra=[]):
 try:
  p=Path(cc((obj,src,content,extra))[1])
 except sp.CalledProcessError:
  print('FAIL',name);return
 dest=w/name;p.replace(dest)
 nm=lambda cmd:set(l.split()[-1] for l in sp.check_output(cmd,text=True).splitlines() if l.strip())
 undef=nm(['llvm-nm','-u',name])
 orig=nm(['llvm-nm',str(w.parent/'dada-v80/dada-v80-kernel')])
 print('PASS',name,dest.stat().st_size,'not in final v80 symbol table',sorted(undef-orig))
 dis=sp.check_output(['llvm-objdump','-d',name],text=True)
 assert not re.findall(r'\t(fadd|fsub|fmul|fdiv|scvtf|ucvtf|fcvtz|fmadd|fmsub|fcmp)\b',dis)
 if 'caches' in name:
  Path('cache81.dis').write_text(dis)
  print([i.strip() for i in dis.splitlines() if 'ctr_el0' in i.lower() or 'ivau' in i.lower()][:7])
rm=w/'rm/patches/xnu-12377/added'
for key,d in [('RM',rm),('K90',w/'kk/xnu/files')]:
 src='iokit/Kernel/MiniAppleARMBacklight.cpp'
 probe(key+'-backlight.cpo','iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo',src,(d/src).read_text())
src='bsd/dev/hakios_ipa_v55.c'
probe('RM-ipa.o','bsd/DEVELOPMENT/hakios_dada_dpu.o',src,(rm/src).read_text(),['-I',str(rm/'bsd')])
src='osfmk/arm64/caches_asm.s'
pt=(w/'arm64-perf-w51.patch').read_text().split('--- a/'+src)[1].split('diff --git')[0]
Path('W51-cache.patch').write_text('--- a/'+src+pt)
delta=sp.check_output(['patch','--fuzz=0','--batch','-s','-o','-',str(v['XNU_SRC']/src),'W51-cache.patch'],text=True)
probe('RM-caches.o','osfmk/DEVELOPMENT/caches_asm.o',src,delta)
