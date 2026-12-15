if __name__=='__main__':
 from pathlib import Path
 import os,time,sys,runpy,tempfile,hashlib,json
 tag='perf96'

 z=Path(__file__).resolve().parent
 w=z.parent/'dada-port81'
 sys.path.insert(0,'F:/dada-v75-work')
 os.chdir('G:/15系统/ios26-dada')
 t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py');ref=runpy.run_path('F:/dada-v64-work/pack-v64.py')
 unpack=t['ctx']['unpack'];inv=t['ctx']['read_inventory']
 h=lambda b:hashlib.sha256(b).hexdigest()
 m='/lib/RedwoodMetal.bundle/RedwoodMetal';tu='/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib'
 prev=z.parent/'dada-port93'
 src=prev/'internal/port93-internal-unreleased.bin'
 meta=json.loads((prev/'verified93.json').read_bytes())
 assert h(src.read_bytes())==meta['sha256']=='513b675404448c5462de39d5061df0ad85b10b3179b71a1d2980d2eb226c7f9d'
 base=unpack(src)
 kf=z/(tag+'-kernel');k=kf.read_bytes()
 manifest=json.loads((z/(tag+'.json')).read_bytes())
 assert h(k)==manifest['/mnt/ios26-build/dada-port96c/'+tag+'-kernel'] and k!=base['kernel']
 for token in [b'hakios_fb_touch_kick',b'8swapWaitEjj',b'clearCommittedLayers',b'claimSwapClient',b'fb_vsync_idle_hz',b'dadacpu_profile',b'_redwood_ufs_core0_is_suspended',b'_redwood_ufs_set_c0_xnu_idle',b'_redwood_ufs_core0_stats',b'fb_clear_on_present',b'fb_scan_overlap_inv',b'surf_clear_ms',b'10showLayers',b'13compositeRows',b'fbCompositeLayersRange',b'dadascan_zc_slots',b'dadascan_zc_pipe',b'active-touch frame intervals',b'gesture-active frame intervals',b'vm_compression_limit',b'_gARM_FEAT_TLBIRANGE',b'keeping previous frame',b'hakios_bb_bridge_start']:
  assert token in k,token
 assert 'Display gates PASS' in (prev/'tests93.log').read_text()
 assert (prev/'wait93.log').read_text().count('PASS')==2
 with tempfile.TemporaryDirectory(dir=z) as td:
  d=Path(td)
  ram=d/'base.apfs';ram.write_bytes(base['ramdisk'])
  files,rt,vol=inv(base['ramdisk'],d/'before.apfs')
  for path,sha in meta['components'].items():assert h(files[path][3])==sha
  args=base['cmdline'].rstrip(b'\0').decode().split()
  assert {'dadascan_zc_slots=3','dadascan_zc_pipe=1'}<=set(args)
  assert set('psci_idle=2 dadagpu_mhz=1100 pandora_tu_debug=nocb'.split())<=set(args)
  assert 'core0_idle=2' in args
  assert not any(x in k for x in (b'dada_diag',b'D94W ',b'D94S ',b'_d94_dispatch_read'))
  assert all(x in k for x in (b'_hakios_pick_idle_cpu',b'_hakios_should_migrate_perf_to_prime'))
  assert (z/'extra96.log').read_text().count('PASS')==2
  assert (z/'cpu-tests.log').read_text().count('PASS SCMI')==2
  assert (z/'radio-tests.log').read_text().count('PASS')==2
  assert 'PASS original 7 objects' in (z/'control.log').read_text()
  import plistlib
  cfg=plistlib.loads(files['/LaunchDaemons/com.redwood.metal-primer.plist'][3])
  pb='/bin/redwood-metal-primer'
  assert cfg['ProgramArguments']==['/redwood'+pb,'--max-restarts=1','--list=/redwood/lib/NativeAdrenoMetal.primelist']
  assert cfg['RunAtLoad'] and cfg['UserName']=='mobile' and files[pb][0]&0o111
  assert set([b'iconservicesagent',b'redwood-metal-primer',b'backboardd'])<=set(files['/lib/NativeAdrenoMetal.clients'][3].splitlines())
  assert all(t in files[pb][3] for t in [b'--list=',b'--max-restarts=',b'redwood_metal_prime_worker_run'])
  entries=files['/lib/NativeAdrenoMetal.primelist'][3].splitlines()
  assert len(set(entries))==len(entries)==272 and all(e.startswith(b'/') for e in entries)
  assert b'libvulkan_freedreno_gpu32.dylib' in files[tu][3]
  assert all(t in k for t in [b'D93 p=',b'D93 gpu_client=',b'D93 panel_busy=',b'_hakios_dada_scanout_hold_panel',b'_hakios_dada_scanout_cancel_panel'])
  assert h(files[m][3])==json.loads((z.parent/'dada-port87/relocated87.json').read_bytes())['sha256']
  assert not set(['gpu-prime=0','gpu-prime-inproc=1']) & set(args)
  assert len(args)==len(set(t.split('=')[0] for t in args))
  assert set('dadacpu_profile=2 dadacpu=3 dada=1 dadagpu=6 dadascan_zc=1 m2v-dyn-fb=1 tu-autotune=0 caenv=CA_DISABLE_INLINE_SDFS=1'.split())<=set(args)
  assert len(files)==847 and h(base['ramdisk'])==meta['ramdisk']
  assert all(k in files[m][3] for k in (b'pandora_tu_debug',b'nocb',b'tu-autotune',b'm2v-dyn-fb'))
  args.append('dada_gpt_check=1')
  cmd=' '.join([t if not t.startswith('epoch=') else 'epoch='+str(int(time.time())) for t in args])
  assert len(cmd)+91<1024 and not any(t.startswith(('bb=','bb_','mpss_')) for t in args)
  dest=d/('port96-internal-unreleased.bin');stage=d/'stage';stage.mkdir()
  ref['pack_payload'](ref['PACKER'],unpack,kf,k,ram,base['ramdisk'],cmd,dest,stage)
  new=unpack(dest)
  assert new['kernel']==k and new['cmdline']==cmd.encode()+b'\0' and new['ramdisk']==base['ramdisk']
  assert inv(new['ramdisk'],d/'after.apfs')==(files,rt,vol)
  report=dict(complete=False,release_ready=False,device_tested=False,radio_enabled=False,sha256=h(dest.read_bytes()),kernel=h(k),ramdisk=h(new['ramdisk']),nodes=len(files),cmd=cmd,parent=meta['sha256'],components=meta['components'])
  dest.replace(z/'internal'/dest.name)
  assert h((z/'internal'/dest.name).read_bytes())==report['sha256']
  (z/('verified96.json')).write_text(json.dumps(report,indent=2))
  print('OK',len(files),report['sha256'])

