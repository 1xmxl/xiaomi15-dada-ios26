from pathlib import Path as P
import hashlib,json,re,zipfile,shutil
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
v=json.loads(P('verified88.json').read_bytes())
prior=json.loads(P('../dada-port87/verified87.json').read_bytes())
assert not any(v[k] for k in ['complete','release_ready','device_tested','radio_enabled'])
assert h(P('internal/port88-internal-unreleased.bin'))==v['sha256']
assert v['components']==prior['changes'] and v['nodes']==847
manifest=json.loads(P('merged.json').read_bytes())
old=json.loads(P('../dada-port87/gpu.json').read_bytes())
def index(d):
 return {P(k).name.removeprefix('port85-'):value for k,value in d.items() if not k.endswith('-kernel')}
a=index(old);b=index(manifest)
assert len(a)==len(b)==1146
assert a.keys()==b.keys()
delta=sorted(name for name in b if a[name]!=b[name])
assert delta==['MiniIOMobileFramebuffer.cpo','psci_smp.o'],delta
log=P('../dada-port86/current-session.txt').read_text().strip()
data=json.loads((P(log)/'observed86.json').read_bytes())
assert len(data['logs'])==47
dev=set();miss=set()
for key,sha in data['logs'].items():
 f=P(log)/key
 assert h(f)==sha
 s=f.read_bytes().decode(errors='ignore')
 dev.update(re.findall(r'/dev/ufs_(modemst1|modemst2|fsg|fsc)\b',s))
 miss.update(re.findall(r'failed lookup: name = (com.apple.commcenter[\w.]+)',s))
assert len(dev)==4
checks={}
for name in ('overlay88','cadence88','waittest88'):
 checks[name]=P(name+'.log').read_text().count('PASS')
 assert checks[name]==2
stats=dict(objects_changed=delta,host_pass_counts=checks,previous_logs=47,previous_nodes=sorted(dev),previous_failed_lookups=sorted(miss),layout_verified=False,live_mobile_service_verified=False,device_tested=False)
P('audit88.json').write_text(json.dumps(stats,indent=2))
print(stats)

