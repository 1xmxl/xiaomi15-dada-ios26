from pathlib import Path
import os,subprocess,json,sys,time,statistics
w=Path(__file__).resolve().parent;d=w.parent/'ir3-v78'
os.chdir(d)
env=dict(os.environ,MESA_SHADER_CACHE_DISABLE='true',XDG_CACHE_HOME=os.environ['TMPDIR'],PYTHONDONTWRITEBYTECODE='1')
env['PATH']=str(Path.home()/'.local/bin')+':'+env['PATH']
src=d/'mesa/src/freedreno/ir3/ir3_shader.c'
orig=src.read_text()
assert 'alt->prefer_freeing = true;' in orig
files=[]
for row in (w/'ir-base.tsv').read_text().splitlines():
 f,*b=row.split('\t')
 s={k:int(v) for k,v in (v.split('=') for v in b)}
 if s['STP Count']>=32 and s['LDP Count'] and not s['Loops'] and 512<=s['Instruction Count']<16384:files.append(f)
assert len(files)==30
def build(text):
 if text!=src.read_text():src.write_text(text)
 subprocess.run(['ninja','-j4','-C','build','src/freedreno/vulkan/libvulkan_freedreno.so'],env=env,check=True)
def run(what):
 for x,y in [(8,4),(8,8),(16,8)]:
  key=f'{what}-{x}x{y}'
  start=time.monotonic()
  with (w/f'cmp-{key}.tsv').open('w') as f:
   subprocess.run(['./verify78',*files],env=dict(env,TGX=str(x),TGY=str(y)),stdout=f,check=True)
  print(key,len(files),round(time.monotonic()-start,3),flush=True)
 with (w/f'timing-{what}.tsv').open('w') as f:
  for ix in range(3):
   subprocess.run(['./verify78',*(files if ix!=1 else files[::-1])],env=dict(env,TIMING='1'),stdout=f,check=True)
try:
 build(orig);run('alt')
 build((d/'gated-original-ir3_shader.c').read_text());run('base')
finally:build(orig)
print('gated isolated host compiler restored.')
