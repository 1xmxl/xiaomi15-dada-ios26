from pathlib import Path as P
import json,re,sys
from datetime import datetime
sys.path.insert(0,'../dada-port97d')
from audit97d import verify
root=P('../dada-port97d').resolve()
f=P((root/'current-session-97d.txt').read_text().strip())
a=verify(root,'97d',f)
assert a['diagnostic_complete'] and len(a['sahara'])==5 and a['shutdown_verified']
files=sorted(json.loads((f/'live96.json').read_bytes())['log_sha256'])
def first(key):
 return next(i for i,n in enumerate(files) if key in (f/n).read_bytes())
i=first(b'CommCenter [17]')
j=first(b'D97d sahara phase=0')
def time(k):return datetime.strptime(files[k],'%H%M%S-%f.log')
assert 0<i<j and first(b'D96f bridge services=')==i
delta=(time(j+1)-time(i-1)).total_seconds()
elapsed=(time(j+1)-time(0)).total_seconds()
print('First USB sample to sample after phase 0',elapsed,'s')
print('Previous capture before services through next capture after phase 0',delta,'s')
print('16 sequential 5 second waits require 80 s. Given the observed service window, this cannot explain all attempts if serial. Partial or overlapping failures remain possible.')
assert 0<delta<80 and delta<elapsed
assert all(b'prepareRemoteData' not in (f/n).read_bytes() and b'th::init' not in (f/n).read_bytes() for n in files)
print('No direct prepareRemoteData or th::init result in verified V97d snapshots.')


