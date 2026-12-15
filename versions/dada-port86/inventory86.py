if __name__=='__main__':
 from pathlib import Path
 import os,time,sys,runpy,tempfile,hashlib,json
 z=Path('F:/dada-port85')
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

  for k,a in files.items():
   if 'primer' in k or 'metal' in k.lower() and 'bundle' not in k.lower() or k.startswith('/LaunchDaemons/') and 'redwood' in k or k in ('/bin/dada-install-geekbench6','/bin','/LaunchDaemons','/etc/inject.conf') or 'commcenter' in k.lower():print(k,[str(x)[:60] for x in a[:3]])
  for k in files:
   if k.endswith('.plist') and b'/redwood/bin' in files[k][3] and b'mobile' in files[k][3]:print('template',k)

