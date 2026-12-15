from pathlib import Path as P
import json,hashlib
d=P('../dada-port96d')
old=json.loads((d/'verified96e.json').read_bytes())
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert h(d/'radio96e-kernel')==old['kernel']
assert all(h(d/'stock'/n)==v for n,v in old['jobs'].items())
new='mpss_probe=5 bb=1 bb_efs=1 bb_ipa=1 mpss_ssr_max=0 mpss_keep=0'
for ix,sl in enumerate('ab',1):
 p=old['payloads'][sl]
 assert h(d/'internal'/p['file'])==p['sha256']
 cmd=p['cmd'].replace('dada_gpt_check=1',new)
 assert len(cmd)+91<1024
 assert cmd.endswith('dada_cc=1 dada_slot='+str(ix))
 assert len({a.split('=')[0] for a in cmd.split()})==len(cmd.split())
 print(sl,len(cmd),len(cmd)+75)
s=(d/'pack96e.py').read_text().replace('radio96e','radio96f').replace('dada-port96d/radio96f','dada-port96f/radio96f').replace('verified96e','verified96f').replace('dada96e-check','dada96f-bounded')
s=s.replace(' from inspect_cc import *'," import sys\n sys.path.insert(0,'F:/dada-port96d')\n from inspect_cc import *").replace("z/'stock","z.parent/'dada-port96d/stock")
s=s.replace("  report=dict(",f"  args[args.index('dada_gpt_check=1'):args.index('dada_gpt_check=1')+1]={new!r}.split()\n  assert b'D96f live preflight passed' in k and b'D96f bridge services=' in k and b'D96f MPSS still starting' in k\n  report=dict(").replace('radio_enabled=False','radio_enabled=True,bounded=True')
s=s.replace("   assert len(cmd)+91<1024","   assert len(cmd)+91<1024\n   assert len(cmd.split())==len(set(a.split('=')[0] for a in cmd.split()))")
compile(s,'pack96f.py','exec')
P('pack96f.py').write_text(s,encoding='utf8')
s=(d/'collect96e.py').read_text().replace('dada-port96d','dada-port96f').replace('v96e-usb','v96f-usb').replace('current-session-e','current-session-f').replace('time.monotonic()+180','time.monotonic()+165')
s=s.replace("if b'D96d firmware read check rc=' in file.read_bytes() and len(list(folder.glob('*.log')))>=12:break","""data=file.read_bytes()
            if b'panic(cpu' in data:break
            if len(list(folder.glob('*.log')))>=14 and any(m in data for m in [b'D96f stopped',b'D96f rejected',b'D96f bridge incomplete',b'mpss-m1: ABORT:',b'mpss-m1: === END']):break""")
P('collect96f.py').write_text(s)
compile(s,'collect96f.py','exec')

