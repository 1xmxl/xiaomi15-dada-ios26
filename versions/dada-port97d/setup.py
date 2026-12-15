from pathlib import Path as P
import json
base=P('../dada-port97c')
old=json.loads((base/'verified97c.json').read_bytes())['kernel']
new=json.loads(P('radio97d.json').read_bytes())['/mnt/ios26-build/dada-port97d/radio97d-kernel']
for n in ['check','pack','prepare','audit']:
 s=(base/(n+'97c.py')).read_text().replace(old,new)
 for a in ['V97c','radio97c','dada-port97c','dada97c-','verified97c','prepare97c','collect97c','boot97c','audit97c','check97c',"'97c'","session-97c"]:s=s.replace(a,a.replace('97c','97d'))
 if n=='check':
  s=s.replace('dada-port97b','dada-port97c').replace('radio97b','radio97c').replace('len(changed)==3','len(changed)==1').replace("{'apfs_vfsops.o','hakios_nx789j_modem.o','apfs_vnops.o'}","{'HakiosBaseband.cpo'}").replace('1143 inputs identical, 3 changed objects','1145 inputs identical, 1 changed object')
 if n=='pack':s=s.replace("['D97c preboot link installed'","['D97d sahara phase=', 'D97c preboot link installed'")
 if n=='audit':s=s.replace('return dict(link_installed=',r"""return dict(sahara=re.findall(r'D97d sahara [a-z0-9_= ]+',s),link_installed=""")
 P(n+'97d.py').write_text(s)

