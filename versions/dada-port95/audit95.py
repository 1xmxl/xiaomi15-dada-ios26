from pathlib import Path as P
import json,shutil,re

exec(P('../dada-port92/images92.py').read_text(encoding='utf-8').split('fw,dt,rest=split(orig)')[0])
j=lambda f:json.loads(P(f).read_bytes())
base=P('../dada-port93')
b=j(base/'verified93.json')
old=(base/'internal/port93-internal-unreleased.bin').read_bytes()
assert h(old)==b['sha256']=='513b675404448c5462de39d5061df0ad85b10b3179b71a1d2980d2eb226c7f9d'
assert h(unpack(old)['kernel'])==b['kernel']==P('../dada-port94/baseline.log').read_text(encoding='utf-8').split()[-1]
pair=j('../dada-port92/pair92.json')
fw,dt,rest=split(orig)
for key,m in pair['images'].items():
 path=P(m['img'])
 if not path.exists():shutil.copy2(base/path,path)
 assert h(path.read_bytes())==h((base/path).read_bytes())==m['sha256']
 body,d,r=split(path.read_bytes())
 assert d==dt and h(d)==pair['dtb'] and r==rest and h(unpack(body[fw.index(b'XNUP'):])['loader.efi'])==m['efi']
 print('PASS loader',key)
for tag in ['perf95']:
 a=j('verified95.json')
 q=P('internal/port95-internal-unreleased.bin').read_bytes()
 assert a['parent']==b['sha256'] and a['sha256']==h(q)
 assert not any(a[n] for n in ['device_tested','complete','release_ready','radio_enabled'])
 parts=unpack(q)
 assert xnup(parts)==q and set(parts)=={'cmdline','ramdisk','kernel'}
 assert parts['kernel']==P(tag+'-kernel').read_bytes() and h(parts['kernel'])==a['kernel']
 assert parts['ramdisk']==unpack(old)['ramdisk'] and a['nodes']==847 and a['components']==b['components']
 args=lambda s:[t for t in s.split() if not t.startswith('epoch=')]
 assert parts['cmdline']==a['cmd'].encode()+b'\0' and args(b['cmd'])==args(a['cmd'])
 x=j(tag+'.json');y=j(base/'joined.json')
 order=P(tag+'.filelist').read_text(encoding='utf-8').splitlines()
 assert len(order)==len(set(order))==1146 and len(x)==1147
 changed=[]
 for i,k in zip(order,(base/'joined.filelist').read_text(encoding='utf-8').splitlines(),strict=True):
  assert P(i).name==P(k).name
  if x[i]!=y[k]:
   assert x[i]==h(P(P(i).name).read_bytes())
   changed.append(P(i).name)
  else:assert i==k
 assert sorted(changed)==['hakios_cpu_idle.o','hakios_dada_cpu.o']
 assert P('build95.log').read_text(encoding='utf-8').count(a['kernel'])==2 and a['kernel']==x['/mnt/ios26-build/dada-port95/'+tag+'-kernel']
 print('PASS',tag,changed,len(a['cmd']),a['sha256'])

assert 'dada_diag' not in a['cmd'] and 'dadacpu_log' not in a['cmd']
assert h(P('wave53idle.c').read_bytes())==h(P('../dada-port85/idle85.c').read_bytes())
assert j('head.json')['sha']==j('fork-head.json')['sha']=='2399474bf91ca7bde0b535b628e609440dfd3cf6'
assert j('wave53.json')['sha']=='9a25e80ad971fe2eae1fff17c30054b4aefd1945'
assert 'D94S' not in P('hakios_dada_cpu.c').read_text(encoding='utf8')
emu=P('emu95.log').read_text().splitlines()
assert len(emu)==22 and all(int(l.split()[8])>int(l.split()[9]) for l in emu[:-1])
print('PASS 21 emulation groups, kernel, headers, payload and no diagnostic flags')
