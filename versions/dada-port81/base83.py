from pathlib import Path
import runpy,shutil,hashlib,subprocess as sp,shlex,json
w=Path.cwd()/'p83';w.mkdir(exist_ok=True);root=w.parent.parent
v=runpy.run_path(str(root/'build-v71-kernel.py'))
base=root/'dada-v75';cc=v['compile_unit'];cc.__globals__['WORK']=w
files=(base/'link.filelist').read_text().splitlines()
shutil.copyfile(base/'redwood_gpu_zpool.inc',w/'redwood_gpu_zpool.inc')
for name in ['RedwoodGPU','MiniIOMobileFramebuffer','hakios_dada_cpu','hakios_dada_dpu']:
 cpp=name[0].isupper()
 src=('iokit/Kernel/'+name+'.cpp' if cpp else 'bsd/dev/'+name+'.c')
 obj=('iokit/DEVELOPMENT/'+name+'.cpo' if cpp else 'bsd/DEVELOPMENT/'+name+'.o')
 _,file=cc((obj,src,(base/Path(src).name).read_text(),[]))
 files[files.index(str(base/Path(file).name))]=file
obj=v['XNU_OBJ'];libs=v['LIBS']
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
def link(files,name):
 ls=w/(name+'.filelist');ls.write_text('\n'.join(files)+'\n')
 out=w/(name+'-kernel')
 sp.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
 print(name,hashlib.sha256(out.read_bytes()).hexdigest())
 return out
out=link(files,'control')
assert hashlib.sha256((base/'dada-v75-kernel').read_bytes()).hexdigest()=='3bd38bf0d6bb482943e1d1190c99b90e4b34238a4efe6a242a0227e5f96c5e55'
print('equal',out.read_bytes()==(base/'dada-v75-kernel').read_bytes())
(w/'control.json').write_text(json.dumps({f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files},indent=1))
