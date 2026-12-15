from pathlib import Path as P
import json,shutil,hashlib
b=P('../dada-port97f')
old=json.loads((b/'verified97f.json').read_bytes())['kernel']
new=hashlib.sha256(P('radio97g-kernel').read_bytes()).hexdigest()
assert new=='612c887e31d7f5da84f2026db27aa3637e2378dd85402f33fd042754f1fb2925'
for name in ['check','pack','prepare','audit','review']:
 s=(b/(name+'97f.py')).read_text().replace(old,new).replace('97f','97g').replace('D97g exchange','D97f exchange')
 if name=='check':s=s.replace('dada-port97e','dada-port97f').replace('radio97e','radio97f')
 if name=='pack':s=s.replace("['D97f exchange", "['D97g qmux phase=', 'D97f exchange")
 if name=='audit':s=s.replace('return dict(exchange=',r"return dict(discovery=re.findall(r'D97g qmux [a-z0-9_= ]+',s),exchange=")
 if name=='review':
  s=s.replace(" transfer=rows",r""" discovery=rows(r'D97g qmux phase=(\d+) ([a-z0-9_= ]+)')
 transfer=rows""")
  s=s.replace(' return dict(handshake_observed=',""" allocation=[i for i in connected if discovery.get(i,{}).get('matched')==1 and discovery[i].get('remote',0)>0 and discovery[i].get('assigned',0)>0]
 routed=[i for i in allocation if discovery[i].get('route',0)>0 and discovery[i].get('forwarded',0)&discovery[i]['assigned']]
 return dict(core_allocated=allocation,core_routed=routed,handshake_observed=""")
  s=s.replace(" print('PASS V97d",r""" d='D97g qmux phase=1 matched=1 blocked=0 bad_svc=0 remote=3 route=1 assigned=7 forwarded=2\n'
 assert classify(s+d)['core_routed']==[1] and not classify(s+d)['forwarding_seen']
 for a,bad in [('matched=1','matched=0'),('remote=3','remote=0'),('route=1','route=0'),('forwarded=2','forwarded=8'),('phase=1','phase=2')]:
  assert not classify(s+d.replace(a,bad))['core_routed']
 f=w.parent/'dada-port97f'
 f=P((f/'current-session-97f.txt').read_text().strip())
 x=classify((f/max(json.loads((f/'live96.json').read_bytes())['log_sha256'])).read_bytes().decode(errors='replace'))
 assert x['control_before_ready']==[0] and x['clients_while_ready']==[1,2,3,4] and not x['core_allocated'] and not x['forwarding_seen']
 print('PASS V97f early control, V97g core allocation and routing distinct from physical traffic and registration')
 print('PASS V97d""")
 P(name+'97g.py').write_text(s,newline='\n')
for n in ['test97e.py','test_reopen.py','test97f.py','test_control.c','test_qmux.c','hakios_bb_qmux.c','kernel-annibale_bb_sahara.h','verify_layout.py','ram97f.py','internal/bridge.apfs']:
 shutil.copyfile(b/n,n)
p=P('verify_layout.py')
p.write_text(p.read_text().replace('from check97f','from check97g'))
p=P('test97e.py')
p.write_text(p.read_text().replace("assert 'if (ch_idx != HAKIOS_BB_CH_SAHARA || g_bb->fake_boot)' in s","assert '(ch_idx != HAKIOS_BB_CH_SAHARA || g_bb->fake_boot)' in s and 'if (!d97g_deferred(g_bb->d97g_wait_qmux, ch_idx)' in s"),newline='\n')
