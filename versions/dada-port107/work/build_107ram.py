"""Build the RAM-only V107 variant in a separate USB folder. Never access a phone."""
from pathlib import Path
import difflib, hashlib, json, re, shutil, subprocess, sys, tempfile
from build_vm import build

work = Path(__file__).resolve().parent
base = Path('F:/dada106/outputs/V107')
out = base.with_name('V107-RAM')
sys.path.insert(0, str(base))
from build_autoboot_rom import pack_xnup, unpack_xnup, require

old = Path('C:/Users/LOCAL_USER/Documents/Codex/2026-12-27/codex-threads-01a2b65e-40bf-7a72-affa/work')
src = old/'v98-final'
cache = Path('F:/dada-port96f/base')
clang = 'C:/Program Files/LLVM/bin/clang.exe'
kernel_id = '3e85219ce29663eb0298dab573b38af553382e901ec4eacc3e9e4035009c92db'
payload = 'v103-dual32-cell-7core.bin'

def sha(data):
    return hashlib.sha256(data).hexdigest()

def compile_ramfs(tmp):
    rel = 'bsd/miscfs/ramfs/ramfs.c'
    raw = (src/rel).read_bytes()
    require(sha(raw) == 'b405e846299437be616613b6836cb61f305b95e14c7311f74eee54b1e185f84e', 'ramfs source changed')
    before = raw.decode().replace('\r\n', '\n')
    expr = 'trunc_page(max_mem / 4)'
    require(before.count(expr) == 1, 'unexpected main range')
    after = before.replace(expr, 'trunc_page(MIN(max_mem / 4, 1984ULL << 20))')
    after = after[:after.index('/* Keep total ramfs KVA')] + """/* Bound both maps together to 2.25 GiB. The main map must also fit
 * the arm64 single-map limit (2 GiB minus one page) on larger boots. */
""" + after[after.index('KMEM_RANGE_REGISTER_DYNAMIC(ramfs_pages_0'):]
    (tmp/'ramfs.c').write_text(after, encoding='utf8', newline='\n')
    (tmp/'ramfs.patch').write_text(''.join(difflib.unified_diff(before.splitlines(True),
        after.splitlines(True), 'a/'+rel, 'b/'+rel)), encoding='utf8', newline='\n')
    rec = json.loads((cache/'ios26-build/xnu-v64/obj/DEVELOPMENT_ARM64_BCM2837/bsd/DEVELOPMENT/ramfs.o.json').read_text().strip().rstrip(','))
    resource = subprocess.check_output([clang, '-print-resource-dir'],text=True).strip().replace('\\','/')
    def translate(a):
        a = re.sub(r'/home/[^/]+/dada/features-r3/kernel/support/xnu-deps',
                   (old/'v98/base-dada/base/xnu-deps').as_posix(),a)
        return a.replace('/mnt/ios26-build/xnu-v64/src',src.as_posix()).replace('/mnt/',cache.as_posix()+'/').replace('/usr/lib/llvm-21/lib/clang/21',resource)
    flags = rec['arguments'][1:]
    flags[flags.index(rec['file'])] = (tmp/'ramfs.c').as_posix()
    for arg in ('-o','-MF','-MJ'):
        if arg in flags:
            flags[flags.index(arg)+1] = (tmp/('ramfs.o' if arg=='-o' else 'ramfs.o'+arg)).as_posix()
    args = ['-I'+(src/x).as_posix() for x in ('bsd','bsd/dev','osfmk','iokit','libkern','pexpert')]
    args += ['-fmacro-prefix-map='+tmp.as_posix()+'=/xnu/bsd/miscfs/ramfs']
    args += [translate(a) for a in flags if not a.startswith('--ld-path=')]
    subprocess.run([clang,*args],cwd=translate(rec['directory']),check=True)

