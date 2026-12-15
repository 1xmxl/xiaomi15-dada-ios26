from pathlib import Path as P
import json,re,hashlib,sys
def check_run(path,ver):
 j=lambda f:json.loads(P(f).read_bytes())
 h=lambda f:hashlib.sha256(P(f).read_bytes()).hexdigest()
 folder=P((path/('current-session-'+ver+'.txt')).read_text().strip())
 assert folder.parent.resolve()==path.resolve() and folder.name.startswith('logs-v96'+ver+'-usb-')
 v=j(path/('verified96'+ver+'.json'));a=j(folder/'start.json');l=j(folder/'live96.json')
 slot,=re.findall(r'current-slot:\s*_?([ab])',(folder/'slot.txt').read_text())
 p=v['payloads'][slot]
 assert a['kernel']==v['kernel']==h(path/f'radio96{ver}-kernel')
 assert a['image']==p['sha256']==h(path/'internal'/p['file'])
 logs=l['log_sha256'];assert logs and all(h(folder/f)==sig for f,sig in logs.items())
 s=(folder/max(logs)).read_bytes().decode('utf8','replace')
 out=dict(session=folder.name,slot=slot,device_tested=True,logs=len(logs),usb_errors=len(l['errors']),
  ready_ms=re.findall(r'boot #0 MPSS READY in (\d+) ms',s),bridge='bridge -> modem_ready=1' in s,
  auth=re.findall(r'mpss-l2:\s+(\w+) \(PAS \w+\): PAS_AUTH_AND_RESET rc=0 ans=0x0\b',s),
  shutdown=re.findall(r'mpss-l2:\s+(\w+) \(PAS \w+\): PAS_SHUTDOWN(?: final)? rc=0 ans=0x0\b',s),
  stopped='state=m1_stopped' in s,clean='EFS LUN5 verify (shutdown): CLEAN (0 disk bytes modified) (rc=0)' in s,
  dsm='DSM1/DSM2 unassign->hlos rc=0/0' in s,completed_window='bounded run complete (60 s' in s,
  bridge_stats=re.findall(r'D96j (?:paths|local|opens) [a-zA-Z0-9_= -]+',s),observations=re.findall(r'D96i (?:path|mode|sim|net|invalid|end) [a-zA-Z0-9_= -]+',s))
 print(json.dumps(out,indent=1))
 if ver=='k':(folder/'audit_k.json').write_text(json.dumps(out,indent=2))
 assert 'panic(cpu' not in s and out['stopped'] and out['clean'] and out['dsm']
 assert sorted(out['auth'])==sorted(out['shutdown']) and {'modem','modem_dtb'}<=set(out['auth'])
 if ver=='k':
  st=j(path/'status.json');st.update(out);(path/'status.json').write_text(json.dumps(st,indent=2))
if __name__=='__main__':
 if '--replay' in sys.argv:
  for v in 'fghij': check_run(P('../dada-port96'+v),v)
 else:check_run(P.cwd(),'k')

