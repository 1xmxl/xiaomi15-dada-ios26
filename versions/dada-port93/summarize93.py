from pathlib import Path as P
import re,hashlib,json
d=P(P('current-session.txt').read_text(encoding='utf-8-sig').strip())
files=sorted(d.glob('*.log')); data={}
pat=r"dcpu: governor: cpu (\d+) kHz \(level (\d+)/(\d+), busiest \d+%\) prime (\d+) kHz \(level (\d+)/(\d+), busiest \d+%\); GPU (\d+) MHz \(cap (\d+) MHz, busiest (\d+)%\); hottest ([\d.]+) C \(sensor \d+\), the GPU's (\d+) C"
t='';w={};probe={}
for f in files:
 b=f.read_bytes(); data[f.name]=hashlib.sha256(b).hexdigest();s=b.decode(errors='replace')
 for m in re.finditer(pat,s):w.setdefault(m.group(0),(f.stem[:6],*m.groups()))
 for m in re.finditer(r'D93 p=(\d+) cpu=(\d+) prime=(\d+) gpu=(\d+) cap=(\d+) busy=(\d+) bridge=(\d+) ib=(\w+) pairs=(\d+) fail=(\d+)\b',s):probe.setdefault(m.group(0),(f.stem[:6],*m.groups()))
 t+=s+'\n'
print(len(files),len(w),len(probe))
print([(x[0],x[7],x[8],x[9],x[10],x[11]) for x in w.values() if x[0]>='120620' or float(x[10])>100])
print(max(float(x[10]) for x in w.values()),max(int(x[-1]) for x in probe.values()))
print(sorted(set(re.findall(r'D93 panel_busy=\d+|D93 gpu_client=\d+|\d+ frames flipped \(\d+ zero-copy, \d+ not taken within 40 ms\)|panic\(cpu|waiting for a scanout flip timed out|zero-copy splash slot \d|redwood-metal-primer: done ok|the GPU is not done with surface',t))))
print([(round((v/b-1)*100,1),round(v/r*100,1)) for v,b,r in [(1816,1616,2071),(6338,5206,7375),(19153,12980,19905)]])
(d/'live93.json').write_text(json.dumps(dict(log_sha256=data,reported_scores=[1816,6338,19153],distinct_governor=list(w.values()),distinct_probes=list(probe.values()),note='First snapshot containing each distinct line. Rolling logs overlap. Times are host filename prefixes.'),indent=1))