def package_max():
    """Pair the separately built 9152 MiB loader only with the repaired kernel."""
    max_img=base.parent.parent/'dada107-max.img'
    require(sha(max_img.read_bytes())=='08d1f1df19b1f50d21b8fc2463fbc5f47e2eb13899ed312911b151414ce292e8','max loader mismatch')
    require(sha(unpack_xnup((out/payload).read_bytes())['kernel'])==
            'ddffcf5e1866fda0e14b61d757fc06972063897aba5e0fc1ffa2ebb2b998d444','unexpected RAM kernel')
    dest=base.with_name('V107-RAM-Max')
    dest.mkdir(exist_ok=True)
    files=[]
    for row in (out/'SHA256SUMS.txt').read_text().splitlines():
        digest,name=row.split()
        data=(out/name).read_bytes()
        require(sha(data)==digest,'source mismatch '+name)
        if name=='dada106-extra.img':
            name=max_img.name
            data=max_img.read_bytes()
        elif name=='launch_v103_7core.py':
            data=data.replace(b'dada106-extra.img',max_img.name.encode()).replace(b'8.75 GiB',b'8.9375 GiB').replace(b'V107-RAM USB OK',b'V107-RAM-Max USB OK')
        elif name=='Start-Extra.cmd':
            name='Start-Max.cmd'
        (dest/name).write_bytes(data)
        files.append(sha(data)+'  '+name)
    (dest/'SHA256SUMS.txt').write_text('\n'.join(files)+'\n',encoding='ascii')
    subprocess.run([sys.executable,'-B',str(dest/'launch_v103_7core.py'),'--extra-ram','--check'],check=True)

def main():
    parts = unpack_xnup((base/payload).read_bytes())
    require(sha(parts['kernel']) == kernel_id, 'V107 kernel mismatch')
    with tempfile.TemporaryDirectory(dir=base.parent) as td:
        tmp = Path(td)
        compile_ramfs(tmp)
        link = """tar xzf v103-inputs.tgz
ln -s ~/v103-build/kern/ios26-firehose.a .
ln -s ~/v103-build/kern/ios26-pthread.a .
export LD64=/home/BUILD_USER/.cache/codex-dada-ios26-20261202/linker/bin/arm64-apple-darwin20.0.0-ld
python3 - <<'PY'
from pathlib import Path
code = Path('link_v103.py').read_text()
key = '    h1 = link("v103", updated, opts, ld)'
assert code.count(key) == 1
exec(code.replace(key, '''    if link("control107", updated, opts, ld) != "KERNEL_ID":
        raise ValueError("V107 input mismatch")
    assert updated.count("o/450/ramfs.o") == 1
    updated[updated.index("o/450/ramfs.o")] = "ramfs.o"
''' + key))
PY""".replace('KERNEL_ID',kernel_id)
        target = 'v103/radio103-dual32-kernel'
        new = build([work/'v103-inputs.tgz',tmp/'ramfs.o'],link,[target])[target]
        require(new[:8]==parts['kernel'][:8] and new!=parts['kernel'], 'kernel update failed')
        parts['kernel'] = new
        blob = pack_xnup(parts)
        require(unpack_xnup(blob)==parts,'USB payload readback')
        (tmp/payload).write_bytes(blob)
        (tmp/Path(target).name).write_bytes(new)
        launcher = 'launch_v103_7core.py'
        start = (base/launcher).read_text(encoding='utf8')
        require(start.count(kernel_id)==1, 'bad launcher')
        (tmp/launcher).write_text(start.replace(kernel_id,sha(new)).replace('V107 USB OK','V107-RAM USB OK'),encoding='utf8')
        files = ['dada106-extra.img','dada92-usb.img','build_autoboot_rom.py','flow_report.py','Start-USB.cmd']
        for name in files:
            shutil.copy2(base/name,tmp/name)
        (tmp/'Start-Extra.cmd').write_bytes((tmp/'Start-USB.cmd').read_bytes().replace(b'.py %*',b'.py --extra-ram --logs %*'))
        files += [launcher,payload,Path(target).name,'ramfs.patch','Start-Extra.cmd']
        (tmp/'SHA256SUMS.txt').write_text(''.join(sha((tmp/name).read_bytes())+'  '+name+'\n' for name in files),encoding='ascii')
        subprocess.run([sys.executable,'-B',str(tmp/launcher),'--extra-ram','--check'],check=True)
        out.mkdir(exist_ok=True)
        for name in files+['SHA256SUMS.txt']:
            (tmp/name).replace(out/name)
        print(out,sha(new))

if __name__=='__main__':
    if sys.argv[1:]==['--package-max']:
        package_max()
    else:
        main()
