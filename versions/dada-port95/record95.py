from pathlib import Path as P
import json,hashlib,zipfile,os
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
j=lambda p:json.loads(P(p).read_bytes())
assert h(P('internal/port95-internal-unreleased.bin'))==j('verified95.json')['sha256'] and j('verified95.json')['sha256'] in P('report95.md').read_text(encoding='utf8')
assert j('tree95.json')['sha']==j('head.json')['commit']['tree']['sha'] and not j('tree95.json')['truncated']
tree=j('tree95.json')['tree']
for s,k in [('hakios_dada_cpu.c','../dada-port85/donor.c'),('hakios_cpu_idle.c','../dada-port85/idle85.c'),('sched-w46-upmigrate.patch','../dada-port87/sched-w46-upmigrate.patch'),('arm64-perf-w51.patch','../dada-port89/arm64-perf-w51.patch'),('sched-jetsam-t106.patch','jetsam.patch')]:
 b=P(k).read_bytes().replace(b'\r\n',b'\n')
 assert [i['sha'] for i in tree if i['path'].endswith('/'+s)]==[hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()]
assert 'PASS 1848' in P('prime95.log').read_text() and 'PASS 3234' in P('nonempty95.log').read_text()
items=[p for p in P('.').iterdir() if p.is_file() and p.suffix in ('.json','.log','.py','.patch','.sym','.filelist','.md','.c') and p.name not in ('memory-before95.md','tune95.py','fast95.py','first95.log','jetsam.patch','wave53cpu.c','wave53idle.c','hakios_dada_cpu.c','hakios_cpu_idle.c','tree95.json','forks.json','fork-head.json','head.json','wave53.json')]
with zipfile.ZipFile('evidence95.zip','w',zipfile.ZIP_DEFLATED) as z:
 for p in items:z.write(p)
with zipfile.ZipFile('evidence95.zip') as z:assert z.testzip() is None and all(z.read(p.name)==p.read_bytes() for p in items)
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes();mark='## 当前工作方式'.encode()
note='- 2026-12-14 F:/dada-port95/report95.md。V95 基于实测 V93 的独立 CPU 候选版，internal/port95-internal-unreleased.bin。核对红魔跑分提交 9a25e80 与主分支 2399474。只改选核、空闲时间查询和调频计算开销，保留温控与动态策略，移除 V94 热路径统计。编译、回读、决策对比及 ARM64 仿真通过，未上机、未刷写，未证明跑分改善或无回退。V93 仍为基线，不主动要求中间测试。'.encode()
if note not in b:
 bak=P('memory-before95.md')
 if not bak.exists():bak.write_bytes(b)
 assert bak.read_bytes()==b and b.count(mark)==1
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 tmp=m.with_suffix('.v95.tmp');assert not tmp.exists()
 tmp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b
 os.replace(tmp,m)
assert m.read_bytes().count(note)==1
print('verified',len(items),h(P('evidence95.zip')))

