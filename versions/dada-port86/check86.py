import json,hashlib,shutil,zipfile
from pathlib import Path as P
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
r=json.loads(P('verified86.json').read_bytes())
v=json.loads(P('../dada-port85/verified85.json').read_bytes())
assert len(r['images'])==5 and not r['device_tested']
d={}
for name,t in r['images'].items():
 key=name.split('-')[1]
 assert h(P('internal')/name)==t['sha256']
 assert t['nodes']==(847 if key=='prime' else 844)
 assert h(P('RedwoodMetal'))==t['metal']
 assert t['turnip']==v['images']['port85-perf-internal-unreleased.bin']['turnip']
 assert ('mpss_probe=1' in t['cmd'])==(key=='cell')
 assert len(t['cmd'])+91<1024
 assert ('dadacpu_profile=2' in t['cmd'])==(key in ('gpu','prime','perf'))
 d[key]=t
assert d['gpu']['cmd']==d['prime']['cmd']==d['perf']['cmd']
assert d['gpu']['kernel']==d['prime']['kernel']!=d['perf']['kernel']
assert len(set(t['kernel'] for t in d.values()))==4
assert all(h(P('../dada-port85/internal')/name)==x['sha256'] for name,x in v['images'].items())
a=json.loads(P('system86.json').read_bytes())
assert next(iter(a['cc'].values())) in P('../dada-port81/rm/scripts/userland/mk_commcenter_bb.py').read_text()
assert 'ALL 5/5' in P('m3-dada.log').read_text() and P('w54-adapted.log').read_text().count('50000 fuzz')==2
assert 'PASS 512' in P('retire86.log').read_text() and len(P('mask86.log').read_text().splitlines())==2
r.update(upstream=v['upstream'],cutout=v['cutout'],previous_translation_tests=v['translation_tests'],system_info=a)
P('verified86.json').write_text(json.dumps(r,indent=2))
with zipfile.ZipFile('evidence86.zip','w',zipfile.ZIP_DEFLATED) as f:
 for g in ('*86.py','*.patch','*.inc','*.primelist','*.plist','*.json','*.log','*.md','mask86.c','results/*.patch','results/*.json','results/*.filelist','rm/scripts/kernel/m3_dada.py'):
  for p in P('.').glob(g):
   if p.name.startswith('memory-'):continue
   f.write(p)
with zipfile.ZipFile('evidence86.zip') as f:assert not f.testzip()
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
s=m.read_text(encoding='utf8')
key='## 当前工作方式'
assert key in s
if 'dada-port86/report86.md' not in s:
 shutil.copy2(m,P('memory-before86.md'))
 note='- 2026-12-13 续接见 F:/dada-port86/report86.md、verified86.json 和 evidence86.zip。V86 五份内部镜像回读通过，仅离线。gpu 版红魔 profile 2 和 GPU 驱动已链接，perf 对照保留原提交路径，prime 增加 272 项独立预热。静态胶囊上移 12 像素。更正 V85 判断，系统卷 26.6.2（23G90）CommCenter 哈希匹配，但 XPC 服务查找失败；cell 仅只读探测。无实机性能或网络结论，保持用户关机离线要求，保留 V84/V85。'
 m.write_text(s.replace(key,key+'\n\n'+note,1),encoding='utf8')
print('PASS 5 V86 images, 4 V85 references, GPU/prime matched, tests, evidence archive',h(P('evidence86.zip')))

