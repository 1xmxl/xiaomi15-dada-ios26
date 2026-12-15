from pathlib import Path as P
import json,re,sys,hashlib
from audit97b import verify,w,results
folder=P((w/'registration-session-97b.txt').read_text().strip())
r=verify(w,'97b',folder)
s=sorted(folder.glob('*.log'))[-1].read_bytes().decode(errors='ignore')
assert r['profile']=='registration-a' and r['diagnostic_complete']
assert r['registered_rounds']==[1,2,3] and not r['bridge_traffic']
assert 'D96i end rounds=3 pending=0 tx=0 rx=0 bridge=0' in s
for t in r['rounds'].values():
 assert t['path']['bridge']==0 and t['sim']['usim0']==7 and t['net']['rat']==12
assert re.search(r'NAS SERVING\(IND\): reg=1\(registered\) cs=2 ps=1 rat=NR5G-SA',s)
assert 'DMS pre-shutdown LPM: ACK' in s
assert 'EFS LUN5 verify (shutdown): CLEAN (0 disk bytes modified) (rc=0)' in s
assert len(re.findall(r'PAS_SHUTDOWN(?: final)? rc=0 ans=0x0',s))==3
assert r['logs']==24 and not r['usb_errors']
assert s.count('DMS SET_OPERATING_MODE(ONLINE) sent')==1
p=dict(standalone=True,mode='NR5G-SA',radio_start_ms=r['ready_ms'],ps_attached=True,registered_checks_s=[5,20,50],primary_sim=1,bridge_tested=False,cellular_data_verified=False,voice_verified=False,sms_verified=False,peak_tested=False,shutdown_verified=True,efs_modified_bytes=0,usb_snapshots=r['logs'],usb_errors=r['usb_errors'])
p['touch_polls']=[int(v) for v in re.findall(r'dtouch: so far \d+ messages in (\d+) looks',s)]
p['governor_pairs']=sum(map(int,re.findall(r'D97 trim_ms=\d+ release_ms=\d+ pairs=(\d+)',s)))
p['battery_decicelsius']=list(map(int,re.findall(r'D96 ms=\d+ top=\d+,\d+ batt=(\d+)',s)))
p['log_sha256']=hashlib.sha256(sorted(folder.glob('*.log'))[-1].read_bytes()).hexdigest()
for i in [1,2,3]:
 x=s.replace('D96i sim round=%d'%i,'missing')
 assert i not in results(x)['registered_rounds']
for token in ['EFS LUN5 verify','DSM1/DSM2 unassign','state=m1_online_stopped','PAS_SHUTDOWN final rc=0']:
 assert not results(s.replace(token,'missing'))['shutdown_verified']
P('result97b.json').write_text(json.dumps(p,indent=2))
print(json.dumps(p))


