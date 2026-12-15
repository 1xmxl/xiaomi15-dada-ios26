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
 prev=z.parent/'dada-port88'
 src=prev/'internal/port88-internal-unreleased.bin'
 meta=json.loads((prev/'verified88.json').read_bytes())
 assert h(src.read_bytes())==meta['sha256']=='0b7ac0313c2ae814124fbf4ad738539cf580c6c99c3078240f107e6b9f9ad063'
 base=unpack(src)
 kf=z/'merged89-kernel';k=kf.read_bytes()
 manifest=json.loads((z/'merged.json').read_bytes())
 assert h(k)==manifest['/mnt/ios26-build/dada-port89/merged89-kernel'] and k!=base['kernel']
 for token in [b'hakios_fb_touch_kick',b'8swapWaitEjj',b'clearCommittedLayers',b'claimSwapClient',b'fb_vsync_idle_hz',b'dadacpu_profile',b'active-touch frame intervals',b'gesture-active frame intervals',b'vm_compression_limit',b'_gARM_FEAT_TLBIRANGE',b'keeping previous frame',b'hakios_bb_bridge_start']:
  assert token in k,token
 for check in ['cadence88.log','overlay88.log']:assert (prev/check).read_text().count('PASS')==2
 with tempfile.TemporaryDirectory(dir=z) as td:
  d=Path(td)
  ram=d/'base.apfs';ram.write_bytes(base['ramdisk'])
  files,rt,vol=inv(base['ramdisk'],d/'before.apfs')
  for path,sha in meta['components'].items():assert h(files[path][3])==sha
  args=base['cmdline'].rstrip(b'\0').decode().split()
  import zipfile
  donor=json.loads(zipfile.ZipFile(z.parent/'dada-port87/donor.zip').read('payload.json'))['kernel_args'].split()
  omit=set('dadahot=950 dadacool=900 dadatoohot=1050 dadaddr=15498 dadaddr_idle=2048 dadacpu_khz=0 dadagpu_mhz=0 caenv=CA_DISABLE_TILE_SHADERS=1 psci_idle=1'.split())
  use=set('dadagpu_mhz=1100 vm_compression_limit=262144 pandora_tu_debug=nocb psci_idle=2'.split())
  assert omit<=set(args) and use<=set(donor)
  args=[t for t in args if t not in omit]+[t for t in donor if t in use]
  assert len(args)==len(set(t.split('=')[0] for t in args))
  assert set('dadacpu_profile=2 dadacpu=3 dada=1 dadagpu=6 dadascan_zc=1 m2v-dyn-fb=1 tu-autotune=0 caenv=CA_DISABLE_INLINE_SDFS=1'.split())<=set(args)
  assert len(files)==847 and h(base['ramdisk'])==meta['ramdisk']
  assert all(k in files[m][3] for k in (b'pandora_tu_debug',b'nocb',b'tu-autotune',b'm2v-dyn-fb'))
  cmd=' '.join([t if not t.startswith('epoch=') else 'epoch='+str(int(time.time())) for t in args])
  assert len(cmd)+91<1024 and not any(t.startswith(('bb=','bb_','mpss_')) for t in args)
  dest=d/'port89-internal-unreleased.bin';stage=d/'stage';stage.mkdir()
  ref['pack_payload'](ref['PACKER'],unpack,kf,k,ram,base['ramdisk'],cmd,dest,stage)
  new=unpack(dest)
  assert new['kernel']==k and new['cmdline']==cmd.encode()+b'\0' and new['ramdisk']==base['ramdisk']
  assert inv(new['ramdisk'],d/'after.apfs')==(files,rt,vol)
  report=dict(complete=False,release_ready=False,device_tested=False,radio_enabled=False,sha256=h(dest.read_bytes()),kernel=h(k),ramdisk=h(new['ramdisk']),nodes=len(files),cmd=cmd,parent=meta['sha256'],components=meta['components'])
  dest.replace(z/'internal'/dest.name)
  assert h((z/'internal'/dest.name).read_bytes())==report['sha256']
  (z/'verified89.json').write_text(json.dumps(report,indent=2))
  print('OK',len(files),report['sha256'])

