import json,hashlib,re
from pathlib import Path
w=Path(__file__).resolve().parent
d=Path((w/'current-session.txt').read_text().strip())
rec=json.loads((d/'start.json').read_bytes())
e=json.loads((w/'audit84.json').read_bytes())
name=Path(rec['payload']).name
assert rec['image']==e['images'][name]['sha256'] and rec['kernel']==e['images'][name]['kernel']
assert (d/'run.txt').read_text().strip().startswith('OKAY')
results={}
for ver,root in [(67,Path('F:/dada-v67-work')),(76,Path('F:/dada-v76-work')),(80,Path('F:/dada-v80-work')),(83,Path('F:/dada-port83')),(84,w)]:
 fs=sorted(root.glob('logs-v*/*.log')) if ver!=67 else [root/'dada-v67-gb5-live.log']
 if ver==84:fs=sorted(d.glob('*.log'))
 rows={};checks=set();timeouts=set();samples=[];observed=[]
 for f in fs:
  s=f.read_bytes().decode('utf8','replace')
  for n,us,latch,pipe in re.findall(r'(\d+) frames shown \([^\n)]*\), (\d+) us avg \(latch (\d+) us, pipe_wait (\d+)',s):
   rows[int(n)]=[int(us),int(latch),int(pipe)]
  checks.update(re.findall(r'dcs: check [^\n\r]+',s))
  timeouts.update(re.findall(r'waiting for a scanout flip timed out \(\d+\)',s))
  if ver==84 and 'resting Dynamic Island mask 376x110 at 415,42' in s:observed.append(f.name)
  if ver==84:samples.append([f.name,hashlib.sha256(f.read_bytes()).hexdigest()])
 stale=re.findall(r'(\d+) swaps came before the GPU work of their surface, (\d+) of them shown without it',s)
 results[ver]=dict(files=len(fs),show_us_latch_us_pipe_wait_us=rows,checks=sorted(checks),timeouts=sorted(timeouts),last_snapshot_stale_pairs=stale,mask_seen=observed,hashes=samples)
 print(ver,len(fs),rows.get(2401),list(rows.items())[-1:],len(checks),len(timeouts),[x for x in stale if x[1]!='0'][-5:])
e.update(device_tested=True,tested_image=name,session=d.name,logs=results)
(w/'device84.json').write_text(json.dumps(e,indent=2))

