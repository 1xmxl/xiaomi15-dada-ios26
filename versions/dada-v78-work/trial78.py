from pathlib import Path
import os,subprocess,shutil,difflib
w=Path(__file__).resolve().parent
d=w.parent/'ir3-v78'
os.chdir(d)
src=Path('mesa/src/freedreno/ir3/ir3_sched.c')
ref=Path('ir3_sched.c.bak')
if not ref.exists():shutil.copyfile(src,ref)
a=ref.read_text();assert a.count('ctx->first_outstanding_sy_index >= 8 &&')==1
env=dict(os.environ,MESA_SHADER_CACHE_DISABLE='true',XDG_CACHE_HOME=os.environ['TMPDIR'],PYTHONDONTWRITEBYTECODE='1')
env['PATH']=str(Path.home()/'.local/bin')+':'+env['PATH']
lib=Path('build/src/freedreno/vulkan/libvulkan_freedreno.so')
def compile_so(s):
 if s!=src.read_text():src.write_text(s)
 subprocess.run(['ninja','-j4','-C','build',str(lib.relative_to('build'))],env=env,check=True)
def measure(label):
 fs=sorted(map(str,Path('samples').glob('*.spv')))
 assert len(fs)==307
 with (w/('ir-'+label+'.tsv')).open('w') as file:
  subprocess.run(['./verify78',*fs],env=env,check=True,stdout=file)
 print(label,len(fs),flush=True)
if not Path('verify-stat.c').exists():
 code=Path('verify-dev.c').read_text()
 i=code.index('for(int i=0;i<ircnt;i++){save(')
 j=code.index('free(ir[i].pData);}',i)
 code=code[:i]+'for(int i=0;i<ircnt;i++){'+code[j:]
 Path('verify-stat.c').write_text(code)
subprocess.run(['cc','-std=c11','-O2','-Imesa/include','verify-stat.c','-ldl','-o','verify78'],check=True)
try:
 compile_so(a);measure('base')
 for num in [4,12,6]:
  b=a.replace('ctx->first_outstanding_sy_index >= 8 &&','ctx->first_outstanding_sy_index >= %d &&'%num)
  (w/('candidate-sy%d.diff'%num)).write_text(''.join(difflib.unified_diff(a.splitlines(True),b.splitlines(True),'a/ir3_sched.c','b/ir3_sched.c')))
  compile_so(b);measure('sy'+str(num))
finally:compile_so(a)
print('baseline restored')
