"""One offline run. No subprocess can be started by this test."""
import contextlib
import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import flow_report as report
import launch_v103_7core as launcher

def fixture():
    lines = []
    step = 0
    actions = ('start home-swipe home-ready '+report.PAIRS+
      ' camera-tap camera-streaming camera-home camera-stopped-home settings-tap settings-front '
      'settings-left settings-right settings-home desktop-returned '+report.PAIRS+' done')
    for action in actions.split():
        gesture = action not in ('start','home-ready','camera-streaming','camera-stopped-home','settings-front','desktop-returned','done')
        if gesture:
            step += 1
        flags = 19 if action in ('camera-streaming','camera-home') else 17
        lines.append(f'flow104c step={step} {action} t={step*500} state={flags}')
        if action == 'camera-home':
            lines.extend(['camera pipeline powered down','stream: stop'])
        if gesture:
            lines += [f'uifirst: pass={step} us=5000',f'uidelta: pass={step} n=8 >12=3 >18=1 >26=0 max=21000']
        if action.startswith('desktop-'):
            lines.append(f'scroll105 pass={step} cb=12 first=3000 gap=8000 work=7000 visible=500 begin=400 delegate=350 library=132 will=270')
    return '\n'.join(lines)


def check_monitor(log, error, stopped, disconnect=False):
    calls = []
    def fake(cmd, **kwargs):
        assert cmd[1:3] == ['-s','xnuloader']
        if cmd[3]=='get_staged':
            Path(cmd[4]).write_text(log)
        else:
            calls.append(cmd[-1])
    ids = [['xnuloader'],['another']] if disconnect else [['xnuloader']]*4
    with TemporaryDirectory() as tmp, patch.object(launcher,'devices',side_effect=ids), \
         patch.object(launcher,'run',fake), patch.object(launcher.time,'sleep'), \
         patch.object(launcher.time,'monotonic',side_effect=[0,32,116]),contextlib.redirect_stdout(io.StringIO()):
        try:
            launcher.monitor_flow(Path(tmp))
        except (RuntimeError,ValueError,TimeoutError) as exc:
            assert error is type(exc),exc
        else:
            assert not error and (Path(tmp)/'flow.csv').exists()
        assert (Path(tmp)/'flow.growth.csv').exists() and (Path(tmp)/'flow.memory.csv').exists()
        assert ',unknown,' in (Path(tmp)/'flow.rings.csv').read_text()
        assert ('stop' in calls)==stopped,calls


