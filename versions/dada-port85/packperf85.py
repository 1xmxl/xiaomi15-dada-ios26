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
 assert b'PASS: arm64e' in (z/'link85.log').read_bytes()
 assert b'02f0c6c46bfffb5a425f229f49b25525' in metal and b'49ce52ac896a7a20322a5366d6616978' not in metal
 out=z/'internal';report={'device_tested':False,'v67':h(v67.read_bytes()),'v76':h(v76.read_bytes()),'images':{}}
 with tempfile.TemporaryDirectory(dir=z) as td:
  d=Path(td);files,rt,vol=inv(base['ramdisk'],d/'old.apfs')
  assert len(files)==844 and files[m][3]==Path('F:/dada-v76-work/RedwoodMetal').read_bytes()
  for mode in ['perf']:
   control=mode=='control';cell=mode=='cell';kname='perf'
   kf=z/(kname+'85-kernel');k=kf.read_bytes()
   assert h(k)==json.loads((z/(kname+'.json')).read_bytes())['/mnt/ios26-build/dada-port85/'+kf.name]
   sub=d/mode;sub.mkdir()
   patched=dict(files);patched[m]=(*files[m][:3],metal)
   if not control:patched[tu]=(*files[tu][:3],turnip)
   ram=t['make_ram'](patched,rt,vol,sub);data=ram.read_bytes()
   args=tokens(older)+['fb_dcs=4','epoch='+str(int(time.time()))]
   args.remove('dadamemlat=0');args+=['dada=1','dadacpu_profile=2']
   assert b'dadacpu_profile' in k and 'mpss_probe=1' not in args
   cmd=' '.join(args)
   assert len(cmd)+91<1024 and b'gpu_fence_uptime' in k and 'bb=' not in cmd and 'bb_ipa=' not in cmd and 'dada_compositor' not in cmd
   assert 'bootcpu=2' in args and 'dadacpu_khz=0' in args and 'dadagpu_mhz=0' in args
   name='port85-'+mode+'-internal-unreleased.bin';dest=sub/name;st=sub/'stage';st.mkdir()
   ref['pack_payload'](ref['PACKER'],unpack,kf,k,ram,data,cmd,dest,st)
   new=unpack(dest);tree,rt2,vol2=inv(new['ramdisk'],sub/'b.apfs')
   assert tree==patched and (rt2,vol2)==(rt,vol) and new['kernel']==k and new['cmdline']==cmd.encode()+b'\0'
   item=dict(sha256=h(dest.read_bytes()),kernel=h(k),metal=h(tree[m][3]),turnip=h(tree[tu][3]),nodes=len(tree),cmd=cmd,changed=[f for f in files if tree[f]!=files[f]])
   report['images'][name]=item
   print(name,item['sha256'],item['nodes'],item['changed'],flush=True)
   dest.replace(out/name)
   assert h((out/name).read_bytes())==item['sha256']
 (z/'auditperf85.json').write_text(json.dumps(report,indent=2))


