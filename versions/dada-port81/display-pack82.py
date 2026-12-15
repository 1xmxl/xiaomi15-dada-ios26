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
    kf=w/'p82/display82-kernel'
    k=kf.read_bytes()
    assert sha256(k).hexdigest()=='325680cfc261fe8a4bf1a8220ada97ef023d901b3ed3ed5a5afd3ea173f62617'
    runtime=(Path('F:/dada-v80-work/runtime-id.txt')).read_bytes()
    assert runtime==b'49ce52ac896a7a20322a5366d6616978' and runtime in metal
    assert sha256(metal).hexdigest()=='d43d69756dc625967fb7becc21fc67c82dfc4a1af2aaacabde57ed67da820ca7'
    assert b'v79 DAG compiled bytes=' in metal and b'v79 DAG library accepted=' in metal
    assert 'PASS: arm64e' in (w/'build81.log').read_text()
    assert b'newLibraryWithDAG:functions:error:' in metal and b'v74 DAG invalid input' in metal and b'v78 DAG functions=' in metal and b'serializedConstantDataForFunction:dataSize:errorMessage:' in metal
    assert b'mayHaveHostAlias' in metal and b'disable-resource-owner-cache' in metal
    for x in (b'v80 fence us=',b'v79 scan changed=',b'v77 missing swap=',b'v77 surface reuse waits=',b'v75 scan us=',b'v75 sync us=',b'v75 dispatch us=',b'v75 spans us=',b'v75 polls us=',b'v75 hold swap=',b'v75 bypid us=',b'dadascan_ack_probe_ms',b'v74 panel busy=',b'v74 submit us=',b'v74 retire retries=',b'v73 gemfail us=',b'v73 cpu us=',b'v73 gpu us=',b'v73 frame us=',b'dadafasttime',b'dadagpu_fence_irq',b'gpu_surface_coherent',b'dadaddr_mc0',b'gemNew rejected size'):
        assert x in k,x
    h=lambda data:sha256(data).hexdigest()
    epoch=int(os.environ.get('V80_EPOCH',time.time()))
    report={'dry_run':False,'runtime':runtime.decode(),'epoch':epoch,'kernel':h(k),'metal':h(metal),'base':h(base.read_bytes())}
    with tempfile.TemporaryDirectory(dir=w) as td:
        d=Path(td)
        files,rt,vol=inventory(b['ramdisk'],d/'old.apfs')
        assert '/bin/dada-install-geekbench6' in files
        assert h(files[tu][3])=='d2acc63b13ac34fce25ae96a5a9290beb6353b8792c67d0c6b62767bf97dde55'
        print('worker scheduling markers', [x for x in files if 'worker-schedul' in x]); patched=dict(files)
        patched[m]=(*files[m][:3],metal)
        turnip=(w/'turnip81.dylib').read_bytes()
        assert h(turnip)=='7e33a4659493ccb35fdc97266ea1a825ca754c422c58df7f9582348499f365eb'
        patched[tu]=(*files[tu][:3],turnip)
        ram=t['make_ram'](patched,rt,vol,d)
        data=ram.read_bytes()
        report.update(turnip=h(turnip),nodes=len(files))
        for eight,name in [(False,'port82-display-internal-unreleased.bin')]:
            tokens=[f'epoch={epoch}' if a.startswith('epoch=') else a for a in cmd.split()]
            assert 'bootcpu=2' in tokens and 'dadacpu_khz=0' in tokens and 'dadagpu_mhz=0' in tokens
            tokens.append('fb_dcs=4')
            cmd2=' '.join(tokens)
            assert len(cmd2)<1024 and 'mpss_probe=' not in cmd2 and 'bb_ipa=' not in cmd2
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
    (w/'display82.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':main()
