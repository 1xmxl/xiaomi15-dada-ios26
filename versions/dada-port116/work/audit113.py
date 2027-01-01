"""Independent readback for V116 userland, immutable manifests and source scope."""
from pathlib import Path
from gpu106 import commands, inspect
import struct,hashlib,tempfile
import pack_v103 as p
import profiles113
w=Path(__file__).resolve().parent
root=w.parents[1];out=root/'V116'
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def check_file(name):
    file=out/name
    data=file.read_bytes()
    assert data==(w/name).read_bytes()
    sigs=set();deps=[]
    for kind,pos,size in commands(data):
        if kind in (12,0x80000018,0x8000001f,0x80000023):deps.append(pos)
        if kind!=29:continue
        sig,length=struct.unpack_from('<II',data,pos+8)
        def be(at):return struct.unpack_from('>I',data,at)[0]
        assert sig+length<=len(data) and be(sig)==0xfade0cc0
        for j in range(be(sig+8)):
            cd=sig+be(sig+16+j*8)
            if be(cd)!=0xfade0c02:continue
            size_hash,kind_hash=data[cd+36:cd+38]
            assert be(cd+12)&2 and (size_hash,kind_hash) in ((20,1),(32,2))
            calc=hashlib.sha256 if kind_hash==2 else hashlib.sha1
            limit,step=be(cd+32),1<<data[cd+39]
            assert limit==sig and be(cd+28)==(limit+step-1)//step
            for i in range(be(cd+28)):
                off=cd+be(cd+16)+size_hash*i
                assert calc(data[i*step:min(limit,(i+1)*step)]).digest()==data[off:off+size_hash]
            sigs.add(kind_hash)
    assert sigs==({1,2} if name=="init-v115" else {2}) and (not deps if name=='init-v115' else bool(deps))
    if name=='activity-v103.dylib':
        assert inspect(data,require_exports=False)[:2]==inspect((root/'V112'/name).read_bytes(),require_exports=False)[:2]
        assert all(s in data for s in (b'worker_hits=',b'compared=',b'leaf=',b'kern.hakios.untouched'))
    if 'poster' in name or name=='po.dylib':
        assert all(s in data for s in (b'@24@0:8I16B20',b'PUIPosterSnapshotDestinationFinalizer',b'PBFPosterSnapshotCoordinator',b'D113 P p=',b'cputop=15',b'sample='))
    print('PASS arm64e ad-hoc all pages',name,len(deps),'deps',sha(file))
for n in ['init-v115','activity-v103.dylib','libredwood26_poster.dylib','po.dylib']:check_file(n)
with tempfile.TemporaryDirectory(dir=root/'tmp') as d:
    for rev in ['V112','V116']:
        disk=Path(d)/(rev+'.apfs')
        disk.write_bytes(p.unpack_xnup((root/rev/'v103-dual32-cell-7core.bin').read_bytes())['ramdisk'])
        with p.volume(disk) as v:
            def read(path):return p.inode(v,path).contents()
            saved=[read('/lib/'+n+'.dylib') for n in ('p','s','libdada-anim-ease','libdada-camera-preload','c','libdada-icon-flat','libdada-widget-spotlight')]
            saved+=[read(x) for x in ('/bin/dada-sensors-service','/EventTimingProfiles/V53.Touch.plist','/EventTimingProfiles/V53.Default.plist','/LaunchDaemons/com.apple.jetsamproperties.V53.plist')]
            configs=[read('/etc/'+n) for n in ('inject.conf','inject.sample.conf')]
            if rev=='V112':old=saved;before=configs
            else:
                assert old[:5]+old[6:]==saved[:5]+saved[6:] and old[5]!=saved[5] and saved[5]==(out/"libdada-icon-flat.dylib").read_bytes()
                for i,raw in enumerate(configs):
                    profiles113.validate(raw,bool(i))
                    assert raw==before[i].replace(b'/redwood/lib/po.dylib SpringBoard PosterBoard GradientPosterExtension',profiles113.PO.encode()).replace(
                        b' SpringBoard PosterBoard EmojiPosterExtension ',b' SpringBoard PosterBoard EmojiPosterExtension Preferences ',1)
print('PASS V112 frozen resources, icon replacement, PNG and diagnostic Preferences profiles')
for num in range(108,117):
    file=root/f'outputs/V{num}-SHA256.txt'
    rows=file.read_text('utf-8-sig').splitlines()
    for line in rows:
        digest,name=line.split(None,1)
        if num==108:
            name=name.replace('F:\\dada106\\outputs\\','F:\\15ios\\').replace('F:\\dada106\\v108\\','F:\\15ios\\v108-build\\')
        assert sha(root/name)==digest,(num,name)
    print('PASS full manifest incl ZIP',num,len(rows))
