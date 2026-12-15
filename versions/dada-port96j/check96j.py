from pathlib import Path as P
import json,hashlib,re,sys
e=P('../dada-port96i')
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
j=lambda p:json.loads(P(p).read_bytes())
def check():
 expected=j(e/'radio96i.json')
 old=(e/'radio96i.filelist').read_text().splitlines()
 new=P('radio96j.filelist').read_text().splitlines()
 now=j('radio96j.json')
 assert len(old)==len(new)==len(set(new))==1146
 changed=[]
 for p,q in zip(old,new):
  if p==q:
   assert expected[p]==now[q]
  else:
   assert P(p).name.removeprefix('port85-')==P(q).name and expected[p]!=now[q]
   assert q.startswith('/mnt/ios26-build/dada-port96j/changed/')
   assert h(P('changed')/P(q).name)==now[q]
   changed.append(P(q).name)
 assert sorted(changed)==['HakiosBaseband.cpo','hakios_nx789j_modem.o']
 assert h(P('radio96j-kernel'))==now['/mnt/ios26-build/dada-port96j/radio96j-kernel']
 meta=j('verified96j.json')
 assert meta['kernel']==h(P('radio96j-kernel')) and meta['ramdisk']==j(e/'verified96i.json')['ramdisk']
 assert 'PASS SMEM' in P('rx.log').read_text() and 'PASS SMP2P' in P('rx.log').read_text()
 assert "PASS board" in P("board.log").read_text()
 assert 'PASS status' in P('probe.log').read_text()
 assert meta['radio_enabled'] and meta['bounded'] and not meta['complete']
 assert meta['jobs']==j(e/'verified96i.json')['jobs']
 assert 'PASS 160' in P('guard.log').read_text()
 assert P('test.log').read_text().count('PASS')==6
 for slot in 'ab':
  p=meta['payloads'][slot]
  assert h(P('internal')/p['file'])==p['sha256']
  before=j(e/'verified96i.json')['payloads'][slot]['cmd']
  cmd=before
  assert re.sub(r'epoch=\d+','',cmd)==re.sub(r'epoch=\d+','',p['cmd'])
  assert len(p['cmd'])+91<1024
 print('PASS 1144 unchanged, command arguments, kernel, ramdisk, stock jobs and both slots')
 return meta
if __name__=='__main__':
 meta=check()
 s=(e/'boot96i.py').read_text().replace('96i','96j').replace('current-session-i','current-session-j')
 s=s[:s.index("assert sha(kernel)")]+"assert sha(kernel)==ref['kernel']=="+repr(meta['kernel'])+"\nexpected="+repr({k:v['sha256'] for k,v in meta['payloads'].items()})+"\n"+s[s.index("for slot,v"):]
 compile(s,'boot96j.py','exec')
 P('boot96j.py').write_text(s)