with patch.object(launcher.subprocess,'Popen',side_effect=AssertionError('no device access')):
    out = io.StringIO()
    report.growth_report('gpu2-turnip[SpringBoard 9] #0:  | pvtmem: 100663296\n'
                         'gpu2-turnip[cameracaptured 90] #2: BoAlloc 402653184 bytes: 0xe00002bd\n'
                         'gpu-large: pid=90 kb=393216 flags=8 n=1 mapreq=0 fence=0',out)
    assert out.getvalue().splitlines()[1:] == [
        '1,SpringBoard,9,0,pvtmem-request,100663296,',
        '2,cameracaptured,90,2,bo-failure,402653184,0xe00002bd']
    sample = io.StringIO()
    report.ring_report('dadagpu_preempt=1\nTWO RINGS, PREEMPTION ON: ring 0 for backboardd\n'
                       'gpu: preemption, 10 s: 7 triggered, 6 completed, 1 faulted; a switch took 17 us on average, 81 at most; submissions 123 to ring 0, 41 to ring 1\n'
                       'RedwoodGPU: 100 Ring-0 compositor submits synced Ring-1 surfaces (ms=3 fs_ms=100 fs=91/2 skipped=4), 431 us each\n'
                       'gpu: PREEMPTION FAULTED: the switch from ring 1\n'
                       'preemption: no memory for it: one ring, as before\n',sample)
    rows=list(csv.DictReader(io.StringIO(sample.getvalue())))
    assert [r['event'] for r in rows]==['enabled','switch-window','sync-window','fault','fallback']
    assert rows[1]['desktop']=='123' and rows[1]['app']=='41' and rows[1]['faults']=='1'
    assert rows[2]['fullscreen_waits']=='91' and rows[2]['fullscreen_timeouts']=='2' and rows[2]['wait_avg_us']=='431'
    assert all(None not in r and None not in r.values() for r in rows)
    # Manual --logs uses the same driver evidence without launching the UI flow.
    def manual_read(cmd, **kwargs):
        assert cmd[1:3] == ['-s', 'xnuloader']
        if cmd[3]=='get_staged':
            path=Path(cmd[4])
            path.write_text('dadagpu_preempt=1\n' + ('TWO RINGS, PREEMPTION ON: ring 0 for backboardd\n'
                            if path.stem=='boot-08s' else ''))
        else:
            assert cmd[3:]==['oem','log']
    with TemporaryDirectory() as tmp, patch.object(launcher,'devices',return_value=['xnuloader']), \
         patch.object(launcher,'run',manual_read), patch.object(launcher.time,'sleep'):
        launcher.collect_logs(Path(tmp))
        for kind in ('rings','memory','growth'):
            assert len(list(Path(tmp).glob('boot-*.'+kind+'.csv'))) == 7
        assert ',enabled,' in (Path(tmp)/'boot-08s.rings.csv').read_text()
        assert ',unknown,' in (Path(tmp)/'boot-90s.rings.csv').read_text()
    log=fixture()
    for suffix,value in [('', ['132','270']), (' will=270', ['132','']), (' library=132 will=270', ['',''])]:
        rows=report.analyze(log.replace(suffix,''))
        assert all(len(row)==len(report.HEADER) for row in rows)
        assert next(row for row in rows if row[1]=='desktop-left')[-3:-1]==value
    check_monitor(log,None,False)
    check_monitor(log.replace('camera pipeline powered down',''),ValueError,True)
    check_monitor(log.replace('stream: stop',''),ValueError,False,True)
    check_monitor(log.replace('cb=12','cb=0'),ValueError,False)
    check_monitor(log.split('camera-home')[0],TimeoutError,True)
    check_monitor(log.split('camera-home')[0]+'abort t=3600 state=19',RuntimeError,True)
    check_monitor('flow104c step=0 start t=0 state=1\nflow104c step=0 abort t=3 state=17',RuntimeError,False)
    for a,b in [('step=2','step=6'),('desktop-right','desktop-left'),('t=1500','t=0'),
                ('state=19','state=17'),('state=17','state=21'),('settings-front','abort'),
                ('uifirst: pass=4','no sample'),('uidelta: pass=3','missing'),
                ('camera-home','camera-return'),('cb=12','cb=0'),(' done ',' abort ')]:
        try:
            report.report(log.replace(a,b,1),io.StringIO(),trace=True)
        except ValueError:
            pass
        else:
            raise AssertionError(a)
    for path in ('work/c104tap2/t067.log','work/d104live/t067.log'):
        if Path(path).exists():
            report.report(Path(path).read_bytes().decode('utf8','ignore'),io.StringIO())
            print(path,'OK')
print('Offline flow and shutdown handling OK')


assert report.merge_snapshots(['a\nb\nb\nc','b\nb\nc\nd'])=='a\nb\nb\nc\nd'
assert report.merge_snapshots(['a\nb\nc\npar','cut\nb\nc\npartial\nd'])=='a\nb\nc\npartial\nd'
try: report.merge_snapshots(['cmdline: a epoch=1','cmdline: a epoch=2'])
except ValueError: pass
else: raise AssertionError('different boots')
out=io.StringIO()
report.monotonic_report('17:31:00 up_ms=4\n17:30:00 at_us=5000\nflow104c step=2 tap t=6',out)
assert [row[2] for row in list(csv.reader(io.StringIO(out.getvalue())))[1:]]==['4000','5000','6000']
print('PASS ring overlap, torn records, repeated lines, cross-boot rejection, monotonic clock')
