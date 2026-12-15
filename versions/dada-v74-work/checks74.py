from pathlib import Path
import runpy,tempfile,json,hashlib,subprocess,re,struct,os
w=Path(__file__).resolve().parent
o=Path('F:/dada-v74-out')
meta=json.loads((w/'verified.json').read_text())
original=json.loads((w/'v73/verified.json').read_text())
name='dada-v74-7core-usb.bin'
h=lambda b:hashlib.sha256(b).hexdigest()
payload=(o/name).read_bytes()
assert len(payload)==meta[name]['bytes'] and h(payload)==meta[name]['sha256']
kernel=(w/'dada-v74-kernel').read_bytes()
assert payload[32:32+len(kernel)]==kernel and h(kernel)==meta['kernel']
assert h((w/'RedwoodMetal').read_bytes())==meta['metal'] and meta['turnip']==original['turnip']
assert meta['base']==original['dada-v73-7core-usb.bin']['sha256']
assert meta['nodes']==original['nodes']==844
assert re.sub(r'epoch=\d+','epoch=',meta[name]['cmdline'])==re.sub(r'epoch=\d+','epoch=',original['dada-v73-7core-usb.bin']['cmdline'])
assert h((w/'ios26-build-dada-v74-20261212.tar.gz').read_bytes())=='8bb9e0f43b38e8f552d5c91463b395a9edc55121dffcc8ac1900db307c9ce493'
parse=runpy.run_path(str(o/'parse-v74-log.py'))['parse']
capture=runpy.run_path(str(o/'capture-v74.py'))['capture']
s=(w/'v73/synthetic.log').read_text()+'\nv74 submit us=2 lookups=4 probes=3 hits=2 timed=3 work_us=48 take_us=66\nddpu: v74 scan us=5 flips=1 repeat=0 guards=0 expired=0 timeout=0 panel_busy=0 tracking=1\nddpu: v74 scan us=6 flips=601 repeat=12 guards=4 expired=1 timeout=0 panel_busy=1 tracking=1\n'
r=parse([s,s,'v74 submit us=3 lookups=4 '])
assert r['submit']['probes_per_lookup']==0.75 and r['submit']['invalid_or_partial']==1 and r['submit']['duplicate_windows']==1
assert r['scan']['latest_since_boot']['flips']==601 and r['scan']['windows']==2 and parse([s],3,5)['scan']['windows']==1
assert r['gpu']['windows']==1 and r['cpu']['samples']==200 and r['frame']['frames']==60
try:parse([s,s.replace('probes=3','probes=6')])
except ValueError:pass
else:raise AssertionError('conflicting snapshots silently merged')
calls=[]
def mock(args,**kw):
 calls.append(args[1:])
 if 'get_staged' in args:Path(args[-1]).write_text(s)
 return subprocess.CompletedProcess(args,0,b'xnuloader\tfastboot\n')
with tempfile.TemporaryDirectory(dir=w/'tmp') as d:
 assert capture(Path(d),w/'checks74.py',mock).read_text()==s
 assert calls[:2]==[['devices'],['-s','xnuloader','oem','log']] and calls[2][:3]==['-s','xnuloader','get_staged'] and len(calls)==3
old=[p.read_bytes().decode('utf8','replace') for p in sorted((w/'logs').glob('*.log'))]
r=parse(old);ref=json.loads((w/'logs/summary.json').read_text())
assert all(r[k]==v for k,v in ref.items()) and len(old)==45
assert not r['submit']['windows'] and not r['scan']['windows']
rows=json.loads((w/'v73/timeline.json').read_text())
series={}
for title,lo,hi in [('GB5-CPU',222,334),('GB5-Metal',373,430),('GB6-CPU',552,844)]:
 a=[v for v in rows if lo<=v['us']/1e6<hi]
 series[title]=dict(estimated_boot_seconds=[lo,hi],windows=len(a),average_gpu_busy_pct=round(sum(v['gpu'] for v in a)/len(a)/10,2),peak_window_gpu_busy_pct=max(v['gpu'] for v in a)/10,peak_sensor_C=max(v['temp10'] for v in a)/10,**{k:sum(v.get(k,0) for v in a) for k in ['n','cap0','cap1','gcap','hw','queued','below']})
print(series)
assert any('signal 11 pc 19f2f1688' in v and 'NBFunction libraryData (answered nil)' in v for v in old)
assert 0x19f2f1688-0x1912c000==0x1861c5688
record={'version':'v73-7core-usb','snapshots':len(old),'summary':ref,'estimated_intervals':series,'user_scores':{'GB5':[2005,6441,12400],'GB6':[2510,7296,'SIGSEGV']},'fault':{'pc':'0x19f2f1688','slide':'0x1912c000','unslid':'0x1861c5688','far':0,'selector':'newLibraryWithDAG:functions:error:'}}
(o/'v73-baseline.json').write_text(json.dumps(record,indent=2))
print('PASS: SHA256, embedded kernel, unchanged boot options apart from epoch, Turnip, archive, 45 v73 logs, v74 parser, synthetic overlap, truncation, conflict and read-only mock capture')
