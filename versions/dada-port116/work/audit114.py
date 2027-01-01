"""Offline readback including all V113 sources and both embedded profiles."""
from pathlib import Path
import hashlib,struct,tempfile
from gpu106 import commands,inspect
import pack_v103 as p
import profiles113
w=Path(__file__).resolve().parent
b=w.parent
root=b.parent
old=root/'V113'
out=root/'V116'
assert b==Path('F:/15ios/v116-build')
def sha(data):return hashlib.sha256(data).hexdigest()
def tree(src):
    return {f.relative_to(src):sha(f.read_bytes()) for f in src.rglob('*') if f.is_file()}
before=tree(root/'v114-build/src')
after=tree(b/'src')
assert before.keys()==after.keys() and len(after)==203
delta={k.as_posix() for k in before if before[k]!=after[k]}
assert delta=={'bsd/dev/top111.h','bsd/dev/top111.inc','osfmk/kern/top111.h','osfmk/kern/task111.inc','osfmk/arm64/loader_return.c','dada_vm.inc'},delta
print('PASS V114 kernel source scope',sorted(delta))
prior114=root/'V114'
for name,expected in [
    ('radio103-dual32-kernel','b639c0c0dedb3542bcfc3fb83e844d26b8d6e5b7549ff0e5e8feebc88ec5dd51'),
    ('init-v115','65ce6e72d1c0d0d1b8fdd6c4b04f7e725dfeeb0dde8c62ee747f5d371377195c'),
    ('po.dylib','de302f7b3497960015c872d7edcc02b48141d5f9edd90ec25f0261311abecedd'),
    ('libredwood26_poster.dylib','de302f7b3497960015c872d7edcc02b48141d5f9edd90ec25f0261311abecedd')]:
    raw=(out/name).read_bytes()
    assert sha(raw)==expected and raw==(w/name).read_bytes()
    if name.endswith('.dylib'):assert raw==(prior114/name).read_bytes()
    print('PASS V116 pin',name,expected)
def dylibs(data):
    result=[]
    for kind,pos,size in commands(data):
        if kind in (12,0x80000018,0x8000001f,0x80000023,13):
            offset=struct.unpack_from('<I',data,pos+8)[0]
            result.append((kind,data[pos+offset:pos+size].split(b'\0')[0]))
        if kind in (0x80000033,0x80000022,0x22):
            off,sz=struct.unpack_from('<II',data,pos+(8 if kind==0x80000033 else 40))
            assert not sz or not any(data[off:off+sz]),'unexpected exports trie'
    return result
act='activity-v103.dylib'
lib=(out/act).read_bytes()
prior=(old/act).read_bytes()
assert sha(prior)=='30382bdcddaff4c8e16da80721c5c244fe700ddac3dc063d7d03162cea105fc1'
assert prior==(b/'activity/control113.dylib').read_bytes()
assert lib!=prior and lib==(b/'activity/pass1.dylib').read_bytes()==(b/'activity/pass2.dylib').read_bytes()
deps,exports,_=inspect(lib,require_exports=False)
assert not exports and len(deps)==6 and deps==inspect(prior,require_exports=False)[0]
assert dylibs(prior)==dylibs(lib)
assert struct.unpack_from('<II',lib,4)[0]==0x100000c and (struct.unpack_from('<I',lib,8)[0]&0xff)==2
for tag in (b'D114 %c p=',b'sbo=1',b'SBFSceneWorkspaceDefaultDelegate',b'v36@0:8@16B24@?28',
            b'_objc_loadWeakRetained',b'_objc_storeWeak',b'_dyld_register_func_for_add_image',
            b'workspace:willRemoveScene:',b'sceneDidDeactivate:withContext:',b'_activateScene:',
            b'sceneDidActivate:',b'workspace:didAddScene:',b'setScene:shouldBeKeptActiveWhileForeground:withContextGenerator:'):
    assert tag in lib,tag
print('PASS activity x2 signed arm64e, 0 exports, ID + ordered dependencies identical',sha(lib))
paths=['/sbin/init','/etc/inject.conf','/etc/inject.sample.conf','/lib/po.dylib','/lib/libredwood26_poster.dylib','/lib/libredwood26.dylib']
with tempfile.TemporaryDirectory(dir=root/'tmp') as td:
    disks=[]
    for directory in (old,out):
        disk=Path(td)/(directory.name+'.apfs')
        disk.write_bytes(p.unpack_xnup((directory/'v103-dual32-cell-7core.bin').read_bytes())['ramdisk'])
        with p.volume(disk) as v:disks.append([p.inode(v,x).contents() for x in paths])
    prev,now=disks
    assert prev[1]==now[1] and prev[3:5]==now[3:5] and prev[0]!=now[0] and prev[2]!=now[2] and prev[-1]==prior and now[-1]==lib
    assert now[0]==(out/'init-v115').read_bytes() and now[3]==now[4]==(out/'po.dylib').read_bytes()
    for i in (0,1):profiles113.validate(now[i+1],bool(i))
print('PASS V113 PNG aliases + default profile identical, new init + diagnostic profile verified')
