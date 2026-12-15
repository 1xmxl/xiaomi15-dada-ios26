from pathlib import Path
from collections import Counter
import subprocess as sp, json,re
src=Path('gpu-rt/crates/metal2vulkan-validation')
out=Path('tmp/variants')
out.mkdir(exist_ok=True)
def run(*cmd):
    return sp.check_output(list(map(str,cmd)),stderr=sp.STDOUT,text=True,encoding='utf-8',errors='replace',timeout=80)
def stats(p):
    for version in ('vulkan1.2','vulkan1.3'):
        run('spirv-val','--target-env',version,p)
    asm=run('spirv-dis','--raw-id',p)
    ops=Counter(re.findall(r'\bOp[A-Za-z0-9_]+\b',asm))
    return dict(bytes=p.stat().st_size,inst=sum(ops.values()),ops=dict(ops))
light='--eliminate-local-single-block --eliminate-local-single-store --simplify-instructions --eliminate-dead-code-aggressive --redundancy-elimination --simplify-instructions'.split()
results={}
for k in (1,3,5):
 for act,bias in (('true','true'),('false','false'),('true','false'),('false','true')):
    tag=f'{k}x{k}_{act}_{bias}'
    a,b,c,d=[out/f'{tag}_{s}.spv' for s in ('base','early','late','both')]
    vals=[f'ushort:{k}',f'ushort:{k}','ushort2:1,1','ushort2:1,1',f'bool:{bias}','ushort:1','short2:0,0','ushort:16',f'bool:{act}','float:0.1']
    args=[z for i,v in enumerate(vals) for z in ('--constant',str(i)+':'+v)]
    try:
        run('target/release/metal2vulkan.exe',src/'fixtures/public/engine/ccb_conv_array.ll',a,'--profile',src/'profiles/runtime-floor.json',*args)
        run('spirv-opt',*light,a,'-o',b)
        for x,y in ((a,c),(b,d)):
            run('spirv-opt','-O','--preserve-bindings',x,'-o',y)
        vals=[stats(p) for p in [a,b,c,d]]
    except sp.CalledProcessError as e:
        print(tag,e.output[-1000:]);raise
    results[tag]=vals
    print(tag,' '.join(str(t['inst']) for t in vals),{op:[t['ops'].get(op,0) for t in vals] for op in ['OpDot','OpQuantizeToF16','OpImageWrite','OpStore']})
    for op in ('OpDot','OpQuantizeToF16','OpImageWrite','OpImageRead','OpControlBarrier'):
        assert vals[0]['ops'].get(op)==vals[1]['ops'].get(op) and vals[2]['ops'].get(op)==vals[3]['ops'].get(op),op
Path('shader75.json').write_text(json.dumps(results,indent=1))
