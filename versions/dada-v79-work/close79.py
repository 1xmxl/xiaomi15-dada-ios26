from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v79-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v79-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

import hashlib,zipfile,shutil,os
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
a=json.loads((out/'audit79.json').read_text())
assert a['internal_only'] and not a['phone_validated'] and (w/'v79-review.md').stat().st_size>4500
shutil.copyfile(w/'v79-review.md',out/'v79-review.md')
files='''kernel79.py guard79.py regress79.py frontend79.py Stitch79.hpp batch79.cpp emu79.py footprint79.py sites79.py logcheck79.py windows79.py audit79.py proof79.py time79.py inherited79.py decode79.py
stress79.py irprobe79.py irselect79.py hold79.py
stress.json probes.json selection79.json independent.json ir79-review.sha256
guard.log regress.log testSpec77.log lookup78.log checkReply78.log batch79.log decode.log build.log emu.log footprint.log sites.log time.log mem.log logcheck.log
sites79.json gpu-windows79.json display-windows79.json mem-results.json decoded79.json recovery79.sha256'''.split()
use=[w/f for f in files]+sorted(w.glob('*.diff'))+sorted(w.glob('copyio*.json'))+[out/'audit79.json',out/'v79-review.md']
assert len(list(w.glob('*.diff')))==6
z=out/'v79-evidence.zip'
with zipfile.ZipFile(z,'w',zipfile.ZIP_DEFLATED) as f:
 for p in use:
  assert p.stat().st_size and p.suffix not in ['.bin','.dylib','.o','.cpo']
  assert b'PRIVATE KEY-----' not in p.read_bytes()
  f.write(p,p.name)
with zipfile.ZipFile(z) as f:
 assert not f.testzip() and len(f.namelist())==len(use)
 for p in use:assert f.read(p.name)==p.read_bytes()
(out/'SHA256SUMS.txt').write_text(''.join(sha(p)+'  '+p.name+'\n' for p in [z,out/'v79-review.md',out/'audit79.json']))
print('verified',len(use),'files in archive',z.stat().st_size,sha(z))
mp=w.parent/'download-edge/ios-dada/PROJECT_MEMORY.md'
oldbytes=mp.read_bytes()
anchor='- 2026-12-13 v78 '.encode()
line='''- 2026-12-13 v79 仅在 F:/dada-v79-work/internal 生成和回读，未上机、未发包。改动和验证见 F:/dada-v79-out/v79-review.md、audit79.json 与 v79-evidence.zip。内核 c80b63d8eb0942d7，Metal 38a7506fbc2bb605，沿用 v76 Turnip 和正常调频温控。XNU copyio 14 次离线对照，已测长度中两个方向指令数都不再回退。显示按直显槽保护 GPU 提交到发布标记的窗口，改为送屏后记账，新增 v79 scan changed/busy/replaced/failed，忙时可能丢帧。GB6 前端一次分配拼接输出，阶段日志 v79 DAG，尚无完整系统服务或真机结果。旧 windows78.py 的 waits 字段相互覆盖，改用 windows79.py，11 个 GB5 窗口 GPU 等待 3925 次，生产者跨队列等待 0 次。IR3 新候选在既有 1967 个样例中只选中 3 个，压力组编译中位数上升 33%，保留在实验目录。不能声称跑分提升、80% 或闪回与闪退已修复。恢复使用 F 盘各版本 recovery77/78/79.tar.gz 及 ir3-recovery78.tar.gz、ir79-review.tar.gz。使用前先读本文件底层开发准则。
'''
if '- 2026-12-13 v79 '.encode() not in oldbytes:
 assert oldbytes.count(anchor)==1
 before=w/'memory-before.md'
 if not before.exists():before.write_bytes(oldbytes)
 assert before.read_bytes()==oldbytes
 new=oldbytes.replace(anchor,line.replace('\n','\r\n' if b'\r\n' in oldbytes else '\n').encode()+anchor)
 assert mp.read_bytes()==oldbytes
 tmp=w/'tmp/memory-v79.tmp';tmp.write_bytes(new)
 os.replace(tmp,mp);assert mp.read_bytes()==new
print('project notes verified')
