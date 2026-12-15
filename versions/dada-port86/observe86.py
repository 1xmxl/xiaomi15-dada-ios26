from pathlib import Path
import hashlib, json, re
d=Path(Path('current-session.txt').read_text().strip())
rec=json.loads((d/'start.json').read_bytes())
meta=json.loads(Path('verified86.json').read_bytes())['images'][Path(rec['payload']).name]
assert rec['image']==meta['sha256'] and rec['kernel']==meta['kernel']
assert (d/'run.txt').read_text().strip().startswith('OKAY')
p=r"governor: cpu (\d+) kHz \(level (\d+)/(\d+), busiest (\d+)%\) prime (\d+) kHz \(level (\d+)/(\d+), busiest (\d+)%\); GPU (\d+) MHz \(cap (\d+) MHz, busiest (\d+)%\); hottest ([\d.]+) C \(sensor (\d+)\), the GPU's (\d+)"
rows=[];prev=[];hashes={};events=set();display={};frames={};island=False
for file in sorted(d.glob('*.log')):
 raw=file.read_bytes();hashes[file.name]=hashlib.sha256(raw).hexdigest()
 s=raw.decode('utf8','replace')
 island|='resting Dynamic Island mask 376x110 at 415,30' in s
 matches=re.findall(p,s)
 overlap=max([n for n in range(1,min(len(prev),len(matches))+1) if prev[-n:]==matches[:n]]+[0])
 rows.extend([[file.name]+[float(i) if '.' in i else int(i) for i in item] for item in matches[overlap:]])
 if matches:prev=matches
 events.update(re.findall(r'(?:hakios: crash Geekbench|panic\(cpu|v74 retire retries=|waiting for a scanout flip timed out|the GPU is not done with surface|[1-9]\d* faulted; a switch)[^\r\n]{0,105}',s))
 for n,us,latch,pipe in re.findall(r'(\d+) frames shown \([^\n)]*\), (\d+) us avg \(latch (\d+) us, pipe_wait (\d+)',s):
  display[int(n)]=[int(us),int(latch),int(pipe)]
 for window in re.findall(r'from one frame to the next: ([^\n]*?95 in 100 under \d+ ms)',s):frames.setdefault(window,file.name)
report=dict(start=rec,logs=hashes,fields='first_snapshot cpu_khz cpu_level cpu_cap cpu_peak_busy prime_khz prime_level prime_cap prime_peak_busy gpu_mhz gpu_cap_mhz gpu_peak_busy hottest_c sensor gpu_c'.split(),observations=rows,island_415_30=island,display=display,frame_intervals=frames,diagnostic_matches=sorted(events),user_feedback='控制中心仍卡，无基带，闪屏减少仍偶发，其他没啥问题',GB5_Metal=12980,GB5_single=1616,GB5_multi=5206,device_tested=True)
(d/'observed86.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(len(hashes),len(rows), 'mask',island,'display',list(display.items())[-1:],'diagnostics',sorted(events)[:3])
for row in rows[-6:]:print(row[0][:6],row[1],row[3],row[5],row[7],row[9:13])


