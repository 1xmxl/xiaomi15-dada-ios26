from pathlib import Path as P
import runpy,hashlib,json,subprocess as sp,shlex,os
w=P.cwd();root=w.parent
v=runpy.run_path(str(root/'build-v71-kernel.py'))
src=v['XNU_SRC'];obj=v['XNU_OBJ'];libs=v['LIBS'];cc=v['compile_unit']
os.environ.update(DADA_XNU_CLANG='/usr/bin/clang-21',TMPDIR=str(w))
h=lambda f:hashlib.sha256(P(f).read_bytes()).hexdigest()
base=root/'dada-port96c'
manifest=json.loads((base/'perf96.json').read_text())
files=list(map(P,(base/'perf96.filelist').read_text().splitlines()))
inc=root/'dada-port86/rm/patches/xnu-12377/added/bsd'
def build(d,unit,code,extra=[]):
 path=root/d;path.mkdir(exist_ok=True)
 cc.__globals__['WORK']=path
 sub='osfmk' if 'sched' in unit else 'bsd'
 return P(cc((sub+'/DEVELOPMENT/'+unit+'.o',sub+('/kern/' if sub=='osfmk' else '/dev/')+unit+'.c',code,extra))[1])
def cpu(d,c):return build(d,'hakios_dada_cpu',c,['-Xclang','-target-feature','-Xclang','+tlb-rmi','-I',str(inc)])
def link(name,seq):
 ls=w/(name+'.filelist');ls.write_text(''.join(str(i)+'\n' for i in seq));out=w/(name+'-kernel')
 flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
 sp.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
 (w/(name+'.json')).write_text(json.dumps({str(i):h(i) for i in [*seq,out]},indent=2))
 print(name,h(out))
 return h(out)
if __name__=='__main__':
 gpu=build('dada-port86-gpu','hakios_dada_gpu',P('gpu86.c').read_text(),['-I',str(inc),'-I',str(inc/'dev')])
 s=sp.check_output(['patch','-s','-o','-',str(src/'osfmk/kern/sched_prim.c'),'sched_prim.c.patch']).decode()
 sched=build('dada-port87','sched_prim',s)
 cp=cpu('dada-port96c',(base/'hakios_dada_cpu.c').read_text())
 for i in [gpu,sched,cp]:print(i.name,h(i),manifest[str(i)])
 assert len(files)==1146 and all(h(i)==manifest[str(i)] for i in files)
 w=base;assert link('joined93',files)==manifest[str(base/'joined93-kernel')]

