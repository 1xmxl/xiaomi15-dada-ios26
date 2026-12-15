from pathlib import Path
import subprocess,os,shlex,hashlib,json,random
w=Path(__file__).resolve().parent
d=w.parent/'ir3-v78';build=d/'build'
lab=w.parent/'ir79-check';lab.mkdir(exist_ok=True)
os.chdir(lab)
env=dict(os.environ,MESA_SHADER_CACHE_DISABLE='true',XDG_CACHE_HOME=os.environ['TMPDIR'],PYTHONDONTWRITEBYTECODE='1')
env['PATH']=str(Path.home()/'.local/bin')+':'+env['PATH']
def run(cmd,cwd=lab):return subprocess.check_output(cmd,env=env,cwd=cwd,text=True)
commands=run(['ninja','-t','commands','src/freedreno/vulkan/libvulkan_freedreno.so'],build).splitlines()
cc=shlex.split(next(x for x in commands if x.endswith(' -c ../mesa/src/freedreno/ir3/ir3_shader.c')))
src=d/'gated-original-ir3_shader.c'
for i,x in enumerate(cc):
 if x.endswith('ir3_shader.c.o'):cc[i]=str(lab/'base.o')
 if x.endswith('ir3_shader.c.o.d'):cc[i]=str(lab/'base.o.d')
cc[-1]=str(src);run(cc,build)
ld=shlex.split(commands[-1]);ld[ld.index('-o')+1]=str(lab/'base.so')
a=ld.index('src/freedreno/ir3/libfreedreno_ir3.a')
ld[a:a]=[str(lab/'base.o')]
run(ld,build)
lib=build/'src/freedreno/vulkan/libvulkan_freedreno.so'
tool=(d/'verify-stat.c').read_text().replace('"build/src/freedreno/vulkan/libvulkan_freedreno.so"','getenv("IR79_LIB")')
(lab/'verify.c').write_text(tool);run(['cc','-O2','-std=c11','-I'+str(d/'mesa/include'),'verify.c','-ldl','-o','verify'])
# Independent texture filtering kernels; preserve all image loads before a data-dependent reduction.
inputs=[]
for k in [24,32,40,48,56,64,72,80,96,112,128,144]:
 for mode in range(4):
  rng=random.Random(79+mode*1000+k)
  shader='''#version 450
layout(local_size_x=8,local_size_y=8,local_size_z=1)in;
layout(set=1,binding=0)uniform texture2D src[8];
layout(set=1,binding=2)uniform sampler sam;
layout(set=1,binding=1,rgba32f)uniform writeonly image2D dst;
void main(){
 ivec2 p=ivec2(gl_GlobalInvocationID.xy);
 vec2 uv=(vec2(p)+vec2(0.5))/2048.0;
'''
  for j in range(k):
   shader+=f'vec4 v{j}=textureLod(sampler2D(src[{j%8}],sam),uv+vec2({rng.randrange(-170,171)}.,{rng.randrange(-160,161)}.)/2048.,0.);\\n'.replace('\\n','\n')
  shader+='vec4 sum=vec4(0.0);\n'
  order=list(range(k));rng.shuffle(order)
  for j in order:
   v=f'v{j}';u=f'v{(j+1)%k}'
   expr=[v+'*'+u, f'mix({v},{u},sum.w)', f'max({v},sum.xzyw)*{u}',f'fma({v},{u},sum.wzyx)'][mode]
   shader+=f'sum+=({expr})*0.004;\n'
  shader+='imageStore(dst,p,sum);}\n'
  stem=f'tex{k:03d}_{mode}';Path(stem+'.comp').write_text(shader)
  run([str(d/'bin/glslangValidator'),'-V',stem+'.comp','-o',stem+'.spv'])
  inputs.append(stem+'.spv')
def stats(what,libpath,files=inputs):
 env['IR79_LIB']=str(libpath)
 data=run(['./verify',*files]);Path(what+'.tsv').write_text(data)
 return {items[0]:{k:int(v) for k,v in (col.split('=') for col in items[1:])} for items in [row.split('\t') for row in data.splitlines()]}
base=stats('baseline',lab/'base.so');alt=stats('narrow',lib)
assert base.keys()==alt.keys() and len(base)==len(inputs)
diff=[k for k in base if base[k]!=alt[k]]
eligible=[k for k,v in base.items() if v['STP Count']>=128 and v['LDP Count'] and v['COV Count']*16<v['Instruction Count'] and 512<=v['Instruction Count']<16384 and not v['Loops']]
for k in diff:
 assert k in eligible and alt[k]['STP Count']==alt[k]['LDP Count']==0 and alt[k]['Instruction Count']*100<=base[k]['Instruction Count']*95
rows={k:{'base':sum(v[k] for v in base.values()),'trial':sum(v[k] for v in alt.values())} for k in ['Instruction Count','STP Count','LDP Count','Estimated cycles stalled on SY']}
print('inputs',len(inputs),'threshold',len(eligible),'chosen',len(diff),rows)
# Verify the separately linked baseline against previous fixture statistics.
prev=w.parent/'dada-v78'
srcs=[r.split('\t')[0] for r in (prev/'cmp-base-8x8.tsv').read_text().splitlines()]
assert len(srcs)==30
for label,oldpath in [('base',lab/'base.so'),('narrow',lib)]:
 stats('verify-'+label,oldpath,[str(d/k) for k in srcs])
 assert Path('verify-'+label+'.tsv').read_text().replace(str(d)+'/', '')==(prev/('cmp-'+label+'-8x8.tsv')).read_text()
print('verified 30 reference shaders per compiler')
Path('stress.json').write_text(json.dumps(dict(cases=len(inputs),eligible=eligible,selected=diff,stats=rows,host_only=True,baseline_hash=hashlib.sha256((lab/'base.so').read_bytes()).hexdigest(),narrow_hash=hashlib.sha256(lib.read_bytes()).hexdigest()),indent=2))
