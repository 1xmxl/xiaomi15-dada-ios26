from pathlib import Path as P
import json, os, hashlib, re
r=P('report96.md').read_text()
for name in re.findall(r'\]\(([^)]+)\)',r):
 if not name.startswith('https://'):assert P(name).is_file(),name
ref=json.loads(P('verified96.json').read_bytes())
assert ref['sha256'] in P('audit96.log').read_text()
assert P('timing96.log').read_text().count('replay d=')==6
assert P('sensors.csv').read_bytes()==P('../dada-port95/review96/sensors.csv').read_bytes()
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert ref['sha256']==h(P('internal/port96-internal-unreleased.bin'))
assert ref['kernel']==h(P('perf96-kernel'))
files=[p for p in P('.').glob('*') if p.suffix in ('.log','.json','.patch','.inc','.py','.csv','.sum','.c','.cpp') or p.name in ['samples','report96.md']]
P('evidence96.sha256').write_text(''.join(h(p)+'  '+p.name+'\n' for p in sorted(files)))
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes()
mark='## 当前工作方式'.encode()
note=('- 2026-12-14 V96 离线候选在 F:/dada-port96/report96.md。由 V93 直接生成，5 个对象变更。按用户要求排除 K90 整套温控。CPU 重复降档与恢复、SCMI 映射及固件回读、测温去重和缺读处理、QMUX 桥接和 RAM 副本保护已编入。426 对安卓温度回放中两组上限各有 37、33 次高一档，非跑分。最终 USB 载荷 '+ref['sha256']+'。手机未连接，未刷写，未启用 MPSS，蜂窝功能及性能未实测。下一步临时 USB 先看 D96 SCMI、fw 与 D96 GPT 主备布局，核清 CommCenter 与 MPSS 后再推进，勿把编译通过当作基带可用。V93 仍为基准。').encode()
if note not in b:
 assert b.count(mark)==1
 backup=P('memory-before96.md')
 if not backup.exists():backup.write_bytes(b)
 assert backup.read_bytes()==b
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 temp=m.with_suffix('.offline96.tmp')
 assert not temp.exists()
 temp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b
 os.replace(temp,m)
assert m.read_bytes().count(note)==1
print('PASS verified handoff',len(files))
