from pathlib import Path
import sys,os,json,re,struct,runpy
b80=Path('F:/dada-v80-work');w=b80.parent/'dada-port81';p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v80-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

b79=w.parent/'dada-v79-work'
src=Path('G:/15系统/ios26-dada/sources')

import tempfile,hashlib,subprocess
if __name__=="__main__":
 z=w.parent/'dada-port83';o=w.parent/'dada-port83-out';o.mkdir(exist_ok=True)
 internal=z/'internal';internal.mkdir(exist_ok=True)
 h=lambda b:hashlib.sha256(b).hexdigest()
 m='/lib/RedwoodMetal.bundle/RedwoodMetal';tu='/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib'
 metal=(z/'RedwoodMetal').read_bytes()
 assert (z/'NativeBridgeMetalFrontend.o').read_bytes()==(w/'NativeBridgeMetalFrontend.o').read_bytes()
 assert b'PASS: arm64e' in (z/'link83.log').read_bytes()
 icon=(z/'runtime-id.txt').read_bytes();oldid=(b80/'runtime-id.txt').read_bytes()
 assert icon in metal and oldid in metal and icon!=oldid
 assert b'iconservicesagent' in metal and b'icon=true' in (z/'icon83.log').read_bytes() and b'icon=false' in (z/'normal83.log').read_bytes()
 assert b'test result: ok' in (z/'normal83.log').read_bytes() and b'test result: ok' in (z/'icon83.log').read_bytes()
 def exports(file):return sorted(l.split()[-1] for l in subprocess.check_output(['C:/Program Files/LLVM/bin/llvm-nm.exe','-gU',str(file)],text=True).splitlines() if l.strip())
 a=exports(w/'RedwoodMetal');b=exports(z/'RedwoodMetal')
 public=lambda xs:[x for x in xs if not x.startswith('__R')]
 assert public(a)==public(b)
 assert len([x for x in a if x.startswith('_nmb_')])>=200
 print('public',len(public(a)))
 os.chdir(src.parent)
 t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py')
 ref=runpy.run_path('F:/dada-v64-work/pack-v64.py')
 unpack=t['ctx']['unpack'];inv=t['ctx']['read_inventory']
 report={'device_tested':False,'runtime_icons':icon.decode(),'runtime_others':oldid.decode(),'non_rust_exports':len(public(a)),'all_exports_before_after':[len(a),len(b)],'metal':h(metal),'images':{}}
 with tempfile.TemporaryDirectory(dir=z) as tmp:
  d=Path(tmp)
  for i,base in enumerate([w.parent/'dada-v76-out/dada-v76-7core-usb.bin',b80/'internal/v80-internal-unreleased.bin']):
   rec=json.loads(([v,b80][i]/'verified.json').read_bytes());assert h(base.read_bytes())==rec[base.name]['sha256']
   orig=unpack(base);tree,_,_=inv(orig['ramdisk'],d/('old%d.apfs'%i))
   if i==0:tree76=tree
   else:
    diff=[k for k in tree if tree[k]!=tree76[k]];assert set(tree)==set(tree76) and diff==[m]
    report['v76_to_v80']={'changed_ramdisk_files':diff,'nodes':len(tree),'same_turnip':tree[tu]==tree76[tu]}
  for mode in ['display','cell']:
   baseline=w/'internal'/('port82-'+mode+'-internal-unreleased.bin')
   a=json.loads((w/(mode+'82.json')).read_bytes())
   assert h(baseline.read_bytes())==a[baseline.name]['sha256']
   b=unpack(baseline);cmd=b['cmdline'].rstrip(b'\0').decode()
   kf=w/'p82'/(mode+'82-kernel');k=kf.read_bytes();assert k==b['kernel']
   sub=d/mode;sub.mkdir()
   files,rt,vol=inv(b['ramdisk'],sub/'a.apfs')
   assert files[m][3]==(w/'RedwoodMetal').read_bytes() and files[tu][3]==(w/'turnip81.dylib').read_bytes()
   patched=dict(files);patched[m]=(*files[m][:3],metal)
   ram=t['make_ram'](patched,rt,vol,sub);data=ram.read_bytes()
   name='port83-'+mode+'-internal-unreleased.bin';dest=sub/name;st=sub/'stage';st.mkdir()
   ref['pack_payload'](ref['PACKER'],unpack,kf,k,ram,data,cmd,dest,st)
   new=unpack(dest);tree,rt2,vol2=inv(new['ramdisk'],sub/'b.apfs')
   assert (rt,vol)==(rt2,vol2) and tree==patched and new['cmdline']==b['cmdline'] and new['kernel']==k
   assert [x for x in files if tree[x]!=files[x]]==[m]
   info=dict(sha256=h(dest.read_bytes()),base=a[baseline.name]['sha256'],kernel=h(k),turnip=h(tree[tu][3]),nodes=len(tree),changes=[m],cmdline_unchanged=True)
   report['images'][name]=info
   target=internal/name
   if target.exists():assert target.read_bytes()==dest.read_bytes()
   else:dest.rename(target)
   print(name,info['sha256'])
 (o/'audit83.json').write_text(json.dumps(report,indent=2))
