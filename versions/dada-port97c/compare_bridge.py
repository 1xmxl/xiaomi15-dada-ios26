"""Read and compare verified local diagnostic boots. This never starts a device."""
from pathlib import Path as P
import re,json
from audit97c import verify,results,w
from save_progress import b,verify as verify_b
def signals(s):
 def counts(line):
  fields={k:int(v,16 if k in ('channels','ifaces') else 10) for k,v in re.findall(r'(\w+)=(-?[a-f0-9]+)\b',line)}
  if 'channels' in fields:fields['failed_channel_mask']=fields.pop('channels')
  return fields
 def last(pattern):
  rows=re.findall(pattern,s)
  return counts(rows[-1]) if rows else {}
 opens=[counts(line) for line in re.findall(r'D96j opens [a-z0-9_= ]+',s)]
 p=last(r'D97c source=-?\d+ via_link=-?\d+')
 d=last(r'D96j paths preboot=-?\d+ firmware=-?\d+')
 end=last(r'D96i end rounds=\d+ pending=\d+ tx=\d+ rx=\d+ bridge=\d+')
 r=results(s)
 link_ok=r['link_installed'] and p=={'source':0,'via_link':0} and d=={'preboot':0,'firmware':0}
 ctrl=any(row.get('ctrl',0)>0 for row in opens)
 qmux_client=any(row.get('ifaces',0)&0x30 for row in opens)
 two_way=end.get('bridge')==1 and end.get('tx',0)>0 and end.get('rx',0)>0
 return dict(link_ok=link_ok,path=p,lookup=d,process_running=bool(re.search(r'/com\.apple\.CommCenter \[\d+\].*(?:job|service) state: running',s)),phases=[row.get('phase') for row in opens],last_open=opens[-1] if opens else {},ctrl=ctrl,qmux_client=qmux_client,traffic=end,two_way=two_way,registered=r['registered_rounds'],data_confirmed=False)
def compare(root,v,folder,fn):
 a=fn(root,v,folder)
 assert a['diagnostic_complete'] and a['profile'].startswith('bridge-')
 logs=json.loads((folder/'live96.json').read_bytes())['log_sha256']
 s=(folder/max(logs)).read_bytes().decode(errors='replace')
 return dict(profile=a['profile'],last_log_sha256=logs[max(logs)],**signals(s))
if __name__=='__main__':
 old=compare(b,'97b',P((b/'bridge-session-97b.txt').read_text().strip()),verify_b)
 assert old['phases']==[0,1,2,3,4] and old['last_open']['bb']==11 and old['process_running']
 assert not any(old[x] for x in ['link_ok','ctrl','qmux_client','two_way','registered','data_confirmed'])
 s='D97c preboot link installed\nD97c source=0 via_link=0\nD96j paths preboot=0 firmware=0\nD96j opens phase=4 bb=11 ctrl=1 channels=1\nD96i end rounds=3 pending=0 tx=2 rx=5 bridge=1'
 assert signals(s)['link_ok'] and signals(s)['two_way'] and not signals(s)['data_confirmed']
 for k in ['installed','source=0','via_link=0','firmware=0']:
  assert not signals(s.replace(k,'?'))['link_ok']
 for k in ['tx=2','rx=5','bridge=1']:
  assert not signals(s.replace(k,k[:-1]+'0'))['two_way']
 assert signals('D96j opens phase=4 bb=6 ctrl=1 ifaces=1f channels=ff')['qmux_client']
 assert not signals('D96j opens phase=4 bb=6 ctrl=0 ifaces=3 channels=30')['qmux_client']
 print('V97b',old)
 f=w/'current-session-97c.txt'
 if f.exists():
  new=compare(w,'97c',P(f.read_text().strip()),verify)
  print('V97c',new)
  (w/'comparison.json').write_text(json.dumps(dict(V97b=old,V97c=new),indent=2))

