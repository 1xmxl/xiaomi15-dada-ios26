from pathlib import Path
p=Path('../dada-port85/packperf85.py').read_text().replace('link85.log','link86.log')
p=p[:p.index("  for mode in")] + '''  import plistlib
  pb='/bin/redwood-metal-primer'
  pl='/LaunchDaemons/com.redwood.metal-primer.plist'
  v85=z.parent/'dada-port85'
  cfg=plistlib.loads((v85/Path(pl).name).read_bytes())
  assert cfg['UserName']=='mobile' and not cfg['KeepAlive'] and cfg['RunAtLoad']
  assert cfg['ProgramArguments']==['/redwood'+pb]
  cfg['ProgramArguments']+=['--max-restarts=1']
  (z/Path(pl).name).write_bytes(plistlib.dumps(cfg))
  epoch=str(int(time.time()))
  assert h(metal)=='578295163d7c24a8835627b1d656c8a71ac74bfa09d4fc59405562fe0f6112d0'
  for mode in ['perf','gpu','prime','cell','display']:
   cell=mode=='cell'
   kname='gpu' if mode=='prime' else mode
   folder=v85 if mode=='display' else z/'results'
   kf=folder/(kname+('85' if mode=='display' else '86')+'-kernel')
   k=kf.read_bytes()
   match=[value for path,value in json.loads((folder/(kname+'.json')).read_bytes()).items() if Path(path).name==kf.name]
   assert match==[h(k)]
   sub=d/mode;sub.mkdir()
   patched=dict(files);patched[m]=(*files[m][:3],metal)
   patched[tu]=(*files[tu][:3],turnip)
   if mode=='prime':
    assert pb not in files and pl not in files
    patched[pb]=(0o100755,0,0,(z/Path(pb).name).read_bytes())
    patched[pl]=(0o100644,0,0,(z/Path(pl).name).read_bytes())
    for val in (b'redwood_metal_prime_worker_run',b'com.redwood.m2v-shared',b'NATIVE_METAL_PRIMER_WORKER'):
     assert val in patched[pb][3] and val in metal,val
   ram=t['make_ram'](patched,rt,vol,sub);data=ram.read_bytes()
   args=tokens(older)+['fb_dcs=4','epoch='+epoch]
   if cell:args+=['dada=1','mpss_probe=1']
   elif mode!='display':
    args.remove('dadamemlat=0');args+=['dada=1','dadacpu_profile=2']
    assert b'dadacpu_profile' in k and 'mpss_probe=1' not in args
   assert ('mpss_probe=1' in args)==cell
''' +p[p.index("   cmd=' '.join(args)"):]
p=p.replace('port85-','port86-').replace('auditperf85','verified86').replace('for f in files if tree[f]!=files[f]','for f in tree if tree[f]!=files.get(f)')
Path('pack86.py').write_text(p)

