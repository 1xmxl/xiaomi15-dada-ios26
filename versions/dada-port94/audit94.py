from pathlib import Path as P
import json,shutil,re
from parse94 import parse
exec(P('../dada-port92/images92.py').read_text(encoding='utf-8').split('fw,dt,rest=split(orig)')[0])
j=lambda f:json.loads(P(f).read_bytes())
base=P('../dada-port93')
b=j(base/'verified93.json')
old=(base/'internal/port93-internal-unreleased.bin').read_bytes()
assert h(old)==b['sha256']=='513b675404448c5462de39d5061df0ad85b10b3179b71a1d2980d2eb226c7f9d'
assert h(unpack(old)['kernel'])==b['kernel']==P('baseline.log').read_text(encoding='utf-8').split()[-1]
pair=j('../dada-port92/pair92.json')
fw,dt,rest=split(orig)
for key,m in pair['images'].items():
 path=P(m['img'])
 if not path.exists():shutil.copy2(base/path,path)
 assert h(path.read_bytes())==h((base/path).read_bytes())==m['sha256']
 body,d,r=split(path.read_bytes())
 assert d==dt and h(d)==pair['dtb'] and r==rest and h(unpack(body[fw.index(b'XNUP'):])['loader.efi'])==m['efi']
 print('PASS loader',key)
for tag in ['main','sched']:
 a=j('verified94-'+tag+'.json')
 q=P('internal/port94-'+tag+'-internal-unreleased.bin').read_bytes()
 assert a['parent']==b['sha256'] and a['sha256']==h(q)
 assert not any(a[n] for n in ['device_tested','complete','release_ready','radio_enabled'])
 parts=unpack(q)
 assert xnup(parts)==q and set(parts)=={'cmdline','ramdisk','kernel'}
 assert parts['kernel']==P(tag+'-kernel').read_bytes() and h(parts['kernel'])==a['kernel']
 assert parts['ramdisk']==unpack(old)['ramdisk'] and a['nodes']==847 and a['components']==b['components']
 args=lambda s:[t for t in s.split() if not t.startswith('epoch=')]
 assert parts['cmdline']==a['cmd'].encode()+b'\0' and args(b['cmd'])+['dada_diag=1']==args(a['cmd'])
 x=j(tag+'.json');y=j(base/'joined.json')
 order=P(tag+'.filelist').read_text(encoding='utf-8').splitlines()
 assert len(order)==len(set(order))==1146 and len(x)==1147
 changed=[]
 for i,k in zip(order,(base/'joined.filelist').read_text(encoding='utf-8').splitlines(),strict=True):
  assert P(i).name==P(k).name
  if x[i]!=y[k]:
   assert x[i]==h(P(tag,P(i).name).read_bytes())
   changed.append(P(i).name)
  else:assert i==k
 assert sorted(changed)==(['hakios_dada_cpu.o'] if tag=='main' else ['hakios_dada_cpu.o','sched_prim.o'])
 assert P('rebuild.log').read_text(encoding='utf-8').count(a['kernel'])==2 and a['kernel']==x['/mnt/ios26-build/dada-port94/'+tag+'-kernel']
 print('PASS',tag,changed,len(a['cmd']),a['sha256'])
s=P('gcc.samples').read_text(encoding='utf-8')
data=parse(s+s,True);w=data['windows']
assert len(w)==2 and w[0]['perf']['pin_busy_pct']==99.8 and w[0]['prime']['mean_reached_ms']==40 and w[1]['ddr_fail_delta']==0
assert data['duplicates']==18 and w[0]['prime']['migrations_in']==500 and w[0]['perf']['mean_wait_us']==2
main='\n'.join(l for l in s.splitlines() if 'D94S' not in l)
assert len(parse(main)['windows'])==2 and not parse(main,True)['windows']
assert parse(s+s.replace('1038','1039'))['conflicts']==[1,2]
assert len(parse(s[:s.rfind('D94C')+9])['windows'])==1
assert not parse(s.replace('26e8','ffff'))['windows'][0]['seq']==1
assert not parse('dcpu: D93 p=2')['windows']
assert P('test94.log').read_text(encoding='utf-8').count('PASS 376116')==2
a=P('../dada-port85/donor.c').read_text(encoding='utf-8');b=P('main/hakios_dada_cpu.c').read_text(encoding='utf-8')
def defs(s):return dict(re.findall(r'^#define\s+(DADA_\w+|NX789J_\w+)[ \t]+([^\n]+)',s,re.M))
assert len(defs(a))==149 and all(defs(b)[k]==v for k,v in defs(a).items())
assert len(j('parity94.json')['same'])==108
print('PASS 108 functions and 149 constants, synthetic roundtrip, truncation, missing rows, duplicates, conflicts, corrupt totals and D93 rejection')


