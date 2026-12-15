def main():
    from pathlib import Path
    from runpy import run_path
    from hashlib import sha256
    import os,time, tempfile,json
    w=Path(__file__).resolve().parent
    out=w/'internal'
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
    metal=(w/'RedwoodMetal').read_bytes()
    kf=w/'dada-v78-kernel'
    k=kf.read_bytes()
    assert sha256(k).hexdigest()=='262ecf6ed23d13f14821164dc236f340d7f664eab4e23d0c449ef20013b32780'
    runtime=(w/'runtime-id.txt').read_bytes()
    assert runtime==b'49ce52ac896a7a20322a5366d6616978' and runtime in metal
    assert sha256(metal).hexdigest()=='dfc245a3b47c9aaf7f9db864cfc4c8908e712159f64a322ff541cceb1e425505'
    assert 'PASS: arm64e' in (w/'link.log').read_text()
    assert b'newLibraryWithDAG:functions:error:' in metal and b'v74 DAG invalid input' in metal and b'v78 DAG functions=' in metal and b'serializedConstantDataForFunction:dataSize:errorMessage:' in metal
    assert b'mayHaveHostAlias' in metal and b'disable-resource-owner-cache' in metal
    for x in (b'v78 draw changed before=',b'v77 missing swap=',b'v77 surface reuse waits=',b'v75 scan us=',b'v75 sync us=',b'v75 dispatch us=',b'v75 spans us=',b'v75 polls us=',b'v75 hold swap=',b'v75 bypid us=',b'dadascan_ack_probe_ms',b'v74 panel busy=',b'v74 submit us=',b'v74 retire retries=',b'v73 gemfail us=',b'v73 cpu us=',b'v73 gpu us=',b'v73 frame us=',b'dadafasttime',b'dadagpu_fence_irq',b'gpu_surface_coherent',b'dadaddr_mc0',b'gemNew rejected size'):
        assert x in k,x
    h=lambda data:sha256(data).hexdigest()
    epoch=int(os.environ.get('V78_EPOCH',time.time()))
    report={'dry_run':False,'runtime':runtime.decode(),'epoch':epoch,'kernel':h(k),'metal':h(metal),'base':h(base.read_bytes())}
    with tempfile.TemporaryDirectory(dir=w) as td:
        d=Path(td)
        files,rt,vol=inventory(b['ramdisk'],d/'old.apfs')
        assert '/bin/dada-install-geekbench6' in files
        assert h(files[tu][3])=='d2acc63b13ac34fce25ae96a5a9290beb6353b8792c67d0c6b62767bf97dde55'
        patched=dict(files)
        patched[m]=(*files[m][:3],metal)
        ram=t['make_ram'](patched,rt,vol,d)
        data=ram.read_bytes()
        report.update(turnip=h(files[tu][3]),nodes=len(files))
        for eight,name in [(False,'v78-internal-unreleased.bin')]:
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
            assert not (out/name).exists()
            dest.rename(out/name)
    assert not dest.exists()
    assert h((out/name).read_bytes())==report[name]['sha256']
    (w/'verified.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':main()
