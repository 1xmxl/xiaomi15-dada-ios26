from pack96k import w,j,stock,sha,P,json,re,shutil
def check():
 v=json.loads((w/'verified96k.json').read_bytes())
 old=json.loads((j/'verified96j.json').read_bytes())
 assert old['kernel']==v['kernel']==sha((j/'radio96j-kernel').read_bytes())=='5fd05535e31f8b3e1ceef121066fc10d1c73959bae34f2cda33aa807dcd41ba6'
 assert v['jobs']==old['jobs'] and v['nodes']==881 and old['nodes']==847
 assert v['bounded'] and v['radio_enabled'] and not v['complete']
 files,digest=stock()
 assert digest==v['bbfw_sha256'] and {k:sha(b) for k,b in files.items()}==v['files']
 assert v['firmware_path']=='/'+(b'redwood'+bytes(41)).hex().upper()+'/usr/local/standalone/firmware/Baseband/Mav25'
 assert set(v['payloads'])=={'a','b'}
 for k,p in v['payloads'].items():
  path=w/'internal'/p['file']
  assert path.stat().st_size<=0xff00000 and p['sha256']==sha(path.read_bytes())
  assert re.sub('epoch=[0-9]+','',old['payloads'][k]['cmd'])==re.sub('epoch=[0-9]+','',p['cmd'])
  assert all(x in p['cmd'].split() for x in ['bb_ipa=1','bb_efs=1','mpss_keep=0','mpss_ssr_max=0','mpss_probe=5'])
 print('PASS V96j kernel, jobs, 27 stock files, loader budget, USB payloads and bounded mode')
 return v
if __name__=='__main__':
 v=check()
 shutil.copyfile(j/'radio96j-kernel',w/'radio96k-kernel')
 s=(j/'boot96j.py').read_text().replace('96j','96k').replace('current-session-j','current-session-k')
 s=s[:s.index('expected=')]+'expected='+repr({k:p['sha256'] for k,p in v['payloads'].items()})+'\n'+s[s.index('for slot,v'):]
 for f,b in [('boot96k.py',s),('collect96k.py',(j/'collect96j.py').read_text().replace('96j','96k').replace('session-j','session-k')),('audit_k.py',(j/'audit_j.py').read_text().replace("ver=='j'","ver=='k'").replace('audit_j.json','audit_k.json').replace("P.cwd(),'j'","P.cwd(),'k'").replace("in 'fghi'","in 'fghij'"))]:
  compile(b,f,'exec');(w/f).write_text(b)
 if not (w/'status.json').exists():
  (w/'status.json').write_text(json.dumps(dict(v,version='V96k',revision='V96j',radio_enabled=False),indent=2))

