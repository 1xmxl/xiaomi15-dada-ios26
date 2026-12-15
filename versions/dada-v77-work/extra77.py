from pathlib import Path
import json,struct,hashlib,subprocess,os
w=Path(__file__).resolve().parent
m={'__file__':str(w/'finalscan.py')}
exec((w/'finalscan.py').read_text().split('if linux:')[0],m)
stats=json.loads((w/'decoded-final.json').read_text())
def sections(f):
    data=f.read_bytes()
    assert struct.unpack_from('<I',data)[0]==0xfeedfacf
    off=32
    for i in range(struct.unpack_from('<I',data,16)[0]):
        cmd,n=struct.unpack_from('<II',data,off)
        if cmd==25:
            for k in range(struct.unpack_from('<I',data,off+64)[0]):
                a=off+72+80*k
                name,seg,addr,size,ptr=struct.unpack_from('<16s16sQQI',data,a)
                flags=struct.unpack_from('<I',data,a+64)[0]
                yield (name.rstrip(b'\0').decode(),seg.rstrip(b'\0').decode(),size,ptr,flags)
        off+=n
res=[]
for v in stats['objects']:
    if v['insns']:continue
    f=w.parent/v['name']
    s=list(sections(f))
    res.append(dict(path=v['name'],flagged_code_bytes=sum(b[2] for b in s if b[4]&0x80000400 or 'text' in b[0]),nonempty_sections=[b for b in s if b[2]]))
print('zero-insn files',len(res),'with executable sections',sum(bool(i['flagged_code_bytes']) for i in res))
(w/'zero77.json').write_text(json.dumps(res))
if (w/'signed77').exists():
    blobs=[w/'signed77',w.parent/'v77-metal/RedwoodMetal.unsigned']
    results=[m['obj'](f) for f in blobs]
    a,b=results
    assert a['ops']==b['ops'] and a['unknown']==b['unknown']==0
    print('signed vs unsigned',[(x['name'],x['insns'],x['file_hash']) for x in results])
    (w/'signed77.json').write_text(json.dumps(results))
