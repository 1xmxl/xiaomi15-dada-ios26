import hashlib,struct,sys
from pathlib import Path
here=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(here.parents[1]/'v97i-dsu-fixed'))
import build_fix40_kernel as base
def normalized(data):
    offset=32
    for _ in range(struct.unpack_from('<I',data,16)[0]):
        kind,size=struct.unpack_from('<II',data,offset)
        if kind==0x1b and size==24:
            return data[:offset+8]+data[offset+24:]
        offset+=size
    raise ValueError('missing LC_UUID')
ref=base.f4.unpack_payload((base.OUT/'kernel-stage-cell-en3f-fix40.xnup').read_bytes())
assert hashlib.sha256(ref['kernel'][1]).hexdigest()=='5d8868ed885cf70e4b988aecedd72d584e0eda3280ca6b59d65ca1d093b2d1bf'
for mode in ['control','flush','noarp']:
    name=Path(mode)/('kernel-stage-cell-en3f-fix40-ipa-'+mode+'.xnup')
    raw=(here/name).read_bytes()
    entries=base.f4.unpack_payload(raw)
    assert entries.keys()==ref.keys() and len(raw)<=base.f4.MAX_STAGE_SIZE
    for key in entries:
        if key!='kernel': assert entries[key]==ref[key]
    assert entries['kernel'][0]==ref['kernel'][0]
    assert (normalized(entries['kernel'][1])==normalized(ref['kernel'][1]))==(mode=='control')
    assert b'reboot-to-fastboot (SDAM 0x71:0x48)' in entries['kernel'][1]
    diff=(here/mode/'ipa.diff').read_text()
    assert diff.count('@@ -')=={'control':0,'flush':2,'noarp':1}[mode]
    assert ('IFF_NOARP' in diff)==(mode=='noarp')
    assert ('tx_ul_pending_tres' in diff)==(mode=='flush')
    print(hashlib.sha256(raw).hexdigest(),name,sep='  ')
