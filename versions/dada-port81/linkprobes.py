from pathlib import Path
import subprocess as sp, json, runpy, re, hashlib, shlex
w=Path.cwd()
v=runpy.run_path(str(w.parent/'build-v71-kernel.py'))
obj=v['XNU_OBJ'];libs=v['LIBS']
base=w.parent/'dada-v80'
files=(base/'link.filelist').read_text().splitlines()
old=json.loads((base/'inputs80.json').read_text())
for f in files: assert hashlib.sha256(Path(f).read_bytes()).hexdigest()==old[f],f
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
def nm(file,*args):
 return set(l.split()[-1] for l in sp.check_output(['llvm-nm',*args,file],text=True).splitlines() if l.strip())
v80=nm(base/'dada-v80-kernel')
for file in ('RM-ipa.o','RM-backlight.cpo','RM-caches.o'):
 print(file,'unresolved', sorted(nm(file,'-u')-v80))
target=next(f for f in files if f.endswith('/caches_asm.o'))
assert nm(target,'-g')==nm('RM-caches.o','-g')
for name,newlist in [('cache',[str(w/'RM-caches.o') if f==target else f for f in files]),('ipa',files+[str(w/'RM-ipa.o')])]:
 ls=w/(name+'.filelist')
 ls.write_text('\n'.join(newlist)+'\n')
 out=w/(name+'-link-probe')
 sp.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
 print(name,hashlib.sha256(out.read_bytes()).hexdigest(),out.stat().st_size,'ipa_start_symbol', '_hakios_ipa_hw_start' in nm(out))
 if name=='cache':
  dis=lambda x:sp.check_output(['llvm-objdump','--no-show-raw-insn','--disassemble-symbols=_CleanPoU_DcacheRegion,_InvalidatePoU_IcacheRegion',str(x)],text=True)
  for tag,file in [('base',target),('port','RM-caches.o'),('linked',out)]:
   asm=dis(file);Path(tag+'.dis').write_text(asm)
   print(tag,asm.lower().count('ctr_el0'),asm.count('ivau'),asm.count('cvau'))
   if tag!='base':assert 'ctr_el0' in asm.lower() and 'tbnz' in asm
