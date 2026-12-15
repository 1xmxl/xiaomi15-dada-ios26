"""Offline log validation. Never infer cellular data or charging power from registration alone."""
import hashlib,json,sys,re
from pathlib import Path as P
w=P(__file__).resolve().parent
def read(p):return json.loads(p.read_bytes())
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def results(s):
 rows={}
 for typ,r,body in re.findall(r'D96i (path|mode|sim|net) round=(\d+) ([a-zA-Z0-9_= -]+)',s):
  fields=dict(re.findall(r'(\w+)=(-?\d+)\b',body))
  rows.setdefault(int(r),{})[typ]={k:int(v) for k,v in fields.items()}
 ready=[]
 for r,t in rows.items():
  a,b,c,d=[t.get(k,{}) for k in ('path','mode','sim','net')]
  if a.get('sent')==7 and a.get('ipa')==a.get('dpm')==1 and b.get('op')==0 and c.get('primary')==7 and d.get('reg')==1 and d.get('ps')==1:
   ready.append(r)
 clean='EFS LUN5 verify (shutdown): CLEAN (0 disk bytes modified) (rc=0)' in s
 auth,stop=[sorted(re.findall(r'mpss-l2:\s+(\w+) \(PAS \w+\): '+op+r' rc=0 ans=0x0\b',s)) for op in ('PAS_AUTH_AND_RESET','PAS_SHUTDOWN(?: final)?')]
 ok=clean and 'DSM1/DSM2 unassign->hlos rc=0/0' in s and auth==stop and 'modem' in auth and 'modem_dtb' in auth and bool(re.search('state=m1_(?:online_)?stopped',s))
 ms=[int(v) for v in re.findall(r'boot #0 MPSS READY in (\d+) ms',s)]
 timeout='boot #0 MPSS READY timeout' in s
 full='bounded run complete (60 s' in s
 acv=re.findall(r'per-client RPMh proxy drop .*?rem=0x([0-9a-fA-F]+)',s)
 started=bool(re.search(r'per-client RPMh proxy voted .*?held=0x3f\b',s))
 clean_proxy=bool(acv) and int(acv[-1],16)==0
 return dict(primary_status=re.findall(r'D97i status [a-z0-9_= -]+',s),policy=re.findall(r'D97h policy [a-z0-9_= ]+',s),reset_events=len(re.findall(r'passive DMS op_mode .*? -> 4\(RESETTING\)',s)),discovery=re.findall(r'D97g qmux [a-z0-9_= ]+',s),exchange=re.findall(r'D97f exchange [a-z0-9_= ]+',s),transport=re.findall(r'D97e transport [a-z0-9_= ]+',s),sahara=re.findall(r'D97d sahara [a-z0-9_= ]+',s),link_installed='D97c preboot link installed' in s,source_visible='D97c source=0 ' in s,opens=re.findall(r'D96j opens [a-z0-9_= ]+',s),power_requested=started,proxy_released=clean_proxy,handshake=re.findall(r'D97b handshake [a-z0-9_ =-]+',s),matched_dpm='D97b DPM matched open response' in s,ready_ms=ms,ready_timeout=timeout,completed_window=full,registration_tested=bool(rows),rounds=rows,registered_rounds=ready,shutdown_verified=ok,firmware_visible='D96j paths preboot=0 firmware=0' in s,bridge_traffic=bool(re.search(r'D96i end rounds=3 pending=0 tx=[1-9]\d* rx=[1-9]\d*',s)),panic='panic(cpu' in s,cellular_data_confirmed=False,governor=re.findall(r'D97 trim_ms=[a-z0-9_,= ]+',s))
def verify(root,v,folder=None):
 f=folder or P((root/('current-session-'+v+'.txt')).read_text().strip())
 assert f.parent.resolve()==root.resolve() and f.name.startswith('logs-v'+('97i' if v=='97i' else '96'+v)+'-usb-')
 start=read(f/'start.json')
 meta=read(root/('verified'+('97i' if v=='97i' else '96'+v)+'.json'))
 sl,=re.findall(r'current-slot:\s*_?([ab])',(f/'slot.txt').read_text())
 key=sl if v!='97i' else ('daily' if start['profile']=='daily' else start['profile']+'-'+sl)
 p=meta['payloads'][key]
 assert start['image']==p['sha256']==h(root/'internal'/p['file'])
 assert start['kernel']==meta['kernel'] and start['loader']==h(root/'internal/dada92-usb.img')
 l=read(f/'live96.json');logs=l['log_sha256']
 assert logs and all(P(n).name==n and h(f/n)==digest for n,digest in logs.items())
 s=(f/max(logs)).read_bytes().decode(errors='replace')
 res=results(s)
 res.update(profile=key,logs=len(logs),usb_errors=len(l['errors']))
 assert not res['panic'] and (key=='daily' or res['shutdown_verified'])
 if v=='97i' and key!='daily':
  res['diagnostic_complete']=bool(res['ready_ms'] and res['completed_window'] and res['shutdown_verified'] and res['power_requested'] and res['proxy_released'] and res['matched_dpm'] and not res['ready_timeout'] and len(res['rounds'])==3)
 if v=='97i':(f/'audit97i.json').write_text(json.dumps(res,indent=2))
 return res
if __name__=='__main__':
 if sys.argv[1:]==['--replay']:
  for c in 'ij':
   r=verify(w.parent/('dada-port96'+c),c)
   assert r['completed_window'] and r['ready_ms'] and not r['ready_timeout']
   assert not r['registered_rounds'] and len(r['rounds'])==3 and not r['bridge_traffic']
   print('PASS V96'+c,'verified snapshots',r['logs'],'no registration')
  sample='D96i path round=2 sent=7 ipa=1 dpm=1\nD96i mode round=2 op=0\nD96i sim round=2 primary=7\nD96i net round=2 reg=1 ps=1'
  assert results(sample)['registered_rounds']==[2] and not results(sample.replace('net round=2','net round=1'))['registered_rounds']
  assert not results(sample)['cellular_data_confirmed']
  print('PASS synthetic same-round check, no data-service inference')
 else:print(json.dumps(verify(w,'97i'),indent=2))


