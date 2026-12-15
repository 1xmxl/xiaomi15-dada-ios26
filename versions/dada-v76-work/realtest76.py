from real76 import *
os.environ['METAL2VULKAN_PSB_BOUNDS_CHECK']='0'
cli='target/release/metal2vulkan.exe'
base='F:/dada-v75-work/target/release/metal2vulkan.exe'
summ={}
work=Path('real')
work.mkdir(exist_ok=True)
for stem in ['MPSMatrix','MPSCore','MPSNeuralNetwork']:
 f=files/(stem+'.metallib');lst=list(entries(f))
 if stem=='MPSNeuralNetwork':lst=[(n,s) for n,s in lst if re.search('half|conv|gemm',n,re.I)]
 for i,(name,sz) in enumerate(lst):
  def build(exe,tag):
   dest=work/(stem+str(i)+tag+'.spv')
   a=sp.run([exe,f,dest,'--profile','half830.json','--function',name],capture_output=True,text=True,errors='ignore',timeout=35)
   if a.returncode: return None,(a.stdout+a.stderr).splitlines()[-1][:175]
   d=sp.run(['spirv-dis',dest],text=True,capture_output=True,check=True).stdout
   return dest,(d.count('OpLoopMerge'),len(re.findall(r'OpLoad %v4half .*Aligned 8',d)),len(re.findall(r'OpLoad %v2uint .*Aligned 8',d)))
  new,b=build(cli,'new')
  if new is None:
   if i==0:print(stem,name,b,flush=True)
   summ[name]=dict(state='blocked',reason=b)
   continue
  old,a=build(base,'old')
  assert old is not None, (stem,name,a)
  changed=old.read_bytes()!=new.read_bytes()
  state='changed' if changed else 'same'
  if changed or i<2:print(stem,name,a,b,state,flush=True)
  summ[name]=dict(state=state,file=stem+str(i),base=a,final=b)
  if changed:
   assert b[0]==1 and b[1]>a[1]
   for p in [new,old]:
    for env in ['vulkan1.2','vulkan1.3']:sp.run(['spirv-val','--target-env',env,p],check=True)
 Path('real76.json').write_text(json.dumps(summ,indent=2))
 from collections import Counter
 print(stem,Counter(v['state'] for v in summ.values()),flush=True)
