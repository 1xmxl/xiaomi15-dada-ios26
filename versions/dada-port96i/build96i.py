from pathlib import Path as P
import json,subprocess as sp,os,runpy,hashlib,shlex
w=P.cwd();root=w.parent
assert w==P('/mnt/ios26-build/dada-port96i')
v=runpy.run_path(str(root/'build-v71-kernel.py'))
src=v['XNU_SRC'];obj=v['XNU_OBJ'];libs=v['LIBS'];cc=v['compile_unit']
os.environ.update(DADA_XNU_CLANG='/usr/bin/clang-21',TMPDIR=str(w))
h=lambda f:hashlib.sha256(P(f).read_bytes()).hexdigest()
seq=list(map(P,P('../dada-port96h/radio96h.filelist').read_text().splitlines()))
before=json.loads(P('../dada-port96h/radio96h.json').read_bytes())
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
assert link('relinked/radio96h',seq)=='41a405aa4b7d97abd076571d28c841a221d502123da9da6c894c9dbbc344cc56'
hdr=root/'dada-port96f/newinc'
def compile_one(f,control):
 d=w/('baseline' if control else 'changed')
 d.mkdir(exist_ok=True)
 cc.__globals__['WORK']=d
 cpp=f.suffix=='.cpp'
 target='iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo' if cpp else 'bsd/DEVELOPMENT/hakios_dada_dpu.o'
 built=P(cc((target,('iokit/Kernel/' if cpp else 'bsd/dev/')+f.name,f.read_text(),['-I',str(hdr),'-I',str(hdr/'dev')]))[1])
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
assert len(set(new)-set(seq))==1
assert link('radio96i',new)==link('radio96i',new)
syms=sp.check_output(['llvm-nm','radio96i-kernel'],text=True)
for sym in ['d96f_wifi_ceiling_mb','d96f_wifi_waiting','hakios_bb_bridge_start','hakios_dada_fw_check','hakios_bb_efs_verify','hakios_nx789j_modem_init']:
 assert '_'+sym in syms
print('PASS 1145 unchanged, double link')


