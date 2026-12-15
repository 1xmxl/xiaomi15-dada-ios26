"""Only classify signals that are visible in the transport snapshots."""
import json,re
from pathlib import Path as P
def classify(s):
 def rows(pattern):
  return [{k:int(v,16 if k=='opened' else 10) for k,v in re.findall(r'(\w+)=([0-9a-f]+)\b',x)} for x in re.findall(pattern,s)]
 sah=rows(r'D97d sahara [a-z0-9_= ]+')
 starts=rows(r'D97e transport [a-z0-9_= ]+')
 if not sah:return 'no snapshot'
 q=sah[-1]
 if q.get('reads',0)>0:return 'read attempted'
 if not q.get('opens') or not q.get('out'):return 'open or enqueue not confirmed'
 if not starts or starts[-1]['phase']!=q.get('phase'):return 'no matched transport snapshot'
 t=starts[-1]
 if t.get('failed',0):return 'callback send error'
 if t.get('sync') or t.get('other') or t.get('sent')!=2*q['opens'] or t.get('in')!=q['opens'] or t.get('out')!=q['opens']:return 'incomplete directional start evidence'
 return 'sends accepted but no read observed'
if __name__=='__main__':
 d=P('../dada-port97d')
 a=json.loads((d/'bridge.log').read_bytes())
 v='\n'.join(a['sahara'])
 actual=classify(v)
 assert actual=='no matched transport snapshot'
 t='D97e transport phase=4 visible=1 in=16 out=16 other=0 sync=0 sent=32 failed=0 short=16 long=0\n'
 assert classify(t+v)=='sends accepted but no read observed'
 assert classify(t.replace('failed=0','failed=1')+v)=='callback send error'
 assert classify(t.replace('out=16','out=15')+v)=='incomplete directional start evidence'
 assert classify(t.replace('phase=4','phase=3')+v)==actual
 assert classify(t+v.replace('reads=0','reads=1'))=='read attempted'
 print('PASS V97d:',actual,'| synthetic callback failure, incomplete start, no read, phase mismatch and read attempt')

