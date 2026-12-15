from pathlib import Path as P
import zipfile,hashlib,shutil,os,json
z=P('evidence94.zip')
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report=P('report94.md').read_text(encoding='utf8')
for tag in ['main','sched']:
 sha=h(P('internal/port94-'+tag+'-internal-unreleased.bin'))
 assert sha in report and sha==json.loads(P('verified94-'+tag+'.json').read_bytes())['sha256']
assert P('audit94.log').read_text().count('PASS')==5 and 'PASS offline 45' in P('replay94.log').read_text()
P('archives94.json').write_text(json.dumps({p.name:h(p) for p in P('.').glob('*.tgz')},indent=2))
files=[p for p in P('.').iterdir() if p.is_file() and (p.suffix in {'.py','.patch','.sh','.json','.log','.filelist','.inc','.samples'} or p.name in {'report94.md','unit94.c'}) and p.name not in ['bias94.py','makepack94.py','refine94.py']]
with zipfile.ZipFile(z,'w',zipfile.ZIP_DEFLATED) as a:
 for p in sorted(files):a.write(p)
with zipfile.ZipFile(z) as a:
 assert a.testzip() is None and all(a.read(p.name)==p.read_bytes() for p in files)
print(len(files),h(z))
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes()
mark='## 当前工作方式'.encode()
note='- 2026-12-14 V94 离线诊断与核验见 F:/dada-port94/report94.md。两套内部载荷均未上机，未刷写。优先主版 port94-main，仅在确有必要时使用增加切换计数的 port94-sched。V93 仍为实测基线 1816/6338/19153。多核先查分域温控，单核查 D94B 的实际调度偏好及 D94T 的最高档条件，未改变控制策略，未证实性能变化。日志用 capture94.py 和 parse94.py。基带保持关闭。'.encode()
if note not in b:
 assert b.count(mark)==1
 backup=P('memory-before94.md')
 if not backup.exists():shutil.copy2(m,backup)
 assert backup.read_bytes()==b
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 temp=m.with_suffix('.v94.tmp')
 assert not temp.exists()
 temp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b
 os.replace(temp,m)
assert m.read_bytes().count(note)==1
print('record verified')
