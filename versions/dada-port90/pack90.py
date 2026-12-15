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
 prev=z.parent/'dada-port89'
 src=prev/'internal/port89-internal-unreleased.bin'
 meta=json.loads((prev/'verified89.json').read_bytes())
 assert h(src.read_bytes())==meta['sha256']=='9976ec8dc8162321f9d99bd2f48603de4dd42fbe3cdb52b0fe1291be064f30bc'
 base=unpack(src)
 kf=z/'merged90-kernel';k=kf.read_bytes()
 manifest=json.loads((z/'merged.json').read_bytes())
 assert h(k)==manifest['/mnt/ios26-build/dada-port90/merged90-kernel'] and k!=base['kernel']
 for token in [b'hakios_fb_touch_kick',b'8swapWaitEjj',b'clearCommittedLayers',b'claimSwapClient',b'fb_vsync_idle_hz',b'dadacpu_profile',b'fb_clear_on_present',b'surf_clear_ms',b'10showLayers',b'13compositeRows',b'fbCompositeLayersRange',b'dadascan_zc_slots',b'dadascan_zc_pipe',b'active-touch frame intervals',b'gesture-active frame intervals',b'vm_compression_limit',b'_gARM_FEAT_TLBIRANGE',b'keeping previous frame',b'hakios_bb_bridge_start']:
  assert token in k,token
 assert 'Display gates PASS' in (z/'tests90.log').read_text()
 assert (z/'wait90.log').read_text().count('PASS')==2
 with tempfile.TemporaryDirectory(dir=z) as td:
  d=Path(td)
  ram=d/'base.apfs';ram.write_bytes(base['ramdisk'])
  files,rt,vol=inv(base['ramdisk'],d/'before.apfs')
  for path,sha in meta['components'].items():assert h(files[path][3])==sha
  args=base['cmdline'].rstrip(b'\0').decode().split()
  args.extend(['dadascan_zc_slots=2','dadascan_zc_pipe=1'])
  assert set('psci_idle=2 dadagpu_mhz=1100 pandora_tu_debug=nocb'.split())<=set(args)
  assert len(args)==len(set(t.split('=')[0] for t in args))
  assert set('dadacpu_profile=2 dadacpu=3 dada=1 dadagpu=6 dadascan_zc=1 m2v-dyn-fb=1 tu-autotune=0 caenv=CA_DISABLE_INLINE_SDFS=1'.split())<=set(args)
  assert len(files)==847 and h(base['ramdisk'])==meta['ramdisk']
  assert all(k in files[m][3] for k in (b'pandora_tu_debug',b'nocb',b'tu-autotune',b'm2v-dyn-fb'))
  cmd=' '.join([t if not t.startswith('epoch=') else 'epoch='+str(int(time.time())) for t in args])
  assert len(cmd)+91<1024 and not any(t.startswith(('bb=','bb_','mpss_')) for t in args)
  dest=d/'port90-internal-unreleased.bin';stage=d/'stage';stage.mkdir()
  ref['pack_payload'](ref['PACKER'],unpack,kf,k,ram,base['ramdisk'],cmd,dest,stage)
  new=unpack(dest)
  assert new['kernel']==k and new['cmdline']==cmd.encode()+b'\0' and new['ramdisk']==base['ramdisk']
  assert inv(new['ramdisk'],d/'after.apfs')==(files,rt,vol)
  report=dict(complete=False,release_ready=False,device_tested=False,radio_enabled=False,sha256=h(dest.read_bytes()),kernel=h(k),ramdisk=h(new['ramdisk']),nodes=len(files),cmd=cmd,parent=meta['sha256'],components=meta['components'])
  dest.replace(z/'internal'/dest.name)
  assert h((z/'internal'/dest.name).read_bytes())==report['sha256']
  (z/'verified90.json').write_text(json.dumps(report,indent=2))
  print('OK',len(files),report['sha256'])

