from pathlib import Path
import json,hashlib,subprocess as sp
data=json.loads(Path('shader75.json').read_text())
d=Path('tmp/variants')
hashes={}
for tag,vals in data.items():
    pair=[]
    for s in ['late','both']:
        src=d/f'{tag}_{s}.spv'
        dest=src.with_suffix('.compact.spv')
        sp.run(['spirv-opt','--compact-ids',src,'-o',dest],check=True)
        sp.run(['spirv-val','--target-env','vulkan1.3',dest],check=True)
        pair.append(hashlib.sha256(dest.read_bytes()).hexdigest())
    hashes[tag]=pair
    assert vals[2]['ops']==vals[3]['ops']
res={'instructions':[sum(v[i]['inst'] for v in data.values()) for i in range(4)],
 'bytes':[sum(v[i]['bytes'] for v in data.values()) for i in range(4)],'cases':len(data),
 'equal_after_id_compaction':sum(a==b for a,b in hashes.values()),'sha256':hashes}
Path('shadereq75.json').write_text(json.dumps(res,indent=2))
print({k:v for k,v in res.items() if k!='sha256'})
