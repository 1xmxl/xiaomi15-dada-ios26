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
for tag in ['perf96']:
 a=j('verified96.json')
 q=P('internal/port96-internal-unreleased.bin').read_bytes()
 assert a['parent']==b['sha256'] and a['sha256']==h(q)
 assert not any(a[n] for n in ['device_tested','complete','release_ready','radio_enabled'])
 parts=unpack(q)
 assert xnup(parts)==q and set(parts)=={'cmdline','ramdisk','kernel'}
 assert parts['kernel']==P(tag+'-kernel').read_bytes() and h(parts['kernel'])==a['kernel']
 assert parts['ramdisk']==unpack(old)['ramdisk'] and a['nodes']==847 and a['components']==b['components']
 args=lambda s:[t for t in s.split() if not t.startswith('epoch=')]
 assert parts['cmdline']==a['cmd'].encode()+b'\0' and args(b['cmd'])+['dada_gpt_check=1']==args(a['cmd'])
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
 assert sorted(changed)==['hakios_dada_cpu.o','port85-HakiosBaseband.cpo','port85-hakios_bb_efs.o','port85-hakios_bb_qmux.o','port85-hakios_nx789j_modem.o','port85-redwood_input.o','redwood_ufs.o']
 assert P('build96.log').read_text(encoding='utf-8').count(a['kernel'])==2 and a['kernel']==x['/mnt/ios26-build/dada-port96c/'+tag+'-kernel']
 print('PASS',tag,changed,len(a['cmd']),a['sha256'])

assert 'dada_diag' not in a['cmd'] and 'dadacpu_log' not in a['cmd']

assert P('extra96.log').read_text().count('PASS')==2
for row in P('src96.sum').read_text().splitlines():
 digest,name=row.split()
 blob=P(name).read_bytes()
 # compile_unit re-emits .c/.cpp in the VM using Python read_text.
 if name.endswith(('.cpp','.c')): blob=blob.replace(bytes([13,10]),bytes([10]))
 assert h(blob)==digest,name
for token in [b'D96c GPT fail=unit-end',b'_redwood_ufs_efs_geometry',b'D96b GPT worker',b'D96 SCMI',b'D96 d=',b'D96 ms=',b'D96 EFS metadata-only',b'dada_gpt_check',b'D96 bridge stopped',b'_hakios_bb_qmux_current96']:
 assert token in parts['kernel'],token
calls=P('calls96.log').read_text()
for sym,n in [('hakios_nx789j_modem_init',1),('hakios_bb_efs_check_layout',2),('hakios_bb_qmux_current96',2),('hakios_bb_bridge_start',1)]:
 assert calls.count('<_'+sym+'>')>=n
assert not any(t.startswith(('bb=','bb_','mpss_')) for t in args(a['cmd']))
assert 'PASS original 7 objects' in P('control.log').read_text()
assert P('cpu-tests.log').read_text().count('PASS SCMI')==2 and P('radio-tests.log').read_text().count('PASS')==2
print('PASS source digests, code markers, call sites, GPT only, 847 entries matched, no radio activation')
