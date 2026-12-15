from pathlib import Path as P
import json,subprocess as sp,os,runpy,hashlib,shlex
w=P.cwd();root=w.parent
assert w==P('/mnt/ios26-build/dada-port97b')
v=runpy.run_path(str(root/'build-v71-kernel.py'))
src=v['XNU_SRC'];obj=v['XNU_OBJ'];libs=v['LIBS'];cc=v['compile_unit']
os.environ.update(DADA_XNU_CLANG='/usr/bin/clang-21',TMPDIR=str(w))
h=lambda f:hashlib.sha256(P(f).read_bytes()).hexdigest()
seq=list(map(P,P('../dada-port97a/radio97a.filelist').read_text().splitlines()))
before=json.loads(P('../dada-port97a/radio97a.json').read_bytes())
assert len(seq)==1146 and all(h(f)==before[str(f)] for f in seq)
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
def link(name,inputs):
 ls=w/(name+'.filelist');ls.write_text(''.join(str(i)+'\n' for i in inputs))
 out=w/(name+'-kernel')
 sp.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
 (w/(name+'.json')).write_text(json.dumps({str(i):h(i) for i in [*inputs,out]},indent=2))
 print(name,h(out))
 return h(out)
(w/'relinked').mkdir(exist_ok=True)
assert link('relinked/radio97a',seq)=='104d70aa857e4943d287f7e19108652aee6222b6676248fc7e5ce20d7a7d30cc'
hdr=root/'dada-port96f/newinc'
def compile_one(f,control):
 d=w/('baseline' if control else 'changed')
 d.mkdir(exist_ok=True)
 cc.__globals__['WORK']=d
 cpp=f.suffix=='.cpp'
 target='iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo' if cpp else 'bsd/DEVELOPMENT/hakios_dada_dpu.o'
 opts=['-I',str(hdr),'-I',str(hdr/'dev')]
 if f.name=='MiniIOSurface.cpp':
  target='iokit/DEVELOPMENT/MiniIOSurface.cpo'
  opts=[]
 if f.name=='hakios_dada_touch.c':
  target='bsd/DEVELOPMENT/hakios_dada_touch.o'
  opts=[]
 if f.name=='hakios_dada_cpu.c':
  target='bsd/DEVELOPMENT/hakios_dada_cpu.o'
  opts=['-Xclang','-target-feature','-Xclang','+tlb-rmi','-I',str(root/'dada-port86/rm/patches/xnu-12377/added/bsd')]
 built=P(cc((target,('iokit/Kernel/' if cpp else 'bsd/dev/')+f.name,f.read_text(),opts))[1])
 return built.replace(d/(f.stem+built.suffix))
new=list(seq)
for f in sorted(P('orig').iterdir()):
 c=compile_one(f,True)
 old,=[a for a in seq if a.name.removeprefix('port85-')==c.name]
 print('control',c.name,h(c)==h(old),flush=True)
 assert h(c)==h(old)
 p=compile_one(w/f.name,False)
 assert h(p)!=h(old)
 new[new.index(old)]=p
assert len(set(new)-set(seq))==3
assert link('radio97b',new)==link('radio97b',new)
syms=sp.check_output(['llvm-nm','radio97b-kernel'],text=True)
for sym in ['d96f_wifi_ceiling_mb','d96f_wifi_waiting','hakios_bb_bridge_start','hakios_dada_fw_check','hakios_bb_efs_verify','hakios_nx789j_modem_init']:
 assert '_'+sym in syms
print('PASS 1143 unchanged, double link')


