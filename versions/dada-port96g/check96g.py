from pathlib import Path as P
import json,hashlib,re,sys
e=P('../dada-port96f')
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
j=lambda p:json.loads(P(p).read_bytes())
def check():
 expected=j(e/'radio96f.json')
 old=(e/'radio96f.filelist').read_text().splitlines()
 new=P('radio96g.filelist').read_text().splitlines()
 now=j('radio96g.json')
 assert len(old)==len(new)==len(set(new))==1146
 changed=[]
 for p,q in zip(old,new):
  if p==q:
   assert expected[p]==now[q]
  else:
   assert P(p).name.removeprefix('port85-')==P(q).name and expected[p]!=now[q]
   assert q.startswith('/mnt/ios26-build/dada-port96g/changed/')
   assert h(P('changed')/P(q).name)==now[q]
   changed.append(P(q).name)
 assert sorted(changed)==['hakios_nx789j_modem.o']
 assert h(P('radio96g-kernel'))==now['/mnt/ios26-build/dada-port96g/radio96g-kernel']
 meta=j('verified96g.json')
 assert meta['kernel']==h(P('radio96g-kernel')) and meta['ramdisk']==j(e/'verified96f.json')['ramdisk']
 assert 'PASS SMEM' in P('rx.log').read_text() and 'PASS SMP2P' in P('rx.log').read_text()
 assert meta['radio_enabled'] and meta['bounded'] and not meta['complete']
 assert meta['jobs']==j(e/'verified96f.json')['jobs']
 assert 'PASS 160' in P('guard.log').read_text()
 assert P('test.log').read_text().count('PASS')==6
 for slot in 'ab':
  p=meta['payloads'][slot]
  assert h(P('internal')/p['file'])==p['sha256']
  before=j(e/'verified96f.json')['payloads'][slot]['cmd']
  cmd=before.replace('bb_ipa=1','bb_ipa=0')
  assert re.sub(r'epoch=\d+','',cmd)==re.sub(r'epoch=\d+','',p['cmd'])
  assert len(p['cmd'])+91<1024
 print('PASS 1145 unchanged, command arguments, kernel, ramdisk, stock jobs and both slots')
 return meta
if __name__=='__main__':
 meta=check()
 s=(e/'boot96f.py').read_text().replace('96f','96g').replace('current-session-f','current-session-g')
 s=s[:s.index("assert sha(kernel)")]+"assert sha(kernel)==ref['kernel']=="+repr(meta['kernel'])+"\nexpected="+repr({k:v['sha256'] for k,v in meta['payloads'].items()})+"\n"+s[s.index("for slot,v"):]
 s=s.replace(" call(adb,'-s',dev,'reboot','bootloader')"," assert battery['level']>=30 and 50<=battery['temperature']<=400\n call(adb,'-s',dev,'reboot','bootloader')")
 compile(s,'boot96g.py','exec')
 P('boot96g.py').write_text(s)
