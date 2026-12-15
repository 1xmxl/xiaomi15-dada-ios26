from pathlib import Path as P
import json,runpy,tempfile,shutil,re
base=P('../dada-port93')
logs=P((base/'current-session.txt').read_text(encoding='utf-8-sig').strip())
source=(base/'capture93.py').read_text(encoding='utf-8').replace('dada-port93','dada-port94').replace('logs-v93-', 'logs-v94-')
source=source.replace('    result={"events"', '''    from parse94 import parse
    raw="\\n".join(texts)
    decoded=parse(raw,'D94S ' in raw or 'sched' in folder.name)
    result={"cpu94":decoded,"events"''')
source=source.replace('    folder=Path((work/"current-session.txt").read_text(encoding="utf-8-sig").strip())','''    folder=work/("logs-v94-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))''').replace('    folder.mkdir(parents=True,exist_ok=True)','    folder.mkdir(parents=True,exist_ok=False)')
P('capture94.py').write_text(source,encoding='utf-8')
shutil.copy2(base/'parse-v80-log.py','parse-v80-log.py')
save=runpy.run_path('capture94.py')['save']
helpers=runpy.run_path('parse-v80-log.py')
snap=sorted(logs.glob('*.log'))
assert len(snap)==45
with tempfile.TemporaryDirectory(dir='tmp') as t:
 t=P(t)
 for f in snap:shutil.copy2(f,t/f.name)
 save(t,helpers)
 read=lambda:json.loads((t/'cpu94.json').read_bytes())
 assert not read()['windows']
 s=P('gcc.samples').read_text()
 for i in range(2):
  (t/('test%d.log'%i)).write_text(s)
 save(t,helpers)
 assert len(read()['windows'])==2 and read()['duplicates']==18
 print('PASS offline 45 V93 snapshots and two simulated V94 scheduler snapshots')
text=(logs/'120559-646467.log').read_text(encoding='utf-8',errors='replace')
groups=re.split('dcpu: governor: each CPU busy % over ',text)
for label,part in [('lower_parallel',groups[5:9]),('higher_parallel',groups[9:15])]:
 vals=[tuple(map(int,m)) for x in part for m in re.findall(r'dcpu: D93 p=2 cpu=(\d+) prime=(\d+).*?fail=(\d+)',x)]
 from collections import Counter
 print(label,'point samples',len(vals),'Prime kHz',dict(Counter(p for c,p,f in vals)),'max ddr failures',max(f for c,p,f in vals))

