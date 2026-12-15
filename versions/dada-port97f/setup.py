from pathlib import Path as P
import json
base=P('../dada-port97e')
old=json.loads((base/'verified97e.json').read_bytes())['kernel']
new=json.loads(P('radio97f.json').read_bytes())['/mnt/ios26-build/dada-port97f/radio97f-kernel']
ram=json.loads(P('layout.json').read_bytes())['ramdisk']
for n in ['check','pack','prepare','audit']:
 s=(base/(n+'97e.py')).read_text().replace(old,new)
 for a in ['V97e','radio97e','dada-port97e','dada97e-','verified97e','prepare97e','collect97e','boot97e','audit97e','check97e',"'97e'","session-97e"]:s=s.replace(a,a.replace('97e','97f'))
 if n=='check':s=s.replace('dada-port97d','dada-port97e').replace('radio97d','radio97e').replace("read(w.parent/'dada-port96k/verified96k.json')['ramdisk']",repr(ram))
 if n=='pack':
  s=s.replace("['D97e transport phase='","['D97f exchange phase=', 'D97e transport phase='")
  s=s.replace("pack('bridge-'+slot,current(old['cmd']),q['ramdisk'])","del q\n  image=(w/'internal/bridge.apfs').read_bytes()\n  assert sha(image)=="+repr(ram)+"\n  pack('bridge-'+slot,current(old['cmd']),image)").replace("  del q\n(w/", "  del image\n(w/")
 if n=='audit':s=s.replace('return dict(transport=',r"""return dict(exchange=re.findall(r'D97f exchange [a-z0-9_= ]+',s),transport=""")
 P(n+'97f.py').write_text(s)

