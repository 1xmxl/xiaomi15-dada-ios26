from pathlib import Path as P
old='104d70aa857e4943d287f7e19108652aee6222b6676248fc7e5ce20d7a7d30cc'
new='cc85ed1f9fc278afc7803c20a676f9c389d9f1d5a053e82100f275a2523b26c5'
for n in ['check','pack','prepare','audit']:
 s=P('../dada-port97a/'+n+'97a.py').read_text().replace(old,new).replace('97a','97b')
 if n=='check':
  s=s.replace("old=w.parent/'dada-port97'","old=w.parent/'dada-port97a'").replace('radio97.', 'radio97a.').replace('len(changed)==2','len(changed)==3').replace('1144 inputs identical, 2','1143 inputs identical, 3')
  s=s.replace(' for x in changed:assert',""" assert {P(x).name for x in changed}=={'redwood_adsp.o','hakios_nx789j_modem.o','hakios_dada_touch.o'}
 assert all(P(x).name==P(y).name for x,y in zip(inputs,orig))
 for x in changed:assert""")
 if n=='pack':s=s.replace("['D97 trim_ms'", "['D97b handshake','D97b DPM matched','D97b ACV','D97 trim_ms'")
 if n=='audit':
  s=s.replace(' return dict(ready_ms=ms,',r''' acv=re.findall(r'per-client RPMh proxy drop .*?rem=0x([0-9a-fA-F]+)',s)
 started=bool(re.search(r'per-client RPMh proxy voted .*?held=0x3f\b',s))
 clean_proxy=bool(acv) and int(acv[-1],16)==0
 return dict(power_requested=started,proxy_released=clean_proxy,handshake=re.findall(r'D97b handshake [a-z0-9_ =-]+',s),matched_dpm='D97b DPM matched open response' in s,ready_ms=ms,''')
  s=s.replace(" if v=='97b':(f/'audit97b.json')", """ if v=='97b' and key!='daily':
  res['diagnostic_complete']=bool(res['ready_ms'] and res['completed_window'] and res['shutdown_verified'] and res['power_requested'] and res['proxy_released'] and res['matched_dpm'] and not res['ready_timeout'] and len(res['rounds'])==3)
 if v=='97b':(f/'audit97b.json')""")
 P(n+'97b.py').write_text(s)
