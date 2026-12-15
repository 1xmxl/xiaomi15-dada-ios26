from pathlib import Path
import hashlib,statistics,json,os
w=Path(__file__).resolve().parent
exec((w/'irprobe79.py').read_text().split('base=parse(')[0])
import random
gen=(w/'stress79.py').read_text()
gen=gen[gen.index('inputs=[]'):gen.index('def stats(')]
gen=gen.replace('[24,32,40,48,56,64,72,80,96,112,128,144]','[60,68,76,84,92,100,108,116,124,132,140,148]').replace('79+mode*1000','79003+mode*1000').replace("f'tex","f'fresh").replace('0.004','0.0035')
gen=gen.replace("v+'*'+u","'abs('+v+'-'+u+')'").replace('sum.wzyx','sum.yxwz').replace('sum.xzyw','sum.ywzx').replace('sum.w)','sum.z)')
exec(gen)
assert len(inputs)==48
def compile_set(tag):
 data=stats(tag,inputs)
 Path(tag+'.tsv').rename('fresh-'+tag+'.tsv')
 return data
a=compile_set('base');b=compile_set('chosen')
changed=[k for k in a if a[k]!=b[k]]
keys=['Instruction Count','Code size','STP Count','LDP Count','Estimated cycles stalled on SY','Estimated cycles stalled on SS']
for k in changed:
 assert all(a[k][f]>=b[k][f] for f in keys) and a[k]['Max Waves Per Core']<=b[k]['Max Waves Per Core']
vals={k:[sum(v[k] for v in z.values()) for z in [a,b]] for k in keys}
print('independent',len(a),'changed',len(changed),vals,flush=True)
result=dict(n=len(a),changed=changed,totals=vals)
(w/'independent.json').write_text(json.dumps(result,indent=2))
