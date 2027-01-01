"""V116 independent readback, including unchanged RAM-disk file contents."""
from pathlib import Path
import hashlib, struct, tempfile, re
from gpu106 import commands,inspect
import profiles113
import pack_v103 as p
w=Path(__file__).resolve().parent
b=w.parent
root=b.parent
assert b==Path('F:/15ios/v116-build') and __debug__
old=root/'V115'
out=root/'V116'
def sha(data):return hashlib.sha256(data).hexdigest()
def tree(d):
    return {f.relative_to(d):sha(f.read_bytes()) for f in d.rglob('*') if f.is_file()}
src=tree(b/'src')
assert len(src)==203 and src==tree(root/'v115-build/src')
print('PASS expanded kernel inputs V115 == V116',len(src))
current=tree(root/'work/v116')
prior=tree(root/'work/v115')
assert prior.keys()<=current.keys()
assert all(k in current and current[k]==sha((w/k).read_bytes()) for k in current)
changes=sorted(k.as_posix() for k in current if current[k]!=prior.get(k))
assert set(changes)==set('README.md archive109.py audit110.py audit112.py audit113.py audit114.py audit115.py audit116.py build_icon.py build_v103.py cb_barrier116.h cb_barrier116.inc dada_icon_flat.m gpu106.py host116.py launch_v103_7core.py pack_v103.py rebuild.ps1 test116.c test_launcher.py verify108.py'.split()),changes
before=(root/'work/v115/dada_icon_flat.m').read_text('utf8')
now=(w/'dada_icon_flat.m').read_text('utf8')
assert now==before.replace('Preferences only sends a test activation signal.', 'Preferences retains the flow notification and a guarded 23G90 barrier fix.').replace(
    '#import "ui_flow.h"','#import "ui_flow.h"\n#include "cb_barrier116.inc"').replace(
    'if (!strcmp(getprogname(),"Preferences") && (flow_state()&1)) {',
    'if (!strcmp(getprogname(),"Preferences")) {\n        cb116_start();\n        if (!(flow_state()&1)) return;')
print('PASS changed paths',len(changes),' '.join(changes))
assert sha((out/'dada115-autoboot.img').read_bytes())=='82cd2c02a66428cd812bb3639cd29bcf6ef76c0abe75bf3ee8101d322baccbe2'
assert sha((out/'radio103-dual32-kernel').read_bytes())=='b639c0c0dedb3542bcfc3fb83e844d26b8d6e5b7549ff0e5e8feebc88ec5dd51'
for name in ['radio103-dual32-kernel','dada115-autoboot.img','dada92-usb.img','dada108-extra.img',
             'init-v115','activity-v103.dylib','po.dylib','libredwood26_poster.dylib',
             'libdada-camera-preload.dylib','libdada-ap-media-v103.dylib','libdada-camera-media-v103.dylib',
             'flow_report.py','desktop_frames.py','Start-USB.cmd','Start-Extra.cmd','Start-10G.cmd',
             'test_v103_host.c','build_autoboot_rom.py']:
    exact=(out/name).read_bytes()
    assert exact==(old/name).read_bytes(),name
    print('PASS freeze',name,sha(exact))
assert (old/'launch_v103_7core.py').read_bytes().replace(b'V115',b'V116')==(out/'launch_v103_7core.py').read_bytes()
icon='libdada-icon-flat.dylib'
data=(out/icon).read_bytes()
assert data==(w/icon).read_bytes()==(b/'icon116/pass1.dylib').read_bytes()==(b/'icon116/pass2.dylib').read_bytes()
assert sha(data)=='1298ad879666d8e060d02665a4578c3b519d21d4f32005f267a74342ec5343dc'
assert sha((b/'host116/cb116.mh').read_bytes())=='40616b4be817aa314c03ca0044ef9992e7c21b3def2169486d41dd2ecbb9f148'
assert all(x in data for x in (b'CBXpcConnection',b'_sendBarrier',b'v16@0:8',b'RW_CB_BARRIER_FIX',
            b'kern.bootargs',b'_dyld_register_func_for_add_image',b'_UIApplicationWillResignActiveNotification',
            b'_NSBundleDidLoadNotification',b'D116 CB p=',b'installed 23G90',b'skip _sendBarrier'))
