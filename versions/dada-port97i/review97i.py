"""Offline summary only. A completed exchange does not imply a data connection."""
from pathlib import Path as P
import json,re,sys
from audit97i import results,verify,w
def classify(s):
 a=results(s)
 def rows(pattern):
  lines=re.findall(pattern,s)
  return {int(k):{x:int(v,16 if x=='opened' else 10) for x,v in re.findall(r'(\w+)=([0-9a-f]+)\b',rest)} for k,rest in lines}
 discovery=rows(r'D97g qmux phase=(\d+) ([a-z0-9_= ]+)')
 transfer=rows(r'D97f exchange phase=(\d+) ([a-z0-9_= ]+)')
 sahara=rows(r'D97d sahara phase=(\d+) ([a-z0-9_= ]+)')
 local=rows(r'D96j local phase=(\d+) ([a-z0-9_= ]+)')
 complete=[];mux=[];connected=[];early=[]
 for i,t in sorted(transfer.items()):
  h=sahara.get(i,{})
  q=local.get(i,{})
  if not (h.get('reads',0)>0 and h.get('pops',0)>0 and h.get('writes',0)>0 and t.get('done',0)>0 and t.get('chunks',0)>=t['done'] and t.get('requests',0)>=t['chunks'] and t.get('left')==0):continue
  complete.append(i)
  if q.get('ready')==0 and q.get('ctl_reqs',0)>0:early.append(i)
  if h.get('opened',0)&48 and q.get('ctl_reqs',0)>0 and q.get('clients',0)>0:
   mux.append(i)
   if q.get('ready')==1 and q.get('servers',0)>0 and q.get('bootstage')==2:connected.append(i)
 allocation=[i for i in connected if discovery.get(i,{}).get('matched')==1 and discovery[i].get('remote',0)>0 and discovery[i].get('assigned',0)>0]
 routed=[i for i in allocation if discovery[i].get('route',0)>0 and discovery[i].get('forwarded',0)&discovery[i]['assigned']]
 policy=rows(r'D97h policy phase=(\d+) ([a-z0-9_= ]+)')
 primary=rows(r'D97i status phase=(\d+) ([a-z0-9_= -]+)')
 ack=[k for k,r in primary.items() if r.get('enabled')==r.get('attempted')==r.get('response')==1 and r.get('result')==r.get('error')==0]
 return dict(primary_ack=ack,policy=policy,reset_events=a['reset_events'],core_allocated=allocation,core_routed=routed,handshake_observed=complete,control_before_ready=early,qmux_clients_observed=mux,clients_while_ready=connected,forwarding_seen=a['bridge_traffic'],registration_samples=a['registered_rounds'],shutdown_verified=a['shutdown_verified'],cellular_data_confirmed=False)
def tests():
 b=w.parent/'dada-port97d'
 d=P((b/'current-session-97d.txt').read_text().strip())
 logs=json.loads((d/'live96.json').read_bytes())['log_sha256']
 old=(d/max(logs)).read_bytes().decode(errors='replace')
 assert not classify(old)['handshake_observed'] and classify(old)['shutdown_verified']
 s='D97d sahara phase=1 opened=33 reads=4 pops=4 writes=3\nD97f exchange phase=1 requests=1 left=0 chunks=1 done=1 errors=0\nD96j local phase=1 ready=1 bootstage=2 servers=55 clients=6 ctl_reqs=9\n'
 r=classify(s)
 assert r['clients_while_ready']==[1] and not r['cellular_data_confirmed'] and not r['registration_samples']
 for token in ['pops=4','done=1','requests=1','chunks=1','left=0','writes=3','reads=4','clients=6','ctl_reqs=9','servers=55','ready=1','opened=33','bootstage=2']:
  assert not classify(s.replace(token,'missing'))['clients_while_ready']
 assert not classify(s.replace('exchange phase=1','exchange phase=0'))['handshake_observed']
 early=classify(s.replace('ready=1','ready=0').replace('servers=55','servers=0').replace('clients=6','clients=0'))
 assert early['control_before_ready']==[1] and not early['clients_while_ready']
 assert not classify(s.replace('opened=33','opened=3'))['qmux_clients_observed']
 d='D97g qmux phase=1 matched=1 blocked=0 bad_svc=0 remote=3 route=1 assigned=7 forwarded=2\n'
 assert classify(s+d)['core_routed']==[1] and not classify(s+d)['forwarding_seen']
 for a,bad in [('matched=1','matched=0'),('remote=3','remote=0'),('route=1','route=0'),('forwarded=2','forwarded=8'),('phase=1','phase=2')]:
  assert not classify(s+d.replace(a,bad))['core_routed']
 f=w.parent/'dada-port97f'
 f=P((f/'current-session-97f.txt').read_text().strip())
 x=classify((f/max(json.loads((f/'live96.json').read_bytes())['log_sha256'])).read_bytes().decode(errors='replace'))
 assert x['control_before_ready']==[0] and x['clients_while_ready']==[1,2,3,4] and not x['core_allocated'] and not x['forwarding_seen']
 g=w.parent/'dada-port97g'
 g=P((g/'current-session-97g.txt').read_text().strip())
 prev=classify((g/max(json.loads((g/'live96.json').read_bytes())['log_sha256'])).read_bytes().decode(errors='replace'))
 assert prev['reset_events']==1 and not prev['policy'] and prev['forwarding_seen'] and not prev['registration_samples']
 assert classify(s+'D97h policy phase=4 prov=1 slot=2 attach=3 reset=1\n')['policy'][4]['slot']==2
 h=w.parent/'dada-port97h'
 h=P((h/'current-session-97h.txt').read_text().strip())
 ph=classify((h/max(json.loads((h/'live96.json').read_bytes())['log_sha256'])).read_bytes().decode(errors='replace'))
 assert ph['policy'][4]['map']==10 and ph['reset_events']==1 and not ph['primary_ack'] and not ph['registration_samples']
 st='D97i status phase=3 enabled=1 primary=1 reads=1 attempted=1 response=1 result=0 error=0 gate=0\n'
 assert classify(st)['primary_ack']==[3] and not classify(st)['registration_samples']
 for k in ('response=1','enabled=1','attempted=1','result=0','error=0'):
  assert not classify(st.replace(k,k[:-1]+'-1'))['primary_ack']
 print('PASS V97h no activation, V97i one-shot acknowledgment distinct from registration')
 print('PASS V97g reset, traffic without registration and synthetic V97i policy')
 print('PASS V97f early control, V97i core allocation and routing distinct from physical traffic and registration')
 print('PASS V97d negative control, synthetic positive, 13 missing fields, phase mismatch, control before readiness, no QMUX, no inferred data session')
if __name__=='__main__':
 tests()
 if sys.argv[1:]==['--review']:
  a=verify(w,'97i')
  assert a['diagnostic_complete'] and a['profile'].startswith('bridge-')
  f=P((w/'current-session-97i.txt').read_text().strip())
  logs=json.loads((f/'live96.json').read_bytes())['log_sha256']
  summary=classify((f/max(logs)).read_bytes().decode(errors='replace'))
  (f/'stages.json').write_text(json.dumps(summary,indent=2))
  print(summary)

