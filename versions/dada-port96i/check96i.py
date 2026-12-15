from pathlib import Path as P
import json,hashlib,re,sys
e=P('../dada-port96h')
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
j=lambda p:json.loads(P(p).read_bytes())
def check():
 expected=j(e/'radio96h.json')
 old=(e/'radio96h.filelist').read_text().splitlines()
 new=P('radio96i.filelist').read_text().splitlines()
 now=j('radio96i.json')
 assert len(old)==len(new)==len(set(new))==1146
 changed=[]
 for p,q in zip(old,new):
  if p==q:
   assert expected[p]==now[q]
  else:
   assert P(p).name.removeprefix('port85-')==P(q).name and expected[p]!=now[q]
   assert q.startswith('/mnt/ios26-build/dada-port96i/changed/')
   assert h(P('changed')/P(q).name)==now[q]
   changed.append(P(q).name)
 assert sorted(changed)==['hakios_nx789j_modem.o']
 assert h(P('radio96i-kernel'))==now['/mnt/ios26-build/dada-port96i/radio96i-kernel']
 meta=j('verified96i.json')
 assert meta['kernel']==h(P('radio96i-kernel')) and meta['ramdisk']==j(e/'verified96h.json')['ramdisk']
 assert 'PASS SMEM' in P('rx.log').read_text() and 'PASS SMP2P' in P('rx.log').read_text()
 assert "PASS board" in P("board.log").read_text()
 assert 'PASS status' in P('probe.log').read_text()
 assert meta['radio_enabled'] and meta['bounded'] and not meta['complete']
 assert meta['jobs']==j(e/'verified96h.json')['jobs']
 assert 'PASS 160' in P('guard.log').read_text()
 assert P('test.log').read_text().count('PASS')==6
 for slot in 'ab':
  p=meta['payloads'][slot]
  assert h(P('internal')/p['file'])==p['sha256']
  before=j(e/'verified96h.json')['payloads'][slot]['cmd']
  cmd=before.replace('bb_ipa=0','bb_ipa=1')
  assert re.sub(r'epoch=\d+','',cmd)==re.sub(r'epoch=\d+','',p['cmd'])
  assert len(p['cmd'])+91<1024
 print('PASS 1145 unchanged, command arguments, kernel, ramdisk, stock jobs and both slots')
 return meta
if __name__=='__main__':
 meta=check()
 s=(e/'boot96h.py').read_text().replace('96h','96i').replace('current-session-h','current-session-i')
 s=s[:s.index("assert sha(kernel)")]+"assert sha(kernel)==ref['kernel']=="+repr(meta['kernel'])+"\nexpected="+repr({k:v['sha256'] for k,v in meta['payloads'].items()})+"\n"+s[s.index("for slot,v"):]
 compile(s,'boot96i.py','exec')
 P('boot96i.py').write_text(s)