assert b'sendSyncMsg:args:' not in data
deps,exports,_=inspect(data,require_exports=False)
assert not exports and len(deps)==7 and not any(b'CoreBluetooth' in x for x in deps)
def signature(raw):
    libs=[];count=0;trie=False
    for k,o,n in commands(raw):
        if k in (12,0xd,0x80000018,0x8000001f,0x80000023):
            libs.append((k,raw[o+struct.unpack_from('<I',raw,o+8)[0]:o+n].split(b'\0')[0]))
        elif k in (0x80000033,0x80000022,0x22):
            at,size=struct.unpack_from('<II',raw,o+(8 if k==0x80000033 else 40))
            assert at+size<=len(raw) and not any(raw[at:at+size])
            trie=True
        elif k==29:
            off,length=struct.unpack_from('<II',raw,o+8)
            be=lambda pos:struct.unpack_from('>I',raw,pos)[0]
            assert off+length<=len(raw) and be(off)==0xfade0cc0
            for j in range(be(off+8)):
                cd=off+be(off+16+8*j)
                if be(cd)!=0xfade0c02:continue
                assert be(cd+12)&2 and raw[cd+36:cd+38]==b'\x20\x02'
                page=1<<raw[cd+39]
                assert be(cd+32)==off and be(cd+28)==(off+page-1)//page
                for i in range(be(cd+28)):
                    h=cd+be(cd+16)+i*32
                    assert h+32<=off+length and raw[h:h+32]==hashlib.sha256(raw[i*page:min(off,i*page+page)]).digest()
                    count+=1
    assert count and trie and len(libs)==8
    return libs,count
libs,count=signature(data)
assert libs==signature((old/icon).read_bytes())[0]
print('PASS icon x2 SHA-256',sha(data),'arm64e ad-hoc pages',count,'ordered deps',len(deps),'exports',len(exports))
for _,name in libs: print(name.decode())
def catalog(vol):
    rows={}
    def walk(path,oid):
        for name,oid2,_ in vol.dir_entries(oid):
            item=vol.inode(oid2)
            key=path+'/'+name
            assert key not in rows
            if item.is_dir: raw=b''
            elif item.is_reg: raw=item.contents()
            elif item.is_link: raw=item.symlink_target_bytes()
            else: raw=b''
            rows[key]=(item.mode,item.owner,item.group,len(raw),sha(raw))
            if item.is_dir: walk(key,oid2)
    walk('',2)
    return rows
with tempfile.TemporaryDirectory(dir=root/'tmp') as td:
    dirs=[]
    for rev in (old,out):
        live=p.unpack_xnup((rev/'v103-dual32-cell-7core.bin').read_bytes())
        disk=Path(td)/(rev.name+'.apfs')
        disk.write_bytes(live['ramdisk'])
        with p.volume(disk) as v:
            dirs.append(catalog(v))
            for i,s in enumerate(('inject.conf','inject.sample.conf')):
                raw=p.inode(v,'/etc/'+s).contents()
                profiles113.validate(raw,bool(i))
                rows=[x.split() for x in raw.replace(b'\n',b';').split(b';') if x.strip()]
                paths=[x[0] for x in rows if b'Preferences' in x[1:]]
                assert b'/redwood/lib/libdada-icon-flat.dylib' in paths
                assert (b'/redwood/lib/libredwood26.dylib' in paths)==bool(i)
                print(rev.name,s,'Preferences env',len(b'DYLD_INSERT_LIBRARIES='+b':'.join(paths))+1)
            assert p.inode(v,'/lib/'+icon).contents()==(rev/icon).read_bytes()
    a,c=dirs
    assert len(a)>100 and a.keys()==c.keys(),(len(a),len(c),a.keys()^c.keys())
    changes=[key for key in a if a[key]!=c[key]]
    assert changes==['/lib/'+icon] and a[changes[0]][:3]==c[changes[0]][:3],changes
    print('PASS APFS paths, modes, uid, gid, regular contents and symlinks',len(a),'sole delta',changes)
for name in ('v103-dual32-cell-7core.bin','v103-dual32-standalone-cell.bin','v116-standalone-8core-10g.bin'):
    def cmd(file):
        data=p.unpack_xnup(file.read_bytes())['cmdline']
        assert data.count(b'exec_deny=')==1 and b'bluetoothd' in next(x[10:].split(b',') for x in data.split() if x.startswith(b'exec_deny='))
        return re.sub(rb'epoch=[0-9]{10}',b'epoch=0',data)
    assert cmd(out/name)==cmd(old/name.replace('v116','v115'))
print('PASS V116 payloads and V115 cmdline policy except epoch')
