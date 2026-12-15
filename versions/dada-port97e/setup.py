from pathlib import Path as P
import json
base=P('../dada-port97d')
old=json.loads((base/'verified97d.json').read_bytes())['kernel']
new=json.loads(P('radio97e.json').read_bytes())['/mnt/ios26-build/dada-port97e/radio97e-kernel']
for n in ['check','pack','prepare','audit']:
 s=(base/(n+'97d.py')).read_text().replace(old,new)
 for a in ['V97d','radio97d','dada-port97d','dada97d-','verified97d','prepare97d','collect97d','boot97d','audit97d','check97d',"'97d'","session-97d"]:s=s.replace(a,a.replace('97d','97e'))
 if n=='check':s=s.replace('dada-port97c','dada-port97d').replace('radio97c','radio97d')
 if n=='pack':s=s.replace("['D97d sahara phase='","['D97e transport phase=', 'D97d sahara phase='")
 if n=='audit':s=s.replace('return dict(sahara=',r"""return dict(transport=re.findall(r'D97e transport [a-z0-9_= ]+',s),sahara=""")
 P(n+'97e.py').write_text(s)

