from pathlib import Path as P
import hashlib,json,re,sys
def audit(path,version):
 h=lambda p:hashlib.sha256(P(p).read_bytes()).hexdigest()
 j=lambda p:json.loads(P(p).read_bytes())
 d=P((path/f'current-session-{version}.txt').read_text().strip())
 assert d.parent.resolve()==path.resolve() and d.name.startswith(f'logs-v96{version}-usb-')
 v=j(path/f'verified96{version}.json')
 a=j(d/'start.json');l=j(d/'live96.json')
 slot,=re.findall(r'current-slot:\s*_?([ab])',(d/'slot.txt').read_text())
 p=v['payloads'][slot]
 assert a['kernel']==v['kernel']==h(path/f'radio96{version}-kernel')
 assert a['image']==p['sha256']==h(path/'internal'/p['file'])
 logs=l['log_sha256']
 assert logs and all(h(d/f)==sig for f,sig in logs.items())
 s=(d/max(logs)).read_bytes().decode('utf8','replace')
 assert 'panic(cpu' not in s
 out=dict(session=d.name,slot=slot,logs=len(logs),usb_errors=len(l['errors']),device_tested=True,
  auth=s.count('PAS_AUTH_AND_RESET rc=0 ans=0x0'),shutdown=len(re.findall(r'mpss-l2:\s+(?:modem|modem_dtb) \(PAS 0x(?:4|26)\): PAS_SHUTDOWN(?: final)? rc=0 ans=0x0\b',s)),
  stopped='state=m1_stopped' in s,clean='EFS LUN5 verify (shutdown): CLEAN (0 disk bytes modified) (rc=0)' in s,
  dsm='DSM1/DSM2 unassign->hlos rc=0/0' in s,
  directory=re.findall(r'D96h directory (\S+) size=(\d+) count=(\d+) free=(\d+) mask=(0x[0-9a-f]+)',s),
  rx=re.findall(r'D96g rx ms=(\d+) status=(\d+) bytes=(\d+)',s),
  ready_ms=re.findall(r'boot #0 MPSS READY in (\d+) ms',s),timeout='MPSS READY timeout' in s,
  bridge='bridge -> modem_ready=1' in s)
 print(json.dumps(out,indent=1))
 assert out['auth']==out['shutdown']==2 and out['clean'] and out['dsm'] and out['stopped']
 assert bool(out['ready_ms'])!=out['timeout']
 if version=='h':
  assert out['directory'] and 'MC0=1(4096) SH0=1(4096)' in s
  assert 'bounded run complete (60 s' in s and 'SSCTL graceful shutdown: ACK' in s
  assert 'modem (PAS 0x4): PAS_SHUTDOWN final rc=0 ans=0x0' in s and 'modem_dtb (PAS 0x26): PAS_SHUTDOWN rc=0 ans=0x0' in s
  out.update(ipa=False,sim_verified=False,network_verified=False,uptime_window=60)
  status=j(path/'status.json')
  status.update(out);(path/'status.json').write_text(json.dumps(status,indent=2))
  (d/'audit.json').write_text(json.dumps(out,indent=2))
 return out
if __name__=='__main__':
 if sys.argv[1:]==['--replay']:audit(P('../dada-port96g'),'g')
 else:audit(P.cwd(),'h')
