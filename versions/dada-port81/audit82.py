from pathlib import Path
import sys,os,json,re,struct,runpy
b80=Path('F:/dada-v80-work');w=b80.parent/'dada-port81';p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v80-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

b79=w.parent/'dada-v79-work'
src=Path('G:/15系统/ios26-dada/sources')
from sources import *
for k in ['opensource','proprietary']:repos['mi-'+k]='MiCode/vendor_qcom_'+k+'_display-devicetree'

import hashlib,tempfile,zipfile
o=w.parent/'dada-port82-out';o.mkdir(exist_ok=True)
h=lambda b:hashlib.sha256(b).hexdigest()
e={'pins':{},'images':{},'mobile_regions':{},'phone_test':False,'mobile_active':False}
for k in ['mi-opensource','rm','kk','ku']:
 pin=json.loads(Path(k+'-tree.json').read_bytes())['sha']
 for i in paths(k):
  f=Path(k,i['path'])
  if i['type']=='blob' and f.is_file():
   b=f.read_bytes();assert hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()==i['sha']
 e['pins'][k]='https://github.com/'+repos[k]+'/tree/'+pin
sun=(src/'xiaomi-dada-memlat-reference/sun.dtsi').read_text()
c=Path('p82/hakios_nx789j_modem.c').read_text()
for a,d in zip(['DSM1','DSM2','REGION','DTB','IPA_FW','IPA_GSI'],['dsm_partition_1','dsm_partition_2','mpss','q6_mpss_dtb','ipa_fw','ipa_gsi']):
 ds=sun.split(d+'_mem:')[1].split('};')[0]
 r=[int(x,16) for x in re.search(r'reg = <(.*?)>',ds)[1].split()]
 assert r[0]==r[2]==0 and 'no-map' in ds
 vals=[int(re.search(r'#define MPSS_'+a+'_'+f+r'\s+(0x\w+?)ULL',c)[1],16) for f in ['BASE','SIZE']]
 assert vals==r[1::2];e['mobile_regions'][a]=list(map(hex,vals))
assert Path("p82/island.log").read_text().count('header tests: PASS')==2
assert 'ALL_DSDS_BB_HOST_TESTS_PASS' in Path('p82/bridge.log').read_text()
assert 'PASS O3 8192' in Path('p82/blcheck.log').read_text()
assert not any('False' in Path('p82/'+k+'.log').read_text() for k in ['cell','display'])
os.chdir(src.parent)
t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py');unpack=t['ctx']['unpack'];inventory=t['ctx']['read_inventory']
with tempfile.TemporaryDirectory(dir=w) as td:
 for i,s in enumerate(['combined','display82','cell82']):
  rep=json.loads((w/(s+'.json')).read_bytes());name=next(x for x in rep if x.endswith('.bin'))
  f=w/'internal'/name; b=unpack(f);assert h(f.read_bytes())==rep[name]['sha256']
  files,rt,vol=inventory(b['ramdisk'],Path(td)/(s+'.apfs'))
  cmd=[x for x in b['cmdline'].rstrip(b'\0').decode().split() if not x.startswith('epoch=')]
  if i==0:base=(files,rt,vol);orig=cmd
  else:
   assert base==(files,rt,vol) and cmd==orig+['fb_dcs=4']
   assert b['kernel']==(w/'p82'/(s+'-kernel')).read_bytes()
   assert ('_hakios_nx789j_modem_init'.encode() in b['kernel'])==(i==2)
  assert h(b['kernel'])==rep['kernel']
  e['images'][name]=dict(kernel=rep['kernel'],sha256=rep[name]['sha256'],nodes=len(files),turnip=rep['turnip'],metal=rep['metal'])
  print(name,len(files))
(o/'audit82.json').write_text(json.dumps(e,indent=2))
print('PASS',len(e['mobile_regions']))
