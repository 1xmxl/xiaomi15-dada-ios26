from pathlib import Path as P
import hashlib,shutil
b=P('../dada-port97g')
old='612c887e31d7f5da84f2026db27aa3637e2378dd85402f33fd042754f1fb2925'
new=hashlib.sha256(P('radio97h-kernel').read_bytes()).hexdigest()
assert new=='ad3539d56b8e0ed34d05f564332335c7cfd7888117493237642452459ad0ae11'
for n in ['check','pack','prepare','audit','review']:
 s=(b/(n+'97g.py')).read_text().replace(old,new).replace('97g','97h').replace('D97h qmux','D97g qmux')
 if n=='check':
  s=s.replace('dada-port97f','dada-port97g').replace('radio97f','radio97g').replace("len(changed)==1","len(changed)==2").replace("{'HakiosBaseband.cpo'}","{'HakiosBaseband.cpo','port85-hakios_bb_qmux.o'}").replace("1145 inputs identical, 1 changed object","1144 inputs identical, 2 changed objects")
 if n=='pack':s=s.replace("['D97g qmux", "['D97h policy phase=', 'D97g qmux")
 if n=='audit':s=s.replace('return dict(discovery=',r"return dict(policy=re.findall(r'D97h policy [a-z0-9_= ]+',s),reset_events=len(re.findall(r'passive DMS op_mode .*? -> 4\(RESETTING\)',s)),discovery=")
 if n=='review':
  s=s.replace(' return dict(core_allocated=',r""" policy=rows(r'D97h policy phase=(\d+) ([a-z0-9_= ]+)')
 return dict(policy=policy,reset_events=a['reset_events'],core_allocated=""")
  s=s.replace(" print('PASS V97f early",r""" g=w.parent/'dada-port97g'
 g=P((g/'current-session-97g.txt').read_text().strip())
 prev=classify((g/max(json.loads((g/'live96.json').read_bytes())['log_sha256'])).read_bytes().decode(errors='replace'))
 assert prev['reset_events']==1 and not prev['policy'] and prev['forwarding_seen'] and not prev['registration_samples']
 assert classify(s+'D97h policy phase=4 prov=1 slot=2 attach=3 reset=1\n')['policy'][4]['slot']==2
 print('PASS V97g reset, traffic without registration and synthetic V97h policy')
 print('PASS V97f early""")
 P(n+'97h.py').write_text(s,newline='\n')
for n in ['test97e.py','test_reopen.py','test97f.py','test97g.py','test_control.c','test_qmux.c','kernel-annibale_bb_sahara.h','verify_layout.py','ram97f.py','internal/bridge.apfs']:
 shutil.copyfile(b/n,n)
p=P('verify_layout.py')
p.write_text(p.read_text().replace('from check97g','from check97h'))

