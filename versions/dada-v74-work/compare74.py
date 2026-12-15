"""Cross-check Xiaomi 15 7-core v73/v74 snapshots from a single boot per directory."""
from pathlib import Path
import json, runpy

root=Path(__file__).resolve().parent
out=root.parent/'dada-v74-out'
p=runpy.run_path(str(out/'parse-v74-log.py'))['parse']
d74=root/'logs-v74-20261212-182843'
result=json.loads((out/'v74-on-device.json').read_text(encoding='utf-8'))
base=json.loads((out/'v73-baseline.json').read_text(encoding='utf-8'))
report={'description':'Approximate windows by boot clock. No subtest markers. One run per build. The numeric threshold only aligns activity for a sensitivity check.',
        'scores':result['scores'],'GB5_Metal':{},'GB5_CPU':{}}
for i,key in enumerate(['GB5-single','GB5-multi','GB5-Metal','GB6-single','GB6-multi']):
    rec=report['scores'][key]
    assert rec['v73']==(base['user_scores']['GB5']+base['user_scores']['GB6'])[i]
    assert rec['pct']==round((rec['v74']/rec['v73']-1)*100,2)
for v,folder,timeline,search,cpu in [('v73',root/'logs',root/'v73/timeline.json',(367,437),(222,334)),('v74',d74,d74/'timeline.json',(597,663),(465,575))]:
    raw=[f.read_bytes().decode('utf8','replace') for f in sorted(folder.glob('*.log'))]
    rows=json.loads(timeline.read_text(encoding='utf8'))
    assert len(raw)==(45 if v=='v73' else 38)
    assert len(rows)==len({r['us'] for r in rows})
    def region(seconds):return [r for r in rows if seconds[0]*1e6<=r['us']<seconds[1]*1e6]
    def stats(s):
        n=sum(x['n'] for x in s)
        return dict(start_end_us=[s[0]['us'],s[-1]['us']],windows=len(s),samples=n,
                    gpu_busy_pct=round(sum(x['gpu']*x['n'] for x in s)/10/n,2),
                    gpu_ge_90pct_windows=sum(x['gpu']>=900 for x in s),
                    sw_limits=[sum(x[k] for x in s) for k in ['cap0','cap1','gcap']],
                    sensor_peak_C=max(x['temp10'] for x in s)/10,
                    requested_top_pct=[round(100*sum(x[k] for x in s)/n,2) for k in ('top0','top1')])
    region_rows=region(search)
    checks={}
    for threshold in [10,15,20]:
        # Select first to last busy window, preserving all the lower-utilisation gaps in between.
        busy=[i for i,x in enumerate(region_rows) if x['gpu']>=10*threshold]
        segment=region_rows[busy[0]:busy[-1]+1]
        assert all(0<b['us']-a['us']<3000000 for a,b in zip(segment,segment[1:]))
        s=stats(segment)
        s['below_samples']=sum(x['below'] for x in segment)
        parsed=p(raw,s['start_end_us'][0],s['start_end_us'][1])
        assert parsed['cpu']['windows']==s['windows'] and parsed['cpu']['gpu_busy_pct']==s['gpu_busy_pct']
        checks[str(threshold)]=s
    report['GB5_Metal'][v]=dict(search_s=search,edge_busy_threshold_pct=checks)
    report['GB5_CPU'][v]=dict(estimated_seconds=cpu,activity=stats(region(cpu)),previous_60s=stats(region((cpu[0]-60,cpu[0]))))
    print(v, 'Metal edge sensitivity',[(t,x['windows'],x['gpu_busy_pct']) for t,x in checks.items()])
    if v=='v74':
        b=p(raw,603000000,657000000)
        assert b==result['estimated_windows']['GB5-Metal']['summary']
        assert b['submit']['lookups']==0 and b['gpu']['submissions']==b['submit']['timed']==3679
        scan=p(raw)['scan']['latest_since_boot']
        assert scan['guards']==scan['expired']==1844 and scan['flips']==9601
        assert any('module contains unresolved function constants' in s and 'crash Geekbench 6[513] signal 6' in s for s in raw)
        report['v74_GB5_Metal_603_657s']={'submissions':b['gpu']['submissions'],'surface_lookups':b['submit']['lookups'],
            'measured_bo_scan_and_flush_us':b['gpu']['flush_sum_us'],'fraction_of_54s_pct':round(100*b['gpu']['flush_sum_us']/54000000,4)}
        report['v74_last_scan_report']=scan
for k in ['GB5-single','GB5-multi','GB5-Metal']:
    r=report['scores'][k]
    r['v61']={'GB5-single':1984,'GB5-multi':6369,'GB5-Metal':11855}[k]
    r['v74_change_from_v61_pct']=round((r['v74']/r['v61']-1)*100,2)
report['GB6_reference']={'source':'https://www.tomsguide.com/phones/android-phones/xiaomi-15-review','same_device':False,
    'android':[2972,9330],'v74_ratio_pct':[round(report['scores'][k]['v74']/denom*100,2) for k,denom in [('GB6-single',2972),('GB6-multi',9330)]]}
(out/'v74-cross-check.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
print(report['v74_GB5_Metal_603_657s'])
print('v73/v74 snapshot cross-check passed')