from pathlib import Path as P
s=P('../dada-port93/pack93.py').read_text()
s=s.replace(" z=Path"," tag=sys.argv[1]\n assert tag in ('main','sched')\n z=Path").replace("dada-port92","dada-port93").replace("port92-internal","port93-internal").replace("verified92","verified93").replace('98d264767a79e2160c806bc1e7b8f28ec1ff686c20ec0fca8744aa8ef2a003e2','513b675404448c5462de39d5061df0ad85b10b3179b71a1d2980d2eb226c7f9d').replace("z/'joined93-kernel'","z/(tag+'-kernel')").replace("z/'joined.json'","z/(tag+'.json')").replace("['/mnt/ios26-build/dada-port93/joined93-kernel']","['/mnt/ios26-build/dada-port94/'+tag+'-kernel']").replace("z/'tests93.log'","prev/'tests93.log'").replace("z/'wait93.log'","prev/'wait93.log'").replace("dadascan_zc_slots=2","dadascan_zc_slots=3").replace("args[args.index('dadascan_zc_slots=3')]='dadascan_zc_slots=3'", """args.append('dada_diag=1')
  assert all(x in k for x in (b'dada_diag',b'D94W ',b'D94H ',b'D94T ',b'D94C '))
  assert (b'D94S ' in k)==(tag=='sched')""").replace("d/'port93-internal-unreleased.bin'","d/('port94-'+tag+'-internal-unreleased.bin')").replace("z/'verified93.json'","z/('verified94-'+tag+'.json')")
P('pack94.py').write_text(s)

