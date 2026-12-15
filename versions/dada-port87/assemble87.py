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
 import plistlib,re
 v86=z.parent/'dada-port86'
 src=v86/'internal/port86-gpu-internal-unreleased.bin'
 assert h(src.read_bytes())=='9af80a627d910d5e25001986a0b171e327ce11cb0f073f06d8f9870396986169'
 base=unpack(src)
 kf=z/'gpu87-kernel';k=kf.read_bytes()
 assert h(k)==json.loads((z/'gpu.json').read_bytes())['/mnt/ios26-build/dada-port87/gpu87-kernel'] and k!=base['kernel']
 info=json.loads((z/'components87.json').read_bytes())
 pl='/LaunchDaemons/com.redwood.metal-primer.plist';pb='/bin/redwood-metal-primer';lst='/lib/NativeAdrenoMetal.primelist'
 cfg=plistlib.loads((z/Path(pl).name).read_bytes())
 assert cfg['UserName']=='mobile' and not cfg['KeepAlive'] and cfg['RunAtLoad']
 assert cfg['ProgramArguments']==['/redwood'+pb]
 cfg['ProgramArguments']+=['--max-restarts=1','--list=/redwood'+lst]
 cache=b'/private/var/mobile/Library/Caches/RedwoodMetal/m2v'
 with tempfile.TemporaryDirectory(dir=z) as td:
  d=Path(td);files,rt,vol=inv(base['ramdisk'],d/'base.apfs')
  assert len(files)==844
  patched=dict(files)
  for f in [m,tu,pb]:
   name=Path(f).name
   if f==m:info[name]=json.loads((z/'relocated87.json').read_bytes())
   data=(z/('RedwoodMetal.dada' if f==m else name)).read_bytes()
   assert h(data)==info[name]['sha256'] and info[name]['pages']>0
   if f!=tu:assert cache in data and b'redwood_metal_prime_worker_run' in data
   patched[f]=(*files.get(f,(0o100755,0,0))[:3],data)
  assert b'libvulkan_freedreno_gpu32.dylib' in patched[tu][3]
  for f in ['Info.plist','_CodeSignature/CodeResources']:
   assert files[str(Path(m).parent.as_posix())+'/'+f][3]==(z/Path(f).name).read_bytes()
  entries=(v86/Path(lst).name).read_bytes()
  assert len(set(entries.splitlines()))==272
  patched[lst]=(0o100644,0,0,entries)
  patched[pl]=(0o100644,0,0,plistlib.dumps(cfg))
  clients='/lib/NativeAdrenoMetal.clients'
  before=files[clients][3].rstrip().splitlines()
  assert b'iconservicesagent' in before and b'backboardd' in before
  patched[clients]=(*files[clients][:3],b'\n'.join(before+[b'redwood-metal-primer'])+b'\n')
  args=base['cmdline'].rstrip(b'\0').decode().split()
  dropped=[]
  for opt in ('dadagpu_ring_range','dadagpu_stamp_range','dadagpu_pte_range','dadagpu_pte_leaf_cache'):
   assert opt.encode() not in k
   args.remove(opt+'=1');dropped.append(opt)
  args=[i for i in args if not i.startswith('epoch=')]+['m2v-dyn-fb=1','tu-autotune=0','epoch='+str(int(time.time()))]
  cmd=' '.join(args)
  assert len(cmd)+91<1024 and all(i in args for i in ['dada=1','dadacpu_profile=2','dadagpu_mhz=0','dadacpu_khz=0','fb_dcs=4'])
  ram=t['make_ram'](patched,rt,vol,d)
  st=d/'stage';st.mkdir();dest=d/'port87-internal-unreleased.bin'
  ref['pack_payload'](ref['PACKER'],unpack,kf,k,ram,ram.read_bytes(),cmd,dest,st)
  new=unpack(dest);tree,rt2,vol2=inv(new['ramdisk'],d/'back.apfs')
  assert tree==patched and len(tree)==847 and (rt2,vol2)==(rt,vol) and new['kernel']==k and new['cmdline']==cmd.encode()+b'\0'
  changed={f:h(tree[f][3]) for f in tree if tree[f]!=files.get(f)}
  assert set(changed)=={m,tu,pb,pl,lst,clients}
  report=dict(device_tested=False,complete=False,release_ready=False,kernel=h(k),cmd=cmd,removed=dropped,nodes=len(tree),changes=changed,sha256=h(dest.read_bytes()))
  dest.replace(z/'internal'/dest.name)
  assert h((z/'internal'/dest.name).read_bytes())==report['sha256']
  (z/'verified87.json').write_text(json.dumps(report,indent=2))
  print('OK',report['sha256'],len(tree),len(cmd))


