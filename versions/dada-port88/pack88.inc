 prev=z.parent/'dada-port87'
 src=prev/'internal/port87-internal-unreleased.bin'
 meta=json.loads((prev/'verified87.json').read_bytes())
 assert h(src.read_bytes())==meta['sha256']=='b6042821eca00287d294817951ed09dcceb600551a2b684e93aead248a345e6e'
 base=unpack(src)
 kf=z/'merged88-kernel';k=kf.read_bytes()
 manifest=json.loads((z/'merged.json').read_bytes())
 assert h(k)==manifest['/mnt/ios26-build/dada-port88/merged88-kernel'] and k!=base['kernel']
 for token in [b'hakios_fb_touch_kick',b'8swapWaitEjj',b'clearCommittedLayers',b'claimSwapClient',b'fb_vsync_idle_hz',b'dadacpu_profile',b'keeping previous frame',b'hakios_bb_bridge_start']:
  assert token in k,token
 for check in ['cadence88.log','overlay88.log']:assert (z/check).read_text().count('PASS')==2
 with tempfile.TemporaryDirectory(dir=z) as td:
  d=Path(td)
  ram=d/'base.apfs';ram.write_bytes(base['ramdisk'])
  files,rt,vol=inv(base['ramdisk'],d/'before.apfs')
  for path,sha in meta['changes'].items():assert h(files[path][3])==sha
  args=base['cmdline'].rstrip(b'\0').decode().split()
  cmd=' '.join([t if not t.startswith('epoch=') else 'epoch='+str(int(time.time())) for t in args])
  assert len(cmd)+91<1024 and not any(t.startswith(('bb=','bb_','mpss_')) for t in args)
  dest=d/'port88-internal-unreleased.bin';stage=d/'stage';stage.mkdir()
  ref['pack_payload'](ref['PACKER'],unpack,kf,k,ram,base['ramdisk'],cmd,dest,stage)
  new=unpack(dest)
  assert new['kernel']==k and new['cmdline']==cmd.encode()+b'\0' and new['ramdisk']==base['ramdisk']
  assert inv(new['ramdisk'],d/'after.apfs')==(files,rt,vol)
  report=dict(complete=False,release_ready=False,device_tested=False,radio_enabled=False,sha256=h(dest.read_bytes()),kernel=h(k),ramdisk=h(new['ramdisk']),nodes=len(files),cmd=cmd,parent=meta['sha256'],components=meta['changes'])
  dest.replace(z/'internal'/dest.name)
  assert h((z/'internal'/dest.name).read_bytes())==report['sha256']
  (z/'verified88.json').write_text(json.dumps(report,indent=2))
  print('OK',len(files),report['sha256'])

