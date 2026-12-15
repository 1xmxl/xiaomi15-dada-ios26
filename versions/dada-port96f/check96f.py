from pathlib import Path as P
import json,hashlib,re,sys
e=P('../dada-port96d')
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
j=lambda p:json.loads(P(p).read_bytes())
def check():
 expected=j(e/'radio96e.json')
 old=(e/'radio96e.filelist').read_text().splitlines()
 new=P('radio96f.filelist').read_text().splitlines()
 now=j('radio96f.json')
 assert len(old)==len(new)==len(set(new))==1146
 changed=[]
 for p,q in zip(old,new):
  if p==q:
   assert expected[p]==now[q]
  else:
   assert P(p).name.removeprefix('port85-')==P(q).name and expected[p]!=now[q]
   assert q.startswith('/mnt/ios26-build/dada-port96f/changed/')
   assert h(P('changed')/P(q).name)==now[q]
   changed.append(P(q).name)
 assert sorted(changed)==['HakiosBaseband.cpo','hakios_dada_wifi.o','hakios_nx789j_modem.o']
 assert h(P('radio96f-kernel'))==now['/mnt/ios26-build/dada-port96f/radio96f-kernel']
 meta=j('verified96f.json')
 assert meta['kernel']==h(P('radio96f-kernel')) and meta['ramdisk']==j(e/'verified96e.json')['ramdisk']
 assert meta['radio_enabled'] and meta['bounded'] and not meta['complete']
 assert meta['jobs']==j(e/'verified96e.json')['jobs']
 assert 'PASS 160' in P('guard.log').read_text()
 assert P('test.log').read_text().count('PASS')==6
 for slot in 'ab':
  p=meta['payloads'][slot]
  assert h(P('internal')/p['file'])==p['sha256']
  before=j(e/'verified96e.json')['payloads'][slot]['cmd']
  cmd=before.replace("dada_gpt_check=1","mpss_probe=5 bb=1 bb_efs=1 bb_ipa=1 mpss_ssr_max=0 mpss_keep=0")
  assert re.sub(r'epoch=\d+','',cmd)==re.sub(r'epoch=\d+','',p['cmd'])
  assert len(p['cmd'])+91<1024
 print('PASS 1143 unchanged, command arguments, kernel, ramdisk, stock jobs and both slots')
 return meta
if __name__=='__main__':
 meta=check()
 s=(e/'boot96e.py').read_text().replace('dada-port96d','dada-port96f').replace('radio96e','radio96f').replace('verified96e','verified96f').replace('v96e-usb','v96f-usb').replace('current-session-e','current-session-f')
 s=s[:s.index('assert sha(kernel)')]+'''from check96f import check
assert check()==ref
assert sha(kernel)==ref['kernel']=='''+repr(meta['kernel'])+'''
expected='''+repr({k:v['sha256'] for k,v in meta['payloads'].items()})+'''
'''+s[s.index('for slot,v'):].replace("assert not any(a.startswith(('mpss_','bb=','bb_')) for a in v['cmd'].split())","assert 'mpss_keep=0' in v['cmd'].split()")
 compile(s,'boot96f.py','exec')
 P('boot96f.py').write_text(s)

