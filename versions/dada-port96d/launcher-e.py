from pathlib import Path as P
import json
w=P('../dada-port96c')
s=(w/'boot96c.py').read_text().replace('dada-port96c','dada-port96d').replace('logs-v96c','logs-v96e').replace('perf96-kernel','radio96e-kernel').replace('verified96.json','verified96e.json')
data=json.loads(P('verified96e.json').read_bytes())
s=s.replace("payload=w/'internal/port96-internal-unreleased.bin'","")
a=s.index('assert sha(payload)')
b=s.index('dev=',a)
s=s[:a]+'''if not __debug__:raise RuntimeError("assertions required")
assert sha(kernel)==ref['kernel']=='''+repr(data['kernel'])+'''
assert not ref['radio_enabled']
expected='''+repr({k:v['sha256'] for k,v in data['payloads'].items()})+'''
for slot,v in ref['payloads'].items():
 assert sha(w/'internal'/v['file'])==v['sha256']==expected[slot]
 assert v['cmd'].endswith('dada_slot='+str('ab'.index(slot)+1))
 assert not any(a.startswith(('mpss_','bb=','bb_')) for a in v['cmd'].split())
'''+s[b:]
s=s.replace(" call(adb,'-s',dev,'reboot','bootloader')"," android_slot=call(adb,'-s',dev,'shell','getprop','ro.boot.slot_suffix')\n assert android_slot in ('_a','_b')\n call(adb,'-s',dev,'reboot','bootloader')")
s=s.replace("(folder/'start.json')",r"""raw=call(fb,'-s',dev,'getvar','current-slot',name='slot')
slots=re.findall(r'(?m)^\s*(?:\(bootloader\)\s*)?current-slot:\s*_?([ab])\s*$',raw)
assert len(slots)==1 and (not android or android_slot=='_'+slots[0])
payload=w/'internal'/ref['payloads'][slots[0]]['file']
assert sha(payload)==expected[slots[0]]
(folder/'start.json')""")
P('boot96e.py').write_text(s.replace('current-session.txt','current-session-e.txt'))
s=(w/'collect96c.py').read_text().replace('dada-port96c','dada-port96d').replace('logs-v96c','logs-v96e').replace("if b'D96 EFS metadata-only check rc=' in file.read_bytes():break","if b'D96d firmware read check rc=' in file.read_bytes() and len(list(folder.glob('*.log')))>=7:break")
P('collect96e.py').write_text(s.replace('current-session.txt','current-session-e.txt').replace('>=7','>=12'))
