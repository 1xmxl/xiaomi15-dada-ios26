from pathlib import Path
from runpy import run_path
m=run_path('F:/dada-v76-out/parse-v76-log.py')
parse,diagnostics,EXTRA=(m[n] for n in ['parse','diagnostics','EXTRA'])
import json,runpy
text="""v75 spans us=20 n=10 b0=1 b1=2 b2=1 b3=0 b4=1 b5=2 b6=3 make_us=65
v75 sync us=20 waits=3 checks=4 slow=1 refused=0 stale=0 peak_us=6000 total_us=7010 retry_park=25
v75 polls us=20 probe_expired=65 short_expired=25 retry_expired=23 recheck=3 reject=1
v75 scan us=20 flips=600 repeat=2 same_at_ack=120 timeout=1 panel_busy=1 tracking=1
dcpu: v75 dispatch us=12 n=200 prime=100 perf=300 hint=6 perf_only=20 both_hot=21
dcpu: v75 dispatch us=21 n=200 prime=150 perf=360 hint=9 perf_only=10 both_hot=27
v75 bypid us=22 pid 44 100 ms/2 pid 72 201 ms/4
v75 bypid us=28 pid 44 5 ms/1
v75 DAG functions=9 scripts=3
v75 producer blocked count=1 waited_us=250000
"""
x=parse([text,text])
assert x['spans']['samples']==10 and x['sync']['waits']==3 and x['sync']['retry_park']==25
assert x['polls']['retry_expired']==23 and x['scan75']['latest_since_boot']['same_at_ack']==120
assert x['dispatch']['delta_between_first_last']==dict(prime=50,perf=60,hint=3)
assert x['dispatch']['samples']==400 and x['bypid']['processes']['44']==dict(span_ms=105,count=3)
assert parse([text],13,21)['dispatch']['delta_between_first_last'] is None and not parse([text],13,21)['bypid']['windows']
assert len(diagnostics([text,text]))==2
assert parse([text.replace('b6=3','b6=8')])['spans']['invalid_or_partial']==1
for token,bad in [('prime=150','prime=149'),('pid 44 5 ms','pid 44 6 ms')]:
 try:parse([text,text.replace(token,bad)])
 except ValueError:pass
 else:raise AssertionError('conflict undetected')
try:parse([text.replace('prime=150','prime=98')])
except ValueError:pass
else:raise AssertionError('reset undetected')
assert parse(['v75 polls us=1 '])['polls']['invalid_or_partial']==1
print('synthetic windows, duplicate, conflict, counter reset, partial and range checks OK')
p=Path('F:/dada-v74-work/logs-v74-20261212-182843')
texts=[f.read_bytes().decode('utf-8','replace') for f in p.glob('*.log')]
old=runpy.run_path('F:/dada-v74-out/parse-v74-log.py')['parse'](texts)
report=parse(texts)
assert all(report[k]==v for k,v in old.items())
assert all(report[k]['windows']==0 for k in [*EXTRA,'bypid'])
print('real log replay',len(texts),'snapshots,',report['cpu']['windows'],'CPU windows, unchanged v74 counts, zero new windows')
gb=parse(texts,603000000,657000000)
assert gb['gpu']['timed_out']==17437 and gb['gpu']['submissions']==3679
print('GB5 slice',gb['gpu']['submissions'],'submissions,',gb['gpu']['timed_out'],'expired waits')
Path('replay76.json').write_text(json.dumps({'v74':report,'gb5':gb},indent=2))
