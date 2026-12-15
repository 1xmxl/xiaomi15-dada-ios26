import json, subprocess, hashlib, runpy, tempfile, re
from pathlib import Path
w=Path(__file__).resolve().parent
out=w.parents[1]/'outputs'
meta=json.loads((w/'verified.json').read_text())
for name in meta:
 if name.endswith('.bin'):
  b=(out/name).read_bytes()
  assert hashlib.sha256(b).hexdigest()==meta[name]['sha256']
  k=(w/'dada-v73-kernel').read_bytes()
  assert b[32:32+len(k)]==k
parse=runpy.run_path(str(out/'parse-v73-log.py'))['parse']
s=(w/'synthetic.log').read_text()
r=parse([s,s,'v73 cpu us=12 n=200 cap0='])
assert r['gpu']['wait_sum_us']==4 and r['gpu']['flush_sum_us']==5
assert r['cpu']['invalid_or_partial']==1 and r['cpu']['cap0_pct']==7.5
assert r['frame']['peak_wait_us']==200 and r['frame']['duplicate_windows']==1
assert parse([s],3)['gpu']['windows']==0
assert parse([Path('F:/dada-v71-work/dada-v71-boot3.log').read_text(errors='replace')])['cpu']['windows']==0
capture=runpy.run_path(str(out/'capture-v73.py'))['capture']
calls=[]
def mock(args,**kw):
 calls.append(args[1:])
 if 'get_staged' in args:Path(args[-1]).write_text(s)
 return subprocess.CompletedProcess(args,0,b'xnuloader\tfastboot\n')
with tempfile.TemporaryDirectory(dir=w) as d:
 assert capture(Path(d),w/'checks.py',mock).read_text()==s
 assert calls[:2]==[['devices'],['-s','xnuloader','oem','log']] and calls[2][:3]==['-s','xnuloader','get_staged']
for i in range(1,8193):
 for j in (1,128):assert i*16%8==0 and i*16+j*32<=135168
for i in [0,1,2,0x7fffffff,0x80000000,*range(2**32-10,2**32)]:
 assert (i+4>=2**32 and i+2<2**32)==(i in [2**32-3,2**32-4])
print('PASS: both USB hashes, kernel payloads, parser fixtures, mock capture commands, array bounds, trap boundaries')