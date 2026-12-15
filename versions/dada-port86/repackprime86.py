if __name__=='__main__':
 from pathlib import Path
 import os,time,sys,runpy,tempfile,hashlib,json
 z=Path(__file__).resolve().parent
 w=z.parent/'dada-port81'
 sys.path.insert(0,'F:/dada-v75-work')
 os.chdir('G:/15系统/ios26-dada')
 t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py');ref=runpy.run_path('F:/dada-v64-work/pack-v64.py')
 unpack=t['ctx']['unpack'];inv=t['ctx']['read_inventory']
 h=lambda b:hashlib.sha256(b).hexdigest()
 m='/lib/RedwoodMetal.bundle/RedwoodMetal';tu='/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib'
 v76=z.parent/'dada-v76-out/dada-v76-7core-usb.bin'
 v67=z.parent/'dada-v67-out/dada-v67-usb.bin'
 assert h(v76.read_bytes())=='5e8e9ddd2492238e65a91dfe97dc19fadf0d363763b90358f3e58fbf89dcf6ae'
 older=unpack(v67);base=unpack(v76)
 assert older['kernel']==Path('F:/dada-v66-work/dada-v66-kernel').read_bytes()
 tokens=lambda x:[i for i in x['cmdline'].rstrip(b'\0').decode().split() if not i.startswith('epoch=')]
 assert tokens(older)==[i for i in tokens(base) if i!='dada_compositor=2'],(set(tokens(older))^set(tokens(base)))
 metal=(z/'RedwoodMetal').read_bytes();turnip=(w/'turnip81.dylib').read_bytes()
 assert h(turnip)=='7e33a4659493ccb35fdc97266ea1a825ca754c422c58df7f9582348499f365eb'
 assert b'PASS: arm64e' in (z/'link86.log').read_bytes()
 assert b'02f0c6c46bfffb5a425f229f49b25525' in metal and b'49ce52ac896a7a20322a5366d6616978' not in metal
 out=z/'internal';report={'device_tested':False,'v67':h(v67.read_bytes()),'v76':h(v76.read_bytes()),'images':{}}
 with tempfile.TemporaryDirectory(dir=z) as td:
  d=Path(td);files,rt,vol=inv(base['ramdisk'],d/'old.apfs')
  assert len(files)==844 and files[m][3]==Path('F:/dada-v76-work/RedwoodMetal').read_bytes()
  import plistlib
  pb='/bin/redwood-metal-primer'
  pl='/LaunchDaemons/com.redwood.metal-primer.plist'
  v85=z.parent/'dada-port85'
  cfg=plistlib.loads((v85/Path(pl).name).read_bytes())
  assert cfg['UserName']=='mobile' and not cfg['KeepAlive'] and cfg['RunAtLoad']
  assert cfg['ProgramArguments']==['/redwood'+pb]
  lst='/lib/NativeAdrenoMetal.primelist'
  entries=(z/Path(lst).name).read_bytes()
  assert len(set(entries.splitlines()))==272 and b'/QuartzCore.framework/default.metallib' in entries
  assert all(i.startswith(b'/') and i.endswith(b'.metallib') and len(i)<1024 for i in entries.splitlines())
  cfg['ProgramArguments']+=['--max-restarts=1','--list=/redwood'+lst]
  (z/Path(pl).name).write_bytes(plistlib.dumps(cfg))
  report=json.loads((z/'verified86.json').read_bytes())
  epoch=report['images']['port86-gpu-internal-unreleased.bin']['cmd'].split('epoch=')[1].split()[0]
  assert h(metal)=='578295163d7c24a8835627b1d656c8a71ac74bfa09d4fc59405562fe0f6112d0'
  for mode in ['prime']:
   cell=mode=='cell'
   kname='gpu' if mode=='prime' else mode
   folder=v85 if mode=='display' else z/'results'
   kf=folder/(kname+('85' if mode=='display' else '86')+'-kernel')
   k=kf.read_bytes()
   match=[value for path,value in json.loads((folder/(kname+'.json')).read_bytes()).items() if Path(path).name==kf.name]
   assert match==[h(k)]
   sub=d/mode;sub.mkdir()
   patched=dict(files);patched[m]=(*files[m][:3],metal)
   patched[tu]=(*files[tu][:3],turnip)
   if mode=='prime':
    assert lst not in files
    patched[lst]=(0o100644,0,0,entries)
    assert pb not in files and pl not in files
    patched[pb]=(0o100755,0,0,(z/Path(pb).name).read_bytes())
    patched[pl]=(0o100644,0,0,(z/Path(pl).name).read_bytes())
    for val in (b'redwood_metal_prime_worker_run',b'com.redwood.m2v-shared',b'NATIVE_METAL_PRIMER_WORKER'):
     assert val in patched[pb][3] and val in metal,val
   ram=t['make_ram'](patched,rt,vol,sub);data=ram.read_bytes()
   args=tokens(older)+['fb_dcs=4','epoch='+epoch]
   if cell:args+=['dada=1','mpss_probe=1']
   elif mode!='display':
    args.remove('dadamemlat=0');args+=['dada=1','dadacpu_profile=2']
    assert b'dadacpu_profile' in k and 'mpss_probe=1' not in args
   assert ('mpss_probe=1' in args)==cell
   cmd=' '.join(args)
   assert len(cmd)+91<1024 and b'gpu_fence_uptime' in k and 'bb=' not in cmd and 'bb_ipa=' not in cmd and 'dada_compositor' not in cmd
   assert 'bootcpu=2' in args and 'dadacpu_khz=0' in args and 'dadagpu_mhz=0' in args
   name='port86-'+mode+'-internal-unreleased.bin';dest=sub/name;st=sub/'stage';st.mkdir()
   ref['pack_payload'](ref['PACKER'],unpack,kf,k,ram,data,cmd,dest,st)
   new=unpack(dest);tree,rt2,vol2=inv(new['ramdisk'],sub/'b.apfs')
   assert tree==patched and (rt2,vol2)==(rt,vol) and new['kernel']==k and new['cmdline']==cmd.encode()+b'\0'
   item=dict(sha256=h(dest.read_bytes()),kernel=h(k),metal=h(tree[m][3]),turnip=h(tree[tu][3]),nodes=len(tree),cmd=cmd,changed=[f for f in tree if tree[f]!=files.get(f)])
   report['images'][name]=item
   print(name,item['sha256'],item['nodes'],item['changed'],flush=True)
   dest.replace(out/name)
   assert h((out/name).read_bytes())==item['sha256']
 (z/'verified86.json').write_text(json.dumps(report,indent=2))


