if __name__=='__main__':
 import sys
 sys.path.insert(0,'F:/dada-port96d')
 from inspect_cc import *
 import time,tempfile,shutil
 t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py')
 ref=runpy.run_path('F:/dada-v64-work/pack-v64.py')
 unpack=ctx['unpack'];inv=ctx['read_inventory']
 h=lambda b:hashlib.sha256(b).hexdigest()
 prev=z.parent/'dada-port96c'
 src=prev/'internal/port96-internal-unreleased.bin'
 meta=json.loads((prev/'verified96.json').read_bytes())
 assert h(src.read_bytes())==meta['sha256']=='92818812dcc87a83e32040700b7494e12b9061855b13cf2d50fa08934d0d6409'
 base=unpack(src)
 assert h(base['kernel'])==meta['kernel'] and h(base['ramdisk'])==meta['ramdisk']
 kf=z/'radio96j-kernel';k=kf.read_bytes()
 assert h(k)==json.loads((z/'radio96j.json').read_bytes())['/mnt/ios26-build/dada-port96j/radio96j-kernel']
 loader='dada92-usb.img'
 assert h((prev/'internal'/loader).read_bytes())=='5993bb645712f9aa42b2f0bd4f319125a8d050f6a448e1932c9dd7d0cd89b656'
 shutil.copyfile(prev/'internal'/loader,z/'internal'/loader)
 with tempfile.TemporaryDirectory(dir=z/'tmp') as td:
  d=P(td)
  f,rt,vol=inv(base['ramdisk'],d/'before.apfs')
  assert len(f)==847 and not any('commcenter' in n.lower() for n in f)
  jobs={i.name:i.read_bytes() for i in (z.parent/'dada-port96d/stock').glob('com.apple.*.plist')}
  assert len(jobs)==4 and plistlib.loads((z.parent/'dada-port96d/stock/SystemVersion.plist').read_bytes())['ProductBuildVersion']=='23G90'
  cell,non=[plistlib.loads(jobs['com.apple.CommCenter'+a+'.plist']) for a in ['','-noncellular']]
  assert cell['_LimitLoadToDeviceTree']==non['_LimitLoadFromDeviceTree']=='baseband'
  assert all('com.apple.commcenter.'+a in cell['MachServices'] for a in ['xpc','atcs.xpc','carrierspace.xpc','coretelephony.xpc'])
  assert all(b in k for b in jobs.values())
  data=base['ramdisk'];ram=d/'before.apfs'; assert ram.read_bytes()==data
  args=base['cmdline'].rstrip(b'\0').decode().split()
  assert 'dada_gpt_check=1' in args and not any(a.startswith(('bb=','bb_','mpss_','dada_slot=')) for a in args)
  args[args.index('dada_gpt_check=1'):args.index('dada_gpt_check=1')+1]='mpss_probe=5 bb=1 bb_efs=1 bb_ipa=1 mpss_ssr_max=0 mpss_keep=0'.split()
  assert all(tag in k for tag in [b'D96h directory',b'D96i path',b'D96i sim',b'D96i net',b'D96i mode',b'D96i end',b'D96j paths',b'D96j local',b'D96j opens']) and b"D96g handshake" in k and b"D96g rx ms=" in k and b'D96f live preflight passed' in k and b'D96f bridge services=' in k and b'D96f MPSS still starting' in k
  report=dict(parent=meta['sha256'],kernel=h(k),ramdisk=h(data),nodes=len(f),jobs={n:h(b) for n,b in jobs.items()},payloads={},device_tested=False,radio_enabled=True,bounded=True,complete=False)
  for ix,slot in enumerate('ab',1):
   cmd=' '.join([a if not a.startswith('epoch=') else 'epoch='+str(int(time.time())) for a in args]+['dada_cc=1','dada_slot='+str(ix)])
   assert len(cmd)+91<1024
   assert len(cmd.split())==len(set(a.split('=')[0] for a in cmd.split()))
   dest=d/('dada96j-bounded-'+slot+'.bin');stage=d/slot;stage.mkdir()
   ref['pack_payload'](ref['PACKER'],unpack,kf,k,ram,data,cmd,dest,stage)
   new=unpack(dest)
   assert new['kernel']==k and new['cmdline']==cmd.encode()+b'\0' and new['ramdisk']==data
   assert inv(new['ramdisk'],d/('after'+slot+'.apfs'))==(f,rt,vol)
   dest=dest.replace(z/'internal'/dest.name)
   report['payloads'][slot]=dict(file=dest.name,sha256=h(dest.read_bytes()),cmd=cmd)
   print('OK',slot,len(cmd),h(dest.read_bytes()))
  (z/'verified96j.json').write_text(json.dumps(report,indent=2))
 
