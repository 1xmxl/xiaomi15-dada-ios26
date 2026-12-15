from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

import zipfile,hashlib,shutil
def digest(data):return hashlib.sha256(data).hexdigest()
members={}
def add(p,name):
 assert p.is_file(),p
 assert name not in members
 assert p.suffix not in {'.bin','.a','.dylib','.ps1','.exe','.o','.cpo'}
 data=p.read_bytes()
 assert not re.search(rb'BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY|LOCAL_BUILD_KEY|\.ssh[/\\]',data),p
 members[name]=data
def group(groupname,items):
 for n in items.split():add(w/n,groupname+'/'+n)
add(w/'v77-review.md','v77-review.md')
for path in sorted(w.glob('*.diff')):
 add(path,('excluded/' if path.name=='translator77.diff' else 'diff/')+path.name)
group('source','locore.s sched_prim.c hakios_cpu_idle.c hakios_dada_cpu.c hakios_dada_dpu.c MiniIOMobileFramebuffer.cpp RedwoodGPU.cpp redwood_gpu_zpool.inc DAG75.hpp Specialize77.hpp NativeBridgeMetalFrontend.mm')
for fn in ('ray77.diff','linkfix77.diff'):
 for name in re.findall(r'^\+\+\+ b/(gpu-rt/.*\.rs)$',(w/fn).read_text(),re.M):add(w/name,'source/'+name)
group('checks','audit77.py table-audit77.py verify-rebuilt.py expanded77.py decode77.py kernel77.py test77.py test75.py test74.py bounds77.py bounds77.cpp dpu77.cpp layers77.cpp hold75.cpp sched77.cpp scan75.cpp sync75.cpp time77.py lookup77.cpp testSpec77.cpp messages77.cpp emuPacked77.py compare_table77.py selected77.py linkfix77.py ray77.py evidence77.py pack77.py verify-dev.c')
group('evidence','audit77.json verified.json observed76.tsv observed77.tsv table-audit77.json ir77.tsv retry.tsv read830.json compiler77.json linux-sources.json win-sources.json decoded-final.json archives77.json signed77.json zero77.json unknown77.json recovered-files.json link.filelist recovery77.sha256 selected77.json')
group('logs','recover-build.log recover-test.log recover-bounds.log recover-wifi.log observed76.log observed77.log selected77.log link-final.log ios-final.log air-tests.log link-tests.log ray-before.log rust-regression.log look.log time77.log emuPacked77.log final-spec.log retry.log pack77.log')
group('excluded','loops77.tsv dynamic77.json dynamic77.py')
r=json.loads((out.parent/'dada-v76-out/v76-on-device.json').read_text())
members['evidence/v76-summary.json']=json.dumps({k:r[k] for k in ('scores','observations','snapshots','summary','estimated_windows','limitations','crash_analysis')},ensure_ascii=False,indent=2).encode()
out.mkdir(exist_ok=True)
archive=out/'v77-offline.zip'
report=out/'v77-review.md'
sums=out/'SHA256SUMS'
def make_sums(m):return ''.join(f'{digest(data)}  {name}\n' for name,data in sorted(m.items())).encode()
members['SHA256SUMS']=make_sums(members)
with zipfile.ZipFile(w/'tmp/v77-offline.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=7) as z:
 for name,data in members.items():z.writestr(name,data)
with zipfile.ZipFile(w/'tmp/v77-offline.zip') as z:
 assert z.testzip() is None and len(z.namelist())==len(members)
 assert all(z.read(k)==b for k,b in members.items())
for src,dst in [(w/'tmp/v77-offline.zip',archive),(w/'v77-review.md',report)]:
 assert not dst.exists() or src.read_bytes()==dst.read_bytes(),dst
 if not dst.exists():os.replace(src,dst) if dst==archive else shutil.copyfile(src,dst)
sums.write_bytes(make_sums({a.name:a.read_bytes() for a in (archive,report)}))
print(len(members),archive.stat().st_size,sums.read_text())
