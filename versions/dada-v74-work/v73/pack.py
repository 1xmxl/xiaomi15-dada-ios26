def main():
    from pathlib import Path
    from runpy import run_path
    from hashlib import sha256
    import os,time, tempfile,json
    w=Path(__file__).resolve().parent
    out=w.parents[1]/'outputs'
    base=Path('F:/dada-v71-out/dada-v71-clean-usb.bin')
    assert sha256(base.read_bytes()).hexdigest()=='188edd128da79ba1bc60362ab7321bf4f5130bfd5cfdeffcbd57abfdd913ebec'
    os.chdir('G:/15系统/ios26-dada')
    t=run_path('F:/15-ios-2/metal-encode-20261204/pack.py')
    ref=run_path('F:/dada-v64-work/pack-v64.py')
    unpack=t['ctx']['unpack']
    inventory=t['ctx']['read_inventory']
    b=unpack(base)
    cmd=b['cmdline'].rstrip(b'\0').decode()
    m='/lib/RedwoodMetal.bundle/RedwoodMetal'
    tu='/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib'
    metal=(w/'RedwoodMetal').read_bytes()
    kf=w/'dada-v73-kernel'
    k=kf.read_bytes()
    for x in (b'v73 cpu us=',b'v73 gpu us=',b'v73 frame us=',b'dadafasttime',b'dadagpu_fence_irq',b'gpu_surface_coherent',b'dadaddr_mc0',b'gemNew rejected size'):
        assert x in k,x
    h=lambda data:sha256(data).hexdigest()
    epoch=int(os.environ.get('V73_EPOCH',time.time()))
    report={'epoch':epoch,'kernel':h(k),'metal':h(metal),'base':h(base.read_bytes())}
    with tempfile.TemporaryDirectory(dir=w) as td:
        d=Path(td)
        files,rt,vol=inventory(b['ramdisk'],d/'old.apfs')
        assert '/bin/dada-install-geekbench6' in files
        patched=dict(files)
        patched[m]=(*files[m][:3],metal)
        ram=t['make_ram'](patched,rt,vol,d)
        data=ram.read_bytes()
        report.update(turnip=h(files[tu][3]),nodes=len(files))
        for eight,name in [(False,'dada-v73-7core-usb.bin'),(True,'dada-v73-8core-usb.bin')]:
            tokens=[f'epoch={epoch}' if a.startswith('epoch=') else a for a in cmd.split()]
            assert 'bootcpu=2' in tokens and 'dadacpu_khz=0' in tokens and 'dadagpu_mhz=0' in tokens
            if eight:
                tokens.remove('bootcpu=2')
                tokens.insert(tokens.index('ufs_native=1')+1,'ufs_native_only=1')
            cmd2=' '.join(tokens)
            sub=d/('stage'+str(int(eight)))
            sub.mkdir()
            dest=d/name
            ref['pack_payload'](ref['PACKER'],unpack,kf,k,ram,data,cmd2,dest,sub)
            result=unpack(dest)
            after,rt2,vol2=inventory(result['ramdisk'],sub/'new.apfs')
            assert (rt,vol)==(rt2,vol2) and after==patched and files[m]!=after[m]
            assert result['kernel']==k and result['cmdline']==cmd2.encode()+b'\0'
            report[name]={'sha256':h(dest.read_bytes()),'bytes':dest.stat().st_size,'cmdline':cmd2}
            print(name,report[name]['sha256'],len(cmd2),len(after))
        for path in d.glob('dada-v73-*.bin'):path.replace(out/path.name)
    (w/'verified.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':main()
