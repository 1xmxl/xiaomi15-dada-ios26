from pathlib import Path as P
s=P('../dada-port92/pack92.py').read_text().replace("dada-port90","dada-port92").replace('port91-internal','port92-internal').replace('verified91','verified92').replace('3e67cdfa2341b10a3770a887259221fadc8ae6f9c51319268c097d531b71ab11','98d264767a79e2160c806bc1e7b8f28ec1ff686c20ec0fca8744aa8ef2a003e2').replace('joined92-kernel','joined93-kernel').replace('/dada-port92/joined','/dada-port93/joined').replace('tests92','tests93').replace('wait92','wait93').replace("args.append('core0_idle=2')","""assert 'core0_idle=2' in args
  args[args.index('dadascan_zc_slots=2')]='dadascan_zc_slots=3'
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
  assert not set(['gpu-prime=0','gpu-prime-inproc=1']) & set(args)""")
i=s.index("  dest=d/'port92")
s=s[:i]+s[i:].replace('port92','port93').replace('verified92','verified93')
P('pack93.py').write_text(s)

