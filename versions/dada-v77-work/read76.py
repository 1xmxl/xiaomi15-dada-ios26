def main():
    from pathlib import Path
    from runpy import run_path
    from hashlib import sha256
    import os,time, tempfile,json
    w=Path(__file__).resolve().parent
    out=w.parent/'dada-v77-out'
    out.mkdir(exist_ok=True)
    base=Path('F:/dada-v76-out/dada-v76-7core-usb.bin')
    assert sha256(base.read_bytes()).hexdigest()=='5e8e9ddd2492238e65a91dfe97dc19fadf0d363763b90358f3e58fbf89dcf6ae'
    os.chdir('G:/15系统/ios26-dada')
    t=run_path('F:/15-ios-2/metal-encode-20261204/pack.py')
    ref=run_path('F:/dada-v64-work/pack-v64.py')
    unpack=t['ctx']['unpack']
    inventory=t['ctx']['read_inventory']
    b=unpack(base)
    cmd=b['cmdline'].rstrip(b'\0').decode()
    m='/lib/RedwoodMetal.bundle/RedwoodMetal'
    tu='/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib'
    with tempfile.TemporaryDirectory(dir=w) as td:
        d=Path(td)
        files,rt,vol=inventory(b['ramdisk'],d/'old.apfs')
        assert sha256(files[tu][3]).hexdigest()=='d2acc63b13ac34fce25ae96a5a9290beb6353b8792c67d0c6b62767bf97dde55'
        (w/'turnip76.dylib').write_bytes(files[tu][3])
        print(len(files),len(files[tu][3]))
        import struct,zipfile
        with zipfile.ZipFile(w/'boot-mach.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
            for name,ent in files.items():
                if isinstance(ent[3],bytes) and ent[3][:4] in (b'\xcf\xfa\xed\xfe',b'\xca\xfe\xba\xbe'):
                    z.writestr('boot/'+name.lstrip('/'),ent[3])
            print('macho',len(z.namelist()))
main()
