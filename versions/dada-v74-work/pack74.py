def main():
    from pathlib import Path
    from runpy import run_path
    from hashlib import sha256
    import os,time, tempfile,json
    w=Path(__file__).resolve().parent
    out=Path('F:/dada-v74-out')
    base=w/'v73/dada-v73-7core-usb.bin'
    assert sha256(base.read_bytes()).hexdigest()=='a1124d98f74dccb21ce8ab57606f938c97b9e2136fc28c34cf8102e70a9c764e'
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
    kf=w/'dada-v74-kernel'
    k=kf.read_bytes()
    assert b'newLibraryWithDAG:functions:error:' in metal and b'v74 DAG invalid input' in metal
    assert b'mayHaveHostAlias' in metal and b'disable-resource-owner-cache' in metal
    for x in (b'v74 scan us=',b'v74 panel busy=',b'v74 submit us=',b'v74 retire retries=',b'v73 gemfail us=',b'v73 cpu us=',b'v73 gpu us=',b'v73 frame us=',b'dadafasttime',b'dadagpu_fence_irq',b'gpu_surface_coherent',b'dadaddr_mc0',b'gemNew rejected size'):
        assert x in k,x
    h=lambda data:sha256(data).hexdigest()
    epoch=int(os.environ.get('V74_EPOCH',time.time()))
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
        for eight,name in [(False,'dada-v74-7core-usb.bin')]:
            tokens=[f'epoch={epoch}' if a.startswith('epoch=') else a for a in cmd.split()]
            assert 'bootcpu=2' in tokens and 'dadacpu_khz=0' in tokens and 'dadagpu_mhz=0' in tokens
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
        for path in d.glob('dada-v74-*.bin'):path.replace(out/path.name)
    (w/'verified.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':main()
