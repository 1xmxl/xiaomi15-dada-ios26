from pathlib import Path as P
import sys,io,hashlib,zipfile,plistlib,json,shutil,tempfile,runpy,time,re,concurrent.futures
w=P(__file__).resolve().parent
j=w.parent/'dada-port96j'
sha=lambda data:hashlib.sha256(data).hexdigest()
def stock():
 ipsw,=P('G:/15系统/ios26-dada/firmware').glob('*23G90*.ipsw')
 with zipfile.ZipFile(ipsw) as z:
  m=plistlib.loads(z.read('BuildManifest.plist'))
  assert m['ProductBuildVersion']=='23G90'
  path,={x['Manifest']['BasebandFirmware']['Info']['Path'] for x in m['BuildIdentities'] if x['Info']['DeviceClass']=='v53ap' and 'BasebandFirmware' in x['Manifest']}
  assert path=='Firmware/Mav25-1.70.01.Release.bbfw'
  blob=z.read(path)
 with zipfile.ZipFile(io.BytesIO(blob)) as z:
  assert len(set(z.namelist()))==len(z.namelist())==27
  assert all(re.fullmatch(r'[\w.-]+\.(?:mbn|elf|plist)',n) for n in z.namelist())
  files={n:z.read(n) for n in z.namelist()}
 assert sum(map(len,files.values()))==206356199
 assert plistlib.loads(files['Info.plist'])['com.apple.EmbeddedSoftwareRestore.Baseband.ChipId']=='0x001F30E1'
 return files,sha(blob)
def main():
 sys.path.insert(0,'F:/dada-port96d')
 from inspect_cc import ctx
 t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py')
 ref=runpy.run_path('F:/dada-v64-work/pack-v64.py')
 unpack=ctx['unpack'];inv=ctx['read_inventory']
 meta=json.loads((j/'verified96j.json').read_bytes())
 ref_a=j/'internal'/meta['payloads']['a']['file']
 assert sha(ref_a.read_bytes())==meta['payloads']['a']['sha256']
 before=unpack(ref_a)
 assert sha(before['kernel'])==meta['kernel'] and sha(before['ramdisk'])==meta['ramdisk']
 loader='dada92-usb.img'
 assert sha((j/'internal'/loader).read_bytes())=='5993bb645712f9aa42b2f0bd4f319125a8d050f6a448e1932c9dd7d0cd89b656'
 shutil.copyfile(j/'internal'/loader,w/'internal'/loader)
 files,digest=stock()
 root='/'+(b'redwood'+bytes(41)).hex().upper()+'/usr/local/standalone/firmware/Baseband/Mav25'
 assert ('/private/preboot'+root).encode() in before['kernel']
 with tempfile.TemporaryDirectory(dir=w/'tmp') as tmp:
  d=P(tmp)
  f,rt,vol=inv(before['ramdisk'],d/'before.apfs')
  assert len(f)==847 and b'/flash private/preboot' in f['/sbin/init'][3]
  old=f.copy()
  sub=''
  for name in root.strip('/').split('/'):
   sub+='/'+name
   assert sub not in f
   f[sub]=(0o40755,0,0,None)
  for n,data in files.items():f[root+'/'+n]=(0o100444,0,0,data)
  assert all(f[n]==v for n,v in old.items())
  pool=concurrent.futures.ProcessPoolExecutor
  concurrent.futures.ProcessPoolExecutor=lambda:pool(max_workers=3)
  try:ram=t['make_ram'](f,rt,vol,d)
  finally:concurrent.futures.ProcessPoolExecutor=pool
  data=ram.read_bytes()
  print('APFS',len(data),'total estimate',len(data)+len(before['kernel']),flush=True)
  report=dict(meta,ramdisk=sha(data),nodes=len(f),parent=meta['payloads']['a']['sha256'],firmware_path=root,bbfw_sha256=digest,files={name:sha(b) for name,b in files.items()},payloads={},device_tested=False)
  for slot,p in meta['payloads'].items():
   cmd=re.sub(r'epoch=\d+','epoch='+str(int(time.time())),p['cmd'])
   assert len(cmd)+91<1024
   dest=d/('dada96k-bounded-'+slot+'.bin');stage=d/slot;stage.mkdir()
   ref['pack_payload'](ref['PACKER'],unpack,j/'radio96j-kernel',before['kernel'],ram,data,cmd,dest,stage)
   new=unpack(dest)
   assert new['kernel']==before['kernel'] and new['cmdline']==cmd.encode()+b'\0' and new['ramdisk']==data
   got,rt2,_=inv(new['ramdisk'],d/('after'+slot+'.apfs'))
   assert got==f and rt2==rt
   del got,new
   assert dest.stat().st_size<=0xff00000,dest.stat().st_size
   dest=dest.replace(w/'internal'/dest.name)
   report['payloads'][slot]=dict(file=dest.name,sha256=sha(dest.read_bytes()),cmd=cmd)
   print('OK',slot,dest.stat().st_size,flush=True)
  (w/'verified96k.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':main()
