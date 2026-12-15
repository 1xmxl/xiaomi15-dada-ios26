from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
import json,tempfile
out=Path('F:/dada-v76-out')
cap=run_path(str(out/'capture-v76.py'))
parse=run_path(str(out/'parse-v76-log.py'))
logdir=Path('F:/dada-v74-work/logs-v74-20261212-182843')
fs=sorted(logdir.glob('*.log'))
src=[f.read_bytes().decode('utf8','replace') for f in fs]
rows=parse['timeline'](src)
ncore=sum('cores' in r for r in rows)
print('timeline',len(rows),ncore)
assert len(rows)==499 and ncore>=490
assert parse['timeline'](src[::-1])==rows
assert parse['timeline'](src+src)==rows
assert all(a['us']<b['us'] for a,b in zip(rows,rows[1:]))
extra=f"v75 dispatch us={rows[0]['us']} n=200 prime=30 perf=20 hint=9 perf_only=20 both_hot=2\n"
assert parse['timeline'](src+[extra])[0]['prime_choices']==30
with tempfile.TemporaryDirectory(dir="tmp") as td:
    folder=Path(td)
    fb=folder/'fake.exe'
    fb.touch()
    calls=[]
    def fake(cmd,**kwargs):
        assert cmd[0]==str(fb)
        calls.append(cmd[1:])
        if cmd[1:]==['devices']:return SimpleNamespace(stdout=b'xnuloader\tfastboot\n')
        if cmd[1:]==['-s','xnuloader','oem','log']:return SimpleNamespace(stdout=b'')
        assert cmd[1:4]==['-s','xnuloader','get_staged']
        Path(cmd[4]).write_bytes(fs[-1].read_bytes())
        return SimpleNamespace(stdout=b'')
    for _ in range(2):cap['capture'](folder,fb,fake)
    assert len(calls)==6 and len(list(folder.glob('*.log')))==2
    cap['save'](folder,parse)
    assert json.loads((folder/'summary.json').read_text())['cpu']['duplicate_windows']>0
    assert len(json.loads((folder/'timeline.json').read_text()))>0
    assert json.loads((folder/'events.json').read_text())==parse['diagnostics']([src[-1]])
    for resp in [b'',b'other\tfastboot',b'xnuloader\tfastboot\nxnuloader\tfastboot\n']:
        try:cap['capture'](folder,fb,lambda cmd,**k:SimpleNamespace(stdout=resp))
        except RuntimeError:pass
        else:raise AssertionError('unsafe USB target')
print('offline only: device selection, exact log-only calls, partial file rename, dedup, summary, timeline and events passed')
