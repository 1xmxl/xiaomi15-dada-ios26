from pathlib import Path as P
import hashlib,shutil,json
b=P('../dada-port97h')
old=json.loads((b/'verified97h.json').read_bytes())['kernel']
new=hashlib.sha256(P('radio97i-kernel').read_bytes()).hexdigest()
assert new==json.loads(P('radio97i.json').read_bytes())['/mnt/ios26-build/dada-port97i/radio97i-kernel']
for name in ['pack','prepare','check','audit','review']:
 s=(b/(name+'97h.py')).read_text().replace(old,new).replace('97h','97i').replace('D97i policy','D97h policy')
 if name=='check':
  s=s.replace('dada-port97g','dada-port97h').replace('radio97g','radio97h').replace('HakiosBaseband.cpo','hakios_nx789j_modem.o')
  s=s.replace("a==common+['mpss_probe=5','bb=1']", "a==[x for x in common if x!='dadagpu_mhz=1100']+['mpss_probe=5','bb=1','bb_uim_prov=1']")
 if name=='pack':
  s=s.replace("['D97h policy", "['D97i status phase=', 'D97i fresh read=', 'D97h policy").replace("pack('bridge-'+slot,current(old['cmd']),image)", "pack('bridge-'+slot,current(old['cmd']).replace(' dadagpu_mhz=1100','').replace(' bb=1 ', ' bb=1 bb_uim_prov=1 '),image)")
 if name=='audit':s=s.replace('return dict(policy=',r"return dict(primary_status=re.findall(r'D97i status [a-z0-9_= -]+',s),policy=")
 if name=='review':
  s=s.replace(' return dict(policy=',r""" primary=rows(r'D97i status phase=(\d+) ([a-z0-9_= -]+)')
 ack=[k for k,r in primary.items() if r.get('enabled')==r.get('attempted')==r.get('response')==1 and r.get('result')==r.get('error')==0]
 return dict(primary_ack=ack,policy=""")
  s=s.replace(" print('PASS V97g reset",r""" h=w.parent/'dada-port97h'
 h=P((h/'current-session-97h.txt').read_text().strip())
 ph=classify((h/max(json.loads((h/'live96.json').read_bytes())['log_sha256'])).read_bytes().decode(errors='replace'))
 assert ph['policy'][4]['map']==10 and ph['reset_events']==1 and not ph['primary_ack'] and not ph['registration_samples']
 st='D97i status phase=3 enabled=1 primary=1 reads=1 attempted=1 response=1 result=0 error=0 gate=0\n'
 assert classify(st)['primary_ack']==[3] and not classify(st)['registration_samples']
 for k in ('response=1','enabled=1','attempted=1','result=0','error=0'):
  assert not classify(st.replace(k,k[:-1]+'-1'))['primary_ack']
 print('PASS V97h no activation, V97i one-shot acknowledgment distinct from registration')
 print('PASS V97g reset""")
 P(name+'97i.py').write_text(s,newline='\n')
for n in ['test97e.py','test_reopen.py','test97f.py','test97g.py','test97h.c','test_control.c','test_qmux.c','kernel-annibale_bb_sahara.h','verify_layout.py','ram97f.py','internal/bridge.apfs','HakiosBaseband.cpp']:
 shutil.copyfile(b/n,n)
p=P('verify_layout.py')
s=p.read_text().replace('from check97h','from check97i').replace("  assert re.sub(r'epoch=", """  if name.startswith('bridge-'):
   orig=dict(orig,cmd=orig['cmd'].replace(' dadagpu_mhz=1100','').replace(' bb=1 ', ' bb=1 bb_uim_prov=1 '))
  assert re.sub(r'epoch=""")
p.write_text(s)

