import runpy, json, re, hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
w=Path(__file__).resolve().parent
out=w.parent/'dada-v76-out'
m=runpy.run_path(str(out/'parse-v76-log.py'))
test=runpy.run_path(str(w/'test_capture76.py'))
texts=test['src']
z=m['benchmark_processes'](texts,m['parse'](texts))
assert z['513']['names']==['Geekbench 6'] and z['566']['names']==['Geekbench 5'] and z['566']['gpu_span'] is None
lines=['v75 bypid us=100 pid 566 15 ms/2 pid 513 31 ms/1\n','v75 bypid us=200 pid 566 29 ms/9\n']
b=m['benchmark_processes'](texts,m['parse'](lines+lines))
assert b['566']['gpu_span']==dict(span_ms=44,count=11) and b['513']['gpu_span']==dict(span_ms=31,count=1)
assert any("unresolved function constants" in l for l in m['diagnostics'](texts))
print('GB5 and GB6 PID replay, missing vs zero, overlapping snapshots, crash extraction passed')
def digest(data):return hashlib.sha256(data).hexdigest()
report=json.loads((w/'verified.json').read_text())
name='dada-v76-7core-usb.bin'
assert report[name]['sha256']==digest((out/name).read_bytes())=='5e8e9ddd2492238e65a91dfe97dc19fadf0d363763b90358f3e58fbf89dcf6ae'
for filename,key in [('RedwoodMetal','metal'),('dada-v76-kernel','kernel')]:
 assert report[key]==digest((w/filename).read_bytes())
ident=hashlib.sha256()
for base in (w/'gpu-rt',w/'gpu-bridge/frontend'):
 for source in sorted(base.rglob("*")):
  if source.is_file() and (source.suffix==".rs" or source.name in ("Cargo.toml","Cargo.lock")):
   ident.update(source.relative_to(base).as_posix().encode()+b"\0")
   ident.update(hashlib.sha256(source.read_bytes().replace(b"\r\n",b"\n")).digest())
assert ident.hexdigest()[:32]==report['runtime'] and report['runtime'].encode() in (w/'RedwoodMetal').read_bytes()
for f in ('NativeBridgeMetalFrontend.mm','DAG75.hpp'):
 assert (w/f).read_bytes()==(w.parent/'dada-v75-work'/f).read_bytes()
assert len(list(out.glob('*.bin')))==1
assert report['nodes']==844 and report['dry_run'] is False
assert '300 bridge/class exports retained, 3949 code pages and bundle slots verified' in (w/'link.log').read_text()
assert '47 passed; 0 failed' in (w/'lastinterp.log').read_text() and '65536 patterns match' in (w/'final-ios.log').read_text()
results=json.loads((w/'real76.json').read_text())
assert len(results)==158 and all(v['state']=='same' for v in results.values())
assert len(list((w/'prodspv').glob('*.spv')))==12
assert all(p.read_bytes()==(w/'candidate'/p.name).read_bytes() for p in (w/'prodspv').glob('*.spv'))
print('runtime ID',report['runtime'],'kernel + metal + payload integrity, profiles and signing log OK')
print('one staged package',name,report[name]['bytes'],report[name]['sha256'])
