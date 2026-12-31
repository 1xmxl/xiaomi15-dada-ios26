"""Assemble a temporary V107 installer from the two local, unmodified app archives."""
import hashlib, json, plistlib, shutil, stat, tarfile, tempfile
from pathlib import Path
from build_vm import build
from pack_v103 import pack_xnup, unpack_xnup, materialize, inode, volume, write_image
import dada_apfs as fs
src=Path(__file__).resolve().parent
v=Path('F:/dada106/outputs/V107')
dest=v.parent/'V107-GB-install'
def main():
    dest.mkdir(exist_ok=True)
    sha=lambda data:hashlib.sha256(data).hexdigest()
    payload='v103-dual32-cell-7core.bin'
    archives=[(5,next(Path('C:/Users/LOCAL_USER/Documents/Codex/2026-12-09').glob('*/work/v40/geekbench5.tar')),'Geekbench 5.app/','store.ipa.geekbench5','5.4.4'),
              (6,Path('F:/dada-v67-work/geekbench6.tar'),'','com.primatelabs.ios.geekbench6','6.1.0')]
    with tempfile.TemporaryDirectory(dir=dest) as td:
        out=Path(td)
        parts=unpack_xnup((v/payload).read_bytes())
        assert sha(parts['kernel'])=='3e85219ce29663eb0298dab573b38af553382e901ec4eacc3e9e4035009c92db'
        disk=out/'base.apfs'
        disk.write_bytes(parts['ramdisk'])
        with volume(disk) as vol:
            root=materialize(vol,'/',out)
            label=vol.volname
        old=root.children['bin'].children['dada-install-geekbench6']
        assert sha(old.source.read_bytes())=='b67080e5d092aecddec2b5aa17bf53d42be3e2468f2adceb889a98c3eb33f073'
        assert 'dada-register-gb' not in root.children['bin'].children and 'gbusb' not in root.children
        def add(name,p,mode):
            node=fs.mk.Node('',stat.S_IFREG | mode)
            node.uid=node.gid=0
            node.source=p
            fs.put(root,name,node)
        add('/bin/dada-register-gb',old.source,0o755)
        lines=[]
        for ver,p,prefix,bid,vs in archives:
            with tarfile.open(p,'r:') as tf:
                info=plistlib.loads(tf.extractfile(prefix+'Info.plist').read())
                exe='Geekbench '+str(ver)
                assert (info['CFBundleIdentifier'],info['CFBundleExecutable'],info['CFBundleShortVersionString'])==(bid,exe,vs)
                names=set()
                for item in tf:
                    if item.isdir():continue
                    assert item.isfile() and item.name.startswith(prefix)
                    name=item.name[len(prefix):]
                    assert name not in names and not any(n in ('','.','..') for n in name.split('/'))
                    names.add(name)
                    token='f'+str(len(lines))
                    file=out/token
                    with tf.extractfile(item) as source,file.open('wb') as destfile:
                        shutil.copyfileobj(source,destfile,1048576)
                    assert file.stat().st_size==item.size
                    digest=hashlib.sha256(file.read_bytes()).digest()
                    add('/gbusb/'+token,file,0o644)
                    lines.append('{%d,"/redwood/gbusb/%s",%s,%d,%d,{%s}},'%(ver,token,json.dumps(name),item.size,name==exe,','.join(map(str,digest))))
                assert {exe,'Info.plist','_CodeSignature/CodeResources','geekbench.plar'}<=names
                print(vs,len(names))
        manifest=out/'gb_entries.inc'
        manifest.write_text('\n'.join(lines),encoding='ascii')
        binary=build([src/'install_gb107.c',manifest],'''clang-21 --ld-path=/home/BUILD_USER/.cache/codex-dada-ios26-20261202/linker/bin/arm64-apple-darwin20.0.0-ld -target arm64e-apple-ios16.5 -isysroot /home/BUILD_USER/dada/local-dependencies/iPhoneOS16.5.sdk -O2 -Wall -Werror -Wl,-adhoc_codesign install_gb107.c -o install''',['install'])['install']
        assert binary.startswith(bytes.fromhex('cffaedfe0c00000102')) and b'GB_USB installed' in binary
        helper=out/'install'
        helper.write_bytes(binary)
        add('/bin/dada-install-geekbench6',helper,0o755)
        print('built',len(binary))
        def check(vol):
            def walk(node,oid):
                actual=vol.inode(oid)
                assert (node.mode,node.uid,node.gid)==(actual.mode,actual.owner,actual.group)
                if actual.is_dir:
                    entries={name:fid for name,fid,_ in vol.dir_entries(oid)}
                    assert entries.keys()==node.children.keys()
                    for name,fid in entries.items():walk(node.children[name],fid)
                else:
                    assert actual.contents()==(node.target if actual.is_link else node.source.read_bytes()),node.name
            walk(root,inode(vol,'/').obj_id)
        ram=out/'gb.apfs'
        write_image(root,label,ram,check,compress=True,plain=('fw','gbusb'))
        parts['ramdisk']=ram.read_bytes()
        blob=pack_xnup(parts)
        assert unpack_xnup(blob)==parts
        (out/payload).write_bytes(blob)
        (out/payload).replace(dest/payload)
        tools=['dada92-usb.img','build_autoboot_rom.py','launch_v103_7core.py','flow_report.py']
        for tool in tools:shutil.copy2(v/tool,dest/tool)
        (dest/'SHA256SUMS.txt').write_text(''.join(sha((dest/name).read_bytes())+'  '+name+'\n' for name in tools+[payload]),encoding='ascii')
        print('Ready',dest,len(blob))

if __name__=="__main__": main()
